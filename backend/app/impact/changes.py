"""Değişiklik girdisi: ``git diff`` -> değişen semboller -> etki raporu.

1. ``parse_unified_diff``: dosya başına eski ve yeni taraftaki değişen satırlar.
2. ``changed_symbols``: her değişen satır, o satırı içeren **en içteki**
   sembole (metot > sınıf > dosya) eşlenir. Yeni taraftaki satırlar yeni
   commit'in grafında, silinen satırlar eski commit'in grafında aranır.
   Yalnızca eski grafta olan semboller "silindi", yalnızca yenide olanlar
   "eklendi" sayılır.
3. ``contract_changes``: uç noktaların sözleşmesi. Eski commit'teki bir uç
   nokta (yöntem + yol) yenide yoksa ya da işleyicisinin parametreleri
   değiştiyse, ona ``calls_api`` ile bağlı istemciler "kırılabilir" diye
   işaretlenir.
4. ``impact_report``: hepsini birleştirip ağırlıklı etkiyi (``cig``) hesaplar.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

import networkx as nx

from backend.app.impact.cig import IMPACT_MODEL, combined_impact, risk_of
from backend.app.laast.linker import is_test_file

SYMBOL_SEP = "::"
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_PATH_PARAM_RE = re.compile(r"\{[^}]*\}|:[A-Za-z_]\w*|<[^>]*>")
MAX_REPORTED = 500  # raporda en fazla bu kadar etkilenen düğüm


@dataclass
class FileDiff:
    old_path: str | None
    new_path: str | None
    old_lines: set[int] = field(default_factory=set)   # eski tarafta silinen / değişen satırlar
    new_lines: set[int] = field(default_factory=set)   # yeni tarafta eklenen / değişen satırlar
    # Saf ekleme/silmede karşı tarafta satır yoktur; değişikliğin oturduğu satır
    old_anchor: set[int] = field(default_factory=set)
    new_anchor: set[int] = field(default_factory=set)
    # Her değişiklik bloğu (hunk): (eski taraftaki satırlar, yeni taraftaki satırlar)
    hunks: list[tuple[set[int], set[int]]] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.old_path is None:
            return "added"
        if self.new_path is None:
            return "deleted"
        if self.old_path != self.new_path:
            return "renamed"
        return "modified"


def _strip_prefix(path: str) -> str | None:
    path = path.strip()
    if path == "/dev/null":
        return None
    if path.startswith('"') and path.endswith('"'):
        path = path[1:-1]
    return path[2:] if path[:2] in {"a/", "b/"} else path


def split_patches(text: str, per_file: int = 30_000, total: int = 400_000) -> dict[str, str]:
    """Birleşik diff'i dosya başına parçalara böler: {yeni yol (silinmişse eski): metin}.

    Arayüzün yan yana gösterimi için. Çok büyük parçalar kısaltılır; toplam
    sınır aşılınca kalan dosyalar boş bırakılır.
    """
    patches: dict[str, str] = {}
    used = 0
    for chunk in text.split("\ndiff --git "):
        chunk = chunk if chunk.startswith("diff --git ") else "diff --git " + chunk
        diffs = parse_unified_diff(chunk)
        if not diffs:
            continue
        path = diffs[0].new_path or diffs[0].old_path
        body = chunk[:per_file]
        if len(chunk) > per_file:
            body += "\n\\ … (kısaltıldı)"
        if used + len(body) > total:
            body = ""
        used += len(body)
        patches[path] = body
    return patches


def parse_unified_diff(text: str) -> list[FileDiff]:
    """``git diff -U0`` çıktısını dosya başına satır kümelerine çevirir."""
    files: list[FileDiff] = []
    current: FileDiff | None = None
    for line in text.splitlines():
        if line.startswith("diff --git "):
            current = FileDiff(old_path=None, new_path=None)
            files.append(current)
            parts = line[len("diff --git "):].split(" b/", 1)
            if len(parts) == 2:  # yeniden adlandırmada --- / +++ gelmeyebilir
                current.old_path = _strip_prefix(parts[0])
                current.new_path = parts[1]
        elif current is None:
            continue
        elif line.startswith("--- "):
            current.old_path = _strip_prefix(line[4:])
        elif line.startswith("+++ "):
            current.new_path = _strip_prefix(line[4:])
        elif line.startswith("new file mode"):
            current.old_path = None
        elif line.startswith("deleted file mode"):
            current.new_path = None
        elif line.startswith("rename from "):
            current.old_path = line[len("rename from "):]
        elif line.startswith("rename to "):
            current.new_path = line[len("rename to "):]
        else:
            match = _HUNK_RE.match(line)
            if not match:
                continue
            old_start, old_count = int(match.group(1)), int(match.group(2) or 1)
            new_start, new_count = int(match.group(3)), int(match.group(4) or 1)
            old = set(range(old_start, old_start + old_count))
            new = set(range(new_start, new_start + new_count))
            current.old_lines |= old
            current.new_lines |= new
            if old_count == 0:  # saf ekleme: eski tarafta "bu satırdan sonra"
                current.old_anchor.add(max(old_start, 1))
                old = {max(old_start, 1)}
            if new_count == 0:  # saf silme
                current.new_anchor.add(max(new_start, 1))
                new = {max(new_start, 1)}
            current.hunks.append((old, new))
    return [f for f in files if f.old_path or f.new_path]


def _contains(outer: str, inner: str) -> bool:
    """"a.py" > "a.py::A" > "a.py::A.run" """
    if SYMBOL_SEP not in outer:
        return inner.startswith(outer + SYMBOL_SEP)
    return inner.startswith(outer + ".")


class SymbolIndex:
    """Dosya -> (satır aralığı, sembol) listesi; satırı içeren en içteki sembol."""

    def __init__(self, graph: nx.DiGraph) -> None:
        self.graph = graph
        self.by_file: dict[str, list[tuple[int, int, str]]] = defaultdict(list)
        for node, attrs in graph.nodes(data=True):
            if SYMBOL_SEP in node and "line" in attrs and attrs.get("node_type") in {"class", "function"}:
                file_id = node.split(SYMBOL_SEP, 1)[0]
                self.by_file[file_id].append((attrs["line"], attrs.get("end_line", attrs["line"]), node))
        for spans in self.by_file.values():
            spans.sort(key=lambda s: (s[1] - s[0], s[0]))  # en dar önce

    def symbol_at(self, file_id: str, line: int) -> str | None:
        for start, end, node in self.by_file.get(file_id, ()):
            if start <= line <= end:
                return node
        return file_id if file_id in self.graph else None

    def symbols_for(self, file_id: str, lines: set[int]) -> set[str]:
        """Satırları içeren en içteki semboller. Aynı blokta bir alt sembol
        değiştiyse kapsayan sınıf / dosya ayrıca sayılmaz: yeni bir metodun
        çevresindeki boş satırlar sınıfı "değişmiş" yapmamalı."""
        found = {s for line in lines if (s := self.symbol_at(file_id, line))}
        return {s for s in found if not any(o != s and _contains(s, o) for o in found)}


def changed_symbols(diffs: list[FileDiff], old: nx.DiGraph, new: nx.DiGraph) -> dict[str, str]:
    """Kimlik -> "added" | "modified" | "deleted"."""
    old_index, new_index = SymbolIndex(old), SymbolIndex(new)
    touched_new: set[str] = set()
    touched_old: set[str] = set()
    for diff in diffs:
        for old_lines, new_lines in diff.hunks:
            if diff.new_path:
                touched_new |= new_index.symbols_for(diff.new_path, new_lines)
            if diff.old_path:
                touched_old |= old_index.symbols_for(diff.old_path, old_lines)

    changes: dict[str, str] = {}
    for node in touched_new:
        changes[node] = "modified" if node in old else "added"
    for node in touched_old:
        if node not in new:
            changes[node] = "deleted"
        else:
            changes.setdefault(node, "modified")
    # Silinen bir dosyadaki tüm semboller silinmiştir; eklenen dosyada eklenmiştir
    for diff in diffs:
        if diff.status == "deleted" and diff.old_path:
            for _, _, node in old_index.by_file.get(diff.old_path, ()):
                changes[node] = "deleted"
        elif diff.status == "added" and diff.new_path:
            for _, _, node in new_index.by_file.get(diff.new_path, ()):
                changes[node] = "added"
    return changes


def _route_key(attrs: dict) -> tuple[str, str]:
    path = _PATH_PARAM_RE.sub("{}", str(attrs.get("path", ""))).rstrip("/") or "/"
    return str(attrs.get("method", "")).upper(), path


def _endpoints(graph: nx.DiGraph) -> dict[tuple[str, str], list[str]]:
    """(yöntem, yol) -> uç noktalar. Farklı servisler aynı yolu sunabilir."""
    result: dict[tuple[str, str], list[str]] = defaultdict(list)
    for node, attrs in graph.nodes(data=True):
        if attrs.get("node_type") == "endpoint":
            result[_route_key(attrs)].append(node)
    return result


def _handler(graph: nx.DiGraph, endpoint: str) -> str | None:
    return next((t for _, t, d in graph.out_edges(endpoint, data=True)
                 if d.get("relation_type") == "handled_by"), None)


def _clients(graph: nx.DiGraph, endpoint: str) -> list[str]:
    return sorted(s for s, _, d in graph.in_edges(endpoint, data=True)
                  if d.get("relation_type") == "calls_api")


def contract_changes(old: nx.DiGraph, new: nx.DiGraph) -> list[dict]:
    """Eski commit'teki uç noktaların sözleşmesi bozuldu mu?

    - ``removed``: aynı yöntem + yol (parametre adları yok sayılarak) yeni commit'te yok
    - ``signature``: işleyicinin parametre listesi değişti
    Yalnızca istemcisi olan uç noktalar raporlanır: kırılacak bir şey yoksa sözleşme sorunu da yok.
    """
    new_eps = _endpoints(new)
    result = []
    for endpoint, attrs in sorted(old.nodes(data=True)):
        if attrs.get("node_type") != "endpoint":
            continue
        clients = _clients(old, endpoint)
        if not clients:
            continue
        key = _route_key(attrs)
        method = key[0]
        # Aynı kimlik yoksa aynı yöntem + yol başka dosyaya taşınmış olabilir
        match = endpoint if endpoint in new else next(iter(new_eps.get(key, [])), None)
        if match is None:
            result.append({"endpoint": endpoint, "method": method, "path": attrs.get("path"),
                           "change": "removed", "clients": clients,
                           "detail": "Uç nokta kaldırıldı ya da yolu / yöntemi değişti."})
            continue
        old_handler, new_handler = _handler(old, endpoint), _handler(new, match)
        if not old_handler or not new_handler:
            continue
        before = old.nodes[old_handler].get("signature")
        after = new.nodes[new_handler].get("signature")
        if before and after and before != after:
            result.append({"endpoint": match, "method": method, "path": new.nodes[match].get("path"),
                           "change": "signature", "clients": clients,
                           "detail": f"İşleyicinin imzası değişti: {before} -> {after}"})
    return result


def _node_info(graph: nx.DiGraph, node: str) -> dict:
    attrs = graph.nodes[node]
    info = {"id": node, "node_type": attrs.get("node_type")}
    for key in ("method", "path", "name"):
        if key in attrs:
            info[key] = attrs[key]
    return info


def impact_report(diffs: list[FileDiff], old: nx.DiGraph, new: nx.DiGraph,
                  limit: int = MAX_REPORTED) -> dict:
    changes = changed_symbols(diffs, old, new)
    contracts = contract_changes(old, new)

    new_seeds = sorted(n for n, kind in changes.items() if kind != "deleted")
    old_seeds = sorted(n for n, kind in changes.items() if kind == "deleted")
    # Kaldırılan uç noktalar eski grafta yayılır: istemcileri ona calls_api ile bağlı
    old_seeds += sorted({c["endpoint"] for c in contracts if c["change"] == "removed"} - set(old_seeds))
    impact = combined_impact([(new, new_seeds), (old, old_seeds)])

    broken = {client for c in contracts for client in c["clients"]}
    seeds = set(impact.seeds)
    affected = []
    for node, score in impact.scores.items():
        if node in seeds:
            continue
        graph = new if node in new else old
        entry = _node_info(graph, node)
        hit = impact.hits[node]
        entry.update(score=score, risk=risk_of(score), distance=hit.distance, via=hit.via,
                     relation=hit.relation, chain=impact.path(node), changes=len(impact.reached_by[node]))
        if node in broken:
            entry["risk"] = "high"
            entry["breaking"] = True
        if is_test_file(node.split(SYMBOL_SEP, 1)[0]):
            entry["test"] = True
        affected.append(entry)
    affected.sort(key=lambda e: (-e["score"], e["id"]))
    tests = [e for e in affected if e.get("test")]
    affected = [e for e in affected if not e.get("test")]

    def of_type(node_type):
        return [e for e in affected if e["node_type"] == node_type]

    counts = {level: sum(1 for e in affected if e["risk"] == level) for level in ("high", "medium", "low")}

    # Değişen kodun doğrudan okuduğu / yazdığı tablolar (tablo bir bağımlılıktır,
    # etkilenen değil; ama veri erişimine dokunan değişiklik ayrıca dikkat ister)
    touched = []
    for node, kind in sorted(changes.items()):
        graph = old if kind == "deleted" else new
        for _, table, data in graph.out_edges(node, data=True):
            if data.get("relation_type") in {"reads_table", "writes_table"}:
                touched.append({"table": table, "by": node,
                                "mode": "write" if data["relation_type"] == "writes_table" else "read"})
    return {
        "changed": [
            {"id": n, "change": kind, "node_type": (new if n in new else old).nodes[n].get("node_type")}
            for n, kind in sorted(changes.items())
        ],
        "files": [{"old_path": d.old_path, "new_path": d.new_path, "status": d.status} for d in diffs],
        "contracts": contracts,
        "affected": affected[:limit],
        "endpoints": of_type("endpoint")[:limit],
        "tables": of_type("table"),
        "touched_tables": touched,
        # Değişiklikten etkilenen testler: yeniden çalıştırılması gerekenler
        "tests": sorted({e["id"] for e in tests if e["node_type"] == "function"}),
        "summary": {
            "changed_files": len(diffs),
            "changed_symbols": len(changes),
            "affected": len(affected),
            "risk": counts,
            "endpoints": len(of_type("endpoint")),
            "tables": len(of_type("table")),
            "breaking_contracts": len(contracts),
            "tests": sum(1 for e in tests if e["node_type"] == "function"),
            "truncated": len(affected) > limit,
        },
        "model": IMPACT_MODEL,
    }
