"""Dal seçerek analiz ve varsayılan dalda kod olmadığında dal önerisi."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.app import main
from backend.app.git_fetcher import GitFetcher, RefNotFoundError
from backend.app.graph.store import NetworkXStore
from tests.helpers import REPO_URL, fake_repo
from tests.test_impact import V1, LocalHistoryRepo, git, write


class BranchAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # main: yalnızca iskelet (Askida_Yemek gibi); kod feature/code dalında
        cls.origin = Path(tempfile.mkdtemp())
        git(cls.origin, "init", "-q", "-b", "main")
        write(cls.origin, {"README.md": "# iskelet\n", "backend/requirements.txt": "fastapi\n"})
        git(cls.origin, "add", ".")
        git(cls.origin, "commit", "-q", "-m", "iskelet")
        git(cls.origin, "checkout", "-q", "-b", "feature/code")
        write(cls.origin, V1)
        git(cls.origin, "add", ".")
        git(cls.origin, "commit", "-q", "-m", "kod")
        git(cls.origin, "checkout", "-q", "main")
        cls.sources = sum(Path(p).suffix in {".py", ".js", ".ts", ".tsx", ".java", ".cs"} for p in V1)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.origin, ignore_errors=True)

    def setUp(self):
        LocalHistoryRepo.source = str(self.origin)
        self.patch = mock.patch.object(main, "HistoryRepo", LocalHistoryRepo)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def analyze(self, ref=""):
        with fake_repo(self.origin, store=NetworkXStore()):  # varsayılan dal: çalışma kopyası (main)
            return main.run_analysis(main.AnalyzeRequest(repo_url=REPO_URL, ref=ref))

    def test_default_branch_without_code_suggests_branches(self):
        result = self.analyze()
        self.assertEqual(result["graph_data"]["nodes"], 0)
        notice = result["notice"]
        self.assertEqual(notice["kind"], "no_sources")
        self.assertEqual(notice["branches"], [{"name": "feature/code", "sources": self.sources}])
        self.assertEqual(result["message"], notice["message"])
        self.assertIn("başka dallarda", notice["message"])

    def test_analyze_branch(self):
        result = self.analyze("feature/code")
        self.assertGreater(result["graph_data"]["nodes"], 0)
        self.assertIsNone(result["notice"])
        self.assertEqual(result["snapshot"]["ref"], "feature/code")
        with LocalHistoryRepo(REPO_URL) as history:
            self.assertEqual(result["snapshot"]["commit_sha"], history.resolve("feature/code"))

    def test_unknown_branch_is_404(self):
        for ref in ("yok-boyle-dal", "-x", "a..b"):
            with self.subTest(ref=ref), self.assertRaises(main.HTTPException) as ctx:
                self.analyze(ref)
            self.assertEqual(ctx.exception.status_code, 404)

    def test_remote_head_rejects_invalid_ref_without_network(self):
        with self.assertRaises(RefNotFoundError):
            GitFetcher.remote_head(REPO_URL, "--upload-pack=x")
        sha = "a" * 40
        self.assertEqual(GitFetcher.remote_head(REPO_URL, sha), sha)


if __name__ == "__main__":
    unittest.main()
