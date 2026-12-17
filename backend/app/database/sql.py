"""Ham SQL: şema dosyalarındaki DDL ve koddaki sorgu metinleri (sqlglot ile).

    CREATE TABLE / ALTER TABLE  -> tablo, kolon, birincil ve yabancı anahtar
    SELECT ... FROM a JOIN b    -> a, b okunur
    INSERT INTO / UPDATE / DELETE FROM t  -> t yazılır

sqlglot ayrıştıramazsa (JPQL'in bazı biçimleri, yarım SQL parçaları) basit
düzenli ifadelere düşülür; yanlış pozitif yerine eksik sonuç tercih edilir.
"""

from __future__ import annotations

import logging
import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import ErrorLevel

from backend.app.database.model import Column, TableDef
from backend.app.database.naming import unquote

logging.getLogger("sqlglot").setLevel(logging.ERROR)

# Koddaki bir string'in SQL olup olmadığı: komutla başlar ve tablo bildiren
# bir anahtar kelime içerir ("Select a file" gibi metinler elenir)
_SQL_START_RE = re.compile(r"^\s*\(?\s*(select|insert|update|delete|with|merge|replace)\b", re.I)
_SQL_SHAPE_RE = re.compile(r"\b(from|into|join)\b|\bupdate\s+[\w`\"\[]+\s+set\b", re.I)
# Parametre yer tutucuları: %s, %(ad)s, ${x}, #{x}, {x}, ?1 -> ?
_PLACEHOLDER_RE = re.compile(r"%\(\w+\)s|%s|\$\{[^}]*\}|#\{[^}]*\}|\{\w*\}|\?\d+")
_QUOTED_RE = re.compile(r'"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'|`((?:[^`\\]|\\.)*)`')

_NAME = r"([`\"\[]?[\w.$]+[`\"\]]?)"
_WRITE_RE = re.compile(
    r"\b(?:insert\s+(?:ignore\s+)?into|replace\s+into|merge\s+into|update|delete\s+from|delete)\s+"
    + _NAME, re.I)
_READ_RE = re.compile(r"\b(?:from|join)\s+" + _NAME, re.I)
_IGNORED_TABLES = {"dual", "set", "where", "select", "values"}

MAX_SCRIPT_SIZE = 2_000_000


def string_content(value: str, is_string: bool) -> str:
    """Argümandaki SQL metni: "SELECT * FROM t WHERE id = " + id -> ... id = ?"""
    if is_string:
        return value
    parts = [next(g for g in m.groups() if g is not None) for m in _QUOTED_RE.finditer(value)]
    return " ? ".join(parts)


def looks_like_sql(text: str) -> bool:
    return bool(_SQL_START_RE.match(text) and _SQL_SHAPE_RE.search(text))


def _parse(text: str, dialect: str | None = None) -> list[exp.Expression]:
    try:
        return [t for t in sqlglot.parse(text, read=dialect, error_level=ErrorLevel.IGNORE) if t]
    except Exception:  # sqlglot bazı bozuk girdilerde yine de hata fırlatabiliyor
        return []


def table_usage(sql: str) -> tuple[list[str], list[str]]:
    """Dönüş: (okunan tablolar, yazılan tablolar) — şema öneki atılmış adlar."""
    text = _PLACEHOLDER_RE.sub("?", sql)
    reads: list[str] = []
    writes: list[str] = []

    def add(target: list[str], name: str) -> None:
        name = unquote(name)
        if name and name.lower() not in _IGNORED_TABLES and name not in target:
            target.append(name)

    dialect = "mysql" if "`" in text else ("tsql" if re.search(r"\[\w+\]", text) else None)
    for tree in _parse(text, dialect):
        ctes = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
        written: set[int] = set()
        for node in tree.find_all(exp.Insert, exp.Update, exp.Delete, exp.Merge):
            target = node.this
            if isinstance(target, exp.Schema):  # INSERT INTO t (a, b)
                target = target.this
            if isinstance(target, exp.Table) and target.name:
                written.add(id(target))
                add(writes, target.name)
        for table in tree.find_all(exp.Table):
            if id(table) in written or not table.name or table.name.lower() in ctes:
                continue
            add(reads, table.name)

    if not reads and not writes:
        for m in _WRITE_RE.finditer(text):
            add(writes, m.group(1))
        for m in _READ_RE.finditer(text):
            if not text[:m.start()].rstrip().lower().endswith("delete"):
                add(reads, m.group(1))
    return reads, writes


# --- Şema dosyaları ------------------------------------------------------


def _dialect(text: str) -> str | None:
    if "`" in text:
        return "mysql"
    if re.search(r"^\s*GO\s*$", text, re.M | re.I) or re.search(r"\[\w+\]\.\[\w+\]", text):
        return "tsql"
    return "postgres"


