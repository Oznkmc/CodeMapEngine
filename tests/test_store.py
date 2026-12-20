"""Faz 4: graf deposu, commit önbelleği, adlandırılmış sorgular ve snapshot farkı.

Neo4j testleri yalnızca NEO4J_TEST_URI verilirse çalışır (CI'da Neo4j servisi ile):

    NEO4J_TEST_URI=bolt://localhost:7687 NEO4J_TEST_PASSWORD=... pytest tests/test_store.py
"""

import os
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

import networkx as nx
from fastapi import HTTPException

from backend.app import main
from backend.app.code_parser import CodeParser
from backend.app.graph import queries, store
from backend.app.graph.builder import GraphBuilder
from backend.app.graph.store import NetworkXStore, SnapshotNotFoundError, diff_graphs
from tests.helpers import REPO_URL, fake_repo

FULLSTACK = Path(__file__).parent / "fixtures" / "fullstack"
SHA_A = "a" * 40
SHA_B = "b" * 40


def fullstack_graph() -> nx.DiGraph:
    parsed, relationships = CodeParser().parse_directory(str(FULLSTACK))
    builder = GraphBuilder()
    builder.add_parsed_data(parsed)
    for rel in relationships:
        builder.add_relationship(rel["source"], rel["target"], rel["relation_type"])
    return builder.graph


def small_graph(extra: bool = False) -> nx.DiGraph:
    g = nx.DiGraph()
    g.add_node("a.py", node_type="file")
    g.add_node("a.py::f", node_type="function", line=3, annotations=["login_required"])
    g.add_node("a.py::g", node_type="function")
    g.add_edge("a.py", "a.py::f", relation_type="contains")
    g.add_edge("a.py::f", "a.py::g", relation_type="calls")
    if extra:
        g.add_node("a.py::h", node_type="function")
        g.add_edge("a.py::g", "a.py::h", relation_type="calls")
        g.remove_edge("a.py::f", "a.py::g")
    return g


class DiffTests(unittest.TestCase):
    def test_added_and_removed_nodes_and_edges(self):
        diff = diff_graphs(small_graph(), small_graph(extra=True))
        self.assertEqual(diff["added_nodes"], ["a.py::h"])
        self.assertEqual(diff["removed_nodes"], [])
        self.assertEqual(diff["added_edges"],
                         [{"source": "a.py::g", "target": "a.py::h", "relation_type": "calls"}])
        self.assertEqual(diff["removed_edges"],
                         [{"source": "a.py::f", "target": "a.py::g", "relation_type": "calls"}])

    def test_same_graph_has_empty_diff(self):
        self.assertTrue(all(not v for v in diff_graphs(small_graph(), small_graph()).values()))


class NetworkXStoreTests(unittest.TestCase):
    def test_save_load_returns_independent_copy(self):
        s = NetworkXStore()
        snap = s.save("r", SHA_A, small_graph(), {"api": {"x": 1}})
        self.assertEqual((snap.nodes, snap.edges), (3, 2))
        graph, meta = s.load("r", SHA_A)
        graph.add_node("degisti")
        self.assertNotIn("degisti", s.load("r", SHA_A)[0])
        self.assertEqual(meta, {"api": {"x": 1}})
        self.assertIsNone(s.load("r", SHA_B))
        self.assertIsNone(s.load("baska", SHA_A))

    def test_resolve_sha_latest_and_prefix(self):
        s = NetworkXStore()
        s.save("r", SHA_A, small_graph(), {})
        s.save("r", SHA_B, small_graph(), {})
        with mock.patch.object(store, "now_iso", return_value="2999-01-01T00:00:00+00:00"):
            s.save("r", SHA_A, small_graph(), {})  # yeniden kaydedilen en yeni olur
        self.assertEqual(s.resolve_sha("r", ""), SHA_A)
        self.assertEqual(s.resolve_sha("r", "bbbb"), SHA_B)
        self.assertTrue(s.has("r", SHA_B))
        with self.assertRaises(SnapshotNotFoundError):
            s.resolve_sha("r", "cccc")
        with self.assertRaises(SnapshotNotFoundError):
            s.resolve_sha("yok", "")

    def test_evicts_least_recently_used(self):
        s = NetworkXStore(max_snapshots=2)
        s.save("r", "1" * 40, small_graph(), {})
        s.save("r", "2" * 40, small_graph(), {})
        s.load("r", "1" * 40)                    # 1 kullanıldı; en eski artık 2
        s.save("r", "3" * 40, small_graph(), {})
        self.assertEqual({x.commit_sha[0] for x in s.snapshots("r")}, {"1", "3"})

    def test_query_and_diff_need_snapshot(self):
        s = NetworkXStore()
        with self.assertRaises(SnapshotNotFoundError):
            s.query("r", SHA_A, "table_users", {"table": "x"})
        s.save("r", SHA_A, small_graph(), {})
        s.save("r", SHA_B, small_graph(extra=True), {})
        self.assertEqual(s.diff("r", SHA_A, SHA_B)["added_nodes"], ["a.py::h"])


class QueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph = fullstack_graph()

    def run_query(self, name, **params):
        return queries.run_networkx(self.graph, name, params)

    def test_annotations_reach_graph(self):
        self.assertEqual(
            self.graph.nodes["billing/InvoicesController.cs::InvoicesController"]["annotations"],
            ["ApiController", "Authorize", "Route"])

    def test_endpoints_writing_table(self):
        rows = self.run_query("endpoints_writing_table")
        self.assertEqual([(r["method"], r["path"], r["table"]) for r in rows], [
            ("POST", "/api/invoices", "db:billing/payments"),
            ("POST", "/api/products/{product_id}/stock", "db:inventory/products"),
            ("POST", "/api/orders", "db:order-service/orders"),
        ])
        # Tablo adıyla da kimliğiyle de süzülebilir; işleyici -> servis -> depo zinciri izlenir
        by_name = self.run_query("endpoints_writing_table", table="orders")
        self.assertEqual([r["endpoint"] for r in by_name],
                         ["order-service/src/shop/orders/OrderController.java::POST /api/orders"])
        self.assertEqual(by_name, self.run_query("endpoints_writing_table", table="db:order-service/orders"))
        self.assertEqual(self.run_query("endpoints_writing_table", table="yok"), [])

    def test_unauthenticated_writes(self):
        # Java: metotta @PreAuthorize; C#: sınıfta [Authorize]. Geriye Flask uç noktası kalır.
        rows = self.run_query("unauthenticated_writes")
        self.assertEqual([r["endpoint"] for r in rows],
                         ["inventory/app.py::POST /api/products/{product_id}/stock"])

    def test_public_annotation_overrides_auth(self):
        g = self.graph.copy()
        g.nodes["billing/InvoicesController.cs::InvoicesController.Pay"]["annotations"] = [
            "HttpPost", "AllowAnonymous"]
        rows = queries.run_networkx(g, "unauthenticated_writes", {})
        self.assertIn("billing/InvoicesController.cs::POST /api/invoices", [r["endpoint"] for r in rows])

    def test_call_depth_is_limited(self):
        g = nx.DiGraph()
        g.add_node("e", node_type="endpoint", method="GET", path="/x")
        g.add_node("t", node_type="table", name="t")
        chain = [f"f{i}" for i in range(queries.MAX_CALL_DEPTH + 2)]
        g.add_edge("e", chain[0], relation_type="handled_by")
        for a, b in zip(chain, chain[1:], strict=False):
            g.add_edge(a, b, relation_type="calls")
        g.add_edge(chain[queries.MAX_CALL_DEPTH], "t", relation_type="writes_table")
        self.assertEqual(len(queries.run_networkx(g, "endpoints_writing_table", {})), 1)
        g.remove_edge(chain[queries.MAX_CALL_DEPTH], "t")
        g.add_edge(chain[queries.MAX_CALL_DEPTH + 1], "t", relation_type="writes_table")
        self.assertEqual(queries.run_networkx(g, "endpoints_writing_table", {}), [])

    def test_table_users(self):
        rows = self.run_query("table_users", table="orders")
        self.assertIn({"source": "order-service/src/shop/orders/OrderService.java::OrderService.placeOrder",
                       "mode": "write", "table": "db:order-service/orders"}, rows)
        self.assertEqual(len(rows), 7)
        self.assertEqual(self.run_query("table_users"), [])  # tablo verilmezse boş

    def test_every_query_has_cypher_with_snapshot_filter(self):
        for q in queries.QUERIES.values():
            self.assertIn("$repo", q.cypher, q.name)
            self.assertIn("$sha", q.cypher, q.name)


