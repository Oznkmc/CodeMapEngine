"""Analiz edilmiş bir commit'teki kaynak dosyanın içeriği (kod görüntüleyici).

Klon analizden sonra silindiği için dosya GitHub'dan, analiz edilen commit'e
sabitlenmiş adresle okunur: raw.githubusercontent.com/<sahip>/<repo>/<sha>/<yol>.
Commit SHA'sı değişmez olduğu için içerik süresiz önbelleğe alınabilir.

Güvenlik: yalnızca o snapshot'ın grafında dosya düğümü olarak bulunan yollar
istenebilir. Böylece uç nokta rastgele bir adrese ya da repo dışı bir yola
istek attırılamaz; adres her zaman github.com reposunun kendisidir.
"""

from __future__ import annotations

import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict

RAW_BASE = "https://raw.githubusercontent.com"
MAX_FILE_BYTES = 1_000_000          # bundan büyük dosyalar gösterilmez
CACHE_BYTES = 48 * 1024 * 1024      # önbelleğin toplam boyutu
TIMEOUT_S = 10
USER_AGENT = "CodeMap-Engine"


class SourceError(Exception):
    """Dosya okunamadı. ``status``: istemciye dönülecek HTTP kodu."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


def raw_url(repo_key: str, commit_sha: str, path: str) -> str:
    """'github.com/owner/repo' anahtarından ham dosya adresi."""
    owner_repo = repo_key.removeprefix("github.com/")
    return f"{RAW_BASE}/{owner_repo}/{commit_sha}/{urllib.parse.quote(path)}"


def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:  # noqa: S310 (adres sabit)
            data = response.read(MAX_FILE_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise SourceError("Dosya GitHub'da bulunamadı (repo özel ya da silinmiş olabilir).", 404) from e
        if e.code in (403, 429):
            raise SourceError("GitHub istek sınırına ulaşıldı; biraz sonra yeniden deneyin.", 503) from e
        raise SourceError(f"GitHub'dan okunamadı (HTTP {e.code}).") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SourceError("GitHub'a bağlanılamadı.") from e
    if len(data) > MAX_FILE_BYTES:
        raise SourceError("Dosya gösterilemeyecek kadar büyük (1 MB üstü).", 413)
    return data


class SourceCache:
    """Boyutla sınırlı LRU önbellek: (repo, sha, yol) -> metin."""

    def __init__(self, max_bytes: int = CACHE_BYTES, fetch=_download) -> None:
        self.max_bytes = max_bytes
        self.fetch = fetch
        self._items: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        self._size = 0
        self._lock = threading.Lock()

    def get(self, repo_key: str, commit_sha: str, path: str) -> str:
        key = (repo_key, commit_sha, path)
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
        data = self.fetch(raw_url(repo_key, commit_sha, path))
        if b"\x00" in data[:8000]:
            raise SourceError("Bu dosya metin değil.", 415)
        text = data.decode("utf-8", errors="replace")
        with self._lock:
            if key not in self._items:
                self._items[key] = text
                self._size += len(text)
                while self._size > self.max_bytes and len(self._items) > 1:
                    _, old = self._items.popitem(last=False)
                    self._size -= len(old)
        return text


cache = SourceCache()
