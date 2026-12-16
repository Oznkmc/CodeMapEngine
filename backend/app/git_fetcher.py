import os
import re
import shutil
import stat
import sys
import tempfile

from git import Repo
from git.exc import GitCommandError

# Yalnızca herkese açık GitHub HTTPS adresleri: https://github.com/<kullanıcı>/<repo>
GITHUB_URL_RE = re.compile(
    r"^https://github\.com/(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/"
    r"(?P<repo>[A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$"
)

CLONE_TIMEOUT_S = 90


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
                env={"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"},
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
