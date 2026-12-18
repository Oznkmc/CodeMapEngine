"""Faz 5: değişiklik girdisi (git diff), ağırlıklı etki yayılımı, API sözleşme kırılması."""

import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import networkx as nx
from fastapi import HTTPException

from backend.app import main
from backend.app.git_fetcher import HistoryRepo, RefNotFoundError
from backend.app.graph.store import NetworkXStore
from backend.app.impact import cig
from backend.app.impact.changes import (
    SymbolIndex,
    changed_symbols,
    contract_changes,
    impact_report,
    parse_unified_diff,
)
from tests.helpers import REPO_URL

SAMPLE_DIFF = """\
diff --git a/svc/a.py b/svc/a.py
index 1..2 100644
--- a/svc/a.py
+++ b/svc/a.py
@@ -3,2 +3,3 @@ def f():
-    x = 1
-    y = 2
+    x = 10
+    y = 20
+    z = 30
@@ -10,0 +12,4 @@ def g():
+def h():
+    pass
diff --git a/old.py b/old.py
deleted file mode 100644
--- a/old.py
+++ /dev/null
@@ -1,3 +0,0 @@
-def gone():
-    pass
diff --git a/x/b.py b/y/b.py
similarity index 90%
rename from x/b.py
rename to y/b.py
"""


class DiffParsingTests(unittest.TestCase):
    def test_parses_hunks_renames_and_deletions(self):
        files = {(f.old_path, f.new_path): f for f in parse_unified_diff(SAMPLE_DIFF)}
        a = files[("svc/a.py", "svc/a.py")]
        self.assertEqual(a.status, "modified")
        self.assertEqual(a.old_lines, {3, 4})
        self.assertEqual(a.new_lines, {3, 4, 5, 12, 13, 14, 15})
        self.assertEqual(a.old_anchor, {10})  # saf ekleme eski tarafta 10. satırdan sonra
        self.assertEqual(len(a.hunks), 2)
        self.assertEqual(files[("old.py", None)].status, "deleted")
        self.assertEqual(files[("x/b.py", "y/b.py")].status, "renamed")


def graph_with_lines() -> nx.DiGraph:
    g = nx.DiGraph()
    g.add_node("a.py", node_type="file")
    g.add_node("a.py::A", node_type="class", line=1, end_line=20)
    g.add_node("a.py::A.run", node_type="function", line=3, end_line=8)
    g.add_node("a.py::A.stop", node_type="function", line=10, end_line=12)
    g.add_node("a.py::top", node_type="function", line=22, end_line=25)
    return g


class SymbolMappingTests(unittest.TestCase):
    def test_innermost_symbol(self):
        index = SymbolIndex(graph_with_lines())
        self.assertEqual(index.symbol_at("a.py", 5), "a.py::A.run")
        self.assertEqual(index.symbol_at("a.py", 9), "a.py::A")       # metotlar arası: sınıf
        self.assertEqual(index.symbol_at("a.py", 30), "a.py")         # sembol dışı: dosya
        self.assertIsNone(index.symbol_at("yok.py", 1))

    def test_container_not_counted_when_child_changed_in_same_hunk(self):
        index = SymbolIndex(graph_with_lines())
        # 9..11: boş satır + stop metodunun başı -> yalnızca stop
        self.assertEqual(index.symbols_for("a.py", {9, 10, 11}), {"a.py::A.stop"})
        self.assertEqual(index.symbols_for("a.py", {9}), {"a.py::A"})
        self.assertEqual(index.symbols_for("a.py", {21, 22}), {"a.py::top"})

    def test_added_modified_deleted(self):
        old = graph_with_lines()
        new = graph_with_lines()
        new.remove_node("a.py::A.stop")
        new.add_node("a.py::A.start", node_type="function", line=10, end_line=12)
        diff = parse_unified_diff(
            "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n"
            "@@ -5 +5 @@\n-x\n+y\n@@ -10,3 +10,3 @@\n-a\n-b\n-c\n+d\n+e\n+f\n")
        self.assertEqual(changed_symbols(diff, old, new), {
            "a.py::A.run": "modified", "a.py::A.start": "added", "a.py::A.stop": "deleted"})


