"""JavaScript, JSX, TypeScript ve TSX adaptörü (aynı sınıf, üç Tree-sitter dili)."""

from __future__ import annotations

import os

import tree_sitter_javascript as tsjavascript
import tree_sitter_typescript as tstypescript
from tree_sitter import Language, Node

from backend.app.laast.adapters.base import (
    IDENTIFIER_RE,
    FileContext,
    LanguageAdapter,
    Scope,
    file_id,
    is_project_file,
)
from backend.app.laast.model import (
    LAnnotation,
    LField,
    LImport,
    LParameter,
    RefKind,
    TypeKind,
)

# import './x' çözülürken denenecek uzantılar
JS_EXTENSIONS = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")


class JavaScriptAdapter(LanguageAdapter):
    type_kinds = {
        "class_declaration": TypeKind.CLASS,
        "abstract_class_declaration": TypeKind.CLASS,
        "interface_declaration": TypeKind.INTERFACE,
        "enum_declaration": TypeKind.ENUM,
    }
    function_types = frozenset({
        "function_declaration", "method_definition", "arrow_function", "function_expression",
        "method_signature", "abstract_method_signature",
    })
    branch_types = frozenset({
        "if_statement", "for_statement", "for_in_statement", "while_statement", "do_statement",
        "catch_clause", "ternary_expression", "switch_case",
    })
    call_types = frozenset({"call_expression"})
    new_types = frozenset({"new_expression"})
    inherit_types = frozenset({"class_heritage"})
    type_ref_types = frozenset({"type_annotation", "type_arguments"})
    field_types = frozenset({"public_field_definition", "field_definition"})
    constant_types = frozenset({"variable_declarator"})  # String sql = "SELECT ..."
    qualified_types = frozenset({"member_expression", "nested_type_identifier"})
    string_types = frozenset({"string", "template_string"})

    def __init__(self, dialect: str = "javascript") -> None:
        language = {
            "javascript": lambda: tsjavascript.language(),
            "typescript": lambda: tstypescript.language_typescript(),
            "tsx": lambda: tstypescript.language_tsx(),
        }[dialect]()
        self.language = dialect
        super().__init__(Language(language))

    def register_extra_handlers(self) -> None:
        self._register({"import_statement", "export_statement"}, self.handle_import)
        self._register({"jsx_self_closing_element", "jsx_opening_element"}, self.handle_jsx)

    # --- Tanımlar ---------------------------------------------------------

    def function_name_node(self, node: Node) -> Node | None:
        name_node = node.child_by_field_name("name")
        if name_node is not None:
            return name_node
        # const App = () => {...}  ve  const f = function() {...}: isim üst düğümde
        parent = node.parent
        if parent is not None and parent.type == "variable_declarator":
            return parent.child_by_field_name("name")
        return None

    def parameters(self, node: Node, ctx: FileContext) -> list[LParameter]:
        params_node = node.child_by_field_name("parameters")
        if params_node is None:
            # x => x + 1
            single = node.child_by_field_name("parameter")
            return [LParameter(name=ctx.text(single))] if single is not None else []
        result = []
        for child in params_node.named_children:
            if child.type in {"required_parameter", "optional_parameter"}:  # TS
                name_node = child.child_by_field_name("pattern")
            elif child.type == "assignment_pattern":  # a = 1
                name_node = child.child_by_field_name("left")
            else:
                name_node = child
            if name_node is None or child.type == "comment":
                continue
            result.append(LParameter(
                name=ctx.text(name_node),
                type_names=self.type_names(child.child_by_field_name("type"), ctx),
                type_text=ctx.text(child.child_by_field_name("type")).lstrip(":").strip(),
            ))
        return result

    def fields(self, node: Node, ctx: FileContext) -> list[LField]:
        name_node = node.child_by_field_name("name") or node.child_by_field_name("property")
        if name_node is None:
            return []
        return [LField(
            name=ctx.text(name_node),
            type_names=self.type_names(node.child_by_field_name("type"), ctx),
            type_text=ctx.text(node.child_by_field_name("type")).lstrip(":").strip(),
            line=node.start_point[0] + 1,
            annotations=self.annotations(node, ctx),
        )]

    def annotations(self, node: Node, ctx: FileContext) -> list[LAnnotation]:
        """TS/Nest decorator'ları: sınıfta çocuk, metotta önceki kardeş düğümler."""
        decorators = [c for c in node.named_children if c.type == "decorator"]
        # @Controller() export class X {}: decorator export ifadesinin çocuğu
        if node.parent is not None and node.parent.type == "export_statement":
            decorators = [c for c in node.parent.named_children if c.type == "decorator"] + decorators
        if node.type == "method_definition":
            sibling = node.prev_named_sibling
            while sibling is not None and sibling.type == "decorator":
                decorators.insert(0, sibling)
                sibling = sibling.prev_named_sibling

        result = []
        for decorator in decorators:
            if not decorator.named_child_count:
                continue
            expr = decorator.named_children[0]
            if expr.type == "call_expression":
                result.append(LAnnotation(
                    name=ctx.text(expr.child_by_field_name("function")),
                    arguments=self.arguments(expr.child_by_field_name("arguments"), ctx),
                    line=decorator.start_point[0] + 1,
                ))
            else:
                result.append(LAnnotation(name=ctx.text(expr), line=decorator.start_point[0] + 1))
        return result

    # --- Kullanımlar ------------------------------------------------------

    def handle_call(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        func_node = node.child_by_field_name("function")
        # CommonJS: require('./x') bir çağrı değil, import'tur
        if func_node is not None and ctx.text(func_node) == "require":
            args = node.child_by_field_name("arguments")
            if args is not None and args.named_child_count == 1 and args.named_children[0].type == "string":
                raw = ctx.text(args.named_children[0])
                declarator = node.parent
                name = declarator.child_by_field_name("name") if declarator is not None \
                    and declarator.type == "variable_declarator" else None
                ctx.module.imports.append(LImport(
                    raw=raw.strip("'\"`"),
                    target=self._import_target(ctx, raw),
                    line=node.start_point[0] + 1,
                    alias=ctx.text(name) if name is not None and name.type == "identifier" else "",
                ))
            return scope
        return super().handle_call(node, ctx, scope)

    def handle_jsx(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        # <Header /> ve <Header>...</Header>
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return scope
        qualifier, _, component = ctx.text(name_node).rpartition(".")
        # Büyük harfle başlayanlar bileşendir; div, p gibi HTML etiketleri elenir
        if component[:1].isupper() and IDENTIFIER_RE.match(component):
            self._add_ref(scope, RefKind.RENDER, component, node, qualifier=qualifier)
        return scope

    # --- Import -----------------------------------------------------------

    def handle_import(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        # import ... from './x'  ve  export ... from './x'
        source_node = node.child_by_field_name("source")
        if source_node is not None:
            raw = ctx.text(source_node)
            clause = next((c for c in node.named_children if c.type == "import_clause"), None)
            default = next((c for c in clause.named_children if c.type == "identifier"), None) \
                if clause is not None else None
            ctx.module.imports.append(LImport(
                raw=raw.strip("'\"`"),
                target=self._import_target(ctx, raw),
                line=node.start_point[0] + 1,
                alias=ctx.text(default) if default is not None else "",  # import users from './users'
            ))
        return scope

    @staticmethod
    def _import_target(ctx: FileContext, raw: str) -> str | None:
        """'./components/Header' gibi yolu gerçek dosyaya çevirir; bulunamazsa None."""
        import_path = raw.strip("'\"`")
        if not import_path.startswith("."):  # paket import'ları (react vb.)
            return None

        base = os.path.normpath(os.path.join(os.path.dirname(ctx.file_path), import_path))
        candidates = [base]
        candidates += [base + ext for ext in JS_EXTENSIONS]
        candidates += [os.path.join(base, "index" + ext) for ext in JS_EXTENSIONS]

        for candidate in candidates:
            if candidate.endswith(JS_EXTENSIONS) and is_project_file(candidate, ctx.root_dir):
                return file_id(candidate, ctx.root_dir)
        return None  # .css, .json, görsel ya da bulunamayan dosya
