"""Veritabanı şemasının dilden bağımsız modeli ve grafa çevrilmesi.

    tablo     "db:orders"              (birden çok servis varsa "db:order-service/orders")
    kolon     "db:orders::user_id"

Grafa katkısı (kenarlar "bağımlı olan -> bağımlı olunan" yönündedir):
    tablo     --contains-->     kolon
    kolon     --foreign_key-->  başka tablonun kolonu
    varlık    --maps_to-->      tablo         (@Entity Order -> orders)
    fonksiyon --reads_table-->  tablo         (SELECT, findById, objects.filter ...)
    fonksiyon --writes_table--> tablo         (INSERT, save, Add, objects.create ...)
Böylece bir kolon değişikliğinin etkisi tabloya, varlık sınıfına, tabloyu
kullanan servis koduna, oradan uç noktaya ve onu çağıran ön yüze yayılır.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from backend.app.database.naming import column_key
from backend.app.laast.model import SYMBOL_SEP

READ = "read"
WRITE = "write"


@dataclass(kw_only=True)
class Column:
    name: str
    type: str = ""
    primary_key: bool = False
    # Yabancı anahtar hedefi: tablo adı ya da varlık kimliği (ikisinden biri) + kolon
    ref_table: str | None = None
    ref_entity: str | None = None
    ref_column: str | None = None
    source: str = ""  # "dosya:satır"


@dataclass(kw_only=True)
class TableDef:
    """Tek bir kaynaktan gelen tablo tanımı (ORM varlığı ya da CREATE TABLE)."""

    name: str
    file: str
    line: int = 0
    store: str = "sql"            # "sql" | "mongodb"
    framework: str = ""           # "jpa", "sqlalchemy", "django", "ef-core", "typeorm", "sql"
    entity: str | None = None     # eşlendiği sınıfın kimliği
    columns: list[Column] = field(default_factory=list)


@dataclass(kw_only=True)
class Table:
    id: str
    name: str
    scope: str = ""
    store: str = "sql"
    frameworks: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    columns: dict[str, Column] = field(default_factory=dict)  # kolon anahtarı -> kolon
    inferred: bool = False  # yalnızca koddaki SQL'den biliniyor (tanımı bulunamadı)

    def column(self, name: str) -> Column | None:
        return self.columns.get(column_key(name))

    def add_column(self, column: Column) -> Column:
        key = column_key(column.name)
        existing = self.columns.get(key)
        if existing is None:
            self.columns[key] = column
            return column
        # Aynı kolon birden çok kaynakta: eksik bilgileri tamamla
        existing.type = existing.type or column.type
        existing.primary_key = existing.primary_key or column.primary_key
        if existing.ref_table is None and existing.ref_entity is None:
            existing.ref_table, existing.ref_entity = column.ref_table, column.ref_entity
            existing.ref_column = column.ref_column
        return existing

    def primary_key(self) -> Column | None:
        return next((c for c in self.columns.values() if c.primary_key), None)

    def column_id(self, column: Column) -> str:
        return f"{self.id}{SYMBOL_SEP}{column.name}"


@dataclass(kw_only=True)
class ForeignKey:
    source: str  # kolon kimliği
    target: str  # kolon kimliği


@dataclass(kw_only=True)
class Access:
    source: str   # tabloyu kullanan fonksiyon / sınıf / dosya
    table: str    # tablo kimliği
    mode: str     # READ | WRITE
    via: str      # "repository", "dbset", "django", "sql"
    file: str
    line: int = 0
    detail: str = ""  # "orderRepository.save", SQL'in başı ...


@dataclass(kw_only=True)
class Schema:
    tables: dict[str, Table] = field(default_factory=dict)  # kimlik -> tablo
    foreign_keys: list[ForeignKey] = field(default_factory=list)
    accesses: list[Access] = field(default_factory=list)

    def summary(self) -> dict:
        tables = []
        for t in self.tables.values():
            tables.append({
                "id": t.id, "name": t.name, "scope": t.scope, "store": t.store,
                "frameworks": t.frameworks, "entities": t.entities, "sources": t.sources,
                "inferred": t.inferred,
                "columns": [
                    {"id": t.column_id(c), "name": c.name, "type": c.type,
                     "primary_key": c.primary_key}
                    for c in t.columns.values()
                ],
            })
        return {
            "tables": tables,
            "foreign_keys": [asdict(fk) for fk in self.foreign_keys],
            "accesses": [asdict(a) for a in self.accesses],
            "stats": {
                "tables": len(self.tables),
                "columns": sum(len(t.columns) for t in self.tables.values()),
                "foreign_keys": len(self.foreign_keys),
                "mapped_entities": len({e for t in self.tables.values() for e in t.entities}),
                "reads": sum(a.mode == READ for a in self.accesses),
                "writes": sum(a.mode == WRITE for a in self.accesses),
            },
        }


def graph_parts(schema: Schema) -> tuple[list[dict], list[dict], list[dict]]:
    """Dönüş: (tablo düğümleri, kolon düğümleri, kenarlar)."""
    table_nodes, column_nodes, edges = [], [], []
    seen: set[tuple[str, str, str]] = set()

    def add(source: str, target: str, relation: str) -> None:
        key = (source, target, relation)
        if source != target and key not in seen:
            seen.add(key)
            edges.append({"source": source, "target": target, "relation_type": relation})

    for table in schema.tables.values():
        table_nodes.append({
            "id": table.id, "name": table.name, "scope": table.scope, "store": table.store,
            "framework": ", ".join(table.frameworks), "inferred": table.inferred,
        })
        for column in table.columns.values():
            column_id = table.column_id(column)
            column_nodes.append({
                "id": column_id, "name": column.name, "type": column.type,
                "primary_key": column.primary_key,
            })
            add(table.id, column_id, "contains")
        for entity in table.entities:
            add(entity, table.id, "maps_to")
    for fk in schema.foreign_keys:
        add(fk.source, fk.target, "foreign_key")
    for access in schema.accesses:
        add(access.source, access.table, "writes_table" if access.mode == WRITE else "reads_table")
    return table_nodes, column_nodes, edges
