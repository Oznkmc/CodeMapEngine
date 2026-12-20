"""Bir klasörü tarar ve her desteklenen dosyayı ilgili adaptörle LAAST'a çevirir."""

from __future__ import annotations

import os
from collections.abc import Iterator

from backend.app.laast.adapters import ADAPTER_FACTORIES, LANGUAGES, LanguageAdapter
from backend.app.laast.model import LProject
from backend.app.progress import AnalysisLimitError, report

# Taranmaması gereken klasörler
SKIP_DIRS = {
    "node_modules", ".git", "dist", "build", "coverage",
    "__pycache__", ".venv", "venv", ".next",
    "target", ".gradle",    # Maven / Gradle derleme çıktıları
}
# .NET derleme çıktıları; Node projelerinde bin/ kaynak kod da olabilir
# (Express: bin/www, bin/router.js), bu yüzden yalnızca derleme izi varsa atlanır
BUILD_OUTPUT_DIRS = {"bin", "obj"}
BUILD_OUTPUT_MARKERS = (".dll", ".pdb", ".exe", ".cache", ".assets.json")

# Bundle/minify dosyalarını elemek için üst boyut sınırı (bayt)
MAX_FILE_SIZE = 500_000

# Bir repoda en fazla bu kadar kaynak dosya analiz edilir (Train Ticket: 703).
# Üstü bellek ve süre açısından sunucuyu kilitler; ortam değişkeniyle değiştirilebilir.
MAX_SOURCE_FILES = int(os.environ.get("CODEMAP_MAX_FILES", "10000"))

SQL_LANGUAGE = "sql"

# Otomatik üretilen ya da yalnızca tür bildirimi içeren dosyalar
SKIP_SUFFIXES = (".min.js", ".d.ts", ".designer.cs", ".g.cs", ".g.i.cs")


def language_for(file_name: str) -> str | None:
    lower = file_name.lower()
    if lower.endswith(SKIP_SUFFIXES):
        return None
    if lower.endswith(".sql"):
        return SQL_LANGUAGE
    return LANGUAGES.get(os.path.splitext(lower)[1])


def _is_build_output(path: str) -> bool:
    """bin/, obj/: .NET çıktısı mı (Debug/Release klasörü ya da .dll / .pdb)?"""
    if os.path.basename(path) not in BUILD_OUTPUT_DIRS:
        return False
    try:
        entries = os.listdir(path)
    except OSError:
        return True
    return any(e in {"Debug", "Release"} or e.lower().endswith(BUILD_OUTPUT_MARKERS) for e in entries)


def iter_source_files(dir_path: str) -> Iterator[tuple[str, str]]:
    for root, dirs, files in os.walk(dir_path):
        dirs[:] = sorted(d for d in dirs  # bu klasörlere hiç girme
                         if d not in SKIP_DIRS and not _is_build_output(os.path.join(root, d)))
        for name in sorted(files):
            lang = language_for(name)
            if lang is None:
                continue
            path = os.path.join(root, name)
            try:
                if os.path.getsize(path) > MAX_FILE_SIZE:
                    continue
            except OSError:
                continue
            yield path, lang


class ProjectBuilder:
    def __init__(self) -> None:
        self._adapters: dict[str, LanguageAdapter] = {}

    def adapter(self, language: str) -> LanguageAdapter:
        if language not in self._adapters:
            self._adapters[language] = ADAPTER_FACTORIES[language]()
        return self._adapters[language]

    def build(self, dir_path: str) -> LProject:
        dir_path = os.path.abspath(dir_path)
        project = LProject()
        report("scan")
        files = list(iter_source_files(dir_path))
        if len(files) > MAX_SOURCE_FILES:
            raise AnalysisLimitError(
                f"Repoda {len(files)} kaynak dosya var; en fazla {MAX_SOURCE_FILES} dosya analiz edilebilir.")
        for index, (file_path, lang) in enumerate(files):
            report("parse", index, len(files))
            try:
                with open(file_path, "rb") as f:
                    source = f.read()
            except OSError:
                continue
            if lang == SQL_LANGUAGE:
                rel = os.path.relpath(file_path, dir_path).replace(os.sep, "/")
                project.sql_scripts[rel] = source.decode("utf-8", errors="ignore")
                continue
            try:
                project.modules.append(self.adapter(lang).parse(file_path, dir_path, source))
            except Exception as e:  # tek bir bozuk dosya tüm analizi durdurmasın
                print(f"[LAAST] {os.path.relpath(file_path, dir_path)} atlandı: {e}")
        return project
