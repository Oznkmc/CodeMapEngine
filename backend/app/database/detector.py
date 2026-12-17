"""LAAST + .sql dosyaları -> veritabanı şeması ve kodun tablolara erişimi.

Adımlar:
    1. Tablo tanımları: ORM varlıkları (orm.py) ve CREATE/ALTER TABLE (sql.py)
    2. Aynı tabloyu tanımlayan kaynakları birleştir (ad anahtarı + kapsam)
    3. Yabancı anahtarları kolon -> kolon olarak çöz
    4. Erişimler:
         depo       orderRepository.save(o)          Spring Data, TypeORM Repository<T>
         DbSet      _context.Orders.Add(o)           EF Core
         Django     Order.objects.filter(...)
         SQL        jdbc.query("SELECT ... FROM orders"), @Query("..."), cursor.execute(...)

Kapsam: Varlıklar birden çok üst klasöre (mikroservislere) dağılmışsa her
servisin tabloları ayrı tutulur. İki servisteki "users" tablosu aynı tablo
sayılmaz; bir erişim önce kendi servisindeki tabloya bağlanır.
"""

from __future__ import annotations

import re

from backend.app.database import orm, sql
from backend.app.database.model import READ, WRITE, Access, Column, ForeignKey, Schema, Table, TableDef
from backend.app.database.naming import table_key
from backend.app.laast.linker import NameResolver, short_name
from backend.app.laast.model import (
    LFunction,
    LModule,
    LProject,
    LType,
    RefKind,
    iter_symbols,
)

# Spring Data depo arayüzleri: interface OrderRepository extends JpaRepository<Order, Long>
REPOSITORY_BASES = {
    "Repository", "CrudRepository", "ListCrudRepository", "PagingAndSortingRepository",
    "ListPagingAndSortingRepository", "JpaRepository", "MongoRepository", "ReactiveCrudRepository",
    "ReactiveMongoRepository", "R2dbcRepository", "CoroutineCrudRepository",
    "ElasticsearchRepository", "JpaSpecificationExecutor", "QuerydslPredicateExecutor",
}
# Varlığı tür argümanı olarak taşıyan sarmalayıcılar: Repository<User>, DbSet<Order>
GENERIC_WRAPPERS = REPOSITORY_BASES | {
    "IRepository", "GenericRepository", "IGenericRepository", "EntityRepository",
    "DbSet", "IDbSet", "IMongoCollection", "MongoCollection", "Model",
}
_WRITE_PREFIXES = (
    "save", "insert", "update", "delete", "remove", "add", "attach", "persist", "merge",
    "create", "bulk", "upsert", "destroy", "truncate", "executeupdate", "execute_update",
    "get_or_create", "update_or_create", "replace", "increment", "decrement",
)
_QUALIFIER_PREFIX_RE = re.compile(r"^(?:this|self|base|super)\.")

# SQL'in veritabanına gittiği belli olan yerler. Bilinmeyen bir tablo adı yalnızca
# bunlardan geliyorsa "çıkarılmış tablo" olarak eklenir; başka string'lerde
# ("Select a file from the list") yalnızca zaten bilinen tablolar eşlenir.
_SQL_CALLS = {
    "query", "update", "batchupdate", "preparestatement", "preparecall", "prepare",
    "createquery", "createnativequery", "createsqlquery", "raw", "text", "sql",
    "fromsqlraw", "fromsqlinterpolated", "run", "all", "one", "many", "none", "exec",
}
_SQL_ANNOTATIONS = {"Query", "NativeQuery", "Select", "Insert", "Update", "Delete", "Sql",
                    "SqlQuery", "SqlUpdate", "Modifying"}
_SQL_CONSTANT_RE = re.compile(r"sql|query|statement", re.I)


def is_sql_call(name: str) -> bool:
    lower = name.lower()
    return lower.startswith(("execute", "query", "executesql")) or lower in _SQL_CALLS


def access_mode(method: str) -> str:
    return WRITE if method.lower().startswith(_WRITE_PREFIXES) else READ


def scope_root(file_id: str) -> str:
    return file_id.split("/", 1)[0] if "/" in file_id else ""


