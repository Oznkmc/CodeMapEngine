"""Kod görüntüleyici: /api/source ve önbellek (ağa çıkmadan)."""

import unittest
import urllib.error
from unittest import mock

import networkx as nx
from fastapi import HTTPException

from backend.app import main, source
from backend.app.graph.store import NetworkXStore

REPO_URL = "https://github.com/Test/Fixture"
REPO = "github.com/test/fixture"
SHA = "a" * 40


def graph() -> nx.DiGraph:
    g = nx.DiGraph()
    g.add_node("src/app.py", node_type="file")
    g.add_node("src/app.py::run", node_type="function", line=2, end_line=3)
    g.add_node("db:orders", node_type="table")
    return g


class SourceCacheTests(unittest.TestCase):
    def test_fetches_pinned_url_once(self):
        calls = []

        def fetch(url):
            calls.append(url)
            return b"print('merhaba')\n"

        cache = source.SourceCache(fetch=fetch)
        self.assertEqual(cache.get(REPO, SHA, "src/my app.py"), "print('merhaba')\n")
        cache.get(REPO, SHA, "src/my app.py")
        self.assertEqual(calls, [f"https://raw.githubusercontent.com/test/fixture/{SHA}/src/my%20app.py"])

    def test_evicts_oldest_when_full(self):
        cache = source.SourceCache(max_bytes=10, fetch=lambda url: b"123456")
        cache.get(REPO, SHA, "a")
        cache.get(REPO, SHA, "b")
        self.assertEqual([k[2] for k in cache._items], ["b"])

    def test_binary_rejected(self):
        cache = source.SourceCache(fetch=lambda url: b"\x89PNG\x00\x00")
        with self.assertRaises(source.SourceError) as ctx:
            cache.get(REPO, SHA, "logo.png")
        self.assertEqual(ctx.exception.status, 415)

    def test_github_errors_mapped(self):
        for code, status in ((404, 404), (429, 503), (500, 502)):
            error = urllib.error.HTTPError("u", code, "x", {}, None)
            urlopen = mock.patch.object(source.urllib.request, "urlopen", side_effect=error)
            with self.subTest(code=code), urlopen, self.assertRaises(source.SourceError) as ctx:
                source._download("https://raw.githubusercontent.com/x")
            self.assertEqual(ctx.exception.status, status)


class SourceEndpointTests(unittest.TestCase):
    def setUp(self):
        self.store = NetworkXStore()
        self.store.save(REPO, SHA, graph(), {})
        self.previous = main._store
        main._store = self.store
        self.fetched = []

        def fetch(url):
            self.fetched.append(url)
            return b"def run():\n    return 1\n"

        patcher = mock.patch.object(main, "source_cache", source.SourceCache(fetch=fetch))
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        main._store = self.previous

    def status_of(self, **params) -> int:
        try:
            main.get_source(**params)
        except HTTPException as e:
            return e.status_code
        return 200

    def test_returns_file_of_snapshot(self):
        body = main.get_source(repo_url=REPO_URL, path="src/app.py")
        self.assertEqual(body["commit_sha"], SHA)
        self.assertEqual(body["text"], "def run():\n    return 1\n")
        self.assertEqual(body["html_url"], f"https://github.com/test/fixture/blob/{SHA}/src/app.py")

    def test_only_file_nodes_of_snapshot(self):
        for path in ("../../etc/passwd", "src/app.py::run", "db:orders", "README.md"):
            with self.subTest(path=path):
                self.assertEqual(self.status_of(repo_url=REPO_URL, path=path), 404)
        self.assertEqual(self.fetched, [])

    def test_unknown_commit_and_repo(self):
        self.assertEqual(self.status_of(repo_url=REPO_URL, path="src/app.py", commit_sha="bbbb"), 404)
        self.assertEqual(self.status_of(repo_url="file:///etc", path="src/app.py"), 400)

    def test_github_error_status_passed_on(self):
        def fail(url):
            raise source.SourceError("sınır", 503)

        with mock.patch.object(main, "source_cache", source.SourceCache(fetch=fail)):
            self.assertEqual(self.status_of(repo_url=REPO_URL, path="src/app.py"), 503)


if __name__ == "__main__":
    unittest.main()
