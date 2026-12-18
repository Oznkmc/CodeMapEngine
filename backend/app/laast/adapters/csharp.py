from __future__ import annotations

import tree_sitter_c_sharp as tscsharp
from tree_sitter import Language, Node

from backend.app.laast.adapters.base import FileContext, LanguageAdapter, Scope
from backend.app.laast.model import (
    LAnnotation,
    LArgument,
    LField,
    LImport,
    LParameter,
    TypeKind,
)


class CSharpAdapter(LanguageAdapter):
    language = "csharp"

    type_kinds = {
        "class_declaration": TypeKind.CLASS,
        "interface_declaration": TypeKind.INTERFACE,
        "enum_declaration": TypeKind.ENUM,
        "record_declaration": TypeKind.RECORD,
        "struct_declaration": TypeKind.STRUCT,
    }
    function_types = frozenset({"method_declaration", "constructor_declaration", "local_function_statement"})
    constructor_types = frozenset({"constructor_declaration"})
    branch_types = frozenset({
        "if_statement", "for_statement", "foreach_statement", "while_statement", "do_statement",
        "catch_clause", "conditional_expression", "switch_section", "switch_expression_arm",
    })
    call_types = frozenset({"invocation_expression"})
    new_types = frozenset({"object_creation_expression"})
    inherit_types = frozenset({"base_list"})
    type_ref_types = frozenset({"type_argument_list"})
    # public Product Item { get; }  /  void Run(Product p)  /  Product p = ...
    typed_decl_types = frozenset({"property_declaration", "parameter", "variable_declaration"})
    field_types = frozenset({"property_declaration", "field_declaration"})
    constant_types = frozenset({"variable_declarator"})  # String sql = "SELECT ..."
    qualified_types = frozenset({"qualified_name", "member_expression", "nested_type_identifier"})
    string_types = frozenset({
        "string_literal", "verbatim_string_literal", "raw_string_literal",
        "interpolated_string_expression",
    })

    def __init__(self) -> None:
        super().__init__(Language(tscsharp.language()))

    def register_extra_handlers(self) -> None:
        self._register({"namespace_declaration", "file_scoped_namespace_declaration"}, self.handle_namespace)
        self._register({"using_directive"}, self.handle_using)

    # --- Tanımlar ---------------------------------------------------------

    def return_type_node(self, node: Node) -> Node | None:
        # method: "returns" alanı, yerel fonksiyon: "type" alanı
        return node.child_by_field_name("returns") or node.child_by_field_name("type")

    def parameters(self, node: Node, ctx: FileContext) -> list[LParameter]:
        params_node = node.child_by_field_name("parameters")
        if params_node is None:
            return []
        return [
            LParameter(
                name=ctx.text(p.child_by_field_name("name")),
                type_names=self.type_names(p.child_by_field_name("type"), ctx),
                type_text=ctx.text(p.child_by_field_name("type")),
            )
            for p in params_node.named_children
            if p.type == "parameter"
        ]

    def fields(self, node: Node, ctx: FileContext) -> list[LField]:
        line = node.start_point[0] + 1
        annotations = self.annotations(node, ctx)
        static = any(c.type == "modifier" and ctx.text(c) == "static" for c in node.named_children)
        if node.type == "property_declaration":
            return [LField(
                name=ctx.text(node.child_by_field_name("name")),
                type_names=self.type_names(node.child_by_field_name("type"), ctx),
                type_text=ctx.text(node.child_by_field_name("type")),
                line=line, annotations=annotations, static=static,
            )]
        # field_declaration -> variable_declaration -> variable_declarator(lar)
        decl = next((c for c in node.named_children if c.type == "variable_declaration"), None)
        if decl is None:
            return []
        type_names = self.type_names(decl.child_by_field_name("type"), ctx)
        type_text = ctx.text(decl.child_by_field_name("type"))
        return [
            LField(name=ctx.text(d.child_by_field_name("name") or d.named_children[0]),
                   type_names=type_names, type_text=type_text, line=line,
                   annotations=annotations, static=static)
            for d in decl.named_children
            if d.type == "variable_declarator" and d.named_child_count
        ]

    def constant_parts(self, node: Node) -> tuple[Node | None, Node | None]:
        # var sql = "SELECT ...": değer alan adı taşımaz, "=" işaretinden sonra gelir
        name = node.child_by_field_name("name")
        values = [c for c in node.named_children if c != name]
        return name, values[-1] if values and node.child_count > 2 else None

    def annotations(self, node: Node, ctx: FileContext) -> list[LAnnotation]:
        result = []
        for attr_list in node.named_children:
            if attr_list.type != "attribute_list":
                continue
            for attr in attr_list.named_children:
                if attr.type != "attribute":
                    continue
                args_node = next(
                    (c for c in attr.named_children if c.type == "attribute_argument_list"), None
                )
                result.append(LAnnotation(
                    name=ctx.text(attr.child_by_field_name("name")),
                    arguments=self.arguments(args_node, ctx),
                    line=attr.start_point[0] + 1,
                ))
        return result

    def argument(self, node: Node, ctx: FileContext) -> LArgument:
        # attribute_argument: [Name =] ifade   /   argument: [ad:] [ref] ifade
        if node.type in {"attribute_argument", "argument"}:
            name_node = node.child_by_field_name("name")
            values = [c for c in node.named_children if c != name_node]
            if not values:
                return LArgument(value=ctx.text(node))
            value = self.argument(values[-1], ctx)
            value.name = ctx.text(name_node) if name_node is not None else None
            return value
        return super().argument(node, ctx)

    # --- Ad alanları ------------------------------------------------------

    def handle_namespace(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        name_node = node.child_by_field_name("name")
        if name_node is not None and ctx.module.namespace is None:
            ctx.module.namespace = ctx.text(name_node)
        return scope

    def handle_using(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        # using Shop.Domain;  (takma adlı/static using'ler de ad alanı verir)
        alias = node.child_by_field_name("name")
        for child in node.named_children:
            if child.type in {"qualified_name", "identifier"} and child != alias:
                namespace = ctx.text(child)
                if namespace not in ctx.module.visible_namespaces:
                    ctx.module.visible_namespaces.append(namespace)
                ctx.module.imports.append(LImport(raw=namespace, line=node.start_point[0] + 1))
        return scope
