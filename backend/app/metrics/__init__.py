"""Mimari metrikler: yalnızca graftan (snapshot'tan) hesaplanır.

Modül düzeyi (Martin; Nord vd.'nin kullandığı kararlılık metrikleri)
    Ca  afferent kuplaj: bu modüle bağımlı dış dosya sayısı
    Ce  efferent kuplaj: bu modülden dışarıya bağımlı dosya sayısı
    I   kararsızlık = Ce / (Ca + Ce)
    A   soyutluk = soyut türler / türler (paket düzeyinde)
    D   ana diziden uzaklık = |A + I - 1|
    Dosya bir "sınıf", klasör bir "paket" yerine geçer.

Graf düzeyi (Hu vd.) — dosya bağımlılık grafında
    derinlik  döngüler tek düğüme indirgendikten sonra en uzun bağımlılık zinciri
    genişlik  aynı derinlikteki en çok dosya
    aracılık  (betweenness) en çok bağımlılık yolunun geçtiği dosyalar
    döngüler  güçlü bağlı bileşenler (birden çok dosyalı)
    fan-in / fan-out  fonksiyon düzeyinde çağıran / çağrılan sayısı

Fonksiyon / sınıf düzeyi
    çevrimsel karmaşıklık ve satır sayısı (LAAST'tan)
    God Class (Lanza & Marinescu): WMC >= 47, ATFD > 5, TCC < 1/3
"""

from __future__ import annotations

import posixpath
from collections import defaultdict

import networkx as nx

SYMBOL_SEP = "::"
NON_DEPENDENCY = {"contains"}

GOD_CLASS = {"wmc": 47, "atfd": 5, "tcc": 1 / 3}
COMPLEX_FUNCTION = 10          # McCabe: 10 üstü "karmaşık"
BETWEENNESS_SAMPLE = 400       # bundan büyük graflarda aracılık örneklemeyle hesaplanır
TOP = 10
MAX_MEMBERS = 30  # raporda bir döngü / kümenin en fazla bu kadar üyesi listelenir

_ACCESSOR_PREFIXES = ("get", "set", "is", "has")


def file_of(graph: nx.DiGraph, node: str) -> str | None:
    """Düğümün ait olduğu kaynak dosya (tablolar ve kolonlar için None)."""
    if node.startswith("db:"):
        return None
    file_id = node.split(SYMBOL_SEP, 1)[0]
    if file_id in graph and graph.nodes[file_id].get("node_type") == "file":
        return file_id
    return None


def package_of(file_id: str) -> str:
    return posixpath.dirname(file_id) or "."


def file_graph(graph: nx.DiGraph) -> nx.DiGraph:
    """Dosyalar arası bağımlılık grafı; kenarda kaç sembol bağı olduğu (weight)."""
    deps = nx.DiGraph()
    deps.add_nodes_from(n for n, a in graph.nodes(data=True) if a.get("node_type") == "file")
    for source, target, data in graph.edges(data=True):
        if data.get("relation_type") in NON_DEPENDENCY:
            continue
        a, b = file_of(graph, source), file_of(graph, target)
        if a and b and a != b:
            if deps.has_edge(a, b):
                deps[a][b]["weight"] += 1
            else:
                deps.add_edge(a, b, weight=1)
    return deps


def _ratio(num: int, den: int) -> float | None:
    return round(num / den, 3) if den else None


def coupling(deps: nx.DiGraph) -> dict[str, dict]:
    result = {}
    for node in deps.nodes:
        ca, ce = deps.in_degree(node), deps.out_degree(node)
        result[node] = {"ca": ca, "ce": ce, "instability": _ratio(ce, ca + ce)}
    return result


