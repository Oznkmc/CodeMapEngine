"""ORM modellerinden tablo ve kolon tanımları.

Her çerçeve, açıkça ad verilmediğinde kendi varsayılan adlandırmasını kullanır;
burada da aynısı uygulanır:

    JPA / Spring Boot   @Entity class OrderItem     -> order_item  (alanlar snake_case)
    Spring Data Mongo   @Document class OrderItem   -> orderItem
    SQLAlchemy          __tablename__ = "users"      (yoksa snake_case)
    Django              shop/models.py: class Order -> shop_order   (Meta.db_table önce)
    EF Core             DbSet<Order> Orders         -> Orders      ([Table], ToTable önce)
    TypeORM             @Entity() class OrderItem   -> order_item
"""

from __future__ import annotations

import re
from collections.abc import Callable

from backend.app.database.model import Column, TableDef
from backend.app.database.naming import lower_camel, snake_case
from backend.app.laast.model import LAnnotation, LArgument, LField, LModule, LType, RefKind, iter_containers

# (modül kimliği, kısa ad) -> sınıf kimlikleri (bağlayıcının görünürlük kurallarıyla)
Resolve = Callable[[str, str], list[str]]

COLLECTION_TYPES = {
    "List", "Set", "Collection", "Map", "Iterable", "ArrayList", "HashSet", "HashMap",
    "ICollection", "IList", "IEnumerable", "IReadOnlyCollection", "Array",
}
_FK_RE = re.compile(r"ForeignKey\(\s*(?:[\"']([\w.]+)[\"']|(\w+)\.(\w+))")
_TS_NAME_RE = re.compile(r"name\s*:\s*[\"'`]([\w.]+)[\"'`]")


def last(name: str) -> str:
    return name.rsplit(".", 1)[-1]


def annotation_map(annotations: list[LAnnotation]) -> dict[str, LAnnotation]:
    return {last(a.name): a for a in annotations}


def arg(annotation: LAnnotation | None, *names: str, positional: bool = True) -> str | None:
    """Anotasyonun string argümanı: önce adlılar (name = "x"), sonra ilk konumsal."""
    if annotation is None:
        return None
    for a in annotation.arguments:
        if a.name in names and a.is_string:
            return a.value
    if positional:
        first = next((a for a in annotation.arguments if a.name is None), None)
        if first is not None and first.is_string:
            return first.value
    return None


def _positional(args: list[LArgument]) -> list[LArgument]:
    return [a for a in args if a.name is None]


def _keyword(args: list[LArgument], name: str) -> LArgument | None:
    return next((a for a in args if a.name == name), None)


def _source(module: LModule, line: int) -> str:
    return f"{module.id}:{line}"


def inherit_names(ltype: LType) -> list[str]:
    return [r.name for r in ltype.references if r.kind == RefKind.INHERIT]


# --- Java: JPA ve Spring Data MongoDB --------------------------------------


def java_table(module: LModule, ltype: LType) -> TableDef | None:
    anns = annotation_map(ltype.annotations)
    if "Entity" in anns or ("Table" in anns and "Embeddable" not in anns):
        store, framework = "sql", "jpa"
        name = arg(anns.get("Table"), "name", positional=False) \
            or arg(anns.get("Entity"), "name", positional=False) or snake_case(ltype.name)
    elif "Document" in anns:
        store, framework = "mongodb", "spring-data-mongodb"
        name = arg(anns.get("Document"), "collection", "value") or lower_camel(ltype.name)
    else:
        return None

    tdef = TableDef(name=name, file=module.id, line=ltype.location.start_line,
                    store=store, framework=framework, entity=ltype.id)
    for f in ltype.fields:
        if f.static or f.name == "serialVersionUID":
            continue
        fa = annotation_map(f.annotations)
        if {"Transient", "OneToMany", "ManyToMany", "ElementCollection"} & fa.keys():
            continue
        source = _source(module, f.line)
        relation = fa.get("ManyToOne") or fa.get("OneToOne")
        if relation is not None:
            if arg(relation, "mappedBy", positional=False):
                continue  # ilişkinin sahibi diğer taraf; bu tabloda kolon yok
            join = fa.get("JoinColumn")
            tdef.columns.append(Column(
                name=arg(join, "name", positional=False) or f"{snake_case(f.name)}_id",
                ref_entity=f.type_names[0] if f.type_names else None,
                ref_column=arg(join, "referencedColumnName", positional=False),
                source=source,
            ))
            continue
        if COLLECTION_TYPES & set(f.type_names) and "Column" not in fa:
            continue
        default = snake_case(f.name) if store == "sql" else f.name
        tdef.columns.append(Column(
            name=arg(fa.get("Column"), "name", positional=False) or arg(fa.get("Field"), "value", "name")
            or default,
            type=f.type_text or (f.type_names[0] if f.type_names else ""),
            primary_key=bool({"Id", "EmbeddedId"} & fa.keys()),
            source=source,
        ))
    return tdef


