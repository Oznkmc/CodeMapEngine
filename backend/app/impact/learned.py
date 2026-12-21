"""Öğrenen etki sıralaması (Faz 9): statik graf + birlikte değişim geçmişi.

RQ3, birlikte değişen dosyaların büyük kısmının grafta bağı olmadığını ve elle
seçilmiş kenar ağırlıklarının ağırlıksız erişilebilirlikten ayırt
edilemediğini gösterdi. Burada her (tohum, aday) dosya çifti için okunabilir
bir özellik vektörü çıkarılır ve "aday, tohumla aynı commit'te değişir mi?"
sorusu lojistik regresyonla öğrenilir. Adaylar, model olasılığına göre
sıralanır.

Özellikler (``FEATURES``):
    cig, reach, imports   statik yöntemlerin skorları (0: erişilemiyor)
    dependency            tohum adaya bağımlı (ters yön)
    sibling               ortak bir dosyaya bağımlı ya da ortak bir dosyanın bağımlısı
    folder, same_dir      yol ortaklığı (oran) ve aynı klasör
    co_conf, co_pairs     geçmişte birlikte değişme: P(aday | tohum) ve çift sayısı (log)
    churn                 adayın geçmişte değişme sayısı (log)
    same_ext              aynı uzantı (aynı dil)
    seed_history          tohumun geçmişi var mı (birlikte değişim özellikleri anlamlı mı)

Sızıntı olmaması için birlikte değişim sayıları yalnızca sorgu commit'inden
*önceki* commit'lerden gelir (``CoChange`` commit'leri eskiden yeniye işler).

Model saf Python'dur (ek bağımlılık yok): standartlaştırılmış özellikler,
L2 cezalı lojistik regresyon, Newton yöntemi. Katsayılar standart sapma
başına etkidir ve doğrudan yorumlanabilir.
"""

from __future__ import annotations

import math
import posixpath
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import networkx as nx

from backend.app.metrics import file_graph

FEATURES = (
    "cig", "reach", "imports", "dependency", "sibling", "folder", "same_dir",
    "co_conf", "co_pairs", "churn", "same_ext", "seed_history",
)
FEATURE_LABELS = {
    "cig": "Ağırlıklı etki skoru",
    "reach": "Erişilebilirlik (1 / (1 + uzaklık))",
    "imports": "Import grafında erişilebilirlik",
    "dependency": "Tohum adaya bağımlı (ters yön)",
    "sibling": "Kardeş (ortak bağımlılık / bağımlı)",
    "folder": "Yol ortaklığı oranı",
    "same_dir": "Aynı klasör",
    "co_conf": "Geçmişte birlikte değişme oranı",
    "co_pairs": "Geçmişte birlikte değişme sayısı (log)",
    "churn": "Adayın değişme sıklığı (log)",
    "same_ext": "Aynı dil",
    "seed_history": "Tohumun geçmişi var",
}

MAX_HISTORY_FILES = 30      # daha büyük commit'ler (toplu düzenleme) birlikte değişime sayılmaz
FOLDER_CANDIDATES = 40      # yol ortaklığına göre en yakın bu kadar dosya aday olur
MAX_NEGATIVES = 30          # eğitimde sorgu başına en fazla bu kadar olumsuz örnek
L2 = 1.0


def _dirs(path: str) -> list[str]:
    d = posixpath.dirname(path)
    return d.split("/") if d else []


def _common(a: list[str], b: list[str]) -> int:
    n = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        n += 1
    return n


def _crc(*parts: str) -> int:
    return zlib.crc32("\0".join(parts).encode())


class CoChange:
    """Birlikte değişim sayıları; commit'ler eskiden yeniye ``add`` ile eklenir."""

    def __init__(self, max_files: int = MAX_HISTORY_FILES) -> None:
        self.max_files = max_files
        self.count: Counter[str] = Counter()
        self.pairs: dict[str, Counter[str]] = defaultdict(Counter)

    def add(self, files) -> None:
        files = sorted(set(files))
        if not files or len(files) > self.max_files:
            return
        for f in files:
            self.count[f] += 1
            row = self.pairs[f]
            for g in files:
                if g != f:
                    row[g] += 1

    def partners(self, seed: str) -> Counter[str]:
        return self.pairs.get(seed, Counter())


