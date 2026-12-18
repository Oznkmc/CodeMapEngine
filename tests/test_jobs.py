"""Faz 6: arka plan işleri, ilerleme, sınırlar, rapor dışa aktarma."""

import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import networkx as nx
from fastapi import HTTPException

from backend.app import main
from backend.app.jobs import JobManager
from backend.app.metrics import modules
from backend.app.progress import report
from backend.app.report import analysis_report_html
from tests.helpers import REPO_URL, fake_repo
from tests.test_code_parser import write_files
from tests.test_impact import EndToEndImpactTests, LocalHistoryRepo


def wait(get, job_id, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = get(job_id)
        status = job["status"] if isinstance(job, dict) else job.status
        if status not in {"queued", "running"}:
            return job
        time.sleep(0.02)
    raise AssertionError("iş zamanında bitmedi")


class JobManagerTests(unittest.TestCase):
    def setUp(self):
        self.jobs = JobManager(max_workers=1)
        self.addCleanup(self.jobs.shutdown)

    def test_progress_and_result(self):
        seen = []
        gate = threading.Event()

        def work():
            report("parse", 3, 10)
            gate.wait(5)
            report("step:head")
            report("metrics")
            return {"ok": True}

        job = self.jobs.submit("analyze", "a", work, timeout_s=10)
        deadline = time.time() + 5
        while job.stage != "parse" and time.time() < deadline:
            time.sleep(0.01)
        seen.append(job.public())
        gate.set()
        wait(self.jobs.get, job.id)
        public = job.public()
        self.assertEqual((seen[0]["stage"], seen[0]["done"], seen[0]["total"]), ("parse", 3, 10))
        self.assertEqual(seen[0]["stage_label"], "Kod ayrıştırılıyor")
        self.assertEqual((public["status"], public["result"], public["step"]), ("done", {"ok": True}, "head"))

    def test_same_key_reuses_running_job(self):
        gate = threading.Event()
        first = self.jobs.submit("analyze", "k", lambda: gate.wait(5) and {}, timeout_s=10)
        second = self.jobs.submit("analyze", "k", lambda: {}, timeout_s=10)
        other = self.jobs.submit("analyze", "z", lambda: {}, timeout_s=10)
        self.assertIs(first, second)
        self.assertIsNot(first, other)
        gate.set()
        wait(self.jobs.get, other.id)

    def test_cancel_running_and_queued(self):
        started = threading.Event()

        def loop():
            started.set()
            while True:
                report("parse")
                time.sleep(0.01)

        running = self.jobs.submit("analyze", "r", loop, timeout_s=10)
        queued = self.jobs.submit("analyze", "q", lambda: {}, timeout_s=10)
        started.wait(5)
        self.jobs.cancel(queued.id)
        self.assertEqual(queued.status, "cancelled")
        self.jobs.cancel(running.id)
        wait(self.jobs.get, running.id)
        self.assertEqual((running.status, running.error["status_code"]), ("cancelled", 499))

    def test_timeout_and_errors(self):
        def slow():
            while True:
                report("parse")
                time.sleep(0.01)

        def bad_request():
            raise HTTPException(status_code=413, detail="çok büyük")

        def crash():
            raise RuntimeError("beklenmedik")

        jobs = [self.jobs.submit("analyze", k, fn, timeout_s=0.1)
                for k, fn in [("slow", slow), ("bad", bad_request), ("crash", crash)]]
        with mock.patch("traceback.print_exc"):
            for job in jobs:
                wait(self.jobs.get, job.id)
        self.assertEqual([(j.status, j.error["status_code"]) for j in jobs],
                         [("failed", 504), ("failed", 413), ("failed", 500)])
        self.assertIsNone(jobs[0].public()["result"])


class JobApiTests(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        write_files(str(self.repo), {
            "app/service.py": "def total(x):\n    return x if x else 0\n",
            "app/api.py": "from app.service import total\n\ndef index():\n    return total(1)\n",
        })
        previous = main.jobs
        main.jobs = JobManager()
        self.addCleanup(setattr, main, "jobs", previous)
        self.addCleanup(main.jobs.shutdown)

    def test_analysis_job_and_reports(self):
        with fake_repo(self.repo, sha="d" * 40):
            started = main.start_analysis(main.AnalyzeRequest(repo_url=REPO_URL))
            self.assertIn(started["status"], {"queued", "running", "done"})
            job = wait(main.get_job, started["id"])
        self.assertEqual(job["status"], "done", job["error"])
        result = job["result"]
        self.assertEqual(result["snapshot"]["commit_sha"], "d" * 40)
        self.assertIn("modules", result["metrics"])
        self.assertEqual(result["metrics"]["risky_files"][0]["id"], "app/service.py")

        html = main.job_report(job["id"]).body.decode("utf-8")
        self.assertIn("CodeMap analiz raporu", html)
        self.assertIn("app/service.py", html)
        exported = main.job_report(job["id"], format="json")
        self.assertIn("attachment", exported.headers["content-disposition"])
        with self.assertRaises(HTTPException) as ctx:
            main.job_report(job["id"], format="pdf")
        self.assertEqual(ctx.exception.status_code, 400)

    def test_errors(self):
        with self.assertRaises(HTTPException) as ctx:
            main.get_job("yok")
        self.assertEqual(ctx.exception.status_code, 404)
        with self.assertRaises(HTTPException) as ctx:
            main.start_analysis(main.AnalyzeRequest(repo_url="https://example.com/a/b"))
        self.assertEqual(ctx.exception.status_code, 400)
        with self.assertRaises(HTTPException) as ctx:
            main.start_impact(main.ImpactRequest(repo_url=REPO_URL))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_file_limit(self):
        with fake_repo(self.repo), mock.patch("backend.app.laast.builder.MAX_SOURCE_FILES", 1):
            job = wait(main.get_job, main.start_analysis(main.AnalyzeRequest(repo_url=REPO_URL))["id"])
        self.assertEqual(job["error"]["status_code"], 413)
        self.assertIn("en fazla 1", job["error"]["detail"])

    def test_report_is_escaped(self):
        html = analysis_report_html({"snapshot": {"repo": "<script>x</script>"}, "metrics": {}})
        self.assertNotIn("<script>x", html)
        self.assertIn("&lt;script&gt;", html)


class ImpactJobTests(EndToEndImpactTests):
    """Uçtan uca etki testini iş olarak da çalıştırır (aynı yerel git reposu)."""

    def impact(self, **kwargs):
        jobs = JobManager()
        self.addCleanup(jobs.shutdown)
        with mock.patch.object(main, "HistoryRepo", LocalHistoryRepo), mock.patch.object(main, "jobs", jobs):
            started = main.start_impact(main.ImpactRequest(repo_url=REPO_URL, **kwargs))
            job = wait(main.get_job, started["id"])
            if job["status"] != "done":
                raise HTTPException(status_code=job["error"]["status_code"], detail=job["error"]["detail"])
            html = main.job_report(job["id"]).body.decode("utf-8")
        self.assertIn("kırılır", html)
        return job["result"]

    def test_patches(self):
        report = self.impact(base="HEAD~1")
        files = {f["new_path"]: f for f in report["files"]}
        patch = files["api/service.py"]["patch"]
        self.assertIn("@@", patch)
        self.assertIn("+from api.app import app", patch)
        self.assertIn(" def load_user", patch)  # -U3: çevre satırlar da var

    def test_bad_requests(self):
        with self.assertRaises(HTTPException) as ctx:
            self.impact(base="yok-boyle")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_history_repo_cleans_up(self):
        pass  # EndToEndImpactTests'te zaten var


class ModuleTests(unittest.TestCase):
    def test_two_dense_groups(self):
        g = nx.DiGraph()
        a = [f"shop/orders/{i}.py" for i in range(4)]
        b = [f"shop/users/{i}.py" for i in range(4)] + ["lib/u.py"]
        for group in (a, b):
            for s in group:
                for t in group:
                    if s != t:
                        g.add_edge(s, t, weight=1)
        g.add_edge(a[0], b[0], weight=1)
        g.add_node("lonely.py")
        clusters, membership, q = modules(g)
        self.assertEqual([(c["name"], c["size"]) for c in clusters],
                         [("shop +1", 5), ("shop/orders", 4)])
        self.assertEqual(clusters[1]["external"], 1)
        self.assertNotIn("lonely.py", membership)
        self.assertGreater(q, 0.3)
        self.assertEqual(modules(nx.DiGraph()), ([], {}, 0.0))


class GenericCallTests(unittest.TestCase):
    def test_dict_get_is_not_linked_to_project_method(self):
        from backend.app.code_parser import CodeParser
        from backend.app.laast.linker import link
        with tempfile.TemporaryDirectory() as root:
            write_files(root, {
                "store.py": "class Settings:\n    def get(self, key):\n        return key\n",
                "use.py": ("from store import Settings\n\n"
                           "def read(data):\n    return data.get('x')\n\n"
                           "def config():\n    return Settings.get('y')\n\n"
                           "def own(s: Settings):\n    return s.lookup()\n"),
            })
            _, relations = link(CodeParser().parse_laast(root))
        calls = {(r["source"], r["target"]) for r in relations if r["relation_type"] == "calls"}
        self.assertNotIn(("use.py::read", "store.py::Settings.get"), calls)
        self.assertIn(("use.py::config", "store.py::Settings.get"), calls)
