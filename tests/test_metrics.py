"""Faz 5: karmaşıklık, sınıf uyumu, modül / graf metrikleri, mimari kurallar ve sapma."""

import shutil
import tempfile
import textwrap
import unittest
from pathlib import Path

import networkx as nx
from fastapi import HTTPException

from backend.app import main
from backend.app.code_parser import CodeParser
from backend.app.laast.linker import is_test_file, link
from backend.app.metrics import (
    class_metrics,
    compute_metrics,
    cycles,
    depth_and_width,
    file_graph,
    packages,
)
from backend.app.metrics.architecture import (
    ArchitectureError,
    drift,
    glob_to_regex,
    parse_architecture,
    violations,
)
from tests.helpers import REPO_URL, fake_repo
from tests.test_code_parser import write_files


def attributes(files: dict) -> dict:
    with tempfile.TemporaryDirectory() as root:
        write_files(root, {k: textwrap.dedent(v) for k, v in files.items()})
        parsed, _ = CodeParser().parse_directory(root)
    return parsed["attributes"]


class ComplexityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.attrs = attributes({
            "a.py": """
                from abc import ABC
                class Base(ABC):
                    def run(self, x):
                        if x and x > 1 or x < -1:
                            return [i for i in x if i]
                        elif x:
                            pass
                        def inner(y):
                            if y: return 1
                        return inner(x) if x else 0
            """,
            "A.java": """
                public abstract class A {
                    int f(int x) {
                        for (int i : xs) { if (x > 0 && i > 0) return 1; }
                        switch (x) { case 1: return 2; case 2: return 3; default: return 0; }
                    }
                    void g(int a) {}
                    void g(int a, int b) { if (a > b) {} }
                }
                interface I { void h(); }
                class C {}
            """,
            "B.cs": """
                public abstract class B {
                    public int F(int? x) {
                        try { if (x > 0 || x < -5) return 1; } catch (Exception e) { }
                        return x ?? 0;
                    }
                }
            """,
            "c.ts": """
                export abstract class C {
                  f(x: number) { const g = (y) => y ? 1 : 2; while (x) { x--; } return x || g(x); }
                }
            """,
        })

    def test_cyclomatic_complexity_per_language(self):
        a = self.attrs
        # if + and + or + comprehension (for, if) + elif + ternary = 7
        self.assertEqual(a["a.py::Base.run"]["complexity"], 8)
        self.assertEqual(a["a.py::Base.run.inner"]["complexity"], 2)   # iç fonksiyon kendi sayısını taşır
        self.assertEqual(a["A.java::A.f"]["complexity"], 6)            # for, if, &&, 2 case; default yok
        self.assertEqual(a["B.cs::B.F"]["complexity"], 5)              # if, ||, catch, ??
        self.assertEqual(a["c.ts::C.f"]["complexity"], 3)              # while, || (lambda kendi düğümü)
        self.assertEqual(a["c.ts::C.f.g"]["complexity"], 2)

    def test_overloads_merge(self):
        g = self.attrs["A.java::A.g"]
        self.assertEqual(g["complexity"], 3)  # 1 + (1 + 1)
        self.assertEqual(g["signature"], "g(int a) | g(int a, int b)")

    def test_abstract_and_lines(self):
        a = self.attrs
        self.assertTrue(a["a.py::Base"]["abstract"])
        self.assertTrue(a["A.java::A"]["abstract"])
        self.assertTrue(a["A.java::I"]["abstract"])
        self.assertFalse(a["A.java::C"]["abstract"])
        self.assertTrue(a["B.cs::B"]["abstract"])
        self.assertTrue(a["c.ts::C"]["abstract"])
        self.assertEqual((a["A.java::A.f"]["line"], a["A.java::A.f"]["end_line"]), (2, 5))
        self.assertEqual(a["A.java"], {"language": "java", "lines": 10})


class CohesionTests(unittest.TestCase):
    def test_tight_class_cohesion(self):
        attrs = attributes({
            "S.java": """
                public class S {
                    private Repo repo;
                    private Mailer mailer;
                    public S(Repo repo) { this.repo = repo; }
                    void a() { repo.save(); }
                    void b() { this.repo.find(); }
                    void c() { mailer.send(); }
                }
            """,
            "s.py": """
                class P:
                    def one(self): return 1
            """,
        })
        # a-b ortak alan (repo); a-c, b-c ortak değil -> 1/3
        self.assertEqual(attrs["S.java::S"]["tcc"], 0.333)
        self.assertEqual((attrs["S.java::S"]["methods"], attrs["S.java::S"]["fields"]), (3, 2))
        self.assertNotIn("tcc", attrs["s.py::P"])  # tek metot: tanımsız