class AnalyzeCacheTests(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        Path(self.repo, "m.py").write_text("def a():\n    b()\n\ndef b():\n    pass\n", encoding="utf-8")
        self.addCleanup(shutil.rmtree, self.repo, True)

    def analyze(self, **kwargs):
        return main.analyze_impact(main.AnalyzeRequest(repo_url=REPO_URL, **kwargs))

    def test_same_commit_is_served_from_store(self):
        with fake_repo(self.repo, sha=SHA_A) as s:
            first = self.analyze()
            self.assertEqual(first["snapshot"],
                             {"repo": "github.com/test/fixture", "commit_sha": SHA_A, "ref": "",
                              "cached": False, "store": "memory"})
            with mock.patch.object(main.GitFetcher, "clone_repository",
                                   side_effect=AssertionError("klonlanmamalı")):
                second = self.analyze(target_node="b")
            self.assertTrue(second["snapshot"]["cached"])
            self.assertEqual(second["focus_nodes"], ["m.py::b"])
            # Budama depodaki grafı değiştirmez
            self.assertEqual(s.load("github.com/test/fixture", SHA_A)[0].number_of_nodes(), 3)
            self.assertFalse(self.analyze(refresh=True)["snapshot"]["cached"])

    def test_unknown_head_skips_cache(self):
        with fake_repo(self.repo, sha=None) as s:
            result = self.analyze()
        self.assertFalse(result["snapshot"]["cached"])
        self.assertEqual(s.snapshots("github.com/test/fixture"), [])

    def test_store_failure_does_not_break_analysis(self):
        with fake_repo(self.repo, sha=SHA_A) as s, \
                mock.patch.object(s, "save", side_effect=RuntimeError("disk dolu")):
            result = self.analyze()
        self.assertEqual(len(result["graph_data"]["node_list"]), 3)

    def test_query_snapshots_and_diff_endpoints(self):
        with fake_repo(self.repo, sha=SHA_A):
            self.analyze()
            Path(self.repo, "n.py").write_text("def c():\n    pass\n", encoding="utf-8")
            with mock.patch.object(main.GitFetcher, "remote_head", staticmethod(lambda url, ref="": SHA_B)), \
                    mock.patch.object(main.GitFetcher, "commit_of", staticmethod(lambda p: SHA_B)):
                self.analyze()

            listed = main.list_snapshots(REPO_URL)
            self.assertEqual([x["commit_sha"] for x in listed["snapshots"]], [SHA_B, SHA_A])

            diff = main.diff_snapshots(REPO_URL, old="aaaa")
            self.assertEqual((diff["old"], diff["new"]), (SHA_A, SHA_B))
            self.assertEqual(diff["added_nodes"], ["n.py", "n.py::c"])
            self.assertEqual(diff["summary"]["removed_nodes"], 0)

            result = main.run_query(main.QueryRequest(repo_url=REPO_URL, name="table_users",
                                                      params={"table": "x"}))
            self.assertEqual((result["commit_sha"], result["rows"]), (SHA_B, []))

            for call, code in [
                (lambda: main.run_query(main.QueryRequest(repo_url=REPO_URL, name="yok")), 404),
                (lambda: main.run_query(main.QueryRequest(repo_url="file:///x", name="table_users")), 400),
                (lambda: main.diff_snapshots(REPO_URL, old="cccc"), 404),
                (lambda: main.run_query(main.QueryRequest(repo_url="https://github.com/a/b",
                                                          name="table_users")), 404),
            ]:
                with self.assertRaises(HTTPException) as ctx:
                    call()
                self.assertEqual(ctx.exception.status_code, code)

    def test_list_queries_exposes_cypher(self):
        names = [q["name"] for q in main.list_queries()["queries"]]
        self.assertEqual(names, ["endpoints_writing_table", "unauthenticated_writes", "table_users"])


class CreateStoreTests(unittest.TestCase):
    def test_memory_without_uri(self):
        with mock.patch.dict(os.environ, {"NEO4J_URI": ""}), mock.patch.object(store, "load_env_file"):
            self.assertIsInstance(store.create_store(), NetworkXStore)

    def test_falls_back_when_neo4j_unreachable(self):
        env = {"NEO4J_URI": "bolt://127.0.0.1:1", "NEO4J_PASSWORD": "x"}
        with mock.patch.dict(os.environ, env), mock.patch.object(store, "load_env_file"):
            self.assertIsInstance(store.create_store(), NetworkXStore)

    def test_env_file_does_not_override_environment(self):
        path = Path(tempfile.mkdtemp(), ".env")
        self.addCleanup(shutil.rmtree, path.parent, True)
        path.write_text("# yorum\nCM_A=dosya\nCM_B='tirnakli'\nbozuk satir\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"CM_A": "ortam"}):
            store.load_env_file(path)
            self.assertEqual((os.environ["CM_A"], os.environ["CM_B"]), ("ortam", "tirnakli"))
        os.environ.pop("CM_B", None)


class Neo4jHelperTests(unittest.TestCase):
    def test_relationship_type_and_properties(self):
        from backend.app.graph import neo4j_store as n

        self.assertEqual(n.relationship_type("writes_table"), "WRITES_TABLE")
        with self.assertRaises(ValueError):
            n.relationship_type("x]->() DETACH DELETE (")
        self.assertEqual(n._property(["a", "b"]), ["a", "b"])
        self.assertIsNone(n._property({"a": 1}))
        self.assertIsNone(n._property(None))
        self.assertEqual(n._labels({"node_type": "class", "role": "entity"}), "CodeNode:Class:Entity")


@unittest.skipUnless(os.environ.get("NEO4J_TEST_URI"), "NEO4J_TEST_URI verilmedi")
class Neo4jStoreTests(unittest.TestCase):
    """Gerçek Neo4j'de: kayıt / okuma, sorguların NetworkX ile aynı sonucu vermesi, fark."""

    @classmethod
    def setUpClass(cls):
        from backend.app.graph.neo4j_store import Neo4jStore

        cls.store = Neo4jStore(os.environ["NEO4J_TEST_URI"], os.environ.get("NEO4J_TEST_USER", "neo4j"),
                               os.environ.get("NEO4J_TEST_PASSWORD", ""))
        cls.store.verify()
        cls.repo = f"test/{uuid.uuid4().hex[:8]}"  # testler kendi reposunda; gerçek veriye dokunmaz
        cls.graph = fullstack_graph()
        cls.store.save(cls.repo, SHA_A, cls.graph, {"database": {"stats": {"tables": 11}}})

    @classmethod
    def tearDownClass(cls):
        for sha in (SHA_A, SHA_B):
            cls.store.delete(cls.repo, sha)
        cls.store.close()

    def test_round_trip_preserves_graph(self):
        graph, meta = self.store.load(self.repo, SHA_A)
        self.assertEqual(set(graph.nodes), set(self.graph.nodes))
        self.assertEqual(store.edge_set(graph), store.edge_set(self.graph))
        self.assertEqual(meta, {"database": {"stats": {"tables": 11}}})
        node = "db:order-service/orders::status"
        self.assertEqual(graph.nodes[node]["node_type"], "column")
        self.assertEqual(graph.nodes["billing/InvoicesController.cs::InvoicesController"]["annotations"],
                         ["ApiController", "Authorize", "Route"])

    def test_labels(self):
        rows = self.store._run(
            "MATCH (n:CodeNode {repo: $repo}) RETURN labels(n) AS l, count(*) AS c", repo=self.repo)
        labels = {label for row in rows for label in row["l"]}
        self.assertTrue({"File", "Class", "Function", "Endpoint", "Table", "Column", "Entity"} <= labels)

    def test_cypher_matches_networkx(self):
        cases = [("endpoints_writing_table", {}), ("endpoints_writing_table", {"table": "orders"}),
                 ("unauthenticated_writes", {}), ("table_users", {"table": "orders"}),
                 ("table_users", {"table": "db:inventory/products"})]
        for name, params in cases:
            with self.subTest(name=name, params=params):
                expected = queries.run_networkx(self.graph, name, params)
                self.assertTrue(expected or name != "endpoints_writing_table")
                self.assertEqual(self.store.query(self.repo, SHA_A, name, params), expected)

    def test_snapshots_and_diff(self):
        changed = self.graph.copy()
        changed.remove_node("inventory/app.py::audit")
        changed.add_node("yeni.py", node_type="file")
        changed.add_edge("yeni.py", "db:inventory/products", relation_type="reads_table")
        self.store.save(self.repo, SHA_B, changed, {})
        self.assertEqual({s.commit_sha for s in self.store.snapshots(self.repo)}, {SHA_A, SHA_B})
        self.assertEqual(self.store.diff(self.repo, SHA_A, SHA_B), diff_graphs(self.graph, changed))

        # Aynı commit yeniden kaydedilince eski düğümler kalmaz
        self.store.save(self.repo, SHA_B, small_graph(), {})
        self.assertEqual(self.store.load(self.repo, SHA_B)[0].number_of_nodes(), 3)
        with self.assertRaises(SnapshotNotFoundError):
            self.store.query(self.repo, "c" * 40, "table_users", {"table": "x"})
