"""LAAST -> graf düğümleri ve ilişkileri.

Bağlayıcı yalnızca LAAST şemasını görür; kaynak dilin ne olduğunu bilmez.
Kısa adla yapılan kullanımları (LReference) gerçek düğüm kimliklerine bağlar.

Çözümleme önceliği:
    1. aynı dosyadaki tanım
    2. görünür dosyalardaki tanım (import edilen dosyalar, aynı/açılan ad alanları)
    3. projede o ada sahip tek bir tanım varsa o
Hiçbirine uymayanlar (print, len, console.log, dış kütüphaneler) grafa eklenmez.
"""

from __future__ import annotations

from collections import defaultdict

from backend.app.laast.model import (
    SYMBOL_SEP,
    LProject,
    LType,
    RefKind,
    iter_containers,
    iter_symbols,
)

# Referans türü -> (graf ilişkisi, hedef yalnızca tür olabilir mi?)
RELATION_FOR = {
    RefKind.CALL: ("calls", False),
    RefKind.INSTANTIATE: ("calls", True),
    RefKind.INHERIT: ("inherits", True),
    RefKind.TYPE_USE: ("uses", True),
    RefKind.RENDER: ("renders_component", False),
}


def short_name(node_id: str) -> str:
    """'a/b.py::Service.run' -> 'run'; dosya kimliğini olduğu gibi döndürür."""
    if SYMBOL_SEP not in node_id:
        return node_id
    return node_id.split(SYMBOL_SEP, 1)[1].split(".")[-1]


def link(project: LProject) -> tuple[dict, list]:
    """Dönüş: ({"files": [...], "classes": [...], "functions": [...]}, ilişkiler)"""
    files: list[str] = []
    classes: list[str] = []
    functions: list[str] = []
    known: set[str] = set()

    edges: list[dict] = []
    seen: set[tuple[str, str, str]] = set()

    def add_edge(source: str, target: str, relation_type: str) -> None:
        key = (source, target, relation_type)
        if source != target and key not in seen:
            seen.add(key)
            edges.append({"source": source, "target": target, "relation_type": relation_type})

    # 1) Düğümler ve "içerir" ilişkileri
    contains: list[tuple[str, str]] = []
    for module in project.modules:
        if module.id not in known:
            known.add(module.id)
            files.append(module.id)
        for parent, symbol in iter_symbols(module):
            if symbol.id not in known:
                known.add(symbol.id)
                (classes if isinstance(symbol, LType) else functions).append(symbol.id)
            contains.append((parent.id, symbol.id))

    # 2) Dosya içe aktarmaları
    module_imports = _resolve_imports(project)
    for module in project.modules:
        for target in module_imports[module.id]:
            if target in known:
                add_edge(module.id, target, "imports_file")
    for parent_id, symbol_id in contains:
        add_edge(parent_id, symbol_id, "contains")

    # 3) Kısa adla yapılan kullanımları çöz
    class_ids = set(classes)
    by_file: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    by_name: dict[str, list[str]] = defaultdict(list)
    for node_id in classes + functions:
        fid = node_id.split(SYMBOL_SEP, 1)[0]
        name = short_name(node_id)
        by_file[fid][name].append(node_id)
        by_name[name].append(node_id)

    visible = _visible_files(project, module_imports)

    for module in project.modules:
        for container in iter_containers(module):
            for ref in container.references:
                relation_type, types_only = RELATION_FOR[ref.kind]

                def keep(ids, types_only=types_only):
                    return [i for i in ids if i in class_ids] if types_only else list(ids)

                targets = keep(by_file.get(module.id, {}).get(ref.name, []))
                if not targets:
                    targets = keep([
                        t for other in sorted(visible.get(module.id, ()))
                        for t in by_file.get(other, {}).get(ref.name, [])
                    ])
                if not targets:
                    candidates = keep(by_name.get(ref.name, []))
                    if len(candidates) == 1:
                        targets = candidates

                for target in targets:
                    add_edge(container.id, target, relation_type)

    return {"files": files, "classes": classes, "functions": functions}, edges


def _resolve_imports(project: LProject) -> dict[str, list[str]]:
    """Her dosyanın içe aktardığı proje dosyaları.

    Adaptörün çözdüğü hedeflere ek olarak "ad.alanı.Tür" biçimindeki import'lar
    (Java: import com.shop.domain.Order) o türü tanımlayan dosyaya bağlanır.
    """
    type_files: dict[tuple[str, str], list[str]] = defaultdict(list)
    for module in project.modules:
        if module.namespace:
            for ltype in module.types:
                type_files[(module.namespace, ltype.name)].append(module.id)

    result: dict[str, list[str]] = defaultdict(list)
    for module in project.modules:
        targets = result[module.id]
        for imp in module.imports:
            if imp.target:
                found = [imp.target]
            else:
                namespace, _, name = imp.raw.rpartition(".")
                found = type_files.get((namespace, name), [])
            for target in found:
                if target != module.id and target not in targets:
                    targets.append(target)
    return result


def _visible_files(project: LProject, module_imports: dict[str, list[str]]) -> dict[str, set[str]]:
    """Bir dosyadan kısa adla erişilebilen diğer dosyalar."""
    files_by_ns: dict[str, set[str]] = defaultdict(set)
    for module in project.modules:
        if module.namespace:
            files_by_ns[module.namespace].add(module.id)

    visible: dict[str, set[str]] = defaultdict(set)
    for module in project.modules:
        files = visible[module.id]
        files |= set(module_imports.get(module.id, ()))
        for namespace in module.visible_namespaces:  # using / import edilen paketler
            files |= files_by_ns.get(namespace, set())
        if module.namespace:  # aynı ad alanı / paket
            files |= files_by_ns[module.namespace]
    return visible
