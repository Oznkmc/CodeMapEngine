"""Testlerde /api/analyze'ı ağa çıkmadan çalıştırmak için yardımcılar."""

from __future__ import annotations

from contextlib import contextmanager
from unittest import mock

from backend.app import main
from backend.app.graph.store import GraphStore, NetworkXStore

REPO_URL = "https://github.com/test/fixture"


@contextmanager
def fake_repo(path, sha: str | None = None, store: GraphStore | None = None, cleaned: list | None = None):
    """Klonlama yerine ``path`` klasörünü kullanır; commit ``sha`` sayılır.

    ``sha`` verilmezse önbellek devre dışıdır (remote_head None döner). Her
    çağrı kendi deposuyla çalışır; testler birbirinin önbelleğini görmez.
    """
    store = store or NetworkXStore()
    with (
        mock.patch.object(main.GitFetcher, "clone_repository", staticmethod(lambda url: str(path))),
        mock.patch.object(main.GitFetcher, "cleanup",
                          staticmethod(cleaned.append if cleaned is not None else (lambda p: None))),
        mock.patch.object(main.GitFetcher, "remote_head", staticmethod(lambda url, ref="": sha)),
        mock.patch.object(main.GitFetcher, "commit_of", staticmethod(lambda p: sha)),
    ):
        previous = main._store
        main._store = store
        try:
            yield store
        finally:
            main._store = previous