def chain_graph() -> nx.DiGraph:
    """ui -calls_api-> ep -handled_by-> handler -calls-> svc -writes_table-> t -contains-> t::col"""
    g = nx.DiGraph()
    for node, kind in [("ui.ts::load", "function"), ("api.py::GET /x", "endpoint"),
                       ("api.py::handler", "function"), ("svc.py::save", "function"),
                       ("db:t", "table"), ("db:t::col", "column"), ("api.py", "file"),
                       ("other.py::f", "function")]:
        g.add_node(node, node_type=kind)
    g.add_edge("ui.ts::load", "api.py::GET /x", relation_type="calls_api")
    g.add_edge("api.py::GET /x", "api.py::handler", relation_type="handled_by")
    g.add_edge("api.py::handler", "svc.py::save", relation_type="calls")
    g.add_edge("svc.py::save", "db:t", relation_type="writes_table")
    g.add_edge("db:t", "db:t::col", relation_type="contains")
    g.add_edge("api.py", "api.py::handler", relation_type="contains")
    g.add_edge("other.py::f", "svc.py::save", relation_type="uses")
    return g


class PropagationTests(unittest.TestCase):
    def test_scores_follow_weights_and_decay(self):
        hits = cig.propagate(chain_graph(), "db:t::col")
        lam = cig.DECAY
        w = cig.EDGE_WEIGHTS
        self.assertAlmostEqual(hits["db:t"].score, w["contains"] * lam)
        self.assertAlmostEqual(hits["svc.py::save"].score, w["contains"] * w["writes_table"] * lam ** 2)
        expected_ui = (w["contains"] * w["writes_table"] * w["calls"] * w["handled_by"] * w["calls_api"]
                       * lam ** 5)
        self.assertAlmostEqual(hits["ui.ts::load"].score, expected_ui)
        self.assertEqual(hits["ui.ts::load"].distance, 5)
        self.assertNotIn("api.py", hits)  # "içerir" yalnızca kolon -> tablo yönünde geçer

    def test_min_score_stops_propagation(self):
        hits = cig.propagate(chain_graph(), "db:t::col", min_score=0.5)
        self.assertIn("svc.py::save", hits)
        self.assertNotIn("ui.ts::load", hits)

    def test_noisy_or_and_explanation_path(self):
        g = chain_graph()
        result = cig.combined_impact([(g, ["svc.py::save", "db:t"])])
        a = cig.propagate(g, "svc.py::save")["api.py::handler"].score
        b = cig.propagate(g, "db:t")["api.py::handler"].score
        self.assertAlmostEqual(result.scores["api.py::handler"], round(1 - (1 - a) * (1 - b), 4))
        self.assertEqual(result.path("ui.ts::load"),
                         ["ui.ts::load", "api.py::GET /x", "api.py::handler", "svc.py::save"])
        self.assertEqual(sorted(result.reached_by["api.py::handler"]), ["db:t", "svc.py::save"])

    def test_constructor_change_reaches_instantiations(self):
        g = nx.DiGraph()
        g.add_node("m.py::Order", node_type="class")
        g.add_node("m.py::Order.__init__", node_type="function", kind="constructor")
        g.add_node("s.py::create", node_type="function")
        g.add_node("s.py::typed", node_type="function")
        g.add_edge("m.py::Order", "m.py::Order.__init__", relation_type="contains")
        g.add_edge("s.py::create", "m.py::Order", relation_type="calls")   # Order(...)
        g.add_edge("s.py::typed", "m.py::Order", relation_type="uses")     # x: Order
        hits = cig.propagate(g, "m.py::Order.__init__")
        self.assertIn("s.py::create", hits)
        self.assertNotIn("s.py::typed", hits)

    def test_risk_classes(self):
        self.assertEqual(cig.risk_of(0.9), "high")
        self.assertEqual(cig.risk_of(0.3), "medium")
        self.assertEqual(cig.risk_of(0.1), "low")