class FeatureBuilder:
    """Bir graf (``Predictor``) üzerinde tohum başına aday kümesi ve özellikler."""

    def __init__(self, predictor) -> None:
        self.predictor = predictor
        self.deps: nx.DiGraph = file_graph(predictor.graph)
        self._forward: dict[str, set[str]] = {}

    def _depends_on(self, seed: str) -> set[str]:
        if seed not in self._forward:
            self._forward[seed] = nx.descendants(self.deps, seed) if seed in self.deps else set()
        return self._forward[seed]

    def rows(self, seed: str, history: CoChange) -> list[tuple[str, list[float]]]:
        """[(aday, özellik vektörü)]; adaylar: statik yöntemlerin bulduğu, en yakın
        klasördekiler ve geçmişte tohumla birlikte değişenler."""
        p = self.predictor
        cig = dict(p.rank("cig", seed))
        reach = dict(p.rank("reach", seed))
        imports = dict(p.rank("imports", seed))
        partners = history.partners(seed)
        seed_count = history.count.get(seed, 0)
        seed_dirs = _dirs(seed)
        seed_ext = posixpath.splitext(seed)[1].lower()

        folder = {}
        for f in p.files:
            if f != seed:
                folder[f] = _common(seed_dirs, _dirs(f))
        nearest = sorted(folder, key=lambda f: (-folder[f], _crc(seed, f)))[:FOLDER_CANDIDATES]

        candidates = (set(cig) | set(reach) | set(imports) | set(nearest)
                      | {f for f in partners if f in p.files}) - {seed}
        depends = self._depends_on(seed)
        succ = set(self.deps.successors(seed)) if seed in self.deps else set()
        pred = set(self.deps.predecessors(seed)) if seed in self.deps else set()

        out = []
        for f in sorted(candidates):
            sibling = 0.0
            if f in self.deps and (succ & set(self.deps.successors(f))
                                   or pred & set(self.deps.predecessors(f))):
                sibling = 1.0
            pair = partners.get(f, 0)
            vector = [
                cig.get(f, 0.0),
                reach.get(f, 0.0),
                imports.get(f, 0.0),
                1.0 if f in depends else 0.0,
                sibling,
                folder[f] / max(1, len(seed_dirs)),
                1.0 if posixpath.dirname(f) == posixpath.dirname(seed) else 0.0,
                pair / seed_count if seed_count else 0.0,
                math.log1p(pair),
                math.log1p(history.count.get(f, 0)),
                1.0 if posixpath.splitext(f)[1].lower() == seed_ext else 0.0,
                1.0 if seed_count else 0.0,
            ]
            out.append((f, vector))
        return out


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gauss eleme (kısmi pivotlama); küçük, simetrik pozitif tanımlı sistemler için."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        if abs(m[col][col]) < 1e-12:
            continue
        for r in range(col + 1, n):
            factor = m[r][col] / m[col][col]
            if factor:
                for c in range(col, n + 1):
                    m[r][c] -= factor * m[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        if abs(m[r][r]) < 1e-12:
            continue
        x[r] = (m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))) / m[r][r]
    return x


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


@dataclass
class Model:
    """Lojistik regresyon; ``weights[0]`` sabit terim, gerisi standart özellik başına."""

    mean: list[float]
    scale: list[float]
    weights: list[float]
    features: tuple[str, ...] = FEATURES
    trained_on: dict = field(default_factory=dict)

    def score(self, vector: list[float]) -> float:
        z = self.weights[0]
        for w, x, mu, s in zip(self.weights[1:], vector, self.mean, self.scale, strict=True):
            z += w * (x - mu) / s
        return _sigmoid(z)

    def coefficients(self) -> dict[str, float]:
        return {name: round(w, 4) for name, w in zip(self.features, self.weights[1:], strict=True)}

    def to_dict(self) -> dict:
        return {"features": list(self.features), "mean": self.mean, "scale": self.scale,
                "weights": self.weights, "trained_on": self.trained_on}

    @classmethod
    def from_dict(cls, data: dict) -> Model:
        return cls(data["mean"], data["scale"], data["weights"], tuple(data["features"]),
                   data.get("trained_on", {}))