# --- Python: SQLAlchemy ve Django -------------------------------------------


def _field_value(ltype: LType, name: str) -> str | None:
    f = next((f for f in ltype.fields if f.name == name), None)
    return f.value.value if f is not None and f.value is not None else None


def _django_app(module: LModule) -> str:
    parts = module.path.split("/")[:-1]
    if parts and parts[-1] == "models":  # shop/models/order.py
        parts = parts[:-1]
    return parts[-1] if parts else "app"


def python_table(module: LModule, ltype: LType) -> TableDef | None:
    initializers = {last(f.initializer.name) for f in ltype.fields if f.initializer}
    tablename = _field_value(ltype, "__tablename__")
    if tablename or initializers & {"Column", "mapped_column"}:
        return _sqlalchemy_table(module, ltype, tablename)
    if "Model" in inherit_names(ltype) and any(
        i.endswith("Field") or i == "ForeignKey" for i in initializers
    ):
        return _django_table(module, ltype)
    return None


def _sqlalchemy_table(module: LModule, ltype: LType, tablename: str | None) -> TableDef:
    tdef = TableDef(name=tablename or snake_case(ltype.name), file=module.id,
                    line=ltype.location.start_line, framework="sqlalchemy", entity=ltype.id)
    for f in ltype.fields:
        if f.name.startswith("__"):
            continue
        init = f.initializer
        if init is None:
            # SQLAlchemy 2.0: name: Mapped[str]
            if f.type_names[:1] == ["Mapped"]:
                tdef.columns.append(Column(name=f.name, type=" ".join(f.type_names[1:]),
                                           source=_source(module, f.line)))
            continue
        if last(init.name) not in {"Column", "mapped_column"}:
            continue
        positional = _positional(init.arguments)
        name = positional[0].value if positional and positional[0].is_string else f.name
        column = Column(name=name, source=_source(module, f.line))
        for a in positional:
            fk = _FK_RE.search(a.value)
            if fk:
                if fk.group(1):  # ForeignKey("users.id")
                    table, _, col = fk.group(1).rpartition(".")
                    column.ref_table, column.ref_column = table or fk.group(1), col or None
                else:            # ForeignKey(User.id)
                    column.ref_entity, column.ref_column = fk.group(2), fk.group(3)
            elif not a.is_string and not column.type:
                column.type = a.value
        if not column.type and f.type_names[:1] == ["Mapped"]:
            column.type = " ".join(f.type_names[1:])
        pk = _keyword(init.arguments, "primary_key")
        column.primary_key = pk is not None and pk.value == "True"
        tdef.columns.append(column)
    return tdef


def _django_table(module: LModule, ltype: LType) -> TableDef:
    meta = next((t for t in ltype.types if t.name == "Meta"), None)
    name = (_field_value(meta, "db_table") if meta else None) \
        or f"{_django_app(module)}_{ltype.name.lower()}"
    tdef = TableDef(name=name, file=module.id, line=ltype.location.start_line,
                    framework="django", entity=ltype.id)
    for f in ltype.fields:
        init = f.initializer
        if init is None:
            continue
        kind = last(init.name)
        db_column = _keyword(init.arguments, "db_column")
        explicit = db_column.value if db_column is not None and db_column.is_string else None
        if kind in {"ForeignKey", "OneToOneField"}:
            positional = _positional(init.arguments)
            target = positional[0] if positional else _keyword(init.arguments, "to")
            ref = None
            if target is not None:
                ref = ltype.name if target.value == "self" else last(target.value)
            tdef.columns.append(Column(name=explicit or f"{f.name}_id", type=kind, ref_entity=ref,
                                       source=_source(module, f.line)))
        elif kind.endswith("Field") and kind != "ManyToManyField":
            pk = _keyword(init.arguments, "primary_key")
            tdef.columns.append(Column(name=explicit or f.name, type=kind,
                                       primary_key=pk is not None and pk.value == "True",
                                       source=_source(module, f.line)))
    if not any(c.primary_key for c in tdef.columns):
        tdef.columns.insert(0, Column(name="id", type="AutoField", primary_key=True,
                                      source=_source(module, ltype.location.start_line)))
    return tdef


# --- C#: Entity Framework Core ---------------------------------------------


def is_db_context(ltype: LType) -> bool:
    return any(n.endswith("DbContext") for n in inherit_names(ltype))


