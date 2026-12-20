import os
import re
import shutil
import stat
import sys
import tempfile

from git import Git, Repo
from git.exc import GitCommandError

# Yalnızca herkese açık GitHub HTTPS adresleri: https://github.com/<kullanıcı>/<repo>
GITHUB_URL_RE = re.compile(
    r"^https://github\.com/(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/"
    r"(?P<repo>[A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$"
)

CLONE_TIMEOUT_S = 90
LS_REMOTE_TIMEOUT_S = 20
_GIT_ENV = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


class InvalidRepoUrlError(ValueError):
    """Repo adresi kabul edilen biçimde değil."""


class CloneError(RuntimeError):
    """Repo indirilemedi."""


class GitFetcher:
    @staticmethod
    def normalize_url(repo_url: str) -> str:
        """Adresi doğrular ve 'https://github.com/owner/repo.git' biçimine getirir.

        Yerel klasör yolları, file:// ve diğer protokoller reddedilir; aksi
        halde sunucudaki dosyalar 'klonlanıp' dışarı sızdırılabilirdi.
        """
        match = GITHUB_URL_RE.match(repo_url.strip())
        if not match or match.group("repo") in {".", ".."}:
            raise InvalidRepoUrlError(
                "Geçersiz repo adresi. Örnek: https://github.com/kullanici/proje"
            )
        return f"https://github.com/{match.group('owner')}/{match.group('repo')}.git"

    @staticmethod
    def repo_key(repo_url: str) -> str:
        """Depolarda reponun anahtarı: 'github.com/owner/repo' (GitHub büyük/küçük harf ayırmaz)."""
        url = GitFetcher.normalize_url(repo_url)
        return url.removeprefix("https://").removesuffix(".git").lower()

    @staticmethod
    def remote_head(repo_url: str, ref: str = "") -> str | None:
        """Varsayılan dalın (ya da ``ref`` dalının / etiketinin) son commit'i,
        repoyu indirmeden (git ls-remote).

        Bulunamazsa None: analiz yine indirmeyle devam eder, yalnızca önbellek
        kontrolü atlanır.
        """
        url = GitFetcher.normalize_url(repo_url)
        ref = (ref or "").strip()
        if ref and not _REF_RE.match(ref):
            raise RefNotFoundError(f"Geçersiz dal / commit adı: {ref!r}")
        if _SHA_RE.match(ref):
            return ref
        patterns = [f"refs/heads/{ref}", f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}"] if ref else ["HEAD"]
        kwargs = {"env": _GIT_ENV}
        if sys.platform != "win32":
            kwargs["kill_after_timeout"] = LS_REMOTE_TIMEOUT_S
        try:
            output = Git().ls_remote(url, *patterns, **kwargs)
        except Exception:
            return None
        found = dict(reversed(line.split("\t", 1)) for line in output.splitlines() if "\t" in line)
        for pattern in reversed(patterns):  # etiketlerde işaret ettiği commit önce
            sha = found.get(pattern, "")
            if _SHA_RE.match(sha):
                return sha
        return None

    @staticmethod
    def commit_of(path: str) -> str | None:
        """Klonlanan klasörün HEAD commit'i."""
        try:
            return Repo(path).head.commit.hexsha
        except Exception:
            return None

    @staticmethod
    def clone_repository(repo_url: str) -> str:
        """
        GitHub URL'sini doğrular, işletim sisteminin geçici (temp) dizinine
        yalnızca son commit'i (depth=1) klonlar ve klasörün yolunu döndürür.
        İş bitince klasörü GitFetcher.cleanup ile silmek çağıranın görevidir.
        """
        url = GitFetcher.normalize_url(repo_url)
        temp_dir = tempfile.mkdtemp(prefix="codemap_repo_")
        print(f"[*] İndiriliyor: {url}")
        print(f"[*] Hedef Klasör: {temp_dir}")

        clone_kwargs = {}
        if sys.platform != "win32":  # GitPython bu özelliği Windows'ta desteklemiyor
            clone_kwargs["kill_after_timeout"] = CLONE_TIMEOUT_S

        try:
            Repo.clone_from(
                url,
                temp_dir,
                depth=1,
                single_branch=True,
                # Özel repo için kullanıcı adı/şifre sorup sunucuyu kilitlemesin
                env=_GIT_ENV,
                **clone_kwargs,
            )
        except GitCommandError as e:
            GitFetcher.cleanup(temp_dir)
            raise CloneError(
                "Repo indirilemedi. Adresin doğru ve reponun herkese açık olduğundan emin olun."
            ) from e
        except Exception:
            GitFetcher.cleanup(temp_dir)
            raise

        print("[+] Klonlama başarılı!")
        return temp_dir

    @staticmethod
    def cleanup(path: str) -> None:
        """Klonlanan klasörü siler. Windows'ta .git içindeki salt okunur dosyaları da kaldırır."""
        if not path or not os.path.isdir(path):
            return

        def make_writable_and_retry(func, target, _exc):
            try:
                os.chmod(target, stat.S_IWRITE)
                func(target)
            except OSError:
                pass

        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=make_writable_and_retry)
        else:
            shutil.rmtree(path, onerror=make_writable_and_retry)


