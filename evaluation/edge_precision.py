"""RQ2 — Çağrı grafı / isim çözümleme doğruluğu (elle etiketlenmiş örneklemle).

İki adım:

    # 1) Örneklem: rastgele kenarlar, çağrı satırıyla birlikte CSV'ye
    python -m evaluation.edge_precision sample https://github.com/FudanSELab/train-ticket

    # 2) CSV'deki "label" sütununu doldurun: 1 = doğru kenar, 0 = yanlış, boş = karar yok
    #    Sonra kesinliği hesaplayın (Wilson %95 güven aralığıyla):
    python -m evaluation.edge_precision score evaluation/data/train-ticket/edges_sample.csv

    # 3) Bağlayıcı değiştikten sonra: aynı commit yeniden analiz edilir, etiketli
    #    kenarlardan hangilerinin kaldığı ve kalanların kesinliği (önce / sonra)
    python -m evaluation.edge_precision recheck evaluation/data/train-ticket/edges_sample.csv

Örneklem, kenar türüne göre katmanlıdır (varsayılan: 200 ``calls``, 50
``calls_api``, 30 ``inherits``) ve sabit tohumla (``--seed``) üretilir; aynı
snapshot için aynı örneklem çıkar. Etiketleme kuralı: kaynak, hedefi gerçekten
çağırıyor / kullanıyor mu? Aynı adlı başka bir sembole gitmesi gerekiyorsa 0.
"""

from __future__ import annotations

import argparse
import csv
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).parent / "data"
DEFAULT_SIZES = {"calls": 200, "calls_api": 50, "inherits": 30}
FIELDS = ["id", "relation", "source", "target", "call_site", "snippet", "target_location", "label", "note"]
SEP = "::"


def _short(node: str) -> str:
    symbol = node.split(SEP, 1)[-1]
    return symbol.rsplit(".", 1)[-1]


def _call_site(root: Path, graph, source: str, target: str) -> tuple[str, str]:
    """Kaynağın gövdesinde hedefin adının geçtiği ilk satır: ("dosya:satır", kod)."""
    attrs = graph.nodes[source]
    file_id = source.split(SEP, 1)[0]
    path = root / file_id
    if not path.is_file():
        return file_id, ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(1, int(attrs.get("line") or 1))
    end = min(len(lines), int(attrs.get("end_line") or len(lines)))
    target_attrs = graph.nodes[target]
    names = [_short(target)]
    if target_attrs.get("node_type") == "endpoint":
        names = [p for p in str(target_attrs.get("path", "")).split("/") if p and "{" not in p][-1:] or names
    for number in range(start, end + 1):
        text = lines[number - 1]
        if any(name and name in text for name in names):
            return f"{file_id}:{number}", text.strip()[:200]
    return f"{file_id}:{start}-{end}", ""


def _location(graph, node: str) -> str:
    attrs = graph.nodes[node]
    if attrs.get("node_type") == "endpoint":
        return f"{attrs.get('method', '')} {attrs.get('path', '')}".strip()
    line = attrs.get("line")
    return f"{node.split(SEP, 1)[0]}:{line}" if line else node.split(SEP, 1)[0]


def sample(repo_url: str, sizes: dict[str, int], seed: int, out: Path | None) -> Path:
    from backend.app.git_fetcher import GitFetcher, HistoryRepo
    from backend.app.main import _analyze_repo

    builder, _, info = _analyze_repo(repo_url, refresh=False)
    graph, sha = builder.graph, info["commit_sha"]
    by_relation: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for source, target, data in graph.edges(data=True):
        if data.get("relation_type") in sizes:
            by_relation[data["relation_type"]].append((source, target))

    rng = random.Random(seed)
    rows = []
    with HistoryRepo(repo_url) as history:
        root = Path(history.checkout(sha))
        for relation, size in sizes.items():
            edges = sorted(by_relation[relation])
            for source, target in rng.sample(edges, min(size, len(edges))):
                site, snippet = _call_site(root, graph, source, target)
                rows.append({"id": len(rows) + 1, "relation": relation, "source": source, "target": target,
                             "call_site": site, "snippet": snippet,
                             "target_location": _location(graph, target), "label": "", "note": ""})

    if out is None:
        name = GitFetcher.repo_key(repo_url).rsplit("/", 1)[-1]
        out = DATA / name / "edges_sample.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:  # BOM: Excel Türkçe karakterleri doğru açar
        f.write(f"# repo={GitFetcher.repo_key(repo_url)} commit={sha} seed={seed}\n")
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return out


