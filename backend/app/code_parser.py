"""Tree-sitter tabanlı kod ayrıştırıcı.

Bir klasördeki Python ve JavaScript/React dosyalarını tarar; dosyaları, sınıfları
ve fonksiyonları düğüm, aralarındaki ilişkileri (içerir, çağırır, içe aktarır,
bileşeni çizer) kenar olarak çıkarır.

Düğüm kimlikleri benzersizdir:
    dosya     -> "src/App.jsx"
    sınıf     -> "pkg/mod.py::Service"
    fonksiyon -> "pkg/mod.py::Service.run"

Böylece farklı dosyalardaki aynı isimli yapılar (ör. iki ayrı ``__init__``)
tek düğümde birleşmez.

Kullanım:
    parsed_data, relationships = CodeParser().parse_directory("/yol/repo")
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import tree_sitter_c_sharp as tscsharp
import tree_sitter_javascript as tsjavascript
import tree_sitter_python as tspython
import tree_sitter_typescript as tstypescript
from tree_sitter import Language, Node, Parser

# ----------------------------------------------------------------------
# Ayarlar
# ----------------------------------------------------------------------

# Taranmaması gereken klasörler
SKIP_DIRS = {
    "node_modules", ".git", "dist", "build", "coverage",
    "__pycache__", ".venv", "venv", ".next",
    "bin", "obj",  # .NET derleme çıktıları
}

# Bundle/minify dosyalarını elemek için üst boyut sınırı (bayt)
MAX_FILE_SIZE = 500_000

# Uzantı -> dil. Daha uzun uzantılar önce denenir (".d.ts" gibi).
LANGUAGES = {
    ".py": "python",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".tsx": "tsx",
    ".cs": "csharp",
}
# Otomatik üretilen ya da yalnızca tür bildirimi içeren dosyalar
SKIP_SUFFIXES = (".min.js", ".d.ts", ".designer.cs", ".g.cs", ".g.i.cs")

JS_LANGS = {"javascript", "typescript", "tsx"}
# import './x' çözülürken denenecek uzantılar
JS_EXTENSIONS = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")

# Dillere göre farklı adlandırılan düğüm tipleri
CLASS_TYPES = {
    "class_definition", "class_declaration",                        # Python, JS/TS, C#
    "abstract_class_declaration", "interface_declaration",          # TS, C#
    "enum_declaration", "record_declaration", "struct_declaration", # TS, C#
}
FUNC_TYPES = {
    "function_definition", "function_declaration", "method_definition",
    "arrow_function", "function_expression",
    "method_signature", "abstract_method_signature",                 # TS
    "method_declaration", "constructor_declaration", "local_function_statement",  # C#
}
CALL_TYPES = {"call", "call_expression", "invocation_expression"}
NEW_TYPES = {"new_expression", "object_creation_expression"}  # new Foo()
JSX_TYPES = {"jsx_self_closing_element", "jsx_opening_element"}
IMPORT_TYPES = {"import_statement", "import_from_statement", "export_statement"}
# Kalıtım: class A extends B / class A : B
INHERIT_TYPES = {"class_heritage", "base_list"}
# Tür kullanımı: DbSet<Product>, x: User, Product p
TYPE_REF_TYPES = {"type_annotation", "type_argument_list", "type_arguments"}
CS_TYPED_DECLS = {"property_declaration", "parameter", "variable_declaration"}
CS_NAMESPACE_TYPES = {"namespace_declaration", "file_scoped_namespace_declaration"}
TYPE_NAME_NODES = {"identifier", "type_identifier"}
QUALIFIED_TYPES = {"qualified_name", "member_expression", "nested_type_identifier"}

IDENTIFIER_RE = re.compile(r"^[A-Za-z_$][\w$]*$")
GENERIC_RE = re.compile(r"<.*>$", re.S)

SYMBOL_SEP = "::"


def short_name(node_id: str) -> str:
    """'a/b.py::Service.run' -> 'run'; dosya kimliğini olduğu gibi döndürür."""
    if SYMBOL_SEP not in node_id:
        return node_id
    return node_id.split(SYMBOL_SEP, 1)[1].split(".")[-1]


# ----------------------------------------------------------------------
# Yardımcı veri yapıları
# ----------------------------------------------------------------------

@dataclass(frozen=True)
class _Scope:
    """Gezinti sırasında içinde bulunulan sınıf ve fonksiyon (kimlikleriyle)."""

    current_class: str | None = None
    current_func: str | None = None
    qualname: str = ""  # "Service.run" gibi iç içe ad


@dataclass
class _FileContext:
    """Tek bir dosyanın ayrıştırılması için gereken tüm bilgiler."""

    file_path: str
    root_dir: str
    file_id: str
    lang: str  # "python" | "javascript" | "typescript" | "tsx" | "csharp"
    source: bytes
    state: _ParseState

    def text(self, node: Node) -> str:
        # tree-sitter bayt konumu verir; str yerine bytes üzerinden okumak
        # Türkçe gibi ASCII dışı karakterlerde kaymayı önler.
        return self.source[node.start_byte:node.end_byte].decode("utf-8", errors="ignore")

    def symbol_id(self, scope: _Scope, name: str) -> tuple[str, str]:
        qualname = f"{scope.qualname}.{name}" if scope.qualname else name
        return f"{self.file_id}{SYMBOL_SEP}{qualname}", qualname

    def owner(self, scope: _Scope) -> str:
        """Bir çağrıyı/tanımı içeren en yakın kapsam (fonksiyon > sınıf > dosya)."""
        return scope.current_func or scope.current_class or self.file_id


@dataclass
class _ParseState:
    """Tüm dosyalar boyunca biriken veriler."""

    files: list = field(default_factory=list)
    classes: list = field(default_factory=list)
    functions: list = field(default_factory=list)
    known: set = field(default_factory=set)
    # Kesin ilişkiler (içerir, içe aktarır): hedef kimliği zaten biliniyor
    relations: list = field(default_factory=list)
    # Çözülmemiş ilişkiler: (kaynak kimliği, hedef kısa adı, dosya kimliği, tip)
    pending: list = field(default_factory=list)
    imports: dict = field(default_factory=lambda: defaultdict(set))
    # C#: dosyanın namespace'i ve using ile açtığı namespace'ler
    cs_namespace: dict = field(default_factory=dict)
    cs_usings: dict = field(default_factory=lambda: defaultdict(set))

    def add_node(self, kind: str, node_id: str) -> None:
        if node_id not in self.known:
            self.known.add(node_id)
            getattr(self, kind).append(node_id)

    def add_relation(self, source: str, target: str, relation_type: str) -> None:
        self.relations.append(
            {"source": source, "target": target, "relation_type": relation_type}
        )


# ----------------------------------------------------------------------
# Ayrıştırıcı
# ----------------------------------------------------------------------

class CodeParser:
    def __init__(self) -> None:
        self._parsers = {
            "python": Parser(Language(tspython.language())),
            "javascript": Parser(Language(tsjavascript.language())),
            "typescript": Parser(Language(tstypescript.language_typescript())),
            "tsx": Parser(Language(tstypescript.language_tsx())),
            "csharp": Parser(Language(tscsharp.language())),
        }

        # Düğüm tipi -> işleyici
        self._handlers: dict[str, Callable[[Node, _FileContext, _Scope], _Scope]] = {
            **{t: self._handle_import for t in IMPORT_TYPES},
            **{t: self._handle_class for t in CLASS_TYPES},
            **{t: self._handle_function for t in FUNC_TYPES},
            **{t: self._handle_call for t in CALL_TYPES},
            **{t: self._handle_new for t in NEW_TYPES},
            **{t: self._handle_jsx for t in JSX_TYPES},
            **{t: self._handle_inherit for t in INHERIT_TYPES},
            **{t: self._handle_type_ref for t in TYPE_REF_TYPES},
            **{t: self._handle_cs_typed_decl for t in CS_TYPED_DECLS},
            **{t: self._handle_cs_namespace for t in CS_NAMESPACE_TYPES},
            "using_directive": self._handle_cs_using,
        }

    # --- Genel arayüz ---------------------------------------------------

    def parse_directory(self, dir_path: str) -> tuple[dict, list]:
        """Klasördeki Python ve JavaScript/React dosyalarını tarar.

        Dönüş: ({"files": [...], "classes": [...], "functions": [...]}, ilişkiler)
        """
        dir_path = os.path.abspath(dir_path)
        state = _ParseState()

        for file_path, lang in self._iter_source_files(dir_path):
            self._parse_file(file_path, dir_path, lang, state)

        relationships = self._resolve(state)
        parsed_data = {
            "files": state.files,
            "classes": state.classes,
            "functions": state.functions,
        }
        return parsed_data, relationships

    # --- Dosya bulma ----------------------------------------------------

    def _iter_source_files(self, dir_path: str) -> Iterator[tuple[str, str]]:
        for root, dirs, files in os.walk(dir_path):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)  # bu klasörlere hiç girme

            for file in sorted(files):
                lang = self._lang_for(file)
                if lang is None:
                    continue

                file_path = os.path.join(root, file)
                try:
                    if os.path.getsize(file_path) > MAX_FILE_SIZE:
                        continue
                except OSError:
                    continue

                yield file_path, lang

    @staticmethod
    def _lang_for(file_name: str) -> str | None:
        lower = file_name.lower()
        if lower.endswith(SKIP_SUFFIXES):
            return None
        return LANGUAGES.get(os.path.splitext(lower)[1])

    # --- Dosya ayrıştırma -----------------------------------------------

    def _parse_file(self, file_path: str, root_dir: str, lang: str, state: _ParseState) -> None:
        try:
            with open(file_path, "rb") as f:
                source = f.read()
        except OSError:
            return

        ctx = _FileContext(
            file_path=file_path,
            root_dir=root_dir,
            file_id=self._file_id(file_path, root_dir),
            lang=lang,
            source=source,
            state=state,
        )

        # Dosyanın kendisi de haritada bir düğümdür
        state.add_node("files", ctx.file_id)

        parser = self._parsers[lang]
        try:
            tree = parser.parse(source)
            self._traverse(tree.root_node, ctx)
        except Exception as e:  # tek bir bozuk dosya tüm analizi durdurmasın
            print(f"[CodeParser] {ctx.file_id} atlandı: {e}")

    def _traverse(self, root: Node, ctx: _FileContext) -> None:
        # Özyineleme yerine yığın kullanıyoruz: çok derin AST'lerde
        # RecursionError oluşmaz.
        stack: list[tuple[Node, _Scope]] = [(root, _Scope())]

        while stack:
            node, scope = stack.pop()

            handler = self._handlers.get(node.type)
            if handler and node.is_named:
                scope = handler(node, ctx, scope)

            for child in reversed(node.children):
                stack.append((child, scope))

    # --- Düğüm tipine göre işleyiciler ----------------------------------
    # Her işleyici, alt düğümlere aktarılacak (güncellenmiş) kapsamı döndürür.

    def _handle_import(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        if ctx.lang == "python":
            targets = self._python_import_targets(node, ctx)
        else:
            # import ... from './x'  ve  export ... from './x'
            source_node = node.child_by_field_name("source")
            targets = [self._js_import_target(ctx, ctx.text(source_node))] if source_node else []

        for target in targets:
            if target and target != ctx.file_id:
                ctx.state.add_relation(ctx.file_id, target, "imports_file")
                ctx.state.imports[ctx.file_id].add(target)
        return scope

    def _handle_class(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        name_node = node.child_by_field_name("name")
        if not name_node:
            return scope

        class_id, qualname = ctx.symbol_id(scope, ctx.text(name_node))
        ctx.state.add_node("classes", class_id)
        ctx.state.add_relation(ctx.owner(scope), class_id, "contains")
        return _Scope(current_class=class_id, current_func=scope.current_func, qualname=qualname)

    def _handle_function(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        name_node = self._function_name_node(node)
        if not name_node:
            return scope  # isimsiz callback: kapsam değişmez

        func_name = ctx.text(name_node)
        if not IDENTIFIER_RE.match(func_name):
            return scope

        func_id, qualname = ctx.symbol_id(scope, func_name)
        ctx.state.add_node("functions", func_id)
        ctx.state.add_relation(ctx.owner(scope), func_id, "contains")
        return _Scope(current_class=scope.current_class, current_func=func_id, qualname=qualname)

    def _handle_call(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        func_node = node.child_by_field_name("function")
        if not func_node:
            return scope

        func_text = ctx.text(func_node)

        # CommonJS: require('./x')
        if ctx.lang in JS_LANGS and func_text == "require":
            args = node.child_by_field_name("arguments")
            if args is not None and args.named_child_count == 1 and args.named_children[0].type == "string":
                target = self._js_import_target(ctx, ctx.text(args.named_children[0]))
                if target and target != ctx.file_id:
                    ctx.state.add_relation(ctx.file_id, target, "imports_file")
                    ctx.state.imports[ctx.file_id].add(target)
            return scope

        # obj.Method<T>(...) -> Method
        called = GENERIC_RE.sub("", func_text).split(".")[-1].strip()
        if IDENTIFIER_RE.match(called):
            ctx.state.pending.append((ctx.owner(scope), called, ctx.file_id, "calls", None))
        return scope

    def _handle_new(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        # JS/TS: new Foo()  ("constructor" alanı) — C#: new Foo()  ("type" alanı)
        type_node = node.child_by_field_name("constructor") or node.child_by_field_name("type")
        if type_node is None:
            return scope
        name = GENERIC_RE.sub("", ctx.text(type_node)).split(".")[-1].strip()
        if IDENTIFIER_RE.match(name):
            ctx.state.pending.append((ctx.owner(scope), name, ctx.file_id, "calls", "classes"))
        return scope

    def _handle_inherit(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        # class A extends B implements C  /  class A : B, IC
        for name in self._type_names(node, ctx):
            ctx.state.pending.append((ctx.owner(scope), name, ctx.file_id, "inherits", "classes"))
        return scope

    def _handle_type_ref(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        # x: User  /  DbSet<Product>  /  Array<Order>
        for name in self._type_names(node, ctx):
            ctx.state.pending.append((ctx.owner(scope), name, ctx.file_id, "uses", "classes"))
        return scope

    def _handle_cs_typed_decl(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        # C#: public Product Item { get; }  /  void Run(Product p)  /  Product p = ...
        if ctx.lang != "csharp":
            return scope
        type_node = node.child_by_field_name("type")
        if type_node is not None:
            for name in self._type_names(type_node, ctx):
                ctx.state.pending.append((ctx.owner(scope), name, ctx.file_id, "uses", "classes"))
        return scope

    def _handle_cs_namespace(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        name_node = node.child_by_field_name("name")
        if name_node is not None and ctx.lang == "csharp":
            ctx.state.cs_namespace.setdefault(ctx.file_id, ctx.text(name_node))
        return scope

    def _handle_cs_using(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        # using StockPilot.Domain.Entities;  (takma adlı/static using'ler de ad alanı verir)
        for child in node.named_children:
            if child.type in {"qualified_name", "identifier"} and node.child_by_field_name("name") != child:
                ctx.state.cs_usings[ctx.file_id].add(ctx.text(child))
        return scope

    @staticmethod
    def _type_names(node: Node, ctx: _FileContext) -> list[str]:
        """Bir tür ifadesindeki tüm tür adlarını toplar: Dictionary<string, User> -> [Dictionary, User]."""
        names, stack = [], [node]
        while stack:
            current = stack.pop()
            if current.type in QUALIFIED_TYPES:
                # Nitelikli adlarda (A.B.User) yalnızca son parça türün adıdır
                last = current.child_by_field_name("name")
                if last is None and current.named_child_count:
                    last = current.named_children[-1]
                if last is not None:
                    stack.append(last)
                continue
            if current.type in TYPE_NAME_NODES:
                name = ctx.text(current)
                if IDENTIFIER_RE.match(name) and name not in names:
                    names.append(name)
                continue
            stack.extend(reversed(current.named_children))
        return names

    def _handle_jsx(self, node: Node, ctx: _FileContext, scope: _Scope) -> _Scope:
        # <Header /> ve <Header>...</Header>
        name_node = node.child_by_field_name("name")
        if not name_node:
            return scope

        component = ctx.text(name_node).split(".")[-1]
        # Büyük harfle başlayanlar bileşendir; div, p gibi HTML etiketleri elenir
        if component[:1].isupper() and IDENTIFIER_RE.match(component):
            ctx.state.pending.append(
                (ctx.owner(scope), component, ctx.file_id, "renders_component", None)
            )
        return scope

    # --- İsim çözümleme ---------------------------------------------------

    def _resolve(self, state: _ParseState) -> list:
        """Kısa adla yapılan çağrıları gerçek düğüm kimliklerine bağlar.

        Öncelik: aynı dosya > içe aktarılan dosyalar > projede tek tanım.
        Hiçbirine uymayanlar (print, len, console.log, dış kütüphaneler)
        haritaya eklenmez.
        """
        class_ids = set(state.classes)
        by_file: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        by_name: dict[str, list[str]] = defaultdict(list)
        for node_id in state.classes + state.functions:
            file_id = node_id.split(SYMBOL_SEP, 1)[0]
            name = short_name(node_id)
            by_file[file_id][name].append(node_id)
            by_name[name].append(node_id)

        # C#: aynı namespace'teki ve using ile açılan namespace'lerdeki dosyalar görünür
        files_by_ns: dict[str, set] = defaultdict(set)
        for file_id, ns in state.cs_namespace.items():
            files_by_ns[ns].add(file_id)
        visible: dict[str, set] = defaultdict(set)
        for file_id, files in state.imports.items():
            visible[file_id] |= files
        for file_id, usings in state.cs_usings.items():
            for ns in usings:
                visible[file_id] |= files_by_ns.get(ns, set())
        for file_id, ns in state.cs_namespace.items():
            visible[file_id] |= files_by_ns[ns]

        relationships = [r for r in state.relations if r["target"] in state.known]
        seen = {(r["source"], r["target"], r["relation_type"]) for r in relationships}

        for source, name, file_id, relation_type, target_kind in state.pending:
            def keep(ids, target_kind=target_kind):
                if target_kind == "classes":
                    return [i for i in ids if i in class_ids]
                return list(ids)

            targets = keep(by_file.get(file_id, {}).get(name, []))
            if not targets:
                targets = keep([
                    t for other in sorted(visible.get(file_id, ()))
                    for t in by_file.get(other, {}).get(name, [])
                ])
            if not targets:
                candidates = keep(by_name.get(name, []))
                if len(candidates) == 1:
                    targets = candidates

            for target in targets or []:
                key = (source, target, relation_type)
                if target != source and key not in seen:
                    seen.add(key)
                    relationships.append(
                        {"source": source, "target": target, "relation_type": relation_type}
                    )
        return relationships

    # --- Import çözümleme -------------------------------------------------

    def _js_import_target(self, ctx: _FileContext, raw: str) -> str | None:
        """'./components/Header' gibi yolu gerçek dosyaya çevirir; bulunamazsa None."""
        import_path = raw.strip("'\"`")
        if not import_path.startswith("."):  # paket import'larını (react, vb.) atla
            return None

        base = os.path.normpath(os.path.join(os.path.dirname(ctx.file_path), import_path))
        candidates = [base]
        candidates += [base + ext for ext in JS_EXTENSIONS]
        candidates += [os.path.join(base, "index" + ext) for ext in JS_EXTENSIONS]

        for candidate in candidates:
            if candidate.endswith(JS_EXTENSIONS) and self._is_project_file(candidate, ctx.root_dir):
                return self._file_id(candidate, ctx.root_dir)
        return None  # .css, .json, görsel vb. ya da bulunamayan dosya: düğüm oluşturma

    def _python_import_targets(self, node: Node, ctx: _FileContext) -> list[str]:
        """import a.b / from .x import y ifadelerini proje içi dosyalara çevirir."""
        if node.type == "import_statement":
            modules = []
            for child in node.children_by_field_name("name"):
                if child.type == "aliased_import":
                    child = child.child_by_field_name("name")
                if child is not None:
                    modules.append(ctx.text(child))
            return [t for m in modules for t in [self._py_module_target(ctx, m, 0)] if t]

        if node.type != "import_from_statement":
            return []

        module_node = node.child_by_field_name("module_name")
        if module_node is None:
            return []

        level = 0
        module = ""
        if module_node.type == "relative_import":
            for child in module_node.named_children:
                if child.type == "import_prefix":
                    level = ctx.text(child).count(".")
                elif child.type == "dotted_name":
                    module = ctx.text(child)
        else:
            module = ctx.text(module_node)

        names = []
        for child in node.children_by_field_name("name"):
            if child.type == "aliased_import":
                child = child.child_by_field_name("name")
            if child is not None:
                names.append(ctx.text(child))

        targets = []
        module_target = self._py_module_target(ctx, module, level)
        if module_target:
            targets.append(module_target)
        # from pkg import submodul -> pkg/submodul.py
        for name in names:
            sub = f"{module}.{name}" if module else name
            sub_target = self._py_module_target(ctx, sub, level)
            if sub_target and sub_target != module_target:
                targets.append(sub_target)
        return targets

    def _py_module_target(self, ctx: _FileContext, module: str, level: int) -> str | None:
        parts = [p for p in module.split(".") if p]

        if level > 0:
            base = os.path.dirname(ctx.file_path)
            for _ in range(level - 1):
                base = os.path.dirname(base)
            bases = [base]
        else:
            if not parts:
                return None
            # Mutlak import: dosyanın klasöründen repo köküne kadar her seviyeyi dene
            # (src/ düzeni ya da "backend.app.x" gibi paket kökleri için).
            bases = []
            current = os.path.dirname(ctx.file_path)
            while True:
                bases.append(current)
                if os.path.normcase(current) == os.path.normcase(ctx.root_dir):
                    break
                parent = os.path.dirname(current)
                if parent == current:
                    break
                current = parent
            bases.reverse()  # önce repo kökü

        for base in bases:
            path = os.path.join(base, *parts)
            for candidate in (path + ".py", os.path.join(path, "__init__.py")):
                if self._is_project_file(candidate, ctx.root_dir):
                    return self._file_id(candidate, ctx.root_dir)
        return None

    # --- Küçük yardımcılar ----------------------------------------------

    @staticmethod
    def _is_project_file(path: str, root_dir: str) -> bool:
        """Dosya var mı ve repo klasörünün içinde mi? ('../../' ile dışarı çıkılamaz.)"""
        path = os.path.abspath(path)
        try:
            inside = os.path.commonpath([path, root_dir]) == root_dir
        except ValueError:  # Windows'ta farklı sürücüler
            return False
        return inside and os.path.isfile(path)

    @staticmethod
    def _function_name_node(node: Node) -> Node | None:
        name_node = node.child_by_field_name("name")
        if name_node:
            return name_node

        # const App = () => {...} ve const f = function() {...}: isim üst düğümde
        parent = node.parent
        if parent is not None and parent.type == "variable_declarator":
            return parent.child_by_field_name("name")
        return None

    @staticmethod
    def _file_id(file_path: str, root_dir: str) -> str:
        return os.path.relpath(file_path, root_dir).replace(os.sep, "/")
