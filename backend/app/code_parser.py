"""Kod ayrıştırıcının dış arayüzü.

Akış:  kaynak dosyalar --(dil adaptörleri)--> LAAST --(bağlayıcı)--> düğümler + ilişkiler

Ayrıntılar ``backend/app/laast`` paketindedir. Bu modül, API'nin ve testlerin
kullandığı ``CodeParser.parse_directory`` imzasını korur.

Düğüm kimlikleri benzersizdir:
    dosya     -> "src/App.jsx"
    sınıf     -> "pkg/mod.py::Service"
    fonksiyon -> "pkg/mod.py::Service.run"

Kullanım:
    parsed_data, relationships = CodeParser().parse_directory("/yol/repo")
    project = CodeParser().parse_laast("/yol/repo")   # ham LAAST
"""

from __future__ import annotations

from backend.app.laast.builder import ProjectBuilder
from backend.app.laast.linker import link, short_name
from backend.app.laast.model import SYMBOL_SEP, LProject

__all__ = ["SYMBOL_SEP", "CodeParser", "short_name"]


class CodeParser:
    def __init__(self) -> None:
        self._builder = ProjectBuilder()

    def parse_laast(self, dir_path: str) -> LProject:
        """Klasördeki desteklenen tüm dosyaları LAAST'a çevirir."""
        return self._builder.build(dir_path)

    def parse_directory(self, dir_path: str) -> tuple[dict, list]:
        """Dönüş: ({"files": [...], "classes": [...], "functions": [...]}, ilişkiler)"""
        return link(self.parse_laast(dir_path))
