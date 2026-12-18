"""Kod ayrıştırıcının dış arayüzü.

Akış:  kaynak dosyalar --(dil adaptörleri)--> LAAST --(bağlayıcı)--> düğümler + ilişkiler
                                               +--(bileşen kuralları)--> uç noktalar, API bağları
                                               +--(ORM + SQL)----------> tablolar, kolonlar, erişimler

Ayrıntılar ``backend/app/laast`` paketindedir. Bu modül, API'nin ve testlerin
kullandığı ``CodeParser.parse_directory`` imzasını korur.

Düğüm kimlikleri benzersizdir:
    dosya     -> "src/App.jsx"
    sınıf     -> "pkg/mod.py::Service"
    fonksiyon -> "pkg/mod.py::Service.run"
    uç nokta  -> "pkg/api.py::GET /users/{id}"
    tablo     -> "db:orders"  (birden çok servis varsa "db:order-service/orders")
    kolon     -> "db:orders::user_id"

Kullanım:
    parsed_data, relationships = CodeParser().parse_directory("/yol/repo")
    project = CodeParser().parse_laast("/yol/repo")   # ham LAAST
"""

from __future__ import annotations

from pathlib import Path

from backend.app.components import detect_components, graph_parts
from backend.app.database import detect_schema
from backend.app.database import graph_parts as schema_graph_parts
from backend.app.laast.builder import ProjectBuilder
from backend.app.laast.linker import link, short_name
from backend.app.laast.model import SYMBOL_SEP, LProject, iter_symbols
from backend.app.metrics.architecture import ARCHITECTURE_FILES
from backend.app.metrics.symbols import symbol_attributes
from backend.app.progress import report

__all__ = ["SYMBOL_SEP", "CodeParser", "short_name"]


MAX_ARCHITECTURE_SIZE = 100_000


def read_architecture(dir_path: str) -> str | None:
    """Reponun kökündeki hedef mimari tanımı (architecture.yml)."""
    for name in ARCHITECTURE_FILES:
        path = Path(dir_path, name)
        if path.is_file() and path.stat().st_size <= MAX_ARCHITECTURE_SIZE:
            return path.read_text(encoding="utf-8", errors="replace")
    return None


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
                    "annotations": {kimlik: ["PreAuthorize", "GetMapping", ...]},
                    "attributes": {kimlik: {"line", "end_line", "complexity", ...}},
                    "architecture": reponun architecture.yml metni (yoksa yok),
                    "tables": [...], "columns": [...],
                    "api": uç nokta / istemci çağrısı özeti,
                    "database": tablo / kolon / erişim özeti}
        """
        project = self.parse_laast(dir_path)
        report("link")
        parsed_data, relationships = link(project)

        report("components")
        components = detect_components(project)
        endpoint_nodes, api_edges = graph_parts(components)
        parsed_data["endpoints"] = endpoint_nodes
        parsed_data["roles"] = dict.fromkeys(components.entities, "entity")
        # Sorgular için anotasyon adları (son parça): @PreAuthorize, [Authorize], @login_required
        parsed_data["annotations"] = {
            symbol.id: sorted({a.name.rsplit(".", 1)[-1] for a in symbol.annotations})
            for module in project.modules
            for _, symbol in iter_symbols(module)
            if symbol.annotations
        }
        parsed_data["api"] = components.summary()
        parsed_data["attributes"] = symbol_attributes(project)
        architecture = read_architecture(dir_path)
        if architecture is not None:
            parsed_data["architecture"] = architecture

        schema = detect_schema(project)
        table_nodes, column_nodes, db_edges = schema_graph_parts(schema)
        parsed_data["tables"] = table_nodes
        parsed_data["columns"] = column_nodes
        parsed_data["database"] = schema.summary()
        return parsed_data, relationships + api_edges + db_edges