def train(samples: list[tuple[list[float], int]], l2: float = L2, iterations: int = 30) -> Model:
    """L2 cezalı lojistik regresyon (Newton / IRLS). ``samples``: [(özellikler, 0/1)]."""
    if not samples:
        raise ValueError("Eğitim örneği yok.")
    d = len(samples[0][0])
    n = len(samples)
    mean = [sum(x[j] for x, _ in samples) / n for j in range(d)]
    scale = []
    for j in range(d):
        var = sum((x[j] - mean[j]) ** 2 for x, _ in samples) / n
        scale.append(math.sqrt(var) or 1.0)
    rows = [([1.0] + [(x[j] - mean[j]) / scale[j] for j in range(d)], y) for x, y in samples]
    k = d + 1
    w = [0.0] * k
    positives = sum(y for _, y in rows)
    if 0 < positives < n:
        w[0] = math.log(positives / (n - positives))
    for _ in range(iterations):
        grad = [0.0] * k
        hess = [[0.0] * k for _ in range(k)]
        for x, y in rows:
            p = _sigmoid(sum(wi * xi for wi, xi in zip(w, x, strict=True)))
            r = p - y
            h = p * (1 - p)
            for i in range(k):
                grad[i] += r * x[i]
                hx = h * x[i]
                row = hess[i]
                for j in range(i, k):
                    row[j] += hx * x[j]
        for i in range(k):
            for j in range(i):
                hess[i][j] = hess[j][i]
            if i:  # sabit terim cezalanmaz
                grad[i] += l2 * w[i]
                hess[i][i] += l2
        step = _solve(hess, grad)
        # Sönümlü Newton: kayıp artarsa adım yarıya iner (ayrılabilir verilerde
        # tam Newton adımları katsayıları sonsuza götürebiliyor)
        current = _loss(rows, w, l2)
        t = 1.0
        while t > 1e-4:
            trial = [wi - t * si for wi, si in zip(w, step, strict=True)]
            if _loss(rows, trial, l2) <= current:
                break
            t /= 2
        else:
            break
        w = trial
        if max(abs(t * s) for s in step) < 1e-6:
            break
    return Model(mean, scale, w, trained_on={"samples": n, "positives": positives})


def _loss(rows, w: list[float], l2: float) -> float:
    """Ortalama değil toplam log kaybı + L2 (sabit terim hariç)."""
    total = 0.0
    for x, y in rows:
        z = sum(wi * xi for wi, xi in zip(w, x, strict=True))
        # log(1 + e^z) - y z, taşmasız
        total += (z if z > 0 else 0.0) + math.log1p(math.exp(-abs(z))) - y * z
    return total + 0.5 * l2 * sum(wi * wi for wi in w[1:])


def training_samples(rows: list[tuple[str, list[float]]], truth: set[str], key: str,
                     max_negatives: int = MAX_NEGATIVES) -> list[tuple[list[float], int]]:
    """Bir sorgunun eğitim örnekleri: tüm olumlular, sabit karışık sırayla en fazla
    ``max_negatives`` olumsuz (büyük repolar eğitimi domine etmesin)."""
    pos = [(v, 1) for f, v in rows if f in truth]
    neg = sorted(((f, v) for f, v in rows if f not in truth), key=lambda fv: _crc(key, fv[0]))
    return pos + [(v, 0) for _, v in neg[:max_negatives]]


def rank_with(model: Model, rows: list[tuple[str, list[float]]], seed: str) -> list[tuple[str, float]]:
    scored = [(f, model.score(v)) for f, v in rows]
    return sorted(scored, key=lambda fs: (-fs[1], _crc(seed, fs[0])))


def rank_cochange(history: CoChange, seed: str, files) -> list[tuple[str, float]]:
    """Taban çizgisi: yalnızca geçmişte birlikte değişme oranı."""
    partners = history.partners(seed)
    total = history.count.get(seed, 0)
    scored = [(f, c / total) for f, c in partners.items() if f in files and f != seed and total]
    return sorted(scored, key=lambda fs: (-fs[1], _crc(seed, fs[0])))


# Statik özelliklerle sınırlı model (ablasyon): kazancın geçmişten mi geldiğini ayırır
STATIC_FEATURES = ("cig", "reach", "imports", "dependency", "sibling", "folder", "same_dir", "same_ext")
LEARNED_METHODS = {
    "cochange": "Yalnızca birlikte değişim",
    "learned_static": "Öğrenen (yalnızca statik)",
    "learned": "Öğrenen (statik + geçmiş)",
}