def packages(graph: nx.DiGraph, deps: nx.DiGraph) -> list[dict]:
    members: dict[str, set[str]] = defaultdict(set)
    for file_id in deps.nodes:
        members[package_of(file_id)].add(file_id)

    types: dict[str, list[bool]] = defaultdict(list)
    for node, attrs in graph.nodes(data=True):
        if attrs.get("node_type") == "class":
            file_id = file_of(graph, node)
            if file_id:
                types[package_of(file_id)].append(bool(attrs.get("abstract")))

    result = []
    for name, files in members.items():
        incoming = {s for f in files for s in deps.predecessors(f) if s not in files}
        outgoing = {f for f in files if any(t not in files for t in deps.successors(f))}
        ca, ce = len(incoming), len(outgoing)
        instability = _ratio(ce, ca + ce)
        abstractness = _ratio(sum(types[name]), len(types[name]))
        distance = (round(abs(abstractness + instability - 1), 3)
                    if instability is not None and abstractness is not None else None)
        result.append({"name": name, "files": len(files), "ca": ca, "ce": ce,
                       "instability": instability, "abstractness": abstractness, "distance": distance})
    result.sort(key=lambda p: (-(p["distance"] or 0), -(p["ca"] + p["ce"]), p["name"]))
    return result


def depth_and_width(deps: nx.DiGraph) -> tuple[int, int]:
    """Döngüler bileşenlere indirgendikten sonra en uzun zincir (kenar sayısı) ve
    en kalabalık katman. Katman: bir dosyanın bağımlılık zincirinin uzunluğu."""
    if deps.number_of_nodes() == 0:
        return 0, 0
    dag = nx.condensation(deps)
    level: dict[int, int] = {}
    for node in reversed(list(nx.topological_sort(dag))):  # önce bağımlılığı olmayanlar
        level[node] = 1 + max((level[s] for s in dag.successors(node)), default=-1)
    sizes: dict[int, int] = defaultdict(int)
    for node, lv in level.items():
        sizes[lv] += len(dag.nodes[node]["members"])
    return max(level.values()), max(sizes.values())


def cycles(deps: nx.DiGraph) -> list[dict]:
    result = []
    for component in nx.strongly_connected_components(deps):
        if len(component) > 1:
            members = sorted(component)
            result.append({"size": len(members), "members": members[:MAX_MEMBERS],
                           "packages": sorted({package_of(m) for m in members})[:10]})
    result.sort(key=lambda c: (-c["size"], c["members"][0]))
    return result


def betweenness(deps: nx.DiGraph) -> dict[str, float]:
    n = deps.number_of_nodes()
    if n < 3:
        return dict.fromkeys(deps.nodes, 0.0)
    k = min(n, BETWEENNESS_SAMPLE) if n > BETWEENNESS_SAMPLE else None
    return nx.betweenness_centrality(deps, k=k, seed=0 if k else None)


def _is_accessor(name: str) -> bool:
    for prefix in _ACCESSOR_PREFIXES:
        if name.startswith(prefix) and len(name) > len(prefix) and name[len(prefix)].isupper():
            return True
    return False


def class_metrics(graph: nx.DiGraph) -> dict[str, dict]:
    """WMC, ATFD, TCC ve God Class bayrağı.

    ATFD yaklaşığı: sınıfın metotlarının çağırdığı, başka sınıflara ait
    erişimci (get/set/is/has...) metotların sayısı.
    """
    owner: dict[str, str] = {}
    methods: dict[str, list[str]] = defaultdict(list)
    for source, target, data in graph.edges(data=True):
        if (data.get("relation_type") == "contains" and graph.nodes[source].get("node_type") == "class"
                and graph.nodes[target].get("node_type") == "function"):
            owner[target] = source
            methods[source].append(target)

    result = {}
    for cls, attrs in graph.nodes(data=True):
        if attrs.get("node_type") != "class":
            continue
        own = methods.get(cls, [])
        wmc = sum(graph.nodes[m].get("complexity", 1) for m in own)
        foreign = set()
        for method in own:
            for _, target, data in graph.out_edges(method, data=True):
                if (data.get("relation_type") == "calls" and owner.get(target) not in (None, cls)
                        and _is_accessor(target.rsplit(".", 1)[-1])):
                    foreign.add(target)
        tcc = attrs.get("tcc")
        god = (wmc >= GOD_CLASS["wmc"] and len(foreign) > GOD_CLASS["atfd"]
               and tcc is not None and tcc < GOD_CLASS["tcc"])
        result[cls] = {"wmc": wmc, "atfd": len(foreign), "tcc": tcc, "god_class": god}
    return result


