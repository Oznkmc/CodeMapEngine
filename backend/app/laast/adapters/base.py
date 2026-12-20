"""Dil adaptörlerinin ortak iskeleti.

Bir adaptör tek bir dosyanın Tree-sitter ağacını gezer ve LAAST üretir.
Gezinme, kapsam takibi ve düğüm üretimi burada; dile özgü kısımlar
(hangi düğüm tipi sınıftır, import nasıl çözülür, annotation nerede durur)
alt sınıflarda tanımlanır.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass

from tree_sitter import Language, Node, Parser

from backend.app.laast.model import (
    SYMBOL_SEP,
    FunctionKind,
    LAnnotation,
    LArgument,
    LConstant,
    LField,
    LFunction,
    LModule,
    Location,
    LParameter,
    LReference,
    LType,
    RefKind,
    TypeKind,
    _Container,
)

IDENTIFIER_RE = re.compile(r"^[A-Za-z_$][\w$]*$")
# Türü derleyicinin çıkardığı bildirimler (var order = ...): tür adı bilinmez
INFERRED_TYPES = frozenset({"var", "dynamic", "auto", "let", "const"})
GENERIC_RE = re.compile(r"<.*>$", re.S)
# Önek harfleri (f, r, b, @, $) ve tırnaklar: f"..", @"..", `..`, """.."""
STRING_RE = re.compile(r'^[A-Za-z@$]*("""|\'\'\'|"|\'|`)(.*)\1$', re.S)

Handler = Callable[[Node, "FileContext", "Scope"], "Scope"]


def has_literal(text: str) -> bool:
    """İfade metni bir string sabit içeriyor mu? ("/a/" + id, {method: 'POST'})"""
    return any(q in text for q in ('"', "'", "`"))


@dataclass(frozen=True)
class Scope:
    """Gezinti sırasında içinde bulunulan en yakın tanım."""

    container: _Container  # LModule, LType ya da LFunction
    qualname: str = ""     # "Service.run" gibi iç içe ad


@dataclass
class FileContext:
    """Tek bir dosyanın ayrıştırılması için gereken bilgiler."""

    file_path: str
    root_dir: str
    source: bytes
    module: LModule

    @property
    def file_id(self) -> str:
        return self.module.id

    def text(self, node: Node | None) -> str:
        # Tree-sitter bayt konumu verir; bytes üzerinden okumak Türkçe gibi
        # ASCII dışı karakterlerde kaymayı önler.
        if node is None:
            return ""
        return self.source[node.start_byte:node.end_byte].decode("utf-8", errors="ignore")


def location(node: Node) -> Location:
    return Location(start_line=node.start_point[0] + 1, end_line=node.end_point[0] + 1)


def file_id(file_path: str, root_dir: str) -> str:
    return os.path.relpath(file_path, root_dir).replace(os.sep, "/")


def is_project_file(path: str, root_dir: str) -> bool:
    """Dosya var mı ve repo klasörünün içinde mi? ('../../' ile dışarı çıkılamaz.)"""
    path = os.path.abspath(path)
    try:
        inside = os.path.commonpath([path, root_dir]) == root_dir
    except ValueError:  # Windows'ta farklı sürücüler
        return False
    return inside and os.path.isfile(path)


