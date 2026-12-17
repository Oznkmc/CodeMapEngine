"""Neo4j deposu: analiz edilen grafın kalıcı, Cypher ile sorgulanabilir hâli.

Model:
    (:CodeNode:File | :Class | :Function | :Endpoint | :Table | :Column [:Entity])
        id, repo, commit_sha, uid = repo␟commit␟id, node_type, ... (graf öznitelikleri)
    ()-[:CALLS | :USES | :CONTAINS | :CALLS_API | :HANDLED_BY | :WRITES_TABLE ...]->()
        (graf ilişkisinin büyük harfli adı; yön grafla aynı: bağımlı olan -> bağımlı olunan)
    (:Snapshot {uid, repo, commit_sha, created_at, nodes, edges, meta})
        meta: API ve veritabanı özetleri (JSON metni)

Her snapshot ayrı düğümlerden oluşur; iki commit'in grafları birbirine
karışmaz ve aynı veritabanında karşılaştırılabilir. :Snapshot düğümü en son
yazılır; yarıda kesilen bir kayıt "var" sayılmaz.
"""

from __future__ import annotations

import json
import re

import networkx as nx

from backend.app.graph import queries
from backend.app.graph.store import GraphStore, Snapshot, SnapshotNotFoundError, now_iso

SEP = "\u241f"  # ␟ — kimliklerde geçmeyen ayraç
BATCH = 2000
LABELS = {
    "file": "File", "class": "Class", "function": "Function", "endpoint": "Endpoint",
    "table": "Table", "column": "Column",
}
_REL_TYPE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_RESERVED = {"uid", "id", "repo", "commit_sha"}

SCHEMA = [
    "CREATE CONSTRAINT codenode_uid IF NOT EXISTS FOR (n:CodeNode) REQUIRE n.uid IS UNIQUE",
    "CREATE CONSTRAINT snapshot_uid IF NOT EXISTS FOR (s:Snapshot) REQUIRE s.uid IS UNIQUE",
    "CREATE INDEX codenode_snapshot IF NOT EXISTS FOR (n:CodeNode) ON (n.repo, n.commit_sha)",
    "CREATE INDEX snapshot_repo IF NOT EXISTS FOR (s:Snapshot) ON (s.repo)",
]

DIFF_NODES = """
MATCH (n:CodeNode {repo: $repo, commit_sha: $new})
WHERE NOT EXISTS { MATCH (:CodeNode {uid: $repo + $sep + $old + $sep + n.id}) }
RETURN n.id AS id ORDER BY id"""

DIFF_EDGES = """
MATCH (a:CodeNode {repo: $repo, commit_sha: $new})-[r]->(b:CodeNode)
WHERE NOT EXISTS {
  MATCH (:CodeNode {uid: $repo + $sep + $old + $sep + a.id})-[r2]->
        (:CodeNode {uid: $repo + $sep + $old + $sep + b.id})
  WHERE type(r2) = type(r)
}
RETURN a.id AS source, toLower(type(r)) AS relation_type, b.id AS target
ORDER BY source, target, relation_type"""


def relationship_type(relation: str) -> str:
    rel = relation.upper()
    if not _REL_TYPE_RE.match(rel):
        raise ValueError(f"Geçersiz ilişki adı: {relation!r}")
    return rel


def _property(value):
    """Neo4j'nin saklayabildiği değerler: sayı, metin, mantıksal ve bunların listeleri."""
    if isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, list | tuple) and all(isinstance(v, bool | int | float | str) for v in value):
        return list(value)
    return None


def _labels(attrs: dict) -> str:
    labels = ["CodeNode"]
    label = LABELS.get(attrs.get("node_type", ""))
    if label:
        labels.append(label)
    if attrs.get("role") == "entity":
        labels.append("Entity")
    return ":".join(labels)


def _batches(items: list, size: int = BATCH):
    for i in range(0, len(items), size):
        yield items[i:i + size]


