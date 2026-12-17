"""Graf üzerinde adlandırılmış sorgular: Cypher metni + aynı sorgunun NetworkX karşılığı.

Her sorgu iki depoda da çalışır. Testler aynı girdide iki sonucun eşit
olduğunu doğrular; böylece tezde gösterilen Cypher'ın doğruluğu, NetworkX'teki
düz Python karşılığıyla sınanmış olur.

    endpoints_writing_table   Bir tabloya (dolaylı da olsa) yazan uç noktalar
    unauthenticated_writes    Kimlik doğrulama anotasyonu olmadan tabloya yazan uç noktalar
    table_users               Bir tabloyu okuyan / yazan kod (uç noktalarıyla)

Kenar yönü grafla aynıdır: (uç nokta)-[:HANDLED_BY]->(işleyici)-[:CALLS*]->(f)-[:WRITES_TABLE]->(tablo)
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import networkx as nx

# İşleyiciden tabloya giden çağrı zincirinin en fazla uzunluğu
MAX_CALL_DEPTH = 6

# Kimlik doğrulama isteyen anotasyonlar (son parça) ve açıkça herkese açık bırakanlar
AUTH_ANNOTATIONS = [
    "PreAuthorize", "PostAuthorize", "Secured", "RolesAllowed", "Authorize", "Authenticated",
    "UseGuards", "login_required", "permission_required", "jwt_required", "auth_required",
    "requires_auth",
]
PUBLIC_ANNOTATIONS = ["AllowAnonymous", "PermitAll"]


@dataclass(frozen=True)
class NamedQuery:
    name: str
    title: str
    description: str
    params: dict[str, str] = field(default_factory=dict)  # ad -> açıklama
    cypher: str = ""


_ENDPOINT_WRITES = f"""
MATCH (e:Endpoint {{repo: $repo, commit_sha: $sha}})-[:HANDLED_BY]->(h)
MATCH (h)-[:CALLS*0..{MAX_CALL_DEPTH}]->(f)-[:WRITES_TABLE]->(t:Table)
WHERE $table = '' OR t.name = $table OR t.id = $table
"""

QUERIES: dict[str, NamedQuery] = {q.name: q for q in [
    NamedQuery(
        name="endpoints_writing_table",
        title="Bir tabloya yazan uç noktalar",
        description=(
            "İşleyicisi doğrudan ya da en fazla "
            f"{MAX_CALL_DEPTH} çağrı ötede tabloya yazan HTTP uç noktaları."
        ),
        params={"table": "Tablo adı ya da kimliği (boşsa tüm tablolar)"},
        cypher=_ENDPOINT_WRITES + """
RETURN DISTINCT e.id AS endpoint, e.method AS method, e.path AS path, t.id AS table
ORDER BY endpoint, table""",
    ),
    NamedQuery(
        name="unauthenticated_writes",
        title="Kimlik doğrulamasız yazan uç noktalar",
        description=(
            "Tabloya yazan ama ne işleyicisinde ne de sınıfında kimlik doğrulama "
            "anotasyonu (@PreAuthorize, [Authorize], @login_required ...) bulunan uç noktalar. "
            "Yol tabanlı güvenlik yapılandırmaları (Spring antMatchers vb.) görülmez."
        ),
        params={"table": "Tablo adı ya da kimliği (boşsa tüm tablolar)"},
        cypher=_ENDPOINT_WRITES + """
OPTIONAL MATCH (c:Class)-[:CONTAINS]->(h)
WITH e, t, coalesce(h.annotations, []) + coalesce(c.annotations, []) AS marks
WHERE none(m IN marks WHERE m IN $auth) OR any(m IN marks WHERE m IN $public)
RETURN DISTINCT e.id AS endpoint, e.method AS method, e.path AS path, t.id AS table
ORDER BY endpoint, table""",
    ),
    NamedQuery(
        name="table_users",
        title="Bir tabloyu kullanan kod",
        description="Tabloyu doğrudan okuyan ya da yazan fonksiyonlar ve sınıflar.",
        params={"table": "Tablo adı ya da kimliği"},
        cypher="""