def wilson(correct: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Oran için Wilson güven aralığı."""
    if n == 0:
        return 0.0, 0.0
    p = correct / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


TRUE_LABELS = {"1", "d", "doğru", "dogru", "true", "yes", "evet"}
FALSE_LABELS = {"0", "y", "yanlış", "yanlis", "false", "no", "hayır", "hayir"}


def read_labels(path: Path) -> tuple[dict[str, str], list[dict]]:
    """(başlık bilgisi {"repo", "commit", "seed"}, satırlar); her satırda ``ok``: True / False / None."""
    with path.open(encoding="utf-8-sig") as f:
        lines = f.readlines()
    meta = {}
    if lines and lines[0].startswith("#"):
        meta = dict(part.split("=", 1) for part in lines[0].lstrip("# ").split() if "=" in part)
    rows = list(csv.DictReader(line for line in lines if not line.startswith("#")))
    for row in rows:
        label = (row.get("label") or "").strip().lower()
        row["ok"] = True if label in TRUE_LABELS else False if label in FALSE_LABELS else None
    return meta, rows


def _cell(ok: int, n: int) -> str:
    if not n:
        return "—"
    low, high = wilson(ok, n)
    return f"{ok / n * 100:.1f} ({low * 100:.1f} – {high * 100:.1f})"


def score(path: Path) -> str:
    _, rows = read_labels(path)
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])  # doğru, yanlış, etiketsiz
    for row in rows:
        counts[row["relation"]][0 if row["ok"] else 1 if row["ok"] is False else 2] += 1
    out = ["| Kenar türü | Etiketli | Doğru | Kesinlik | %95 güven aralığı | Etiketsiz |",
           "|---|---|---|---|---|---|"]
    total = [sum(c[i] for c in counts.values()) for i in range(3)]
    for relation, (ok, bad, missing) in [*sorted(counts.items()), ("toplam", total)]:
        n = ok + bad
        low, high = wilson(ok, n)
        precision = f"{ok / n * 100:.1f}" if n else "—"
        interval = f"{low * 100:.1f} – {high * 100:.1f}" if n else "—"
        out.append(f"| {relation} | {n} | {ok} | {precision} | {interval} | {missing} |")
    return "\n".join(out)


def recheck(rows: list[dict], edges: dict[str, set[tuple[str, str]]]) -> str:
    """Etiketli kenarlardan güncel grafta kalanlar ve kalanların kesinliği.

    Örneklem eski graftaki kenarlardan düzgün rastgele seçildiği için kalan
    satırlar, güncel graftaki eski kenarların da düzgün bir örneklemidir.
    Yeni bağlayıcının eklediği kenarlar bu örneklemde yoktur; ayrıca sayılır.
    """
    # doğru, yanlış, kalan doğru, kalan yanlış
    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for row in rows:
        if row["ok"] is None:
            continue
        kept = (row["source"], row["target"]) in edges.get(row["relation"], set())
        bucket = stats[row["relation"]]
        bucket[0 if row["ok"] else 1] += 1
        if kept:
            bucket[2 if row["ok"] else 3] += 1
    out = ["| Kenar türü | Önce: kesinlik (%95 GA) | Doğru kenar kaldı | Yanlış kenar kaldı "
           "| Sonra: kesinlik (%95 GA) |", "|---|---|---|---|---|"]
    for relation, (ok, bad, kept_ok, kept_bad) in sorted(stats.items()):
        out.append(f"| {relation} | {_cell(ok, ok + bad)} | {kept_ok} / {ok} | {kept_bad} / {bad} "
                   f"| {_cell(kept_ok, kept_ok + kept_bad)} |")
    return "\n".join(out)


def _current_edges(repo: str, commit: str) -> dict[str, set[tuple[str, str]]]:
    """CSV'deki commit'i güncel bağlayıcıyla yeniden analiz eder (depoya yazmadan)."""
    from backend.app.git_fetcher import HistoryRepo
    from backend.app.main import build_graph

    edges: dict[str, set[tuple[str, str]]] = defaultdict(set)
    with HistoryRepo(f"https://{repo}") as history:
        builder, _ = build_graph(history.checkout(history.resolve(commit)))
    for source, target, data in builder.graph.edges(data=True):
        edges[data.get("relation_type", "")].add((source, target))
    return edges


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sample", help="etiketlenecek kenar örneklemini üret")
    s.add_argument("repo")
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--out", type=Path)
    for relation, size in DEFAULT_SIZES.items():
        s.add_argument(f"--{relation.replace('_', '-')}", type=int, default=size, dest=relation)
    c = sub.add_parser("score", help="etiketlenmiş CSV'den kesinlik")
    c.add_argument("csv", type=Path)
    r = sub.add_parser("recheck", help="aynı commit'i güncel bağlayıcıyla analiz edip önce / sonra")
    r.add_argument("csv", type=Path)
    args = parser.parse_args(argv)

    if args.command == "sample":
        sizes = {relation: getattr(args, relation) for relation in DEFAULT_SIZES}
        print(sample(args.repo, sizes, args.seed, args.out))
    elif args.command == "recheck":
        meta, rows = read_labels(args.csv)
        print(recheck(rows, _current_edges(meta["repo"], meta["commit"])))
    else:
        print(score(args.csv))


if __name__ == "__main__":
    sys.exit(main())
