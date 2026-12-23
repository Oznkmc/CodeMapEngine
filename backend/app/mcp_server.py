"""CodeMap MCP sunucusu: yapay zekâ ajanları "bunu değiştirirsem ne olur?" diye sorar.

Claude Code, Cursor gibi istemciler bu süreci başlatır ve stdin / stdout
üzerinden satır başına bir JSON-RPC mesajıyla konuşur. İki protokol dönemi de
desteklenir: her isteği kendi ``_meta`` alanıyla gelen yeni sürüm (2026-07-28)
ve ``initialize`` el sıkışmasıyla başlayan eski sürümler.

Analiz, web arayüzünün kullandığı kodla aynıdır. Proje olarak GitHub adresi ya
da yerel bir klasör verilebilir; yerel klasör, dosyalar değiştikçe yeniden
ayrıştırılır (commit gerekmez).

Çalıştırma (proje kökünden): ``python codemap_mcp.py``
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import HTTPException

from backend.app import main as api
from backend.app.graph.builder import GraphBuilder, NodeNotFoundError
from backend.app.impact.cig import combined_impact, risk_of
from backend.app.laast.builder import iter_source_files
from backend.app.laast.linker import is_test_file
from backend.app.laast.model import SYMBOL_SEP
from backend.app.metrics.architecture import ARCHITECTURE_FILES

SERVER_INFO = {"name": "codemap", "version": api.app.version}
MODERN_VERSIONS = ["2026-07-28"]
LEGACY_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
META = "io.modelcontextprotocol/"
INSTRUCTIONS = (
    "CodeMap builds a static dependency graph (Python, JavaScript/TypeScript, Java, C#) including HTTP "
    "endpoints and database tables. Before changing a function, class, file or table column, call impact_of "
    "to see what depends on it. Pass the absolute path of the local project as `project` to include "
    "uncommitted changes. Results come from static analysis and can miss dynamic dependencies."
)

_GITHUB_SHORT = re.compile(r"^[\w.-]+/[\w.-]+$")
# Yerel klasör -> (dosya parmak izi, graf)
_local_cache: dict[str, tuple[int, GraphBuilder]] = {}


class ToolError(Exception):
    """Ajana metin olarak dönen, düzeltebileceği hata."""


# ------------------------------------------------------------------ #
#  Proje yükleme                                                      #
# ------------------------------------------------------------------ #
def _fingerprint(path: str) -> int:
    """Kaynak dosyalar değişti mi: yol, değişme zamanı ve boyut."""
    files = [p for p, _ in iter_source_files(path)]
    files += [p for p in (os.path.join(path, n) for n in ARCHITECTURE_FILES) if os.path.isfile(p)]
    stats = ((p, os.stat(p)) for p in files)
    return hash(tuple((p, s.st_mtime_ns, s.st_size) for p, s in stats))


def _github_url(project: str) -> str:
    return f"https://github.com/{project}" if _GITHUB_SHORT.match(project) else project


def load_project(project: str, ref: str = "") -> tuple[GraphBuilder, dict]:
    """Projenin grafı ve neyin analiz edildiği."""
    project = project.strip()
    if not project:
        raise ToolError("'project' is required: a local folder path or a GitHub repository URL.")
    if os.path.isdir(project):
        if ref:
            raise ToolError("'ref' only applies to GitHub repositories; "
                            "a local folder is read as it is on disk.")
        path = str(Path(project).resolve())
        mark = _fingerprint(path)
        cached = _local_cache.get(path)
        if cached is None or cached[0] != mark:
            cached = _local_cache[path] = (mark, api.build_graph(path)[0])
        return cached[1], {"project": path, "source": "local"}
    builder, _, snapshot = api._analyze_repo(_github_url(project), False, ref)
    return builder, {"project": snapshot["repo"], "source": "github", "commit": snapshot["commit_sha"]}


# ------------------------------------------------------------------ #
#  Araçlar                                                            #
# ------------------------------------------------------------------ #
def _file_of(node: str) -> str:
    return node.split(SYMBOL_SEP, 1)[0]


def _resolve(builder: GraphBuilder, target: str) -> str:
    """Ajanın yazdığı adı tek bir düğüm kimliğine çevirir."""
    graph = builder.graph
    target = target.strip().replace("\\", "/")
    for candidate in (target, f"db:{target}"):
        if candidate in graph:
            return candidate
    matches = sorted(n for n, a in graph.nodes(data=True)
                     if a.get("node_type") == "file" and n.endswith("/" + target))
    if not matches:
        try:
            matches = builder.find_nodes(target)
        except NodeNotFoundError:
            raise ToolError(f"Nothing named '{target}' here. Use find_symbols to search.") from None
    if len(matches) > 1:
        shown = "\n".join(matches[:20])
        raise ToolError(f"'{target}' is ambiguous ({len(matches)} matches). "
                        f"Call again with one of these ids:\n{shown}")
    return matches[0]


def _members(graph, node: str) -> list[str]:
    """Seçilen yapı ve içindekiler (arayüzdeki seçimle aynı kural)."""
    kind = graph.nodes[node].get("node_type")
    if kind in {"file", "table"}:
        prefix = node + SYMBOL_SEP
    elif kind == "class":
        prefix = node + "."
    else:
        return [node]
    return [node] + [n for n in graph.nodes if n.startswith(prefix)]


def analyze_project(project: str, ref: str = "") -> dict:
    builder, info = load_project(project, ref)
    graph = builder.graph
    by_type: dict[str, list[str]] = {}
    for node, attrs in graph.nodes(data=True):
        by_type.setdefault(attrs.get("node_type", "other"), []).append(node)
    users: dict[str, set[str]] = {}
    for source, target, data in graph.edges(data=True):
        a, b = _file_of(source), _file_of(target)
        if data.get("relation_type") != "contains" and a != b and not b.startswith("db:"):
            users.setdefault(b, set()).add(a)
    top = sorted(users.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:10]
    return {
        **info,
        "counts": {kind: len(nodes) for kind, nodes in sorted(by_type.items())},
        "most_depended_on_files": [{"file": f, "used_by_files": len(u)} for f, u in top],
        "endpoints": sorted(by_type.get("endpoint", []))[:40],
        "tables": sorted(by_type.get("table", []))[:40],
    }


def find_symbols(project: str, query: str, ref: str = "", limit: int = 25) -> dict:
    builder, info = load_project(project, ref)
    needle = query.strip().lower()
    if not needle:
        raise ToolError("'query' is required.")
    found = sorted((n for n in builder.graph.nodes if needle in n.lower()), key=lambda n: (len(n), n))
    return {**info, "total": len(found), "matches": [
        {"id": n, "type": builder.graph.nodes[n].get("node_type")} for n in found[:max(1, limit)]]}


def impact_of(project: str, target: str, ref: str = "", limit: int = 30) -> dict:
    builder, info = load_project(project, ref)
    graph = builder.graph
    node = _resolve(builder, target)
    seeds = _members(graph, node)
    impact = combined_impact([(graph, seeds)])
    seed_set = set(seeds)
    hits = sorted(((n, s) for n, s in impact.scores.items() if n not in seed_set),
                  key=lambda x: (-x[1], x[0]))
    tests = sorted({_file_of(n) for n, _ in hits if is_test_file(_file_of(n))})
    code = [(n, s) for n, s in hits if not is_test_file(_file_of(n))]
    risks = {"high": 0, "medium": 0, "low": 0}
    for _, score in code:
        risks[risk_of(score)] += 1
    limit = max(1, limit)
    return {
        **info,
        "target": node,
        "affected_count": len(code),
        "affected_files": len({_file_of(n) for n, _ in code}),
        "risk": risks,
        "affected": [{"id": n, "risk": risk_of(s), "score": s, "distance": impact.hits[n].distance,
                      "because": " <- ".join(impact.path(n))} for n, s in code[:limit]],
        "truncated": len(code) > limit,
        "endpoints": [n for n, _ in code if graph.nodes[n].get("node_type") == "endpoint"][:limit],
        "tests_to_run": tests[:limit],
    }


def change_impact(project: str, base: str = "", head: str = "", pr: int | None = None,
                  limit: int = 30) -> dict:
    if os.path.isdir(project.strip()):
        raise ToolError("change_impact compares commits on GitHub. For a local folder use impact_of.")
    request = api.ImpactRequest(repo_url=_github_url(project.strip()), base=base, head=head, pr=pr,
                                limit=max(1, limit))
    result = api.run_impact(request)
    keys = ("id", "risk", "score", "distance", "breaking")
    return {
        **{k: result[k] for k in ("repo", "base", "head", "pr", "summary", "contracts", "touched_tables")},
        "changed": result["changed"][:limit],
        "affected": [{k: e[k] for k in keys if k in e} for e in result["affected"]],
        "endpoints": [e["id"] for e in result["endpoints"]],
        "tests_to_run": result["tests"][:limit],
    }


_PROJECT = {"type": "string", "description": "Absolute path of a local project folder, or a public GitHub "
                                             "repository as URL or owner/name."}
_REF = {"type": "string", "description": "GitHub only: branch, tag or commit. Default branch if omitted."}
_LIMIT = {"type": "integer", "minimum": 1, "maximum": 200, "description": "Maximum entries per list."}


def _tool(function, description: str, required: list[str], **properties) -> tuple:
    schema = {"type": "object", "properties": properties, "required": required,
              "additionalProperties": False}
    spec = {"name": function.__name__, "description": description, "inputSchema": schema,
            "annotations": {"readOnlyHint": True}}
    return function, spec


TOOLS = dict((spec["name"], (function, spec)) for function, spec in (
    _tool(impact_of, "What breaks or needs checking if this function, class, file, endpoint, table or column "
                     "changes: affected code with risk scores, dependency chain, endpoints, tests to run.",
          ["project", "target"], project=_PROJECT, ref=_REF, limit=_LIMIT,
          target={"type": "string", "description": "Name or id, e.g. Order.save, signer.py."}),
    _tool(find_symbols, "Search files, classes, functions, endpoints and tables by part of their name.",
          ["project", "query"], project=_PROJECT, ref=_REF, limit=_LIMIT, query={"type": "string"}),
    _tool(analyze_project, "Overview of a project: counts, most depended-on files, HTTP endpoints, tables.",
          ["project"], project=_PROJECT, ref=_REF),
    _tool(change_impact, "Impact of a GitHub pull request or of the changes between two commits, including "
                         "API clients that will break.",
          ["project"], project=_PROJECT, limit=_LIMIT, base={"type": "string"}, head={"type": "string"},
          pr={"type": "integer"}),
))


def call_tool(name: str, arguments: dict) -> dict:
    """tools/call sonucu. Çalışma hataları protokol hatası değil, isError sonucudur."""
    function, spec = TOOLS[name]
    schema = spec["inputSchema"]
    try:
        unknown = set(arguments) - set(schema["properties"])
        missing = set(schema["required"]) - set(arguments)
        if unknown or missing:
            raise ToolError(f"Bad arguments. Missing: {sorted(missing)}. Unknown: {sorted(unknown)}.")
        text, failed = json.dumps(function(**arguments), ensure_ascii=False, indent=1), False
    except (ToolError, HTTPException) as e:
        text, failed = str(getattr(e, "detail", e)), True
    except Exception as e:  # sunucu ayakta kalsın; ayrıntı stderr'e
        traceback.print_exc()
        text, failed = f"{type(e).__name__}: {e}", True
    return {"content": [{"type": "text", "text": text}], "isError": failed}


# ------------------------------------------------------------------ #
#  Protokol                                                           #
# ------------------------------------------------------------------ #
class RpcError(Exception):
    def __init__(self, code: int, message: str, data: dict | None = None):
        super().__init__(message)
        self.error = {"code": code, "message": message, **({"data": data} if data else {})}


class Server:
    def __init__(self) -> None:
        self.legacy = False  # initialize ile açıldıysa

    def handle(self, method: str, params: dict) -> dict:
        meta = params.get("_meta") or {}
        version = meta.get(META + "protocolVersion")
        if version is None:
            return self._legacy(method, params)
        if version not in MODERN_VERSIONS:
            raise RpcError(-32022, "Unsupported protocol version",
                           {"supported": MODERN_VERSIONS, "requested": version})
        if not isinstance(meta.get(META + "clientCapabilities"), dict):
            raise RpcError(-32602, f"Missing _meta field: {META}clientCapabilities")
        if method == "server/discover":
            result = {"supportedVersions": MODERN_VERSIONS, "capabilities": {"tools": {}},
                      "instructions": INSTRUCTIONS}
        elif method == "tools/list":
            result = {**self._list(), "ttlMs": 3_600_000, "cacheScope": "private"}
        elif method == "tools/call":
            result = self._call(params)
        else:
            raise RpcError(-32601, f"Method not found: {method}")
        return {**result, "resultType": "complete", "_meta": {META + "serverInfo": SERVER_INFO}}

    def _legacy(self, method: str, params: dict) -> dict:
        if method == "initialize":
            self.legacy = True
            wanted = params.get("protocolVersion")
            return {"protocolVersion": wanted if wanted in LEGACY_VERSIONS else LEGACY_VERSIONS[0],
                    "capabilities": {"tools": {}}, "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS}
        if method == "ping":
            return {}
        if not self.legacy:
            raise RpcError(-32602, f"Missing _meta field: {META}protocolVersion")
        if method == "tools/list":
            return self._list()
        if method == "tools/call":
            return self._call(params)
        raise RpcError(-32601, f"Method not found: {method}")

    @staticmethod
    def _list() -> dict:
        return {"tools": [spec for _, spec in TOOLS.values()]}

    @staticmethod
    def _call(params: dict) -> dict:
        name = params.get("name")
        if name not in TOOLS:
            raise RpcError(-32602, f"Unknown tool: {name}")
        return call_tool(name, params.get("arguments") or {})


def serve(reader, writer) -> None:
    """Satır satır okur. Araç çağrıları ayrı iş parçacığında sırayla çalışır;
    böylece uzun analiz sürerken ping ve iptal bildirimi yanıtsız kalmaz."""
    server = Server()
    lock = threading.Lock()
    cancelled: set = set()

    def send(message: dict) -> None:
        with lock:
            writer.write(json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False).encode() + b"\n")
            writer.flush()

    def answer(request_id, method: str, params: dict) -> None:
        try:
            reply = {"id": request_id, "result": server.handle(method, params)}
        except RpcError as e:
            reply = {"id": request_id, "error": e.error}
        except Exception as e:
            traceback.print_exc()
            reply = {"id": request_id, "error": {"code": -32603, "message": str(e)}}
        if request_id not in cancelled:
            send(reply)

    with ThreadPoolExecutor(max_workers=1) as worker:
        for line in reader:
            if not line.strip():
                continue
            try:
                message = json.loads(line)
                method, params = message.get("method"), message.get("params") or {}
                request_id = message.get("id")
            except (ValueError, AttributeError):
                send({"id": None, "error": {"code": -32700, "message": "Parse error"}})
                continue
            if method == "notifications/cancelled":
                cancelled.add(params.get("requestId"))
            if method is None or request_id is None:
                continue  # bildirimlere ve yanıtlara cevap verilmez
            if method == "tools/call":
                worker.submit(answer, request_id, method, params)
            else:
                answer(request_id, method, params)


def main() -> None:
    # stdout yalnızca protokole aittir: print() ve alt süreçlerin çıktısı stderr'e
    # gider. git gibi alt süreçler de protokol girdisini tüketemesin.
    reader = os.fdopen(os.dup(0), "rb")
    writer = os.fdopen(os.dup(1), "wb")
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    serve(reader, writer)
