from __future__ import annotations

import os

import tree_sitter_python as tspython
from tree_sitter import Language, Node

from backend.app.laast.adapters.base import (
    FileContext,
    LanguageAdapter,
    Scope,
    file_id,
    is_project_file,
)
from backend.app.laast.model import (
    LAnnotation,
    LArgument,
    LField,
    LImport,
    LParameter,
    LReference,
    LType,
    RefKind,
    TypeKind,
)

# Bu sınıflardan türeyenler soyut sayılır (paket soyutluğu metriği için)
ABSTRACT_BASES = {"ABC", "Protocol"}


class PythonAdapter(LanguageAdapter):
    language = "python"

    type_kinds = {"class_definition": TypeKind.CLASS}
    function_types = frozenset({"function_definition"})
    branch_types = frozenset({
        "if_statement", "elif_clause", "for_statement", "while_statement", "except_clause",
        "conditional_expression", "for_in_clause", "if_clause", "case_clause",
    })
    boolean_operators = frozenset({"and", "or"})
    call_types = frozenset({"call"})
    type_ref_types = frozenset({"type"})  # x: User, -> List[Order]
    field_types = frozenset({"expression_statement"})  # sınıf gövdesinde  x: int = 0
    constant_types = frozenset({"assignment"})             # fonksiyonda  sql = "SELECT ..."
    qualified_types = frozenset({"attribute"})  # models.User -> User
    string_types = frozenset({"string", "concatenated_string"})

    def __init__(self) -> None:
        super().__init__(Language(tspython.language()))

    def register_extra_handlers(self) -> None:
        self._register({"import_statement", "import_from_statement"}, self.handle_import)

    # --- Tanımlar ---------------------------------------------------------

    def on_type(self, node: Node, ctx: FileContext, ltype: LType) -> None:
        # class A(B, metaclass=M): B kalıtımdır, anahtar kelimeli argümanlar değil
        superclasses = node.child_by_field_name("superclasses")
        if superclasses is None:
            return
        for child in superclasses.named_children:
            if child.type in {"identifier", "attribute"}:
                for name in self.type_names(child, ctx):
                    ltype.references.append(
                        LReference(kind=RefKind.INHERIT, name=name, line=child.start_point[0] + 1)
                    )
                    if name in ABSTRACT_BASES:
                        ltype.abstract = True
            elif child.type == "keyword_argument" and "ABCMeta" in ctx.text(child):
                ltype.abstract = True

    def annotations(self, node: Node, ctx: FileContext) -> list[LAnnotation]:
        parent = node.parent
        if parent is None or parent.type != "decorated_definition":
            return []
        result = []
        for decorator in parent.named_children:
            if decorator.type != "decorator" or not decorator.named_child_count:
                continue
            expr = decorator.named_children[0]
            if expr.type == "call":
                result.append(LAnnotation(
                    name=ctx.text(expr.child_by_field_name("function")),
                    arguments=self.arguments(expr.child_by_field_name("arguments"), ctx),
                    line=decorator.start_point[0] + 1,
                ))
            else:
                result.append(LAnnotation(name=ctx.text(expr), line=decorator.start_point[0] + 1))
        return result

    def parameters(self, node: Node, ctx: FileContext) -> list[LParameter]:
        params_node = node.child_by_field_name("parameters")
        if params_node is None:
            return []
        result = []
        for child in params_node.named_children:
            name_node = child.child_by_field_name("name")
            if name_node is None:
                name_node = next((c for c in child.named_children if c.type == "identifier"), None)
            if child.type == "identifier":
                name_node = child
            if name_node is None:
                continue
            result.append(LParameter(
                name=ctx.text(name_node),
                type_names=self.type_names(child.child_by_field_name("type"), ctx),
                type_text=ctx.text(child.child_by_field_name("type")).lstrip(":").strip(),
            ))
        return result

    def fields(self, node: Node, ctx: FileContext) -> list[LField]:
        # Sınıf gövdesinde: name = ...  /  name: Type  /  name: Type = ...
        if not node.named_child_count or node.named_children[0].type != "assignment":
            return []
        assignment = node.named_children[0]
        left = assignment.child_by_field_name("left")
        if left is None or left.type != "identifier":
            return []
        result = LField(
            name=ctx.text(left),
            type_names=self.type_names(assignment.child_by_field_name("type"), ctx),
            line=node.start_point[0] + 1,
        )
        right = assignment.child_by_field_name("right")
        if right is not None and right.type == "call":
            result.initializer = LAnnotation(
                name=ctx.text(right.child_by_field_name("function")),
                arguments=self.arguments(right.child_by_field_name("arguments"), ctx),
                line=result.line,
            )
        elif right is not None and right.type in self.string_types:
            result.value = self.argument(right, ctx)
        return [result]

    def constant_parts(self, node: Node) -> tuple[Node | None, Node | None]:
        return node.child_by_field_name("left"), node.child_by_field_name("right")

    def argument(self, node: Node, ctx: FileContext) -> LArgument:
        if node.type == "keyword_argument":
            value = self.argument(node.child_by_field_name("value"), ctx)
            value.name = ctx.text(node.child_by_field_name("name"))
            return value
        return super().argument(node, ctx)

    # --- Import -----------------------------------------------------------

    def handle_import(self, node: Node, ctx: FileContext, scope: Scope) -> Scope:
        """import a.b  /  from .x import y  ifadelerini proje içi dosyalara çevirir."""
        line = node.start_point[0] + 1
        if node.type == "import_statement":
            for module in self._names(node, ctx):
                target = self._module_target(ctx, module, 0)
                ctx.module.imports.append(LImport(raw=module, target=target, line=line))
            return scope

        module_node = node.child_by_field_name("module_name")
        if module_node is None:
            return scope

        level, module = 0, ""
        if module_node.type == "relative_import":
            for child in module_node.named_children:
                if child.type == "import_prefix":
                    level = ctx.text(child).count(".")
                elif child.type == "dotted_name":
                    module = ctx.text(child)
        else:
            module = ctx.text(module_node)

        raw = "." * level + module
        targets = []
        module_target = self._module_target(ctx, module, level)
        if module_target:
            targets.append(module_target)
        # from pkg import submodul -> pkg/submodul.py
        for name in self._names(node, ctx):
            sub = f"{module}.{name}" if module else name
            sub_target = self._module_target(ctx, sub, level)
            if sub_target and sub_target not in targets:
                targets.append(sub_target)

        if not targets:
            ctx.module.imports.append(LImport(raw=raw, line=line))
        for target in targets:
            ctx.module.imports.append(LImport(raw=raw, target=target, line=line))
        return scope

    @staticmethod
    def _names(node: Node, ctx: FileContext) -> list[str]:
        names = []
        for child in node.children_by_field_name("name"):
            if child.type == "aliased_import":
                child = child.child_by_field_name("name")
            if child is not None:
                names.append(ctx.text(child))
        return names

    @staticmethod
    def _module_target(ctx: FileContext, module: str, level: int) -> str | None:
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
                if is_project_file(candidate, ctx.root_dir):
                    return file_id(candidate, ctx.root_dir)
        return None
