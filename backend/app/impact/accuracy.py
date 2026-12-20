"""Etki tahmininin isabeti: commit geçmişiyle ölçüm (Faz 7, RQ3 ve güven paneli).

Soru: "Bir dosya değiştiğinde başka hangi dosyaların da değişmesi gerekir?"
Gerçek cevabı geçmiş verir: aynı commit'te birlikte değişen dosyalar.

Her uygun commit için (birleştirme değil; grafta bulunan 2–``MAX_COMMIT_FILES``
kaynak dosyası değişmiş) değişen her dosya sırayla tohum alınır. Yöntem diğer
dosyaları sıralar; doğru cevap aynı commit'te değişen diğer dosyalardır.

Yöntemler
    cig      ağırlıklı etki grafı (``cig.combined_impact``); dosya skoru, içindeki
             düğümlerin en yüksek skoru
    reach    ağırlıksız erişilebilirlik ("blast radius"): aynı kenarlar, yalnızca
             uzaklığa göre sıralama; rakip araçların yaptığı
    imports  yalnızca dosyalar arası import kenarları üzerinden erişilebilirlik
    folder   grafsız taban: yol ortak önekine göre (aynı klasördeki dosyalar önce)

Ölçütler sorgu başına hesaplanıp ortalanır: P@k, R@k (k = 1, 5, 10), MAP
(ortalama kesinlik), MRR, ve tahmin kümesinin tamamı için kesinlik / duyarlılık.
Eşit skorlu dosyalar, sorguya bağlı sabit bir karışık sırayla dizilir; böylece
alfabe sırası bir yönteme avantaj sağlamaz.

Birlikte değişen dosya çiftleri ayrıca grafla ilişkilerine göre sayılır
(``relations``): tohuma bağımlı (etkinin yayıldığı yön), tohumun bağımlılığı
(ters yön), kardeş (ortak bir dosyaya bağımlı ya da ortak bir dosyanın
bağımlısı) ve bağsız. Etki analizi yalnızca ilkini hedefler; gerisi aynı
değişikliğin başka yerlere de uygulanmasıdır (davranışsal veri gerektirir).

Sınır: birlikte değişim, etkinin alt sınırıdır. Etkilenen ama değişmesi
gerekmeyen dosyalar "yanlış" sayılır; bu yüzden kesinlik gerçek isabetten
düşük çıkar. Yöntemleri birbiriyle karşılaştırmak için yine de adildir.
"""

from __future__ import annotations

import posixpath
import zlib
from collections import deque
from collections.abc import Callable, Iterable

import networkx as nx

from backend.app.impact.cig import MIN_SCORE, combined_impact, dependents, passes, risk_of
from backend.app.metrics import file_graph, file_of
from backend.app.progress import report

METHODS = ("cig", "reach", "imports", "folder")
METHOD_LABELS = {
    "cig": "Ağırlıklı etki (CodeMap)",
    "reach": "Ağırlıksız erişilebilirlik",
    "imports": "Yalnızca import grafı",
    "folder": "Aynı klasör",
}
KS = (1, 5, 10)
MAX_COMMIT_FILES = 20   # daha büyük commit'ler toplu düzenleme sayılır, ölçüme alınmaz
MAX_EXAMPLES = 5


def _tiebreak(seed: str, file: str) -> int:
    return zlib.crc32(f"{seed}\0{file}".encode())


class Predictor:
    """Bir graf üzerinde dosya düzeyinde etki sıralamaları (sonuçlar önbelleğe alınır)."""

    def __init__(self, graph: nx.DiGraph) -> None:
        self.graph = graph
        self.members: dict[str, list[str]] = {}
        for node, attrs in graph.nodes(data=True):
            owner = node if attrs.get("node_type") == "file" else file_of(graph, node)
            if owner:
                self.members.setdefault(owner, []).append(node)
        self.files = frozenset(self.members)
        self._deps: nx.DiGraph | None = None
        self._cache: dict[tuple[str, str], list[tuple[str, float]]] = {}

    def relation(self, seed: str, other: str) -> str:
        """Birlikte değişen iki dosyanın graf ilişkisi (bkz. modül açıklaması)."""
        if any(f == other for f, _ in self.rank("reach", seed)):
            return "dependent"
        if self._deps is None:
            self._deps = file_graph(self.graph)
        deps = self._deps
        if seed not in deps or other not in deps:
            return "unrelated"
        if nx.has_path(deps, seed, other):
            return "dependency"
        if (set(deps.successors(seed)) & set(deps.successors(other))
                or set(deps.predecessors(seed)) & set(deps.predecessors(other))):
            return "sibling"
        return "unrelated"

    def rank(self, method: str, seed: str) -> list[tuple[str, float]]:
        """Tohum dışındaki dosyalar, en olası etkilenenden başlayarak: [(dosya, skor)]."""
        key = (method, seed)
        if key not in self._cache:
            scores = getattr(self, f"_{method}")(seed)
            scores.pop(seed, None)
            self._cache[key] = sorted(scores.items(), key=lambda kv: (-kv[1], _tiebreak(seed, kv[0])))
        return self._cache[key]

    def _cig(self, seed: str) -> dict[str, float]:
        impact = combined_impact([(self.graph, self.members[seed])])
        scores: dict[str, float] = {}
        for node, score in impact.scores.items():
            owner = file_of(self.graph, node) or (node if node in self.files else None)
            if owner and score > scores.get(owner, 0.0):
                scores[owner] = score
        return scores

    def _bfs(self, starts: Iterable[str], step) -> dict[str, int]:
        distance = {node: 0 for node in starts}
        queue = deque(distance)
        while queue:
            node = queue.popleft()
            for source in step(node):
                if source not in distance:
                    distance[source] = distance[node] + 1
                    queue.append(source)
        return distance

    def _by_file(self, distance: dict[str, int]) -> dict[str, float]:
        best: dict[str, int] = {}
        for node, d in distance.items():
            owner = file_of(self.graph, node) or (node if node in self.files else None)
            if owner and d < best.get(owner, 1 << 30):
                best[owner] = d
        return {f: 1.0 / (1 + d) for f, d in best.items()}

    def _reach(self, seed: str) -> dict[str, float]:
        graph = self.graph

        def step(node):
            for source, relation in dependents(graph, node):
                if source != node and passes(graph, source, relation):
                    yield source
        return self._by_file(self._bfs(self.members[seed], step))

    def _imports(self, seed: str) -> dict[str, float]:
        graph = self.graph

        def step(node):
            for source, _, data in graph.in_edges(node, data=True):
                if data.get("relation_type") == "imports_file" and source in self.files:
                    yield source
        return self._by_file(self._bfs([seed], step))

    def _folder(self, seed: str) -> dict[str, float]:
        parts = posixpath.dirname(seed).split("/")
        scores = {}
        for other in self.files:
            common = 0
            for a, b in zip(parts, posixpath.dirname(other).split("/"), strict=False):
                if a != b:
                    break
                common += 1
            scores[other] = float(common)
        return scores