def _identifiers(node: exp.Expression | None) -> list[str]:
    if node is None:
        return []
    return [i.name for i in node.find_all(exp.Identifier)]


def _line_of(text: str, keyword: str, name: str) -> int:
    pattern = re.compile(
        keyword + r"\s+(?:if\s+not\s+exists\s+)?[^\s(]*?\b" + re.escape(name) + r"\b", re.I)
    m = pattern.search(text)
    return text.count("\n", 0, m.start()) + 1 if m else 0


def _foreign_key(fk: exp.ForeignKey) -> tuple[list[str], str | None, list[str]]:
    reference = fk.args.get("reference")
    ref_schema = reference.this if reference is not None else None
    ref_table = ref_schema.this if isinstance(ref_schema, exp.Schema) else ref_schema
    ref_columns = [i for e in ref_schema.expressions for i in _identifiers(e)] \
        if isinstance(ref_schema, exp.Schema) else []
    name = ref_table.name if isinstance(ref_table, exp.Table) else None
    return [i for e in fk.expressions for i in _identifiers(e)], name, ref_columns


def parse_script(file_id: str, text: str) -> list[TableDef]:
    """Bir .sql dosyasındaki CREATE TABLE ve ALTER TABLE ifadeleri."""
    if len(text) > MAX_SCRIPT_SIZE or not re.search(r"\b(create|alter)\s+table\b", text, re.I):
        return []
    tables: dict[str, TableDef] = {}

    def table_def(name: str, line: int) -> TableDef:
        key = name.lower()
        if key not in tables:
            tables[key] = TableDef(name=name, file=file_id, line=line, framework="sql")
        return tables[key]

    def source(line: int) -> str:
        return f"{file_id}:{line}"

    for statement in _parse(text, _dialect(text)):
        if isinstance(statement, exp.Create) and str(statement.args.get("kind", "")).upper() == "TABLE":
            schema = statement.this
            table = schema.this if isinstance(schema, exp.Schema) else schema
            if not isinstance(table, exp.Table) or not table.name:
                continue
            line = _line_of(text, r"create\s+table", table.name)
            tdef = table_def(table.name, line)
            if not isinstance(schema, exp.Schema):
                continue
            for item in schema.expressions:
                if not isinstance(item, exp.ColumnDef):
                    continue
                column = Column(name=item.name, source=source(line),
                                type=item.args["kind"].sql() if item.args.get("kind") else "")
                for constraint in item.args.get("constraints") or []:
                    kind = constraint.args.get("kind")
                    if isinstance(kind, exp.PrimaryKeyColumnConstraint):
                        column.primary_key = True
                    elif isinstance(kind, exp.Reference):
                        ref = kind.this
                        ref_table = ref.this if isinstance(ref, exp.Schema) else ref
                        if isinstance(ref_table, exp.Table):
                            column.ref_table = ref_table.name
                            cols = [i for e in ref.expressions for i in _identifiers(e)] \
                                if isinstance(ref, exp.Schema) else []
                            column.ref_column = cols[0] if cols else None
                tdef.columns.append(column)
            _apply_constraints(schema, tdef, source(line))
        elif isinstance(statement, exp.Alter) and isinstance(statement.this, exp.Table):
            name = statement.this.name
            line = _line_of(text, r"alter\s+table", name)
            tdef = table_def(name, line)
            for action in statement.args.get("actions") or []:
                for column_def in action.find_all(exp.ColumnDef):
                    tdef.columns.append(Column(
                        name=column_def.name, source=source(line),
                        type=column_def.args["kind"].sql() if column_def.args.get("kind") else ""))
            _apply_constraints(statement, tdef, source(line))
    return list(tables.values())


def _apply_constraints(node: exp.Expression, tdef: TableDef, source: str) -> None:
    """Tablo düzeyindeki PRIMARY KEY (...) ve FOREIGN KEY (...) REFERENCES ..."""
    by_name = {c.name.lower(): c for c in tdef.columns}

    def column(name: str) -> Column:
        if name.lower() not in by_name:
            by_name[name.lower()] = Column(name=name, source=source)
            tdef.columns.append(by_name[name.lower()])
        return by_name[name.lower()]

    for pk in node.find_all(exp.PrimaryKey):
        for name in [i for e in pk.expressions for i in _identifiers(e)]:
            column(name).primary_key = True
    for fk in node.find_all(exp.ForeignKey):
        columns, ref_table, ref_columns = _foreign_key(fk)
        if not ref_table:
            continue
        for i, name in enumerate(columns):
            col = column(name)
            col.ref_table = ref_table
            col.ref_column = ref_columns[i] if i < len(ref_columns) else None