def dependency_graph() -> nx.DiGraph:
    """core <- svc <- api, svc <-> util döngüsü; api içinde soyut olmayan sınıf"""
    g = nx.DiGraph()
    files = ["core/model.py", "svc/service.py", "svc/util.py", "api/routes.py"]
    for f in files:
        g.add_node(f, node_type="file")
    g.add_node("core/model.py::Model", node_type="class", abstract=True)
    g.add_node("core/model.py::Base", node_type="class", abstract=False)
    g.add_node("svc/service.py::run", node_type="function", complexity=12)
    g.add_node("svc/util.py::helper", node_type="function", complexity=1)
    g.add_node("api/routes.py::index", node_type="function", complexity=2)
    for parent, child in [("core/model.py", "core/model.py::Model"), ("core/model.py", "core/model.py::Base"),
                          ("svc/service.py", "svc/service.py::run"), ("svc/util.py", "svc/util.py::helper"),
                          ("api/routes.py", "api/routes.py::index")]:
        g.add_edge(parent, child, relation_type="contains")
    g.add_edge("svc/service.py::run", "core/model.py::Model", relation_type="uses")
    g.add_edge("svc/service.py::run", "svc/util.py::helper", relation_type="calls")
    g.add_edge("svc/util.py::helper", "svc/service.py::run", relation_type="calls")
    g.add_edge("api/routes.py::index", "svc/service.py::run", relation_type="calls")
    g.add_edge("api/routes.py", "core/model.py", relation_type="imports_file")
    g.add_node("db:t", node_type="table")
    g.add_edge("svc/service.py::run", "db:t", relation_type="writes_table")
    return g


class ModuleMetricTests(unittest.TestCase):
    def setUp(self):
        self.graph = dependency_graph()
        self.deps = file_graph(self.graph)

    def test_file_graph(self):
        self.assertEqual(set(self.deps.edges), {
            ("svc/service.py", "core/model.py"), ("svc/service.py", "svc/util.py"),
            ("svc/util.py", "svc/service.py"), ("api/routes.py", "svc/service.py"),
            ("api/routes.py", "core/model.py")})

    def test_package_coupling_abstractness_distance(self):
        by_name = {p["name"]: p for p in packages(self.graph, self.deps)}
        core = by_name["core"]
        self.assertEqual((core["ca"], core["ce"], core["instability"]), (2, 0, 0.0))
        self.assertEqual((core["abstractness"], core["distance"]), (0.5, 0.5))
        svc = by_name["svc"]   # util <-> service paket içi; dışarıya yalnız service -> core
        self.assertEqual((svc["ca"], svc["ce"], svc["instability"]), (1, 1, 0.5))
        self.assertIsNone(svc["abstractness"])
        self.assertEqual(by_name["api"]["instability"], 1.0)

    def test_cycles_depth_width(self):
        found = cycles(self.deps)
        self.assertEqual([c["members"] for c in found], [["svc/service.py", "svc/util.py"]])
        # api -> {svc döngüsü} -> core: 2 adım; core ve svc döngüsü farklı katmanlarda
        self.assertEqual(depth_and_width(self.deps), (2, 2))

    def test_compute_metrics(self):
        m = compute_metrics(self.graph)
        self.assertEqual(m["summary"]["files"], 4)
        self.assertEqual(m["summary"]["cycles"], 1)
        self.assertEqual(m["summary"]["complex_functions"], 1)
        self.assertEqual(m["hotspots"]["complexity"][0], {"id": "svc/service.py::run", "value": 12})
        self.assertEqual(m["nodes"]["svc/service.py::run"]["fan_in"], 2)
        self.assertEqual(m["nodes"]["core/model.py"]["ca"], 2)
        self.assertGreater(m["nodes"]["svc/service.py"]["betweenness"], 0)

    def test_empty_graph(self):
        self.assertEqual(compute_metrics(nx.DiGraph())["summary"]["depth"], 0)


