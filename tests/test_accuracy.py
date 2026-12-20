"""Faz 7: etki tahmininin commit geçmişiyle ölçülmesi, RQ2 puanlaması."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import networkx as nx

from backend.app import main
from backend.app.graph.store import NetworkXStore
from backend.app.impact.accuracy import Predictor, evaluate, score_query
from backend.app.report import accuracy_report_html
from evaluation.edge_precision import read_labels, recheck, wilson
from evaluation.edge_precision import score as score_edges
from tests.helpers import REPO_URL
from tests.test_impact import V1, V2_CHANGES, LocalHistoryRepo, git, write

A, B, C, D, E, X, Z = (f"{p}.py" for p in ("pkg/a", "pkg/b", "pkg/c", "other/d", "pkg/e", "pkg/x", "lone/z"))


def sample_graph() -> nx.DiGraph:
    """b -> a (çağrı), x -> a ve x -> e (çağrı), c -> a (import), d -> b (çağrı), z bağsız."""
    g = nx.DiGraph()
    for f in (A, B, C, D, E, X, Z):
        g.add_node(f, node_type="file")
        g.add_node(f"{f}::f", node_type="function")
        g.add_edge(f, f"{f}::f", relation_type="contains")
    for source, target in ((B, A), (X, A), (X, E), (D, B)):
        g.add_edge(f"{source}::f", f"{target}::f", relation_type="calls")
    g.add_edge(C, A, relation_type="imports_file")
    return g


class PredictorTests(unittest.TestCase):
    def setUp(self):
        self.p = Predictor(sample_graph())

    def test_cig_orders_by_weighted_score(self):
        ranked = [f for f, _ in self.p.rank("cig", A)]
        self.assertEqual(set(ranked[:2]), {B, X})        # doğrudan çağıranlar 0,8 × 0,85
        self.assertEqual(ranked[2:], [D, C])             # iki adım çağrı (0,46) > import (0,26)
        self.assertNotIn(A, ranked)

    def test_baselines(self):
        reach = dict(self.p.rank("reach", A))
        self.assertEqual(reach, {B: 0.5, X: 0.5, C: 0.5, D: 1 / 3})
        self.assertEqual([f for f, _ in self.p.rank("imports", A)], [C])
        folder = dict(self.p.rank("folder", A))
        self.assertEqual((folder[B], folder[D]), (1.0, 0.0))
        self.assertEqual(len(folder), 6)

    def test_relations(self):
        self.assertEqual(self.p.relation(A, B), "dependent")
        self.assertEqual(self.p.relation(A, D), "dependent")   # dolaylı bağımlı
        self.assertEqual(self.p.relation(B, A), "dependency")
        self.assertEqual(self.p.relation(A, E), "sibling")     # ikisini de x kullanıyor
        self.assertEqual(self.p.relation(A, Z), "unrelated")


class MetricTests(unittest.TestCase):
    def test_score_query(self):
        s = score_query([B, C, D], {C, Z})
        self.assertEqual((s["p@1"], s["p@5"], s["r@5"], s["r@1"]), (0.0, 0.2, 0.5, 0.0))
        self.assertEqual((s["map"], s["mrr"], s["recall"]), (0.25, 0.5, 0.5))
        self.assertAlmostEqual(s["precision"], 1 / 3)

    def test_evaluate_filters_and_calibrates(self):
        p = Predictor(sample_graph())
        commits = [
            {"sha": "1" * 40, "time": 10, "subject": "a ve b", "files": [A, B, "README.md"]},
            {"sha": "2" * 40, "time": 20, "subject": "yalnız a", "files": [A, "docs/x.md"]},
            {"sha": "3" * 40, "time": 30, "subject": "büyük", "files": [A, B, C]},
        ]
        result = evaluate(commits, lambda _c: p, max_files=2)
        self.assertEqual(result["commits"], {"total": 3, "used": 1, "too_small": 1, "too_large": 1,
                                             "no_graph": 0})
        self.assertEqual(result["queries"], 2)
        self.assertEqual(result["window"], {"from": 10, "to": 10})
        self.assertEqual(result["relations"], {"dependent": 1, "dependency": 1, "sibling": 0, "unrelated": 0})
        # a tohumken b, b x ile eşit skorlu ilk iki tahminde; b tohumken a hiç tahmin edilmez
        self.assertEqual(result["methods"]["cig"]["r@5"], 0.5)
        self.assertEqual(result["methods"]["folder"]["r@5"], 1.0)
        high = result["calibration"]["high"]
        self.assertEqual((high["predicted"], high["correct"]), (3, 1))  # b tohumken: d

    def test_no_graph_and_empty(self):
        result = evaluate([{"sha": "1" * 40, "time": 1, "subject": "", "files": [A, B]}], lambda _c: None)
        self.assertEqual((result["commits"]["no_graph"], result["queries"], result["window"]), (1, 0, None))
        self.assertIn("Yöntemler", accuracy_report_html({"repo": "r", **result}))


class EdgePrecisionTests(unittest.TestCase):
    def test_wilson(self):
        low, high = wilson(8, 10)
        self.assertTrue(0.44 < low < 0.5 and 0.94 < high < 0.97)
        self.assertEqual(wilson(0, 0), (0.0, 0.0))

    def test_score_csv(self):
        path = Path(tempfile.mkdtemp()) / "edges.csv"
        self.addCleanup(shutil.rmtree, path.parent, True)
        path.write_text(
            "# repo=x commit=y seed=7\n"
            "id,relation,source,target,call_site,snippet,target_location,label,note\n"
            "1,calls,a,b,,,,1,\n2,calls,a,c,,,,0,\n3,calls,a,d,,,,evet,\n4,calls_api,a,e,,,,,\n",
            encoding="utf-8-sig")
        table = score_edges(path)
        self.assertIn("| calls | 3 | 2 | 66.7 |", table)
        self.assertIn("| calls_api | 0 | 0 | — |", table)
        self.assertIn("| toplam | 3 | 2 | 66.7 |", table)

    def test_recheck_after_linker_change(self):
        path = Path(tempfile.mkdtemp()) / "edges.csv"
        self.addCleanup(shutil.rmtree, path.parent, True)
        path.write_text(
            "# repo=github.com/o/r commit=abc seed=7\n"
            "id,relation,source,target,call_site,snippet,target_location,label,note\n"
            "1,calls,a,b,,,,1,\n2,calls,a,c,,,,0,\n3,calls,a,d,,,,1,\n4,calls,a,e,,,,,\n",
            encoding="utf-8-sig")
        meta, rows = read_labels(path)
        self.assertEqual(meta, {"repo": "github.com/o/r", "commit": "abc", "seed": "7"})
        self.assertEqual([r["ok"] for r in rows], [True, False, True, None])
        # yeni grafta yanlış kenar (a, c) ve doğru kenarlardan biri (a, d) yok
        table = recheck(rows, {"calls": {("a", "b"), ("a", "e")}})
        self.assertIn("| calls | 66.7 (20.8 – 93.9) | 1 / 2 | 0 / 1 | 100.0 (20.7 – 100.0) |", table)


class HistoryAccuracyTests(unittest.TestCase):
    """Uçtan uca: yerel git geçmişi, snapshot ve /api/impact/accuracy."""

    @classmethod
    def setUpClass(cls):
        cls.origin = Path(tempfile.mkdtemp())
        git(cls.origin, "init", "-q", "-b", "main")
        write(cls.origin, V1)
        git(cls.origin, "add", ".")
        git(cls.origin, "commit", "-q", "-m", "v1")
        write(cls.origin, V2_CHANGES)
        git(cls.origin, "commit", "-q", "-am", "v2")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.origin, ignore_errors=True)

    def setUp(self):
        self.previous = main._store
        main._store = NetworkXStore()
        main._accuracy_cache.clear()
        LocalHistoryRepo.source = str(self.origin)
        self.patch = mock.patch.object(main, "HistoryRepo", LocalHistoryRepo)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        main._store = self.previous
        main._accuracy_cache.clear()

    def test_log(self):
        with LocalHistoryRepo(REPO_URL) as history:
            log = history.log("HEAD", 10)
        self.assertEqual([c["subject"] for c in log], ["v2", "v1"])
        self.assertEqual(sorted(log[0]["files"]), ["api/app.py", "api/service.py"])
        self.assertEqual(log[0]["parent"], log[1]["sha"])
        self.assertIsNone(log[1]["parent"])
        self.assertIn("architecture.yml", log[1]["files"])

    def test_accuracy_endpoint(self):
        impact = main.change_impact(main.ImpactRequest(repo_url=REPO_URL, base="HEAD~1"))
        result = main.impact_accuracy(main.AccuracyRequest(repo_url=REPO_URL, commit_sha=impact["head"]))
        self.assertEqual(result["commit_sha"], impact["head"])
        self.assertEqual(result["commits"]["used"], 2)
        self.assertEqual(result["queries"], 6)                 # v1: 4 kaynak dosya, v2: 2
        self.assertEqual(sum(result["relations"].values()), 14)  # 4 × 3 + 2 × 1 çift
        self.assertEqual(set(result["methods"]), {"cig", "reach", "imports", "folder"})
        # v2: servis değişince aynı commit'teki app.py onu çağırıyor -> CIG bulur
        self.assertGreater(result["methods"]["cig"]["recall"], 0)
        again = main.impact_accuracy(main.AccuracyRequest(repo_url=REPO_URL, commit_sha=impact["head"]))
        self.assertIs(again, result)  # önbellekten

    def test_accuracy_without_snapshot(self):
        with self.assertRaises(main.HTTPException) as ctx:
            main.impact_accuracy(main.AccuracyRequest(repo_url=REPO_URL))
        self.assertEqual(ctx.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()


class EndpointAccuracyTests(unittest.TestCase):
    """RQ1: bağımsız tarama, birleştirme ve puanlama."""

    def test_scan_java_endpoints_and_clients(self):
        from evaluation.endpoint_accuracy import scan_java

        found = scan_java("svc/A.java", """
            @RestController
            @RequestMapping("/api/v1/orders")
            public class A {
                @GetMapping(path = "/{id}")
                public Object get() {
                    map.put("k", 1);
                    return restTemplate.exchange(base + "/api/v1/users/" + id,
                                                 HttpMethod.DELETE, null, X.class);
                }
                @RequestMapping(value = "/x", method = {RequestMethod.POST, RequestMethod.PUT})
                public void x() {}
            }
        """)
        endpoints = [(f["method"], f["path"]) for f in found if f["kind"] == "endpoint"]
        self.assertEqual(endpoints, [("GET", "/api/v1/orders/{id}"), ("POST", "/api/v1/orders/x"),
                                     ("PUT", "/api/v1/orders/x")])
        clients = [(f["method"], f["path"]) for f in found if f["kind"] == "client"]
        self.assertEqual(clients, [("DELETE", "{}/api/v1/users/{}")])  # map.put sayılmaz

    def test_scan_js_ajax_and_express(self):
        from evaluation.endpoint_accuracy import scan_js

        found = scan_js("ui/a.js", """
            $.ajax({ type: "post", url: "/api/v1/login", data: d });
            // $.ajax({ url: "/eski" });
            $http({ method: "get", url: url });
            router.get('/getAll', function (req, res) {});
        """)
        self.assertEqual([(f["kind"], f["method"], f["path"]) for f in found], [
            ("client", "POST", "/api/v1/login"), ("client", "GET", "{}"), ("endpoint", "GET", "/getAll")])

    def test_merge_and_score(self):
        from evaluation.endpoint_accuracy import merge, score_rows

        detected = [{"kind": "client", "method": "GET", "path": "/a", "file": "f.js", "line": 3,
                     "matches": "GET /a"}]
        scanned = [{"kind": "client", "method": "GET", "path": "/a", "file": "f.js", "line": 2},
                   {"kind": "client", "method": "GET", "path": "{}", "file": "f.js", "line": 9}]
        rows = merge(detected, scanned)
        self.assertEqual([(r["detected"], r["scanned"]) for r in rows], [(1, 1), (0, 1)])
        for row in rows:
            row.update(label="1", details_ok="1" if row["detected"] else "")
        table = score_rows(rows)
        self.assertIn("| İstemci çağrısı | 2 | 1 | 1 | 100.0", table)
        self.assertIn("1 / 1 tanesi bir uç noktaya bağlandı", table)