class LanguageAdapter:
    """Tüm adaptörlerin temel sınıfı. Alt sınıflar aşağıdaki kümeleri doldurur."""

    #: Bu adaptörün ürettiği LModule.language değeri
    language: str = ""

    # Tanımlar: düğüm tipi -> TypeKind
    type_kinds: dict[str, TypeKind] = {}
    function_types: frozenset[str] = frozenset()
    constructor_types: frozenset[str] = frozenset()

    # Kullanımlar
    call_types: frozenset[str] = frozenset()
    new_types: frozenset[str] = frozenset()
    inherit_types: frozenset[str] = frozenset()
    # Tüm alt ağacı bir tür ifadesi olan düğümler: x: User, List<Order>
    type_ref_types: frozenset[str] = frozenset()
    # "type" alanında tür taşıyan bildirimler: Order o, public User Item { get; }
    typed_decl_types: frozenset[str] = frozenset()
    # Sınıf gövdesindeki alan bildirimleri
    field_types: frozenset[str] = frozenset()
    # Değişkene değer atayan düğümler (sql = "SELECT ..."): sabit olarak saklanır
    constant_types: frozenset[str] = frozenset()
    # Çevrimsel karmaşıklık: karar noktası olan düğüm tipleri ve mantıksal işleç belirteçleri
    branch_types: frozenset[str] = frozenset()
    boolean_operators: frozenset[str] = frozenset({"&&", "||", "??"})

    #: Saklanan sabit metinlerin üst sınırı (bellek)
    MAX_CONSTANT_LENGTH = 4000

    # Tür adlarını toplarken
    type_name_nodes: frozenset[str] = frozenset({"identifier", "type_identifier"})
    qualified_types: frozenset[str] = frozenset()  # A.B.User -> yalnızca User

    def __init__(self, language: Language) -> None:
        self.parser = Parser(language)
        self._handlers: dict[str, list[Handler]] = {}
        self._register(self.type_kinds, self.handle_type)
        self._register(self.function_types, self.handle_function)
        self._register(self.call_types, self.handle_call)
        self._register(self.new_types, self.handle_new)
        self._register(self.inherit_types, self.handle_inherit)
        self._register(self.type_ref_types, self.handle_type_ref)
        self._register(self.typed_decl_types, self.handle_typed_decl)
        self._register(self.field_types, self.handle_field)
        self._register(self.constant_types, self.handle_constant)
        self.register_extra_handlers()

    def _register(self, node_types, handler: Handler) -> None:
        for node_type in node_types:
            self._handlers.setdefault(node_type, []).append(handler)

    def register_extra_handlers(self) -> None:
        """Dile özgü ek işleyiciler (import, namespace, JSX ...)."""

    # --- Genel akış -------------------------------------------------------

    def parse(self, file_path: str, root_dir: str, source: bytes) -> LModule:
        fid = file_id(file_path, root_dir)
        module = LModule(id=fid, path=fid, language=self.language)
        ctx = FileContext(file_path=file_path, root_dir=root_dir, source=source, module=module)

        tree = self.parser.parse(source)
        module.has_errors = tree.root_node.has_error
        module.line_count = source.count(b"\n") + (1 if source and not source.endswith(b"\n") else 0)
        self._traverse(tree.root_node, ctx)
        return module

    def _traverse(self, root: Node, ctx: FileContext) -> None:
        # Özyineleme yerine yığın: çok derin ağaçlarda RecursionError oluşmaz.
        stack: list[tuple[Node, Scope]] = [(root, Scope(container=ctx.module))]
        while stack:
            node, scope = stack.pop()
            if node.is_named:
                for handler in self._handlers.get(node.type, ()):
                    scope = handler(node, ctx, scope)
            for child in reversed(node.children):
                stack.append((child, scope))

    # --- Tanımlar ---------------------------------------------------------

    def _symbol_id(self, ctx: FileContext, scope: Scope, name: str) -> tuple[str, str]:
        qualname = f"{scope.qualname}.{name}" if scope.qualname else name
        return f"{ctx.file_id}{SYMBOL_SEP}{qualname}", qualname

    def handle_type(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return scope

        type_id, qualname = self._symbol_id(ctx, scope, ctx.text(name_node))
        kind = self.type_kinds[node.type]
        ltype = LType(
            id=type_id,
            name=ctx.text(name_node),
            qualname=qualname,
            kind=kind,
            location=location(node),
            annotations=self.annotations(node, ctx),
            abstract=kind == TypeKind.INTERFACE or self.is_abstract(node, ctx),
        )
        scope.container.types.append(ltype)
        self.on_type(node, ctx, ltype)
        return Scope(container=ltype, qualname=qualname)

    def is_abstract(self, node: Node, ctx: FileContext) -> bool:
        """abstract class (Java, C#, TS); Python'da ABC'den türeyen sınıflar adaptörde."""
        if node.type.startswith("abstract_"):
            return True
        return any(
            child.type in {"modifiers", "modifier"} and "abstract" in ctx.text(child).split()
            for child in node.children
        )

    def on_type(self, node: Node, ctx: FileContext, ltype: LType) -> None:
        """Tür oluşturulduktan sonra dile özgü ek bilgiler (ör. record alanları)."""

    def handle_function(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        name_node = self.function_name_node(node)
        if name_node is None:
            return scope  # isimsiz callback/lambda: kapsam değişmez

        name = ctx.text(name_node)
        if not IDENTIFIER_RE.match(name):
            return scope

        func_id, qualname = self._symbol_id(ctx, scope, name)
        func = LFunction(
            id=func_id,
            name=name,
            qualname=qualname,
            kind=self.function_kind(node, name, scope),
            location=location(node),
            parameters=self.parameters(node, ctx),
            annotations=self.annotations(node, ctx),
            complexity=self.complexity(node),
        )
        scope.container.functions.append(func)
        return_type = self.return_type_node(node)
        if return_type is not None:
            func.return_type = self.declared_type(return_type, ctx)
            for type_name in self.type_names(return_type, ctx):
                func.references.append(LReference(
                    kind=RefKind.TYPE_USE, name=type_name, line=return_type.start_point[0] + 1
                ))
        return Scope(container=func, qualname=qualname)

    def complexity(self, node: Node) -> int:
        """1 + karar noktası sayısı. İç içe tanımlanan adlı fonksiyonlar ve
        sınıflar kendi karmaşıklıklarını taşır; isimsiz lambda / callback'ler
        çevreleyen fonksiyona sayılır."""
        total = 1
        stack = list(node.children)
        while stack:
            current = stack.pop()
            if current.type in self.type_kinds:
                continue
            if current.type in self.function_types and self.function_name_node(current) is not None:
                continue
            if current.type in self.branch_types:
                # switch'teki default bir karar noktası değildir
                if not (current.child_count and current.children[0].type == "default"):
                    total += 1
            elif not current.is_named and current.type in self.boolean_operators:
                total += 1
            stack.extend(current.children)
        return total

    def function_kind(self, node: Node, name: str, scope: Scope) -> FunctionKind:
        if node.type in self.constructor_types or name in {"constructor", "__init__"}:
            return FunctionKind.CONSTRUCTOR
        if isinstance(scope.container, LType):
            return FunctionKind.METHOD
        return FunctionKind.FUNCTION

    def function_name_node(self, node: Node) -> Node | None:
        return node.child_by_field_name("name")

    def parameters(self, node: Node, ctx: FileContext) -> list[LParameter]:
        return []

    def return_type_node(self, node: Node) -> Node | None:
        """Gezinmede tür kullanımı olarak yakalanmayan dönüş türü (C#, Java)."""
        return None

    def annotations(self, node: Node, ctx: FileContext) -> list[LAnnotation]:
        return []

    def handle_field(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        if isinstance(scope.container, LType):
            scope.container.fields.extend(self.fields(node, ctx))
        return scope

    def fields(self, node: Node, ctx: FileContext) -> list[LField]:
        return []

    def constant_parts(self, node: Node) -> tuple[Node | None, Node | None]:
        """(ad düğümü, değer düğümü). Varsayılan: "name" ve "value" alanları."""
        return node.child_by_field_name("name"), node.child_by_field_name("value")

    def handle_constant(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        if isinstance(scope.container, LType):
            return scope  # sınıf alanları LField olarak tutulur
        name_node, value_node = self.constant_parts(node)
        if name_node is None or value_node is None or name_node.type != "identifier":
            return scope
        if value_node.type not in self.string_types and not (
            value_node.type.startswith("binary") and has_literal(ctx.text(value_node))
        ):
            return scope
        value = self.argument(value_node, ctx)
        if len(value.value) <= self.MAX_CONSTANT_LENGTH:
            scope.container.constants.append(LConstant(
                name=ctx.text(name_node), value=value, line=node.start_point[0] + 1))
        return scope

    # --- Kullanımlar ------------------------------------------------------

    def _add_ref(self, scope: Scope, kind: RefKind, name: str, node: Node, **extra) -> None:
        scope.container.references.append(
            LReference(kind=kind, name=name, line=node.start_point[0] + 1, **extra)
        )

    def callee(self, node: Node, ctx: FileContext) -> tuple[str, str] | None:
        """Çağrılan şeyin (niteleyici, ad) ikilisi: repo.save -> ("repo", "save")."""
        func_node = node.child_by_field_name("function")
        if func_node is None:
            return None
        text = GENERIC_RE.sub("", ctx.text(func_node))
        qualifier, _, name = text.rpartition(".")
        return qualifier.strip(), name.strip()

    def call_arguments_node(self, node: Node) -> Node | None:
        return node.child_by_field_name("arguments")

    def handle_call(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        callee = self.callee(node, ctx)
        if callee is None:
            return scope
        qualifier, name = callee
        if IDENTIFIER_RE.match(name):
            args = self.arguments(self.call_arguments_node(node), ctx)
            keep = any(a.is_string or has_literal(a.value) for a in args)
            if not keep and not self._uses_constant(args, scope, ctx):
                # bellek: yalnızca string içeren çağrıların argümanlarını sakla
                # ("/api/x", "http://host/" + id, { method: "POST" } ...) ve string
                # değişken geçirilenleri (String url = base + "/api"; exchange(url, ...))
                args = []
            self._add_ref(scope, RefKind.CALL, name, node, qualifier=qualifier, arguments=args)
        return scope

    @staticmethod
    def _uses_constant(args: list[LArgument], scope: Scope, ctx: FileContext) -> bool:
        """Argümanlardan biri doğrudan string atanmış bir değişken mi?"""
        names = {a.value.strip() for a in args if IDENTIFIER_RE.match(a.value.strip())}
        if not names:
            return False
        return any(c.name in names for c in (*scope.container.constants, *ctx.module.constants))

    def handle_new(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        # JS/TS: new Foo()  ("constructor" alanı) — C#/Java: new Foo()  ("type" alanı)
        type_node = node.child_by_field_name("constructor") or node.child_by_field_name("type")
        if type_node is None:
            return scope
        qualifier, _, name = GENERIC_RE.sub("", ctx.text(type_node)).rpartition(".")
        name = name.strip()
        if IDENTIFIER_RE.match(name):
            self._add_ref(scope, RefKind.INSTANTIATE, name, node, qualifier=qualifier.strip())
        return scope

    def handle_inherit(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        for name in self.type_names(node, ctx):
            self._add_ref(scope, RefKind.INHERIT, name, node)
        return scope

    def handle_type_ref(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        for name in self.type_names(node, ctx):
            self._add_ref(scope, RefKind.TYPE_USE, name, node)
        return scope

    def handle_typed_decl(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        type_node = node.child_by_field_name("type")
        if type_node is not None:
            for name in self.type_names(type_node, ctx):
                self._add_ref(scope, RefKind.TYPE_USE, name, node)
            if isinstance(scope.container, LFunction):
                declared = self.declared_type(type_node, ctx)
                if declared:
                    for var in self.declared_names(node, ctx):
                        scope.container.variables[var] = declared
        return scope

    def declared_type(self, type_node: Node, ctx: FileContext) -> str:
        """Bildirimdeki asıl tür: List<Order> -> List, a.b.Order -> Order, Order[] -> Order.
        ``var`` / ``auto`` gibi çıkarımlı türlerde boş."""
        names = self.type_names(type_node, ctx)
        if not names or names[0] in INFERRED_TYPES:
            return ""
        return names[0]

    def declared_names(self, node: Node, ctx: FileContext) -> list[str]:
        """Bildirimin tanımladığı değişken adları: Order a, b;  /  (Order o)  /  for (Order o : xs)."""
        name = node.child_by_field_name("name")
        if name is not None and name.type == "identifier":
            return [ctx.text(name)]
        result = []
        for child in node.named_children:
            if child.type in {"variable_declarator", "declarator"}:
                inner = child.child_by_field_name("name") or next(
                    (c for c in child.named_children if c.type == "identifier"), None)
                if inner is not None and inner.type == "identifier":
                    result.append(ctx.text(inner))
        return result

    # --- Yardımcılar ------------------------------------------------------

    def type_names(self, node: Node | None, ctx: FileContext) -> list[str]:
        """Bir tür ifadesindeki tür adları: Dictionary<string, User> -> [Dictionary, User]."""
        if node is None:
            return []
        names: list[str] = []
        stack = [node]
        while stack:
            current = stack.pop()
            if current.type in self.qualified_types:
                # A.B.User: yalnızca son parça türün adıdır
                last = current.child_by_field_name("name")
                if last is None and current.named_child_count:
                    last = current.named_children[-1]
                if last is not None:
                    stack.append(last)
                continue
            if current.type in self.type_name_nodes:
                name = ctx.text(current)
                if IDENTIFIER_RE.match(name) and name not in names:
                    names.append(name)
                continue
            stack.extend(reversed(current.named_children))
        return names

    #: string sabit düğüm tipleri
    string_types: frozenset[str] = frozenset()

    def argument(self, node: Node, ctx: FileContext) -> LArgument:
        text = ctx.text(node)
        if node.type in self.string_types:
            match = STRING_RE.match(text)
            return LArgument(value=match.group(2) if match else text, is_string=True)
        return LArgument(value=text)

    def arguments(self, args_node: Node | None, ctx: FileContext) -> list[LArgument]:
        if args_node is None:
            return []
        return [self.argument(child, ctx) for child in args_node.named_children
                if child.type != "comment"]