class GodClassTests(unittest.TestCase):
    def test_thresholds(self):
        g = nx.DiGraph()
        g.add_node("a.py::Big", node_type="class", tcc=0.1)
        g.add_node("a.py::Small", node_type="class", tcc=0.1)
        for i in range(10):
            m = f"a.py::Big.m{i}"
            g.add_node(m, node_type="function", complexity=5)
            g.add_edge("a.py::Big", m, relation_type="contains")
        g.add_node("b.py::Other", node_type="class")
        for i in range(6):
            getter = f"b.py::Other.getX{i}"
            g.add_node(getter, node_type="function")
            g.add_edge("b.py::Other", getter, relation_type="contains")
            g.add_edge("a.py::Big.m0", getter, relation_type="calls")
        g.add_node("b.py::Other.compute", node_type="function")
        g.add_edge("b.py::Other", "b.py::Other.compute", relation_type="contains")
        g.add_edge("a.py::Big.m1", "b.py::Other.compute", relation_type="calls")  # erişimci değil

        result = class_metrics(g)
        self.assertEqual(result["a.py::Big"], {"wmc": 50, "atfd": 6, "tcc": 0.1, "god_class": True})
        self.assertFalse(result["a.py::Small"]["god_class"])
        g.nodes["a.py::Big"]["tcc"] = 0.5
        self.assertFalse(class_metrics(g)["a.py::Big"]["god_class"])


RULES = """
layers:
  domain: "src/domain/**"
  api: ["src/api/**", "src/web"]
  infra: "**/infra/*.py"
forbidden:
  - from: domain
    to: [api, infra]
allowed:
  api: [domain]
"""


def layered_graph(extra_edge=None) -> nx.DiGraph:
    g = nx.DiGraph()
    files = ["src/domain/order.py", "src/api/routes.py", "src/web/page.py", "lib/infra/db.py", "misc.py"]
    for f in files:
        g.add_node(f, node_type="file")
        g.add_node(f + "::f", node_type="function")
        g.add_edge(f, f + "::f", relation_type="contains")
    g.add_edge("src/api/routes.py::f", "src/domain/order.py::f", relation_type="calls")   # izinli
    g.add_edge("src/api/routes.py::f", "lib/infra/db.py::f", relation_type="calls")       # allowed dışı
    g.add_edge("src/domain/order.py::f", "misc.py::f", relation_type="calls")             # katmansız
    if extra_edge:
        g.add_edge(*extra_edge, relation_type="uses")
    return g


class ArchitectureTests(unittest.TestCase):
    def test_glob(self):
        cases = [("src/domain/**", "src/domain/a/b.py", True), ("src/domain/**", "src/domainx/a.py", False),
                 ("**/infra/*.py", "lib/infra/db.py", True), ("**/infra/*.py", "infra/db.py", True),
                 ("**/infra/*.py", "lib/infra/x/db.py", False), ("src/web", "src/web/page.py", True),
                 ("./src/*.py", "src/a.py", True), ("a?.py", "ab.py", True)]
        for pattern, path, expected in cases:
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(bool(glob_to_regex(pattern).match(path)), expected)

    def test_violations(self):
        arch = parse_architecture(RULES)
        result = violations(layered_graph(), arch)
        self.assertEqual([(v["source"], v["target"], v["rule"]) for v in result["violations"]], [
            ("src/api/routes.py", "lib/infra/db.py", "api yalnızca domain katmanına bağımlı olabilir")])
        self.assertEqual(result["violations"][0]["examples"][0]["relation_type"], "calls")
        self.assertEqual({layer["name"]: layer["files"] for layer in result["layers"]},
                         {"domain": 1, "api": 2, "infra": 1})
        self.assertEqual(result["unassigned_files"], 1)

    def test_drift(self):
        arch = parse_architecture(RULES)
        before = violations(layered_graph(), arch)
        after = violations(layered_graph(("src/domain/order.py::f", "src/web/page.py::f")), arch)
        d = drift(before, after)
        self.assertEqual(d["summary"], {"before": 1, "after": 2, "introduced": 1, "resolved": 0, "change": 1})
        self.assertEqual(d["introduced"][0]["rule"], "domain → api yasak")
        self.assertEqual(drift(after, before)["summary"]["resolved"], 1)

    def test_invalid_rules(self):
        for text in ["", "layers: []", "layers: {a: x}\nforbidden: [{from: a, to: b}]",
                     "layers: {a: x}\nforbidden: [{from: a}]", "layers: {a: 3}", "layers: [",
                     "layers: {a: x}\nallowed: [a]"]:
            with self.subTest(text=text), self.assertRaises(ArchitectureError):
                parse_architecture(text)


