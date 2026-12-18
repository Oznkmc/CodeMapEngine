"""Change Impact Graph: değişen düğümlerden ağırlıklı etki yayılımı.

Grafta kenar "kaynak hedefe bağımlıdır" yönündedir; etki hedeften kaynağa,
yani kenarın tersine yayılır. Bir yol boyunca skor:

    skor(yol) = Π  ağırlık(kenar) × λ        (her adımda kenar türünün ağırlığı ve sönümlenme)

Bir düğümün bir değişiklikten aldığı skor, ona ulaşan en güçlü yolun skorudur
(en iyi yol; ağırlıklar ve λ 1'den küçük olduğundan en-iyi-önce arama ile
bulunur). Birden çok değişiklik aynı düğüme ulaşıyorsa skorlar "gürültülü
VEYA" ile birleşir: 1 - Π(1 - skor_i). Böylece skor [0, 1] aralığında kalır ve
çok sayıda değişikliğin ulaştığı düğüm daha yüksek puan alır.

Risk sınıfı skordan eşiklerle belirlenir. Ağırlıklar, sönümlenme ve eşikler
``IMPACT_MODEL`` içindedir; arayüz aynı modeli kullanır.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field

import networkx as nx

# Kenar türü -> etkinin o kenardan geçerken korunan oranı
EDGE_WEIGHTS: dict[str, float] = {
    "calls_api": 1.0,      # istemci -> uç nokta: sözleşme değişirse istemci kırılır
    "handled_by": 1.0,     # uç nokta -> işleyici
    "contains": 1.0,       # yalnızca tablo -> kolon (bkz. passes)
    "writes_table": 0.9,
    "reads_table": 0.9,
    "inherits": 0.9,
    "calls": 0.8,
    "renders_component": 0.8,
    "maps_to": 0.8,
    "foreign_key": 0.6,
    "uses": 0.5,
    "imports_file": 0.3,
}
DEFAULT_WEIGHT = 0.5
DECAY = 0.85           # λ: her adımda sönümlenme
MIN_SCORE = 0.05       # bunun altındaki etki raporlanmaz (yayılım da durur)
RISK_THRESHOLDS = {"high": 0.5, "medium": 0.25}  # altı "low"

IMPACT_MODEL = {
    "weights": EDGE_WEIGHTS,
    "default_weight": DEFAULT_WEIGHT,
    "decay": DECAY,
    "min_score": MIN_SCORE,
    "thresholds": RISK_THRESHOLDS,
}


def risk_of(score: float) -> str:
    if score >= RISK_THRESHOLDS["high"]:
        return "high"
    if score >= RISK_THRESHOLDS["medium"]:
        return "medium"
    return "low"


def passes(graph: nx.DiGraph, source: str, relation: str) -> bool:
    """Etki bu kenardan geçer mi? "içerir" kenarı yalnızca kolon -> tablo yönünde
    geçer: bir metodun değişmesi sınıfını ya da dosyasını "etkilemez", onları
    zaten çağıranlar üzerinden bulunur."""
    if relation == "contains":
        return graph.nodes[source].get("node_type") == "table"
    return True


@dataclass
class Hit:
    score: float
    distance: int
    via: str | None = None  # en güçlü yolda bir önceki düğüm (değişikliğe doğru)
    relation: str | None = None


def dependents(graph: nx.DiGraph, node: str):
    """Düğüme bağımlı olanlar: (kaynak, ilişki).

    ``new Order()`` grafta sınıfa bağlanır (``calls``), kurucuya değil. Bu
    yüzden bir kurucunun bağımlıları, sınıfını örnekleyen yerlerdir.
    """
    for source, _, data in graph.in_edges(node, data=True):
        yield source, data.get("relation_type", "uses")
    if graph.nodes[node].get("kind") == "constructor" and "." in node:
        owner = node.rsplit(".", 1)[0]
        if owner in graph and graph.nodes[owner].get("node_type") == "class":
            for source, _, data in graph.in_edges(owner, data=True):
                if data.get("relation_type") == "calls":
                    yield source, "calls"


def propagate(graph: nx.DiGraph, seed: str, min_score: float = MIN_SCORE) -> dict[str, Hit]:
    """Tek bir değişiklikten en güçlü yol skorları (değişen düğüm dahil, skor 1)."""
    best: dict[str, Hit] = {seed: Hit(1.0, 0)}
    heap = [(-1.0, 0, seed)]
    while heap:
        neg, dist, node = heapq.heappop(heap)
        score = -neg
        if score < best[node].score:
            continue
        for source, relation in dependents(graph, node):
            if source == node or not passes(graph, source, relation):
                continue
            new = score * EDGE_WEIGHTS.get(relation, DEFAULT_WEIGHT) * DECAY
            if new < min_score:
                continue
            current = best.get(source)
            if current is None or new > current.score:
                best[source] = Hit(new, dist + 1, node, relation)
                heapq.heappush(heap, (-new, dist + 1, source))
    return best


@dataclass
class ImpactResult:
    seeds: list[str]
    scores: dict[str, float] = field(default_factory=dict)
    hits: dict[str, Hit] = field(default_factory=dict)       # en güçlü tek yol (açıklama için)
    reached_by: dict[str, list[str]] = field(default_factory=dict)

    def path(self, node: str, limit: int = 12) -> list[str]:
        """Düğümden değişikliğe giden en güçlü yol: [düğüm, ..., değişen]."""
        result = [node]
        while len(result) < limit:
            hit = self.hits.get(result[-1])
            if hit is None or hit.via is None:
                break
            result.append(hit.via)
        return result


def combined_impact(graphs: list[tuple[nx.DiGraph, list[str]]]) -> ImpactResult:
    """Birden çok (graf, değişen düğümler) çiftinden birleşik etki.

    Silinen semboller eski commit'in grafında, eklenen / değişenler yenisinde
    yayılır; sonuçlar aynı düğüm kimliklerinde birleşir.
    """
    result = ImpactResult(seeds=[])
    miss: dict[str, float] = {}  # Π(1 - skor)
    for graph, seeds in graphs:
        for seed in seeds:
            if seed not in graph:
                continue
            result.seeds.append(seed)
            for node, hit in propagate(graph, seed).items():
                miss[node] = miss.get(node, 1.0) * (1.0 - hit.score)
                result.reached_by.setdefault(node, []).append(seed)
                best = result.hits.get(node)
                if best is None or hit.score > best.score:
                    result.hits[node] = hit
    result.scores = {node: round(1.0 - m, 4) for node, m in miss.items()}
    return result