def function_fans(graph: nx.DiGraph) -> dict[str, dict]:
    fans: dict[str, dict] = {}
    for node, attrs in graph.nodes(data=True):
        if attrs.get("node_type") == "function":
            fans[node] = {"fan_in": 0, "fan_out": 0}
    for source, target, data in graph.edges(data=True):
        if data.get("relation_type") == "calls":
            if source in fans:
                fans[source]["fan_out"] += 1
            if target in fans:
                fans[target]["fan_in"] += 1
    return fans


def _top(items: dict[str, float | int], n: int = TOP) -> list[dict]:
    ranked = sorted(((v, k) for k, v in items.items() if v), key=lambda x: (-x[0], x[1]))
    return [{"id": k, "value": round(v, 4) if isinstance(v, float) else v} for v, k in ranked[:n]]


def _module_name(members: list[str]) -> str:
    """Kümenin adı: üyelerin ortak klasörü; yoksa en kalabalık üst klasör ve "+n".

    Uzun yollar kısaltılır: ``ts-common/src/main/java/edu/fudan/common`` ->
    ``ts-common/…/common``.
    """
    dirs = [posixpath.dirname(m) for m in members]
    common = posixpath.commonpath(dirs) if all(dirs) else ""
    if common:
        parts = common.split("/")
        return common if len(parts) <= 3 else f"{parts[0]}/…/{parts[-1]}"
    counts: dict[str, int] = defaultdict(int)
    for d in dirs:
        counts[d.split("/")[0] if d else "kök dizin"] += 1
    top = max(sorted(counts), key=lambda k: counts[k])
    return f"{top} +{len(counts) - 1}" if len(counts) > 1 else top


def modules(deps: nx.DiGraph, resolution: float = 1.0) -> tuple[list[dict], dict[str, int], float]:
    """Louvain topluluk tespitiyle otomatik modül kümeleri.

    Dosya bağımlılık grafı yönsüz ve ağırlıklı (bağlantı sayısı) ele alınır;
    birbirine yoğun bağlı dosyalar aynı kümeye düşer. Klasör yapısından
    bağımsızdır: klasörün söylediği ile kodun gerçekte nasıl kümelendiği
    karşılaştırılabilir. Tohum sabit (0): aynı graf hep aynı kümeleri verir.

    Dönüş: (kümeler, {dosya: küme no}, modülerlik). Tek dosyalık kümeler ve
    bağlantısız dosyalar kümelenmez.
    """
    undirected = nx.Graph()
    for source, target, data in deps.edges(data=True):
        weight = data.get("weight", 1)
        if undirected.has_edge(source, target):
            undirected[source][target]["weight"] += weight
        else:
            undirected.add_edge(source, target, weight=weight)
    if undirected.number_of_edges() == 0:
        return [], {}, 0.0
    found = nx.community.louvain_communities(undirected, weight="weight", resolution=resolution, seed=0)
    modularity = nx.community.modularity(undirected, found, weight="weight")
    groups = sorted((sorted(c) for c in found if len(c) > 1), key=lambda c: (-len(c), c[0]))
    membership = {f: i for i, members in enumerate(groups) for f in members}
    result = []
    seen_names: dict[str, int] = defaultdict(int)
    for i, members in enumerate(groups):
        inside = sum(1 for s, t in deps.edges() if membership.get(s) == i and membership.get(t) == i)
        crossing = sum(1 for s, t in deps.edges() if (membership.get(s) == i) != (membership.get(t) == i)
                       and i in (membership.get(s), membership.get(t)))
        name = _module_name(members)
        seen_names[name] += 1
        if seen_names[name] > 1:  # aynı klasörde birden çok küme
            name = f"{name} ({seen_names[name]})"
        result.append({
            "id": i, "name": name, "size": len(members),
            "internal": inside, "external": crossing, "cohesion": _ratio(inside, inside + crossing),
            "folders": len({posixpath.dirname(m) for m in members}),
            "members": members[:MAX_MEMBERS],
        })
    return result, membership, round(modularity, 3)