class ContractTests(unittest.TestCase):
    def endpoint_graph(self, path="/api/users/{id}", signature="get(int id)"):
        g = nx.DiGraph()
        g.add_node("web.ts::load", node_type="function")
        g.add_node(f"api.py::GET {path}", node_type="endpoint", method="GET", path=path)
        g.add_node("api.py::get", node_type="function", signature=signature)
        g.add_edge("web.ts::load", f"api.py::GET {path}", relation_type="calls_api")
        g.add_edge(f"api.py::GET {path}", "api.py::get", relation_type="handled_by")
        return g

    def test_unchanged_route_with_renamed_parameter_is_same_contract(self):
        self.assertEqual(contract_changes(self.endpoint_graph(), self.endpoint_graph("/api/users/<uid>")), [])

    def test_removed_route_breaks_clients(self):
        changes = contract_changes(self.endpoint_graph(), self.endpoint_graph("/api/v2/users/{id}"))
        self.assertEqual([(c["change"], c["clients"]) for c in changes], [("removed", ["web.ts::load"])])

    def test_signature_change(self):
        changes = contract_changes(self.endpoint_graph(),
                                   self.endpoint_graph(signature="get(int id, bool full)"))
        self.assertEqual(changes[0]["change"], "signature")
        self.assertIn("get(int id, bool full)", changes[0]["detail"])


# --- Uçtan uca: gerçek bir git reposunda iki commit --------------------------

V1 = {
    "api/app.py": """
        from fastapi import FastAPI
        from api.service import load_user, save_order

        app = FastAPI()


        @app.get("/api/users/{user_id}")
        def get_user(user_id: int):
            return load_user(user_id)


        @app.post("/api/orders")
        def create_order(payload: dict):
            return save_order(payload)
    """,
    "api/service.py": """
        def load_user(user_id, cursor=None):
            cursor.execute("SELECT name FROM users WHERE id = %s", (user_id,))
            return cursor.fetchone()


        def save_order(payload, cursor=None):
            cursor.execute("INSERT INTO orders (total) VALUES (%s)", (payload["total"],))
    """,
    "web/client.ts": """
        import axios from 'axios';

        export async function loadUser(id: number) {
          return (await axios.get(`/api/users/${id}`)).data;
        }

        export async function placeOrder(total: number) {
          return axios.post('/api/orders', { total });
        }
    """,
    "tests/test_service.py": """
        from api.service import load_user


        def test_load_user():
            assert load_user(1) is not None
    """,
    "architecture.yml": """
        layers:
          web: "web/**"
          api: "api/app.py"
          service: "api/service.py"
        forbidden:
          - from: service
            to: api
    """,
}

V2_CHANGES = {
    # load_user'ın gövdesi değişti; /api/orders yolu /api/v2/orders oldu (istemci kırılır);
    # servis katmanı api katmanına bağımlı hâle geldi (mimari ihlal)
    "api/service.py": """
        from api.app import app


        def load_user(user_id, cursor=None):
            cursor.execute("SELECT name, email FROM users WHERE id = %s", (user_id,))
            row = cursor.fetchone()
            return row if row else None


        def save_order(payload, cursor=None):
            cursor.execute("INSERT INTO orders (total) VALUES (%s)", (payload["total"],))
            app()
    """,
    "api/app.py": V1["api/app.py"].replace('@app.post("/api/orders")', '@app.post("/api/v2/orders")'),
}


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": __import__("os").environ["PATH"],
                        "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")})


def write(root: Path, files: dict):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")


class LocalHistoryRepo(HistoryRepo):
    """Testte GitHub yerine yerel repodan klonlar."""

    source = ""

    def __init__(self, repo_url: str) -> None:
        with mock.patch("backend.app.git_fetcher.GitFetcher.normalize_url", return_value=self.source):
            super().__init__(repo_url)


class EndToEndImpactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.origin = Path(tempfile.mkdtemp())
        git(cls.origin, "init", "-q", "-b", "main")
        write(cls.origin, V1)
        git(cls.origin, "add", ".")
        git(cls.origin, "commit", "-q", "-m", "v1")
        write(cls.origin, V2_CHANGES)
        git(cls.origin, "commit", "-q", "-am", "v2")
        LocalHistoryRepo.source = str(cls.origin)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.origin, ignore_errors=True)

    def impact(self, **kwargs):
        with mock.patch.object(main, "HistoryRepo", LocalHistoryRepo):
            return main.change_impact(main.ImpactRequest(repo_url=REPO_URL, **kwargs))

    def setUp(self):
        self.previous = main._store
        main._store = NetworkXStore()

    def tearDown(self):
        main._store = self.previous

    def test_report(self):
        report = self.impact(base="HEAD~1")
        changed = {c["id"]: c["change"] for c in report["changed"]}
        self.assertEqual(changed.get("api/service.py::load_user"), "modified")
        self.assertEqual(changed.get("api/service.py::save_order"), "modified")
        self.assertNotIn("web/client.ts::loadUser", changed)

        affected = {e["id"]: e for e in report["affected"]}
        self.assertEqual(affected["api/app.py::get_user"]["risk"], "high")
        self.assertEqual(affected["api/app.py::get_user"]["relation"], "calls")
        # Ön yüze kadar: loadUser -> GET /api/users/{user_id} -> get_user -> load_user
        load_user = affected["web/client.ts::loadUser"]
        self.assertEqual(load_user["chain"][-1], "api/service.py::load_user")
        self.assertIn("api/app.py::GET /api/users/{user_id}", [e["id"] for e in report["endpoints"]])
        # Tablolar etkilenen değil, değişen kodun dokunduğu yerler olarak raporlanır
        self.assertEqual(report["tables"], [])
        self.assertIn({"table": "db:users", "by": "api/service.py::load_user", "mode": "read"},
                      report["touched_tables"])

        # Sözleşme: /api/orders kaldırıldı -> placeOrder kırılır
        self.assertEqual([(c["change"], c["path"], c["clients"]) for c in report["contracts"]],
                         [("removed", "/api/orders", ["web/client.ts::placeOrder"])])
        self.assertTrue(affected["web/client.ts::placeOrder"]["breaking"])
        self.assertEqual(affected["web/client.ts::placeOrder"]["risk"], "high")

        # Testler ayrı listelenir ve risk sayılarına girmez
        self.assertEqual(report["tests"], ["tests/test_service.py::test_load_user"])
        self.assertNotIn("tests/test_service.py::test_load_user", affected)

        # Mimari sapma: servis -> api bağımlılığı yeni eklendi
        drift = report["architecture_drift"]
        self.assertEqual(drift["summary"]["introduced"], 1)
        self.assertEqual(drift["introduced"][0]["source"], "api/service.py")
        self.assertEqual(report["cached"], {"base": False, "head": False})

        again = self.impact(base="HEAD~1", head="main")
        self.assertEqual(again["cached"], {"base": True, "head": True})
        self.assertEqual(again["summary"], report["summary"])

    def test_bad_requests(self):
        for kwargs, code in [({}, 400), ({"base": "yok-boyle"}, 404), ({"base": "--upload-pack=x"}, 404)]:
            with self.subTest(kwargs=kwargs), self.assertRaises(HTTPException) as ctx:
                self.impact(**kwargs)
            self.assertEqual(ctx.exception.status_code, code)

    def test_history_repo_cleans_up(self):
        with LocalHistoryRepo(REPO_URL) as history:
            head = history.head()
            path = Path(history.checkout(head))
            self.assertTrue((path / "api" / "app.py").is_file())
            with self.assertRaises(RefNotFoundError):
                history.checkout("not-a-sha")
        self.assertFalse(path.exists())
        self.assertFalse(Path(history.path).exists())


class ReportShapeTests(unittest.TestCase):
    def test_empty_diff(self):
        g = chain_graph()
        report = impact_report([], g, g)
        self.assertEqual(report["summary"]["affected"], 0)
        self.assertEqual(report["model"]["decay"], cig.DECAY)