def score_query(ranked: list[str], truth: set[str]) -> dict[str, float]:
    """Tek bir sorgunun ölçütleri. ``ranked`` tahmin sırası, ``truth`` gerçekten değişenler."""
    result: dict[str, float] = {}
    for k in KS:
        hits = sum(1 for f in ranked[:k] if f in truth)
        result[f"p@{k}"] = hits / k
        result[f"r@{k}"] = hits / len(truth)
    hits, precision_sum, first = 0, 0.0, 0
    for i, f in enumerate(ranked, 1):
        if f in truth:
            hits += 1
            precision_sum += hits / i
            first = first or i
    result["map"] = precision_sum / len(truth)
    result["mrr"] = 1.0 / first if first else 0.0
    result["recall"] = hits / len(truth)
    result["precision"] = hits / len(ranked) if ranked else 0.0
    result["predicted"] = float(len(ranked))
    return result


def _mean(rows: list[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    return {key: round(sum(r[key] for r in rows) / len(rows), 4) for key in rows[0]}


def evaluate(commits: list[dict], predictor_for: Callable[[dict], Predictor | None],
             methods: Iterable[str] = METHODS, max_files: int = MAX_COMMIT_FILES) -> dict:
    """Commit listesi üzerinde yöntemleri sınar.

    ``commits``: ``HistoryRepo.log`` biçiminde. ``predictor_for(commit)`` o commit
    için kullanılacak grafı (``Predictor``) verir; tek bir güncel graf için hep
    aynı nesneyi, kesin ölçüm için commit'in ebeveyninin grafını döndürebilir.
    """
    methods = [m for m in methods if m in METHODS]
    stats = {"total": len(commits), "used": 0, "too_small": 0, "too_large": 0, "no_graph": 0}
    plan: list[tuple[dict, Predictor, list[str]]] = []
    for commit in commits:
        predictor = predictor_for(commit)
        if predictor is None:
            stats["no_graph"] += 1
            continue
        changed = sorted({f for f in commit["files"] if f in predictor.files})
        if len(changed) < 2:
            stats["too_small"] += 1
        elif len(changed) > max_files:
            stats["too_large"] += 1
        else:
            stats["used"] += 1
            plan.append((commit, predictor, changed))

    total = sum(len(changed) for _, _, changed in plan)
    rows: dict[str, list[dict[str, float]]] = {m: [] for m in methods}
    calibration = {level: {"predicted": 0, "correct": 0} for level in ("high", "medium", "low")}
    relations = {"dependent": 0, "dependency": 0, "sibling": 0, "unrelated": 0}
    examples = []
    done = 0
    for commit, predictor, changed in plan:
        for seed in changed:
            report("evaluate", done, total)
            done += 1
            truth = set(changed) - {seed}
            for other in truth:
                relations[predictor.relation(seed, other)] += 1
            for method in methods:
                ranked = predictor.rank(method, seed)
                rows[method].append(score_query([f for f, _ in ranked], truth))
                if method == "cig":
                    for f, score in ranked:
                        if score >= MIN_SCORE:
                            bucket = calibration[risk_of(score)]
                            bucket["predicted"] += 1
                            bucket["correct"] += f in truth
            if "cig" in methods and len(examples) < MAX_EXAMPLES and len(truth) <= 6:
                top = predictor.rank("cig", seed)[:5]
                if any(f in truth for f, _ in top):
                    examples.append({
                        "commit": commit["sha"], "subject": commit["subject"][:120], "seed": seed,
                        "truth": sorted(truth),
                        "predicted": [{"file": f, "score": round(s, 3), "hit": f in truth} for f, s in top],
                    })

    for bucket in calibration.values():
        predicted = bucket["predicted"]
        bucket["precision"] = round(bucket["correct"] / predicted, 4) if predicted else None
    times = [c["time"] for c, _, _ in plan]
    return {
        "commits": stats,
        "queries": total,
        "window": {"from": min(times), "to": max(times)} if times else None,
        "methods": {m: {"label": METHOD_LABELS[m], **_mean(rows[m])} for m in methods},
        "calibration": calibration if "cig" in methods else None,
        "relations": relations,
        "examples": examples,
        "max_commit_files": max_files,
    }