def _pick(vector: list[float], idx: list[int]) -> list[float]:
    return [vector[i] for i in idx]


def evaluate_learned(commits: list[dict], predictor_for, is_source=lambda f: True,
                     split: float = 0.5, max_files: int = 20) -> dict:
    """Zamansal bölmeyle öğrenen sıralamanın ölçümü.

    Commit'ler eskiden yeniye işlenir. Ölçüme uygun commit'lerin (2–``max_files``
    kaynak dosya, grafı olan) ilk ``split`` kadarı eğitim, kalanı sınama içindir.
    Birlikte değişim sayılarına her commit, kendi sorguları hazırlandıktan sonra
    eklenir: hiçbir sorgu kendi commit'ini ya da geleceği göremez. Tüm yöntemler
    yalnızca sınama sorgularında karşılaştırılır.
    """
    from backend.app.impact.accuracy import METHOD_LABELS, METHODS, _mean, score_query

    ordered = sorted(commits, key=lambda c: c["time"])
    eligible: list[tuple[dict, object, list[str]]] = []
    for commit in ordered:
        predictor = predictor_for(commit) if 2 <= sum(map(is_source, commit["files"])) else None
        if predictor is None:
            continue
        changed = sorted({f for f in commit["files"] if f in predictor.files})
        if 2 <= len(changed) <= max_files:
            eligible.append((commit, predictor, changed))
    cut = int(len(eligible) * split)
    train_shas = {c["sha"] for c, _, _ in eligible[:cut]}
    plan = {c["sha"]: (p, changed) for c, p, changed in eligible}

    history = CoChange()
    builders: dict[int, FeatureBuilder] = {}
    samples: list[tuple[list[float], int]] = []
    tests = []  # (seed, truth, predictor, satırlar, birlikte değişim sıralaması)
    for commit in ordered:
        if commit["sha"] in plan:
            predictor, changed = plan[commit["sha"]]
            builder = builders.get(id(predictor))
            if builder is None:
                builder = builders[id(predictor)] = FeatureBuilder(predictor)
            for seed in changed:
                truth = set(changed) - {seed}
                rows = builder.rows(seed, history)
                if commit["sha"] in train_shas:
                    samples += training_samples(rows, truth, f"{commit['sha']}:{seed}")
                else:
                    cochange = rank_cochange(history, seed, predictor.files)
                    tests.append((seed, truth, predictor, rows, cochange))
        history.add(f for f in commit["files"] if is_source(f))

    static_idx = [FEATURES.index(f) for f in STATIC_FEATURES]
    model = train(samples) if samples and any(y for _, y in samples) else None
    static_model = train([(_pick(v, static_idx), y) for v, y in samples]) if model else None
    if static_model:
        static_model.features = STATIC_FEATURES

    rows_by_method: dict[str, list[dict[str, float]]] = {m: [] for m in (*METHODS, *LEARNED_METHODS)}
    for seed, truth, predictor, rows, cochange in tests:
        for method in METHODS:
            rows_by_method[method].append(score_query([f for f, _ in predictor.rank(method, seed)], truth))
        rows_by_method["cochange"].append(score_query([f for f, _ in cochange], truth))
        if model:
            rows_by_method["learned"].append(score_query([f for f, _ in rank_with(model, rows, seed)], truth))
            static_rows = [(f, _pick(v, static_idx)) for f, v in rows]
            rows_by_method["learned_static"].append(
                score_query([f for f, _ in rank_with(static_model, static_rows, seed)], truth))

    labels = {**METHOD_LABELS, **LEARNED_METHODS}
    train_commits = eligible[:cut]
    test_commits = eligible[cut:]

    def span(items) -> dict:
        if not items:
            return {"commits": 0}
        return {"commits": len(items), "from": items[0][0]["time"], "to": items[-1][0]["time"]}

    return {
        "split": split,
        "train": {**span(train_commits), "queries": sum(len(c) for _, _, c in train_commits),
                  "samples": len(samples)},
        "test": {**span(test_commits), "queries": len(tests)},
        "methods": {m: {"label": labels[m], **_mean(r)} for m, r in rows_by_method.items() if r},
        "model": model.to_dict() if model else None,
        "coefficients": model.coefficients() if model else None,
        "static_coefficients": static_model.coefficients() if static_model else None,
        "max_commit_files": max_files,
    }
