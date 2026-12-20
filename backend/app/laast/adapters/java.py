from __future__ import annotations

import tree_sitter_java as tsjava
from tree_sitter import Language, Node

from backend.app.laast.adapters.base import GENERIC_RE, FileContext, LanguageAdapter, Scope
from backend.app.laast.model import (
    LAnnotation,
    LArgument,
    LField,
    LImport,
    LParameter,
    LType,
    TypeKind,
)

NAME_TYPES = frozenset({"scoped_identifier", "identifier"})


class JavaAdapter(LanguageAdapter):
    language = "java"

    type_kinds = {
        "class_declaration": TypeKind.CLASS,
        "interface_declaration": TypeKind.INTERFACE,
        "annotation_type_declaration": TypeKind.INTERFACE,
        "enum_declaration": TypeKind.ENUM,
        "record_declaration": TypeKind.RECORD,
    }
    function_types = frozenset({
        "method_declaration", "constructor_declaration", "compact_constructor_declaration",
    })
    constructor_types = frozenset({"constructor_declaration", "compact_constructor_declaration"})
    branch_types = frozenset({
        "if_statement", "for_statement", "enhanced_for_statement", "while_statement", "do_statement",
        "catch_clause", "ternary_expression", "switch_label", "switch_rule",
    })
    call_types = frozenset({"method_invocation"})
    new_types = frozenset({"object_creation_expression"})
    # class A extends B implements C  /  interface I extends J
    inherit_types = frozenset({"superclass", "super_interfaces", "extends_interfaces"})
    type_ref_types = frozenset({"type_arguments"})
    # Order o;  void run(Order o)  /  private Order order;
    typed_decl_types = frozenset({
        "field_declaration", "local_variable_declaration", "formal_parameter",
        "enhanced_for_statement",  # for (Order o : list)
    })
    field_types = frozenset({"field_declaration"})
    constant_types = frozenset({"variable_declarator"})  # String sql = "SELECT ..."
    qualified_types = frozenset({"scoped_type_identifier", "scoped_identifier"})
    string_types = frozenset({"string_literal", "text_block"})

    def __init__(self) -> None:
        super().__init__(Language(tsjava.language()))

    def register_extra_handlers(self) -> None:
        self._register({"package_declaration"}, self.handle_package)
        self._register({"import_declaration"}, self.handle_import)

    # --- Tanımlar ---------------------------------------------------------

    def on_type(self, node: Node, ctx: FileContext, ltype: LType) -> None:
        # record Money(BigDecimal amount, String currency): bileşenler alandır
        if node.type == "record_declaration":
            for param in self.parameters(node, ctx):
                ltype.fields.append(LField(name=param.name, type_names=param.type_names,
                                           line=ltype.location.start_line))

    def return_type_node(self, node: Node) -> Node | None:
        return node.child_by_field_name("type") if node.type == "method_declaration" else None

    def parameters(self, node: Node, ctx: FileContext) -> list[LParameter]:
        params_node = node.child_by_field_name("parameters")
        if params_node is None:
            return []
        result = []
        for p in params_node.named_children:
            if p.type == "formal_parameter":
                name_node = p.child_by_field_name("name")
            elif p.type == "spread_parameter":  # String... args
                declarator = next((c for c in p.named_children if c.type == "variable_declarator"), None)
                name_node = declarator.child_by_field_name("name") if declarator else None
            else:
                continue
            if name_node is not None:
                type_node = p.child_by_field_name("type") or next(
                    (c for c in p.named_children if c.type not in {"modifiers", "variable_declarator"}),
                    None,
                )
                result.append(LParameter(name=ctx.text(name_node),
                                         type_names=self.type_names(type_node, ctx),
                                         type_text=ctx.text(type_node)))
        return result

    def fields(self, node: Node, ctx: FileContext) -> list[LField]:
        type_node = node.child_by_field_name("type")
        type_names = self.type_names(type_node, ctx)
        annotations = self.annotations(node, ctx)
        modifiers = next((c for c in node.named_children if c.type == "modifiers"), None)
        static = modifiers is not None and any(c.type == "static" for c in modifiers.children)
        result = []
        for d in node.children_by_field_name("declarator"):
            value_node = d.child_by_field_name("value")
            result.append(LField(
                name=ctx.text(d.child_by_field_name("name")), type_names=type_names,
                type_text=ctx.text(type_node), line=node.start_point[0] + 1,
                annotations=annotations, static=static,
                value=self.argument(value_node, ctx)
                if value_node is not None and value_node.type in self.string_types else None,
            ))
        return result

    def annotations(self, node: Node, ctx: FileContext) -> list[LAnnotation]:
        modifiers = next((c for c in node.named_children if c.type == "modifiers"), None)
        if modifiers is None:
            return []
        result = []
        for ann in modifiers.named_children:
            if ann.type not in {"annotation", "marker_annotation"}:
                continue
            result.append(LAnnotation(
                name=ctx.text(ann.child_by_field_name("name")),
                arguments=self.arguments(ann.child_by_field_name("arguments"), ctx),
                line=ann.start_point[0] + 1,
            ))
        return result

    def argument(self, node: Node, ctx: FileContext) -> LArgument:
        if node.type == "element_value_pair":  # @GetMapping(value = "/x")
            value = self.argument(node.child_by_field_name("value"), ctx)
            value.name = ctx.text(node.child_by_field_name("key"))
            return value
        return super().argument(node, ctx)

    # --- Kullanımlar ------------------------------------------------------

    def callee(self, node: Node, ctx: FileContext) -> tuple[str, str] | None:
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return None
        return ctx.text(node.child_by_field_name("object")), GENERIC_RE.sub("", ctx.text(name_node))

    # --- Paket ve import --------------------------------------------------

    def handle_package(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        name = next((c for c in node.named_children if c.type in NAME_TYPES), None)
        if name is not None and ctx.module.namespace is None:
            ctx.module.namespace = ctx.text(name)
        return scope

    def handle_import(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        """import a.b.C;  import a.b.*;  import static a.b.C.m;

        Paketi görünür ad alanlarına ekler; "a.b.C" bağlayıcıda C'yi
        tanımlayan dosyaya çözülür.
        """
        name_node = next((c for c in node.named_children if c.type in NAME_TYPES), None)
        if name_node is None:
            return scope
        is_static = any(c.type == "static" for c in node.children)
        is_wildcard = any(c.type == "asterisk" for c in node.named_children)
        parts = ctx.text(name_node).split(".")

        if is_wildcard and not is_static:      # import a.b.*
            package = ".".join(parts)
            raw = package + ".*"
        else:
            # import a.b.C  /  import static a.b.C.m  /  import static a.b.C.*
            type_parts = parts[:-1] if is_static and not is_wildcard else parts
            package = ".".join(type_parts[:-1])
            raw = ".".join(type_parts)
        if package and package not in ctx.module.visible_namespaces:
            ctx.module.visible_namespaces.append(package)

        ctx.module.imports.append(LImport(raw=raw, line=node.start_point[0] + 1))
        return scope