class SchemaDetector:
    def __init__(self, project: LProject) -> None:
        self.project = project
        self.resolver = NameResolver(project)
        self.schema = Schema()
        self.entity_table: dict[str, str] = {}             # varlık kimliği -> tablo kimliği
        self.by_key: dict[tuple[str, str], str] = {}        # (kapsam, ad anahtarı) -> tablo kimliği
        self.use_scopes = False
        self._seen_access: set[tuple[str, str, str]] = set()

    def resolve_types(self, module_id: str, name: str) -> list[str]:
        return self.resolver.resolve(module_id, name, types_only=True)

    # --- 1-3. Tablolar ---------------------------------------------------

    def collect_definitions(self) -> list[TableDef]:
        defs: list[TableDef] = []
        modules = self.project.modules

        # EF Core: önce tüm DbContext'lerdeki DbSet'ler ve ToTable ayarları
        ef_default: dict[str, str] = {}       # varlık kimliği -> DbSet özellik adı
        ef_override: dict[str, tuple[str, int]] = {}
        for module in modules:
            if module.language != "csharp":
                continue
            ef_override.update(orm.ef_table_overrides(module))
            for _, symbol in iter_symbols(module):
                if isinstance(symbol, LType) and orm.is_db_context(symbol):
                    for prop, entity in orm.db_sets(symbol).items():
                        for entity_id in self.resolve_types(module.id, entity):
                            ef_default.setdefault(entity_id, prop)
        ef_names = {short_name(eid) for eid in ef_default}

        for module in modules:
            for _, symbol in iter_symbols(module):
                if not isinstance(symbol, LType):
                    continue
                tdef = None
                if module.language == "java":
                    tdef = orm.java_table(module, symbol)
                elif module.language == "python":
                    tdef = orm.python_table(module, symbol)
                elif module.language in {"typescript", "tsx", "javascript"}:
                    tdef = orm.typescript_table(module, symbol)
                elif module.language == "csharp":
                    anns = orm.annotation_map(symbol.annotations)
                    if symbol.id in ef_default or "Table" in anns:
                        tdef = orm.csharp_table(module, symbol, ef_default.get(symbol.id),
                                                ef_override.get(symbol.name), ef_names)
                if tdef is not None:
                    defs.append(tdef)

        for file_id, text in self.project.sql_scripts.items():
            defs.extend(sql.parse_script(file_id, text))
        return defs

    def table_id(self, scope: str, name: str) -> str:
        return f"db:{scope}/{name}" if scope else f"db:{name}"

    def table_for(self, scope: str, name: str, create: bool = False, store: str = "sql") -> Table | None:
        key = (scope, table_key(name))
        table_id = self.by_key.get(key)
        if table_id is None:
            if not create:
                return None
            table_id = self.table_id(scope, name)
            self.schema.tables[table_id] = Table(id=table_id, name=name, scope=scope, store=store)
            self.by_key[key] = table_id
        return self.schema.tables[table_id]

    def scope_of(self, file_id: str) -> str:
        return scope_root(file_id) if self.use_scopes else ""

    def build_tables(self, defs: list[TableDef]) -> None:
        roots = {scope_root(d.file) for d in defs}
        self.use_scopes = len(roots) > 1
        # Önce ORM tanımları: tablonun görünen adı varlığın çözdüğü ad olsun
        for tdef in sorted(defs, key=lambda d: d.framework == "sql"):
            table = self.table_for(self.scope_of(tdef.file), tdef.name, create=True, store=tdef.store)
            if tdef.framework not in table.frameworks:
                table.frameworks.append(tdef.framework)
            source = f"{tdef.file}:{tdef.line}"
            if source not in table.sources:
                table.sources.append(source)
            if tdef.entity and tdef.entity not in table.entities:
                table.entities.append(tdef.entity)
                self.entity_table.setdefault(tdef.entity, table.id)
            for column in tdef.columns:
                merged = table.add_column(column)
                merged.source = merged.source or column.source

    def resolve_foreign_keys(self) -> None:
        for table in list(self.schema.tables.values()):
            module_id = table.sources[0].rsplit(":", 1)[0] if table.sources else ""
            for column in list(table.columns.values()):
                target: Table | None = None
                if column.ref_entity:
                    for entity_id in self.resolve_types(module_id, column.ref_entity):
                        if entity_id in self.entity_table:
                            target = self.schema.tables[self.entity_table[entity_id]]
                            break
                elif column.ref_table:
                    target = self.lookup(table.scope, column.ref_table, module_id)
                if target is None:
                    continue
                ref_column = target.column(column.ref_column) if column.ref_column else None
                if ref_column is None:
                    ref_column = target.primary_key()
                if ref_column is None:
                    ref_column = target.add_column(Column(name=column.ref_column or "id",
                                                          primary_key=not column.ref_column))
                self.schema.foreign_keys.append(ForeignKey(
                    source=table.column_id(column), target=target.column_id(ref_column)))

    def lookup(self, scope: str, name: str, module_id: str = "") -> Table | None:
        """SQL'deki ya da yabancı anahtardaki bir tablo adını tabloya çevirir.

        Sıra: aynı kapsamda aynı adlı tablo, projede o adda tek tablo, aynı
        adlı bir varlık sınıfının tablosu (JPQL: "select o from Order o").
        """
        table = self.table_for(scope, name)
        if table is not None:
            return table
        key = table_key(name)
        matches = [tid for (_, k), tid in self.by_key.items() if k == key]
        if len(matches) == 1:
            return self.schema.tables[matches[0]]
        if module_id:
            for entity_id in self.resolve_types(module_id, name.rsplit(".", 1)[-1]):
                if entity_id in self.entity_table:
                    return self.schema.tables[self.entity_table[entity_id]]
        return None

    # --- 4. Erişimler ----------------------------------------------------

    def add_access(self, source: str, table: Table, mode: str, via: str, module: LModule,
                   line: int, detail: str) -> None:
        key = (source, table.id, mode)
        if key in self._seen_access:
            return
        self._seen_access.add(key)
        self.schema.accesses.append(Access(source=source, table=table.id, mode=mode, via=via,
                                           file=module.id, line=line, detail=detail[:160]))

    def _members(self, module: LModule, ltype: LType, repo_entity, contexts) -> dict[str, tuple[str, str]]:
        """Sınıfın veritabanına açılan üyeleri: alan / yapıcı parametresi adı -> hedef."""
        found: dict[str, tuple[str, str]] = {}
        for f in ltype.fields:
            target = self._target(module.id, f.type_names, repo_entity, contexts)
            if target:
                found[f.name] = target
        # TS / C# / Java: yapıcıya enjekte edilen parametreler
        for fn in ltype.functions:
            if fn.kind == "constructor":
                for p in fn.parameters:
                    target = self._target(module.id, p.type_names, repo_entity, contexts)
                    if target:
                        found.setdefault(p.name, target)
        return found

    def detect_accesses(self) -> None:
        repo_entity = self._repository_entities()
        contexts = self._db_contexts()

        for module in self.project.modules:
            scope = self.scope_of(module.id)
            parents: dict[str, object] = {}
            for parent, symbol in iter_symbols(module):
                parents[symbol.id] = parent
            members: dict[str, dict[str, tuple[str, str]]] = {}

            containers = [module] + [s for _, s in iter_symbols(module)]
            for container in containers:
                owner = container
                while owner is not None and not isinstance(owner, LType):
                    owner = parents.get(owner.id)
                names: dict[str, tuple[str, str]] = {}
                if owner is not None:
                    if owner.id not in members:
                        members[owner.id] = self._members(module, owner, repo_entity, contexts)
                    names.update(members[owner.id])
                if isinstance(container, LFunction):
                    for p in container.parameters:
                        target = self._target(module.id, p.type_names, repo_entity, contexts)
                        if target:
                            names[p.name] = target

                for ref in container.references:
                    if ref.kind != RefKind.CALL:
                        continue
                    self._ref_access(module, scope, container.id, ref, names, contexts)
                    self._sql_arguments(module, scope, container.id, ref.line,
                                        [(a.value, a.is_string) for a in ref.arguments],
                                        trusted=is_sql_call(ref.name))
                for annotation in getattr(container, "annotations", []):
                    self._sql_arguments(module, scope, container.id, annotation.line,
                                        [(a.value, a.is_string) for a in annotation.arguments],
                                        trusted=orm.last(annotation.name) in _SQL_ANNOTATIONS)
                for constant in container.constants:
                    self._sql_arguments(module, scope, container.id, constant.line,
                                        [(constant.value.value, constant.value.is_string)],
                                        trusted=bool(_SQL_CONSTANT_RE.search(constant.name)))
                if isinstance(container, LType):
                    for f in container.fields:
                        if f.value is not None:
                            self._sql_arguments(module, scope, container.id, f.line,
                                                [(f.value.value, True)],
                                                trusted=bool(_SQL_CONSTANT_RE.search(f.name)))

    def _repository_entities(self) -> dict[str, str]:
        """Depo arayüzü kimliği -> varlık kimliği."""
        result: dict[str, str] = {}
        for module in self.project.modules:
            for _, symbol in iter_symbols(module):
                if not isinstance(symbol, LType):
                    continue
                names = orm.inherit_names(symbol)
                if not REPOSITORY_BASES & set(names):
                    continue
                for name in names:
                    entity = next((e for e in self.resolve_types(module.id, name)
                                   if e in self.entity_table), None)
                    if entity:
                        result[symbol.id] = entity
                        break
        return result

    def _db_contexts(self) -> dict[str, dict[str, str]]:
        """DbContext kimliği -> {DbSet özellik adı: varlık kimliği}."""
        result: dict[str, dict[str, str]] = {}
        for module in self.project.modules:
            if module.language != "csharp":
                continue
            for _, symbol in iter_symbols(module):
                if isinstance(symbol, LType) and orm.is_db_context(symbol):
                    sets = {}
                    for prop, entity in orm.db_sets(symbol).items():
                        entity_id = next((e for e in self.resolve_types(module.id, entity)
                                          if e in self.entity_table), None)
                        if entity_id:
                            sets[prop] = entity_id
                    result[symbol.id] = sets
        return result

    def _target(self, module_id: str, type_names: list[str], repo_entity: dict[str, str],
                contexts: dict[str, dict[str, str]]) -> tuple[str, str] | None:
        """Bir alanın / parametrenin türü veritabanına mı açılıyor?
        ("entity", varlık kimliği) ya da ("context", DbContext kimliği)."""
        for name in type_names:
            for type_id in self.resolve_types(module_id, name):
                if type_id in repo_entity:
                    return "entity", repo_entity[type_id]
                if type_id in contexts:
                    return "context", type_id
        if type_names and type_names[0] in GENERIC_WRAPPERS:
            for name in type_names[1:]:
                for type_id in self.resolve_types(module_id, name):
                    if type_id in self.entity_table:
                        return "entity", type_id
        return None

    def _ref_access(self, module, scope, source, ref, names, contexts) -> None:
        qualifier = _QUALIFIER_PREFIX_RE.sub("", ref.qualifier.strip())
        entity: str | None = None
        via = "repository"

        m = re.fullmatch(r"(\w+)\.objects", qualifier)
        if m:  # Django: Order.objects.filter(...)
            entity = next((e for e in self.resolve_types(module.id, m.group(1))
                           if e in self.entity_table), None)
            via = "django"
        else:
            m = re.fullmatch(r"(\w+)\.Set<(\w+)>\(\)", qualifier)
            if m and names.get(m.group(1), ("",))[0] == "context":  # _context.Set<Order>()
                entity = next((e for e in self.resolve_types(module.id, m.group(2))
                               if e in self.entity_table), None)
                via = "dbset"
            else:
                head, _, rest = qualifier.partition(".")
                target = names.get(head)
                if target and target[0] == "entity" and not rest:
                    entity = target[1]  # orderRepository.save(o)
                elif target and target[0] == "context" and rest and "." not in rest:
                    entity = contexts.get(target[1], {}).get(rest)  # _context.Orders.Add(o)
                    via = "dbset"
        if entity is None or entity not in self.entity_table:
            return
        table = self.schema.tables[self.entity_table[entity]]
        self.add_access(source, table, access_mode(ref.name), via, module, ref.line,
                        f"{ref.qualifier}.{ref.name}")

    def _sql_arguments(self, module, scope, source, line, args, trusted: bool) -> None:
        for value, is_string in args:
            text = sql.string_content(value, is_string)
            if not text or not sql.looks_like_sql(text):
                continue
            reads, writes = sql.table_usage(text)
            for mode, tables in ((WRITE, writes), (READ, reads)):
                for name in tables:
                    table = self.lookup(scope, name, module.id)
                    if table is None and not trusted:
                        continue
                    if table is None:
                        # Şemasını bilmediğimiz bir tablo: koddaki SQL'den çıkarıldı
                        table = self.table_for(scope, name, create=True)
                        table.inferred = True
                        table.frameworks = table.frameworks or ["sql"]
                        table.sources.append(f"{module.id}:{line}")
                    self.add_access(source, table, mode, "sql", module, line, " ".join(text.split()))

    def detect(self) -> Schema:
        self.build_tables(self.collect_definitions())
        self.resolve_foreign_keys()
        self.detect_accesses()
        return self.schema


def detect_schema(project: LProject) -> Schema:
    return SchemaDetector(project).detect()