class LinkerTestFileTests(unittest.TestCase):
    def test_is_test_file(self):
        for path, expected in [("src/test/java/a/ATest.java", True), ("a/OrderTests.cs", True),
                               ("tests/test_a.py", True), ("src/a.spec.ts", True), ("src/latest.py", False),
                               ("src/Contest.java", False), ("src/TestUtils.java", False)]:
            with self.subTest(path=path):
                self.assertEqual(is_test_file(path), expected)

    def test_production_code_does_not_link_to_test_doubles(self):
        with tempfile.TemporaryDirectory() as root:
            write_files(root, {
                "src/main/java/web/Filter.java": "package web;\npublic class Filter {\n"
                                                 "  void run(Request request) { request.getHeader(); }\n}\n",
                "src/test/java/web/FakeRequest.java": "package web;\npublic class FakeRequest {\n"
                                                      "  String getHeader() { return \"\"; }\n}\n",
                "src/test/java/web/FilterTest.java": "package web;\npublic class FilterTest {\n"
                                                     "  void t(FakeRequest r) { r.getHeader(); }\n}\n",
            })
            _, relations = link(CodeParser().parse_laast(root))
        calls = {(r["source"], r["target"]) for r in relations if r["relation_type"] == "calls"}
        target = "src/test/java/web/FakeRequest.java::FakeRequest.getHeader"
        self.assertNotIn(("src/main/java/web/Filter.java::Filter.run", target), calls)
        self.assertIn(("src/test/java/web/FilterTest.java::FilterTest.t", target), calls)


class MetricsApiTests(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, True)
        write_files(str(self.repo), {
            "src/domain/order.py": "from src.api.routes import index\n\ndef total():\n    return index()\n",
            "src/api/routes.py": "def index():\n    if True:\n        return 1\n",
            "architecture.yml": "layers:\n  domain: src/domain\n  api: src/api\n"
                                "forbidden:\n  - from: domain\n    to: api\n",
        })

    def test_analysis_contains_metrics_and_violations(self):
        with fake_repo(self.repo, sha="a" * 40):
            result = main.analyze_impact(main.AnalyzeRequest(repo_url=REPO_URL))
            nodes = dict(result["graph_data"]["node_list"])
            self.assertEqual(nodes["src/api/routes.py::index"]["complexity"], 2)
            self.assertEqual(nodes["src/api/routes.py::index"]["fan_in"], 1)
            self.assertEqual(nodes["src/api/routes.py"]["ca"], 1)
            self.assertEqual(result["metrics"]["summary"]["files"], 2)
            self.assertNotIn("nodes", result["metrics"])
            self.assertEqual(result["architecture"]["summary"]["violations"], 1)
            self.assertEqual(result["impact_model"]["decay"], 0.85)

            metrics = main.get_metrics(REPO_URL)
            self.assertEqual(metrics["commit_sha"], "a" * 40)
            self.assertNotIn("nodes", metrics)
            self.assertIn("nodes", main.get_metrics(REPO_URL, include_nodes=True))

            v = main.get_violations(REPO_URL)
            self.assertEqual(v["violations"][0]["source"], "src/domain/order.py")
            custom = main.post_violations(main.ViolationsRequest(
                repo_url=REPO_URL, rules="layers: {domain: src/domain, api: src/api}\n"))
            self.assertEqual(custom["violations"], [])
            with self.assertRaises(HTTPException) as ctx:
                main.post_violations(main.ViolationsRequest(repo_url=REPO_URL, rules="layers: ["))
            self.assertEqual(ctx.exception.status_code, 400)

    def test_old_snapshot_version_is_reanalyzed(self):
        with fake_repo(self.repo, sha="b" * 40) as store:
            main.analyze_impact(main.AnalyzeRequest(repo_url=REPO_URL))
            graph, meta = store.load("github.com/test/fixture", "b" * 40)
            meta["version"] = 1
            store.save("github.com/test/fixture", "b" * 40, graph, meta)
            with self.assertRaises(HTTPException) as ctx:
                main.get_metrics(REPO_URL)
            self.assertEqual(ctx.exception.status_code, 409)
            result = main.analyze_impact(main.AnalyzeRequest(repo_url=REPO_URL))
            self.assertFalse(result["snapshot"]["cached"])
            self.assertTrue(main.analyze_impact(main.AnalyzeRequest(repo_url=REPO_URL))["snapshot"]["cached"])

    def test_without_rules(self):
        (self.repo / "architecture.yml").unlink()
        with fake_repo(self.repo, sha="c" * 40):
            self.assertIsNone(main.analyze_impact(main.AnalyzeRequest(repo_url=REPO_URL))["architecture"])
            with self.assertRaises(HTTPException) as ctx:
                main.get_violations(REPO_URL)
            self.assertEqual(ctx.exception.status_code, 404)
