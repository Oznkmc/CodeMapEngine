"""Hedef mimari ve sapma (architectural drift).

Reponun kökündeki ``architecture.yml`` (ya da ``.codemap/architecture.yml``)
hedef katmanları ve kuralları tanımlar:

    layers:
      domain: "src/domain/**"
      api: ["src/api/**", "src/controllers/**"]
      infra: "src/infra/**"
    forbidden:            # bu bağımlılıklar yasak
      - from: domain
        to: [api, infra]
    allowed:              # (isteğe bağlı) katman yalnızca bunlara bağımlı olabilir
      api: [domain]

Bir dosya ilk eşleşen katmana aittir. Bağımlılıklar dosya düzeyindedir
(``metrics.file_graph``): iki dosya arasında çağrı, kalıtım, tür kullanımı,
import, API çağrısı ... varsa bağımlılık vardır. Aynı katman içindeki
bağımlılıklar kurala tabi değildir.

Sapma: iki commit'in ihlal kümeleri karşılaştırılır; yeni eklenen ve
giderilen ihlaller ayrı raporlanır.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import networkx as nx
import yaml

from backend.app.metrics import file_graph

ARCHITECTURE_FILES = ("architecture.yml", "architecture.yaml",
                      ".codemap/architecture.yml", ".codemap/architecture.yaml")
MAX_EXAMPLES = 3


class ArchitectureError(ValueError):
    """architecture.yml okunamadı ya da kurallar geçersiz."""


def glob_to_regex(pattern: str) -> re.Pattern:
    """``**`` her derinlikte klasör, ``*`` klasör içinde ad parçası, ``?`` tek karakter."""
    pattern = pattern.strip().removeprefix("./").rstrip("/") or "**"
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    # Klasör adı verildiyse içindekiler de eşleşsin: "src/domain" == "src/domain/**"
    return re.compile("^" + "".join(out) + "(?:/.*)?$")


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    raise ArchitectureError(f"Metin ya da metin listesi bekleniyordu: {value!r}")


@dataclass
class Architecture:
    layers: dict[str, list[re.Pattern]] = field(default_factory=dict)
    patterns: dict[str, list[str]] = field(default_factory=dict)
    forbidden: set[tuple[str, str]] = field(default_factory=set)
    allowed: dict[str, set[str]] = field(default_factory=dict)

    def layer_of(self, file_id: str) -> str | None:
        for name, regexes in self.layers.items():
            if any(r.match(file_id) for r in regexes):
                return name
        return None

    def rule_for(self, source: str, target: str) -> str | None:
        """İhlal edilen kuralın açıklaması; izinliyse None."""
        if (source, target) in self.forbidden:
            return f"{source} → {target} yasak"
        if source in self.allowed and target not in self.allowed[source]:
            allowed = ", ".join(sorted(self.allowed[source])) or "hiçbir katman"
            return f"{source} yalnızca {allowed} katmanına bağımlı olabilir"
        return None


def parse_architecture(text: str) -> Architecture:
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as e:
        raise ArchitectureError(f"architecture.yml okunamadı: {e}") from e
    if not isinstance(data, dict) or not isinstance(data.get("layers"), dict) or not data["layers"]:
        raise ArchitectureError("architecture.yml en az bir katman tanımlayan 'layers' içermeli.")

    arch = Architecture()
    for name, patterns in data["layers"].items():
        arch.patterns[str(name)] = _as_list(patterns)
        arch.layers[str(name)] = [glob_to_regex(p) for p in arch.patterns[str(name)]]

    def known(layer: str) -> str:
        if layer not in arch.layers:
            raise ArchitectureError(f"Tanımsız katman: {layer!r}")
        return layer

    for rule in data.get("forbidden") or []:
        if not isinstance(rule, dict) or "from" not in rule or "to" not in rule:
            raise ArchitectureError(f"forbidden kuralı 'from' ve 'to' içermeli: {rule!r}")
        for src in _as_list(rule["from"]):
            for dst in _as_list(rule["to"]):
                arch.forbidden.add((known(src), known(dst)))
    allowed = data.get("allowed") or {}
    if not isinstance(allowed, dict):
        raise ArchitectureError("allowed bir katman -> katman listesi eşlemesi olmalı.")
    for src, targets in allowed.items():
        arch.allowed[known(str(src))] = {known(t) for t in _as_list(targets)}
    return arch


def _examples(graph: nx.DiGraph, source_file: str, target_file: str) -> list[dict]:
    """İki dosya arasındaki bağımlılığa örnek sembol bağları."""
    result = []
    for source, target, data in graph.edges(data=True):
        if data.get("relation_type") == "contains":
            continue
        if source.split("::", 1)[0] == source_file and target.split("::", 1)[0] == target_file:
            result.append({"source": source, "target": target, "relation_type": data.get("relation_type")})
            if len(result) >= MAX_EXAMPLES:
                break
    return result


def violations(graph: nx.DiGraph, arch: Architecture, deps: nx.DiGraph | None = None) -> dict:
    deps = deps if deps is not None else file_graph(graph)
    layer = {f: arch.layer_of(f) for f in deps.nodes}
    found = []
    for source, target, data in deps.edges(data=True):
        a, b = layer[source], layer[target]
        if a is None or b is None or a == b:
            continue
        rule = arch.rule_for(a, b)
        if rule:
            found.append({"source": source, "target": target, "from_layer": a, "to_layer": b,
                          "rule": rule, "links": data.get("weight", 1)})
    found.sort(key=lambda v: (v["from_layer"], v["to_layer"], v["source"], v["target"]))
    for v in found:
        v["examples"] = _examples(graph, v["source"], v["target"])

    counts: dict[str, int] = {name: 0 for name in arch.layers}
    for name in layer.values():
        if name:
            counts[name] += 1
    by_rule: dict[str, int] = {}
    for v in found:
        key = f"{v['from_layer']} → {v['to_layer']}"
        by_rule[key] = by_rule.get(key, 0) + 1
    return {
        "layers": [{"name": n, "patterns": arch.patterns[n], "files": counts[n]} for n in arch.layers],
        "unassigned_files": sum(1 for name in layer.values() if name is None),
        "violations": found,
        "summary": {"violations": len(found), "by_rule": by_rule},
    }


def drift(old: dict, new: dict) -> dict:
    """İki ``violations`` sonucunu karşılaştırır."""
    def key(v):
        return v["source"], v["target"]

    before = {key(v): v for v in old["violations"]}
    after = {key(v): v for v in new["violations"]}
    introduced = [after[k] for k in sorted(after.keys() - before.keys())]
    resolved = [before[k] for k in sorted(before.keys() - after.keys())]
    return {
        "introduced": introduced,
        "resolved": resolved,
        "summary": {"before": len(before), "after": len(after), "introduced": len(introduced),
                    "resolved": len(resolved), "change": len(after) - len(before)},
    }
