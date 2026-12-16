"""Komut satırından LAAST üretme.

    python -m backend.app.laast <klasör>                 # özet istatistik
    python -m backend.app.laast <klasör> -o laast.json   # tam LAAST'ı dosyaya yaz
    python -m backend.app.laast <klasör> --json          # tam LAAST'ı ekrana yaz
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from backend.app.laast.builder import ProjectBuilder
from backend.app.laast.serialize import project_stats, to_json


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.app.laast",
                                     description="Bir klasörün LAAST temsilini üretir.")
    parser.add_argument("path", help="taranacak klasör")
    parser.add_argument("-o", "--output", help="LAAST JSON çıktısının yazılacağı dosya")
    parser.add_argument("--json", action="store_true", help="LAAST JSON'unu ekrana yaz")
    args = parser.parse_args(argv)

    started = time.perf_counter()
    project = ProjectBuilder().build(args.path)
    elapsed = time.perf_counter() - started

    if args.json:
        sys.stdout.write(to_json(project) + "\n")
        return 0
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(to_json(project))

    stats = project_stats(project)
    stats["seconds"] = round(elapsed, 2)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