# Dal, etiket, SHA, HEAD~2 ya da pull/<n>/head.
# Seçenek gibi görünen ("-...") ya da ".." içeren adlar reddedilir.
_REF_RE = re.compile(r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/+~^-]{1,200}$")
HISTORY_TIMEOUT_S = 300
MAX_BRANCH_SCAN = 30


class RefNotFoundError(ValueError):
    """Verilen dal / commit / PR repoda bulunamadı."""


class HistoryRepo:
    """Değişiklik analizi için geçmişiyle klonlanmış repo.

    Dosya içerikleri (blob) indirilmez (``--filter=blob:none``); ``git diff``
    ve commit çıkarma gerektiğinde yalnızca ilgili dosyalar indirilir.
    ``with HistoryRepo(url) as repo: ...`` biçiminde kullanılır; çıkışta silinir.
    """

    def __init__(self, repo_url: str) -> None:
        self.url = GitFetcher.normalize_url(repo_url)
        self.path = tempfile.mkdtemp(prefix="codemap_history_")
        self._worktrees: list[str] = []
        kwargs = {}
        if sys.platform != "win32":
            kwargs["kill_after_timeout"] = HISTORY_TIMEOUT_S
        try:
            self.repo = Repo.clone_from(self.url, self.path, no_checkout=True,
                                        multi_options=["--filter=blob:none"], env=_GIT_ENV, **kwargs)
        except GitCommandError as e:
            GitFetcher.cleanup(self.path)
            raise CloneError(
                "Repo indirilemedi. Adresin doğru ve reponun herkese açık olduğundan emin olun."
            ) from e
        except Exception:
            GitFetcher.cleanup(self.path)
            raise

    def __enter__(self) -> "HistoryRepo":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def _git(self, *args: str) -> str:
        return self.repo.git.execute(["git", *args], env=_GIT_ENV)

    def _rev_parse(self, ref: str) -> str | None:
        try:
            sha = self._git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").strip()
        except GitCommandError:
            return None
        return sha if _SHA_RE.match(sha) else None

    def resolve(self, ref: str) -> str:
        """Dal adı, etiket, (kısa) SHA ya da ``pull/12/head`` -> tam SHA."""
        ref = (ref or "").strip()
        if not _REF_RE.match(ref):
            raise RefNotFoundError(f"Geçersiz dal / commit adı: {ref!r}")
        for candidate in (ref, f"origin/{ref}"):
            sha = self._rev_parse(candidate)
            if sha:
                return sha
        try:  # PR başı ya da varsayılan dal dışında bir ref: sunucudan iste
            self._git("fetch", "--quiet", "--filter=blob:none", "origin", ref)
        except GitCommandError as e:
            raise RefNotFoundError(f"'{ref}' repoda bulunamadı.") from e
        sha = self._rev_parse("FETCH_HEAD")
        if not sha:
            raise RefNotFoundError(f"'{ref}' repoda bulunamadı.")
        return sha

    def head(self) -> str:
        return self.resolve("HEAD")

    def pull_request(self, number: int) -> tuple[str, str]:
        """PR'ın (taban, baş) commit'leri: taban, varsayılan dalla ortak ata."""
        head = self.resolve(f"pull/{int(number)}/head")
        base = self._git("merge-base", self.head(), head).strip()
        if not _SHA_RE.match(base):
            raise RefNotFoundError(f"#{number} için ortak ata bulunamadı.")
        return base, head

    def diff(self, base: str, head: str, context: int = 0) -> str:
        """``git diff -U<context>``: değişen satırlar (ve çevresi), yeniden adlandırmalar dahil."""
        return self._git("diff", f"-U{int(context)}", "--no-color", "--no-ext-diff", "-M", base, head)

    def log(self, ref: str, limit: int) -> list[dict]:
        """``ref``'ten geriye, birleştirme olmayan son ``limit`` commit ve değişen dosyaları.

        Her öğe: ``{"sha", "parent", "time", "subject", "files"}``. Yeniden
        adlandırmalar silme + ekleme sayılır; yalnızca ağaçlar gerekir, dosya
        içerikleri indirilmez.
        """
        out = self._git("log", "--no-merges", "--no-renames", "--name-only", "--no-color",
                        "--format=%x1e%H%x1f%P%x1f%ct%x1f%s", f"-n{int(limit)}", self.resolve(ref))
        commits = []
        for block in out.split("\x1e"):
            if not block.strip():
                continue
            header, _, body = block.partition("\n")
            sha, parents, time, subject = (header.split("\x1f") + ["", "", "", ""])[:4]
            if not _SHA_RE.match(sha):
                continue
            commits.append({
                "sha": sha,
                "parent": parents.split(" ")[0] if parents else None,
                "time": int(time or 0),
                "subject": subject,
                "files": [line.strip() for line in body.splitlines() if line.strip()],
            })
        return commits

    def branch_sources(self, extensions, limit: int = MAX_BRANCH_SCAN) -> list[dict]:
        """Dallar ve her birindeki desteklenen kaynak dosya sayısı, en çoğu önce.

        Yalnızca ağaçlar okunur (dosya içerikleri indirilmez). Varsayılan dalda
        kod yoksa kullanıcıya kodu olan dalları önermek için kullanılır.
        """
        exts = tuple(extensions)
        names = self._git("for-each-ref", "--format=%(refname:short)", "refs/remotes/origin").split()
        branches = []
        for name in names[:limit]:
            branch = name.removeprefix("origin/")
            if branch in {"HEAD", "origin"}:
                continue
            try:
                files = self._git("ls-tree", "-r", "--name-only", name).splitlines()
            except GitCommandError:
                continue
            branches.append({"name": branch, "sources": sum(f.lower().endswith(exts) for f in files)})
        branches.sort(key=lambda b: (-b["sources"], b["name"]))
        return branches

    def checkout(self, sha: str) -> str:
        """Commit'i ayrı bir klasöre çıkarır (git worktree); yolu döndürür."""
        if not _SHA_RE.match(sha):
            raise RefNotFoundError(f"Geçersiz commit: {sha!r}")
        target = tempfile.mkdtemp(prefix="codemap_commit_")
        os.rmdir(target)  # worktree boş olmayan / var olan klasöre eklenmez
        self._git("worktree", "add", "--detach", "--quiet", target, sha)
        self._worktrees.append(target)
        return target

    def close(self) -> None:
        for target in self._worktrees:
            GitFetcher.cleanup(target)
        self._worktrees.clear()
        GitFetcher.cleanup(self.path)
