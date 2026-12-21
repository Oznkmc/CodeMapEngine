"""RQ3 — Etki tahmininin isabeti (commit geçmişindeki birlikte değişimle).

Kullanım (proje kökünden, .venv etkinken):

    python -m evaluation.impact_accuracy https://github.com/FudanSELab/train-ticket
    python -m evaluation.impact_accuracy URL --commits 500 --exact
    python -m evaluation.impact_accuracy URL --learned        # Faz 9: öğrenen sıralama

Varsayılan mod reponun son analizinin grafını kullanır (hızlı; arayüzdeki güven
paneliyle aynı). ``--exact`` her commit'i kendi ebeveyn commit'inin grafıyla
sınar: sonradan eklenen kod tahmine sızmaz, ama her commit ayrıca analiz edilir.
Bu ebeveyn snapshot'ları varsayılan olarak yalnızca bellekte tutulur; kalıcı
depoya (Neo4j) yazılsın istenirse ``--persist`` verilir. Kalıcı depoda "son
analiz" en son kaydedilen snapshot olduğu için, eski commit'ler yazıldıktan
sonra baş commit'i ``--persist`` ile yeniden kaydetmek gerekir (betik yapar).

``--learned`` commit'leri zamana göre ikiye böler: eski yarıyla öğrenen model
(``backend/app/impact/learned.py``) eğitilir, tüm yöntemler yeni yarıda
karşılaştırılır. Birlikte değişim özellikleri yalnızca sorgudan önceki
commit'lerden hesaplanır.

Sonuçlar ``evaluation/results/`` altına JSON ve Markdown olarak yazılır.
Yöntem ve ölçütler: ``backend/app/impact/accuracy.py``.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from backend.app.git_fetcher import GitFetcher, HistoryRepo
from backend.app.impact.accuracy import MAX_COMMIT_FILES, METHODS, Predictor, evaluate
from backend.app.impact.learned import FEATURE_LABELS, LEARNED_METHODS, evaluate_learned
from backend.app.laast.adapters import LANGUAGES
from backend.app.progress import reporting

RESULTS = Path(__file__).parent / "results"
RELATION_LABELS = {
    "dependent": "Tohuma bağımlı (etki yönü)",
    "dependency": "Tohumun bağımlılığı (ters yön)",
    "sibling": "Kardeş (ortak bağımlılık / bağımlı)",
    "unrelated": "Graf bağı yok",
}


def _is_source(path: str) -> bool:
    return posixpath.splitext(path)[1].lower() in LANGUAGES


def _source_files(files: list[str]) -> int:
    return sum(1 for f in files if _is_source(f))


def _progress(stage: str, done=None, total=None) -> None:
    if total:
        print(f"\r  {stage}: {done}/{total}", end="", file=sys.stderr, flush=True)


def run(repo_url: str, commits: int, exact: bool, persist: bool = False, learned: bool = False) -> dict:
    # main içe aktarılınca depo (Neo4j ya da bellek) .env'e göre seçilir
    from backend.app import main
    from backend.app.graph.store import NetworkXStore
    from backend.app.main import _analyze_commit, _analyze_repo

    repo = GitFetcher.repo_key(repo_url)
    started = time.perf_counter()
    with reporting(_progress):
        builder, meta, info = _analyze_repo(repo_url, refresh=False)
        head = info["commit_sha"]
        with HistoryRepo(repo_url) as history:
            log = history.log(head, commits)
            if exact:
                cache: dict[str, Predictor | None] = {}
                persistent = main.get_store()
                if not persist:  # eski commit'ler kalıcı depoyu doldurmasın (set_store eskisini kapatır)
                    main._store = NetworkXStore(max_snapshots=1)

                def predictor_for(commit: dict) -> Predictor | None:
                    parent = commit["parent"]
                    if not parent or not 2 <= _source_files(commit["files"]) <= MAX_COMMIT_FILES:
                        return None
                    if parent not in cache:
                        print(f"\n  ebeveyn analiz ediliyor: {parent[:8]}", file=sys.stderr)
                        try:
                            graph = _analyze_commit(history, repo, parent)[0].graph
                            cache[parent] = Predictor(graph)
                        except Exception as e:  # bozuk / çok büyük commit: atla
                            print(f"  atlandı: {e}", file=sys.stderr)
                            cache[parent] = None
                    return cache[parent]
            else:
                current = Predictor(builder.graph)

                def predictor_for(_commit: dict) -> Predictor:
                    return current

            try:
                if learned:
                    result = evaluate_learned(log, predictor_for, is_source=_is_source)
                else:
                    result = evaluate(log, predictor_for)
            finally:
                if exact and not persist:
                    main._store = persistent
        if exact and persist:  # "son analiz" yeniden baş commit olsun
            main.get_store().save(repo, head, builder.graph, meta)
    print(file=sys.stderr)
    return {
        "repo": repo, "head": head,
        "mode": ("exact" if exact else "current_graph") + ("+learned" if learned else ""),
        "commits_requested": commits, "seconds": round(time.perf_counter() - started, 1),
        "date": datetime.now(UTC).strftime("%Y-%m-%d"), **result,
    }


def _pct(value) -> str:
    return "—" if value is None else f"{value * 100:.1f}"


def to_markdown(result: dict) -> str:
    stats = result["commits"]
    lines = [
        f"## {result['repo']} ({result['mode']})",
        "",
        f"Baş commit `{result['head'][:8]}`, {result['date']}. "
        f"{stats['total']} commit okundu, {stats['used']} commit ölçüldü "
        f"({stats['too_small']} tanesinde 2'den az, {stats['too_large']} tanesinde "
        f"{result['max_commit_files']}'den fazla kaynak dosya değişmiş"
        + (f", {stats['no_graph']} tanesi ön elemede ya da ebeveyn analizinde düştü"
           if stats["no_graph"] else "")
        + f"); {result['queries']} sorgu.",
        "",
        "| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for method in METHODS:
        m = result["methods"].get(method)
        if not m:
            continue
        lines.append(
            f"| {m['label']} | {_pct(m['p@1'])} | {_pct(m['p@5'])} | {_pct(m['p@10'])} | "
            f"{_pct(m['r@5'])} | {_pct(m['r@10'])} | {_pct(m['map'])} | {_pct(m['mrr'])} | "
            f"{_pct(m['recall'])} | {_pct(m['precision'])} | {m['predicted']:.1f} |")
    lines += ["", "Değerler yüzde. Kapsama: tahmin kümesinin tamamının duyarlılığı.", ""]
    if result.get("calibration"):
        lines += ["**Risk sınıfına göre isabet (CIG):**", "",
                  "| Risk | Tahmin | Birlikte değişen | Oran |", "|---|---|---|---|"]
        for level, label in (("high", "Yüksek"), ("medium", "Orta"), ("low", "Düşük")):
            b = result["calibration"][level]
            lines.append(f"| {label} | {b['predicted']} | {b['correct']} | {_pct(b['precision'])} |")
        lines.append("")
    relations = result.get("relations") or {}
    total = sum(relations.values())
    if total:
        lines += ["**Birlikte değişen çiftlerin grafla ilişkisi:**", "",
                  "| İlişki | Çift | Oran |", "|---|---|---|"]
        for key, label in RELATION_LABELS.items():
            lines.append(f"| {label} | {relations[key]} | {_pct(relations[key] / total)} |")
        lines.append("")
    return "\n".join(lines)


def learned_markdown(result: dict) -> str:
    train, test = result["train"], result["test"]
    lines = [
        f"## {result['repo']} ({result['mode']})",
        "",
        f"Baş commit `{result['head'][:8]}`, {result['date']}. Zamansal bölme: eğitim "
        f"{train['commits']} commit / {train['queries']} sorgu ({train.get('samples', 0)} örnek), "
        f"sınama {test['commits']} commit / {test['queries']} sorgu. Tüm yöntemler sınama sorgularında.",
        "",
        "| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for method in (*METHODS, *LEARNED_METHODS):
        m = result["methods"].get(method)
        if not m:
            continue
        lines.append(
            f"| {m['label']} | {_pct(m['p@1'])} | {_pct(m['p@5'])} | {_pct(m['p@10'])} | "
            f"{_pct(m['r@5'])} | {_pct(m['r@10'])} | {_pct(m['map'])} | {_pct(m['mrr'])} | "
            f"{_pct(m['recall'])} | {_pct(m['precision'])} | {m['predicted']:.1f} |")
    lines += ["", "Değerler yüzde.", ""]
    if result.get("coefficients"):
        static = result.get("static_coefficients") or {}
        lines += ["**Model katsayıları** (standart sapma başına; pozitif: birlikte değişmeyi artırır):", "",
                  "| Özellik | Statik + geçmiş | Yalnızca statik |", "|---|---|---|"]
        for name, value in result["coefficients"].items():
            other = static.get(name)
            lines.append(f"| {FEATURE_LABELS[name]} | {value:+.2f} | "
                         f"{'—' if other is None else f'{other:+.2f}'} |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("repos", nargs="+", help="GitHub repo adresleri")
    parser.add_argument("--commits", type=int, default=1000, help="geriye en fazla bu kadar commit")
    parser.add_argument("--exact", action="store_true", help="her commit'i ebeveyninin grafıyla sına")
    parser.add_argument("--learned", action="store_true",
                        help="zamansal bölmeyle öğrenen sıralamayı da ölç (Faz 9)")
    parser.add_argument("--persist", action="store_true",
                        help="--exact ile analiz edilen ebeveynleri kalıcı depoya da yaz")
    args = parser.parse_args(argv)

    RESULTS.mkdir(exist_ok=True)
    sections = []
    for url in args.repos:
        print(f"[*] {url}", file=sys.stderr)
        result = run(url, args.commits, args.exact, args.persist, args.learned)
        name = (result["repo"].split("/", 1)[-1].replace("/", "_") + ("_exact" if args.exact else "")
                + ("_learned" if args.learned else ""))
        (RESULTS / f"impact_{name}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        section = learned_markdown(result) if args.learned else to_markdown(result)
        (RESULTS / f"impact_{name}.md").write_text(section + "\n", encoding="utf-8")
        sections.append(section)
    print("\n\n".join(sections))


if __name__ == "__main__":
    main()