def db_sets(ltype: LType) -> dict[str, str]:
    """DbContext'teki DbSet<Order> Orders özellikleri: özellik adı -> varlık adı."""
    return {f.name: f.type_names[1] for f in ltype.fields
            if len(f.type_names) > 1 and f.type_names[0] in {"DbSet", "IDbSet"}}


def ef_table_overrides(module: LModule) -> dict[str, tuple[str, int]]:
    """modelBuilder.Entity<Order>().ToTable("orders") ve IEntityTypeConfiguration<Order>
    içindeki builder.ToTable("orders"): varlık adı -> (tablo adı, satır)."""
    result: dict[str, tuple[str, int]] = {}
    configured: dict[str, str] = {}  # yapılandırma sınıfı kimliği -> varlık adı
    for container in iter_containers(module):
        if isinstance(container, LType):
            names = inherit_names(container)
            if "IEntityTypeConfiguration" in names and len(names) > 1:
                configured[container.id] = names[names.index("IEntityTypeConfiguration") + 1]
    for container in iter_containers(module):
        entity_of_scope = next((e for cid, e in configured.items()
                                if container.id == cid or container.id.startswith(cid + ".")), None)
        for ref in container.references:
            if ref.name != "ToTable" or not ref.arguments or not ref.arguments[0].is_string:
                continue
            m = re.search(r"\bEntity<(\w+)>\(\)", ref.qualifier)
            entity = m.group(1) if m else entity_of_scope
            if entity:
                result[entity] = (ref.arguments[0].value, ref.line)
    return result


def csharp_table(module: LModule, ltype: LType, default_name: str | None,
                 override: tuple[str, int] | None, entity_names: set[str]) -> TableDef:
    anns = annotation_map(ltype.annotations)
    name = arg(anns.get("Table"), "Name") or (override[0] if override else None) \
        or default_name or ltype.name
    tdef = TableDef(name=name, file=module.id, line=ltype.location.start_line,
                    framework="ef-core", entity=ltype.id)
    fields = [f for f in ltype.fields if not f.static]
    navigations = {f.name: f.type_names[0] for f in fields
                   if f.type_names and f.type_names[0] in entity_names}
    for f in fields:
        if f.name in navigations or (COLLECTION_TYPES & set(f.type_names)):
            continue  # gezinme özelliği: tabloda kolon değil
        fa = annotation_map(f.annotations)
        if "NotMapped" in fa:
            continue
        column = Column(
            name=arg(fa.get("Column"), "Name") or f.name,
            type=f.type_text or (f.type_names[0] if f.type_names else ""),
            primary_key="Key" in fa or f.name in {"Id", f"{ltype.name}Id"},
            source=_source(module, f.line),
        )
        nav = arg(fa.get("ForeignKey"), "Name")
        if nav is None and f.name.endswith("Id") and not column.primary_key:
            nav = f.name[:-2]
        if nav in navigations:
            column.ref_entity = navigations[nav]
        elif nav in entity_names:
            column.ref_entity = nav
        tdef.columns.append(column)
    return tdef


# --- TypeScript: TypeORM ----------------------------------------------------


def typescript_table(module: LModule, ltype: LType) -> TableDef | None:
    anns = annotation_map(ltype.annotations)
    entity = anns.get("Entity")
    if entity is None:
        return None
    name = arg(entity, "name")
    if name is None and entity.arguments:
        m = _TS_NAME_RE.search(entity.arguments[0].value)
        name = m.group(1) if m else None
    tdef = TableDef(name=name or snake_case(ltype.name), file=module.id,
                    line=ltype.location.start_line, framework="typeorm", entity=ltype.id)
    for f in ltype.fields:
        fa = annotation_map(f.annotations)
        column_ann = next((a for n, a in fa.items() if n.endswith("Column") and n != "JoinColumn"),
                          None)
        relation = fa.get("ManyToOne") or fa.get("OneToOne")
        if column_ann is not None:
            explicit = arg(column_ann, "name")
            if explicit is None and column_ann.arguments:
                m = _TS_NAME_RE.search(column_ann.arguments[-1].value)
                explicit = m.group(1) if m else None
            tdef.columns.append(Column(
                name=explicit or f.name, type=f.type_text or (f.type_names[0] if f.type_names else ""),
                primary_key=last(column_ann.name).startswith("Primary"),
                source=_source(module, f.line)))
        elif relation is not None and ("JoinColumn" in fa or "ManyToOne" in fa):
            tdef.columns.append(Column(
                name=f"{f.name}Id", ref_entity=f.type_names[0] if f.type_names else None,
                source=_source(module, f.line)))
    return tdef


def field_by_name(ltype: LType, name: str) -> LField | None:
    return next((f for f in ltype.fields if f.name == name), None)