def risky_files(graph: nx.DiGraph, files: dict[str, dict], n: int = TOP) -> list[dict]:
    """Değişmesi en riskli dosyalar: çok bağımlı olunan (Ca) ve karmaşık (toplam CC).

    risk = Ca × toplam karmaşıklık. Biri sıfırsa risk de sıfırdır: kimsenin
    kullanmadığı karmaşık kod ya da çok kullanılan ama basit sabitler
    listelenmez.
    """
    total: dict[str, int] = defaultdict(int)
    for node, attrs in graph.nodes(data=True):
        if attrs.get("node_type") == "function":
            owner = file_of(graph, node)
            if owner is not None:
                total[owner] += attrs.get("complexity", 1)
    ranked = [{"id": f, "ca": e["ca"], "complexity": total.get(f, 0), "score": e["ca"] * total.get(f, 0)}
              for f, e in files.items()]
    ranked = [r for r in ranked if r["score"] > 0]
    ranked.sort(key=lambda r: (-r["score"], r["id"]))
    for f, entry in files.items():
        entry["complexity_total"] = total.get(f, 0)
    return ranked[:n]


def compute_metrics(graph: nx.DiGraph) -> dict:
    deps = file_graph(graph)
    files = coupling(deps)
    between = betweenness(deps)
    for file_id, entry in files.items():
        entry["betweenness"] = round(between.get(file_id, 0.0), 4)
    classes = class_metrics(graph)
    fans = function_fans(graph)
    complexity = {n: a.get("complexity", 1) for n, a in graph.nodes(data=True)
                  if a.get("node_type") == "function"}
    for node, entry in fans.items():
        entry["complexity"] = complexity[node]
        entry["loc"] = graph.nodes[node].get("loc")

    depth, width = depth_and_width(deps)
    found_cycles = cycles(deps)
    package_list = packages(graph, deps)
    god = sorted((c for c, m in classes.items() if m["god_class"]), key=lambda c: -classes[c]["wmc"])
    complex_functions = sum(1 for v in complexity.values() if v > COMPLEX_FUNCTION)
    clusters, membership, modularity = modules(deps)
    for file_id, entry in files.items():
        if file_id in membership:
            entry["module"] = membership[file_id]
    risky = risky_files(graph, files)

    return {
        "summary": {
            "files": deps.number_of_nodes(),
            "packages": len(package_list),
            "dependencies": deps.number_of_edges(),
            "density": round(nx.density(deps), 5) if deps.number_of_nodes() > 1 else 0.0,
            "depth": depth,
            "width": width,
            "cycles": len(found_cycles),
            "files_in_cycles": sum(c["size"] for c in found_cycles),
            "god_classes": len(god),
            "complex_functions": complex_functions,
            "avg_complexity": round(sum(complexity.values()) / len(complexity), 2) if complexity else 0.0,
            "modules": len(clusters),
            "modularity": modularity,
        },
        "modules": clusters,
        "risky_files": risky,
        "packages": package_list,
        "cycles": found_cycles,
        "god_classes": [{"id": c, **classes[c]} for c in god],
        "hotspots": {
            "betweenness": _top({f: e["betweenness"] for f, e in files.items()}),
            "afferent": _top({f: e["ca"] for f, e in files.items()}),
            "efferent": _top({f: e["ce"] for f, e in files.items()}),
            "fan_in": _top({f: e["fan_in"] for f, e in fans.items()}),
            "fan_out": _top({f: e["fan_out"] for f, e in fans.items()}),
            "complexity": _top({f: c for f, c in complexity.items() if c > 1}),
        },
        "nodes": {**files, **classes, **fans},
        "thresholds": {"god_class": GOD_CLASS, "complex_function": COMPLEX_FUNCTION},
    }