MATCH (f:CodeNode {repo: $repo, commit_sha: $sha})-[r:READS_TABLE|WRITES_TABLE]->(t:Table)
WHERE t.name = $table OR t.id = $table
RETURN f.id AS source, CASE type(r) WHEN 'WRITES_TABLE' THEN 'write' ELSE 'read' END AS mode,
       t.id AS table
ORDER BY source, mode""",
    ),
]}


def query_params(name: str, params: dict) -> dict:
    """Sorgunun beklediği parametreleri doldurur (eksikler boş string)."""
    query = QUERIES[name]
    result = {key: str(params.get(key, "") or "") for key in query.params}
    result["auth"] = AUTH_ANNOTATIONS
    result["public"] = PUBLIC_ANNOTATIONS
    return result


# --- NetworkX karşılıkları -------------------------------------------------


def _edges(graph: nx.DiGraph, node: str, relation: str):
    return [t for _, t, d in graph.out_edges(node, data=True) if d.get("relation_type") == relation]


def _table_matches(graph: nx.DiGraph, table_id: str, wanted: str) -> bool:
    return not wanted or table_id == wanted or graph.nodes[table_id].get("name") == wanted


def _written_tables(graph: nx.DiGraph, handler: str, wanted: str) -> set[str]:
    """İşleyiciden en fazla MAX_CALL_DEPTH çağrı ötede yazılan tablolar."""
    tables: set[str] = set()
    seen = {handler}
    queue = deque([(handler, 0)])
    while queue:
        node, depth = queue.popleft()
        for table in _edges(graph, node, "writes_table"):
            if graph.nodes[table].get("node_type") == "table" and _table_matches(graph, table, wanted):
                tables.add(table)
        if depth < MAX_CALL_DEPTH:
            for callee in _edges(graph, node, "calls"):
                if callee not in seen:
                    seen.add(callee)
                    queue.append((callee, depth + 1))
    return tables


def _endpoint_writes(graph: nx.DiGraph, wanted: str):
    for endpoint, attrs in graph.nodes(data=True):
        if attrs.get("node_type") != "endpoint":
            continue
        for handler in _edges(graph, endpoint, "handled_by"):
            for table in _written_tables(graph, handler, wanted):
                yield endpoint, attrs, handler, table


def _row(endpoint: str, attrs: dict, table: str) -> dict:
    return {"endpoint": endpoint, "method": attrs.get("method"), "path": attrs.get("path"), "table": table}


def _sorted_unique(rows: list[dict], keys: tuple[str, ...]) -> list[dict]:
    unique = {tuple(r[k] for k in r): r for r in rows}
    return sorted(unique.values(), key=lambda r: tuple(str(r[k]) for k in keys))


def run_networkx(graph: nx.DiGraph, name: str, params: dict) -> list[dict]:
    p = query_params(name, params)
    if name == "endpoints_writing_table":
        rows = [_row(e, a, t) for e, a, _, t in _endpoint_writes(graph, p["table"])]
        return _sorted_unique(rows, ("endpoint", "table"))
    if name == "unauthenticated_writes":
        rows = []
        for endpoint, attrs, handler, table in _endpoint_writes(graph, p["table"]):
            owners = [s for s, _, d in graph.in_edges(handler, data=True)
                      if d.get("relation_type") == "contains" and graph.nodes[s].get("node_type") == "class"]
            own = list(graph.nodes[handler].get("annotations", []))
            # Cypher'daki OPTIONAL MATCH: sahip sınıf başına bir satır; sahip yoksa tek satır
            for owner in owners or [None]:
                marks = own + (list(graph.nodes[owner].get("annotations", [])) if owner else [])
                if not any(m in p["auth"] for m in marks) or any(m in p["public"] for m in marks):
                    rows.append(_row(endpoint, attrs, table))
                    break
        return _sorted_unique(rows, ("endpoint", "table"))
    if name == "table_users":
        rows = []
        for source, table, d in graph.edges(data=True):
            relation = d.get("relation_type")
            if relation in {"reads_table", "writes_table"} and p["table"] and \
                    _table_matches(graph, table, p["table"]):
                rows.append({"source": source, "mode": "write" if relation == "writes_table" else "read",
                             "table": table})
        return _sorted_unique(rows, ("source", "mode"))
    raise KeyError(name)
