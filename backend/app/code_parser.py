"""Kod ayrıştırıcının dış arayüzü.

Akış:  kaynak dosyalar --(dil adaptörleri)--> LAAST --(bağlayıcı)--> düğümler + ilişkiler
                                               +--(bileşen kuralları)--> uç noktalar, API bağları

Ayrıntılar ``backend/app/laast`` paketindedir. Bu modül, API'nin ve testlerin
kullandığı ``CodeParser.parse_directory`` imzasını korur.

Düğüm kimlikleri benzersizdir:
    dosya     -> "src/App.jsx"
    sınıf     -> "pkg/mod.py::Service"
    fonksiyon -> "pkg/mod.py::Service.run"
    uç nokta  -> "pkg/api.py::GET /users/{id}"

Kullanım:
    parsed_data, relationships = CodeParser().parse_directory("/yol/repo")
    project = CodeParser().parse_laast("/yol/repo")   # ham LAAST
"""

from __future__ import annotations

from backend.app.components import detect_components, graph_parts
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
        """Dönüş: (düğümler, ilişkiler)

        düğümler = {"files", "classes", "functions": [kimlik, ...],
                    "endpoints": [{"id", "method", "path", "framework"}, ...],
                    "roles": {kimlik: "entity"},
                    "api": uç nokta / istemci çağrısı özeti}
        """
        project = self.parse_laast(dir_path)
        parsed_data, relationships = link(project)

        components = detect_components(project)
        endpoint_nodes, api_edges = graph_parts(components)
        parsed_data["endpoints"] = endpoint_nodes
        parsed_data["roles"] = dict.fromkeys(components.entities, "entity")
        parsed_data["api"] = components.summary()
        return parsed_data, relationships + api_edges