class Neo4jStore(GraphStore):
    kind = "neo4j"

    def __init__(self, uri: str, user: str, password: str, database: str | None = None,
                 driver=None) -> None:
        if driver is None:
            from neo4j import GraphDatabase  # sürücü yalnızca Neo4j kullanılırken gerekir

            driver = GraphDatabase.driver(uri, auth=(user, password))
        self.driver = driver
        self.database = database
        self._schema_ready = False

    # --- Bağlantı ---------------------------------------------------------

    def _session(self):
        return self.driver.session(database=self.database) if self.database else self.driver.session()

    def _run(self, cypher: str, **params) -> list[dict]:
        with self._session() as session:
            return [record.data() for record in session.run(cypher, **params)]

    def verify(self) -> None:
        self.driver.verify_connectivity()
        self.ensure_schema()

    def ensure_schema(self) -> None:
        if self._schema_ready:
            return
        for statement in SCHEMA:
            self._run(statement)
        self._schema_ready = True

    def close(self) -> None:
        self.driver.close()

    def uid(self, repo: str, commit_sha: str, node_id: str) -> str:
        return f"{repo}{SEP}{commit_sha}{SEP}{node_id}"

    # --- Yazma ------------------------------------------------------------

    def delete(self, repo: str, commit_sha: str) -> None:
        self._run("MATCH (s:Snapshot {uid: $uid}) DELETE s", uid=self.uid(repo, commit_sha, ""))
        self._run(
            """MATCH (n:CodeNode {repo: $repo, commit_sha: $sha})
               CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS""",
            repo=repo, sha=commit_sha,
        )

    def save(self, repo, commit_sha, graph: nx.DiGraph, meta: dict) -> Snapshot:
        self.ensure_schema()
        self.delete(repo, commit_sha)

        by_labels: dict[str, list[dict]] = {}
        for node_id, attrs in graph.nodes(data=True):
            props = {k: p for k, v in attrs.items()
                     if k not in _RESERVED and (p := _property(v)) is not None}
            props.update(id=str(node_id), repo=repo, commit_sha=commit_sha)
            by_labels.setdefault(_labels(attrs), []).append(
                {"uid": self.uid(repo, commit_sha, str(node_id)), "props": props})

        by_type: dict[str, list[dict]] = {}
        for source, target, attrs in graph.edges(data=True):
            rel = relationship_type(attrs.get("relation_type", "uses"))
            by_type.setdefault(rel, []).append({
                "s": self.uid(repo, commit_sha, str(source)),
                "t": self.uid(repo, commit_sha, str(target)),
            })

        with self._session() as session:
            for labels, rows in by_labels.items():
                for batch in _batches(rows):
                    session.execute_write(lambda tx, b=batch, lb=labels: tx.run(
                        f"UNWIND $rows AS row CREATE (n:{lb} {{uid: row.uid}}) SET n += row.props",
                        rows=b).consume())
            for rel, rows in by_type.items():
                for batch in _batches(rows):
                    session.execute_write(lambda tx, b=batch, r=rel: tx.run(
                        "UNWIND $rows AS row "
                        "MATCH (a:CodeNode {uid: row.s}) MATCH (b:CodeNode {uid: row.t}) "
                        f"CREATE (a)-[:{r}]->(b)",
                        rows=b).consume())

        snapshot = Snapshot(repo=repo, commit_sha=commit_sha, created_at=now_iso(),
                            nodes=graph.number_of_nodes(), edges=graph.number_of_edges())
        self._run(
            """MERGE (s:Snapshot {uid: $uid})
               SET s.repo = $repo, s.commit_sha = $sha, s.created_at = $created_at,
                   s.nodes = $nodes, s.edges = $edges, s.meta = $meta""",
            uid=self.uid(repo, commit_sha, ""), repo=repo, sha=commit_sha,
            created_at=snapshot.created_at, nodes=snapshot.nodes, edges=snapshot.edges,
            meta=json.dumps(meta, ensure_ascii=False),
        )
        return snapshot

    # --- Okuma ------------------------------------------------------------

    def snapshots(self, repo):
        self.ensure_schema()
        rows = self._run(
            """MATCH (s:Snapshot {repo: $repo})
               RETURN s.repo AS repo, s.commit_sha AS commit_sha, s.created_at AS created_at,
                      s.nodes AS nodes, s.edges AS edges
               ORDER BY s.created_at DESC""",
            repo=repo,
        )
        return [Snapshot(**row) for row in rows]

    def load(self, repo, commit_sha):
        self.ensure_schema()
        snap = self._run("MATCH (s:Snapshot {uid: $uid}) RETURN s.meta AS meta",
                         uid=self.uid(repo, commit_sha, ""))
        if not snap:
            return None
        graph = nx.DiGraph()
        for row in self._run(
            "MATCH (n:CodeNode {repo: $repo, commit_sha: $sha}) RETURN n.id AS id, properties(n) AS p",
            repo=repo, sha=commit_sha,
        ):
            attrs = {k: v for k, v in row["p"].items() if k not in _RESERVED}
            graph.add_node(row["id"], **attrs)
        for row in self._run(
            """MATCH (a:CodeNode {repo: $repo, commit_sha: $sha})-[r]->(b:CodeNode)
               RETURN a.id AS s, toLower(type(r)) AS rel, b.id AS t""",
            repo=repo, sha=commit_sha,
        ):
            graph.add_edge(row["s"], row["t"], relation_type=row["rel"])
        return graph, json.loads(snap[0]["meta"] or "{}")

    def _require(self, repo, commit_sha) -> None:
        if not self._run("MATCH (s:Snapshot {uid: $uid}) RETURN 1 AS ok",
                         uid=self.uid(repo, commit_sha, "")):
            raise SnapshotNotFoundError(repo, commit_sha)

    def query(self, repo, commit_sha, name, params):
        self._require(repo, commit_sha)
        cypher = queries.QUERIES[name].cypher
        return self._run(cypher, repo=repo, sha=commit_sha, **queries.query_params(name, params))

    def diff(self, repo, old_sha, new_sha):
        self._require(repo, old_sha)
        self._require(repo, new_sha)
        added = self._run(DIFF_NODES, repo=repo, old=old_sha, new=new_sha, sep=SEP)
        removed = self._run(DIFF_NODES, repo=repo, old=new_sha, new=old_sha, sep=SEP)
        added_edges = self._run(DIFF_EDGES, repo=repo, old=old_sha, new=new_sha, sep=SEP)
        removed_edges = self._run(DIFF_EDGES, repo=repo, old=new_sha, new=old_sha, sep=SEP)
        return {
            "added_nodes": [r["id"] for r in added],
            "removed_nodes": [r["id"] for r in removed],
            "added_edges": added_edges,
            "removed_edges": removed_edges,
        }
