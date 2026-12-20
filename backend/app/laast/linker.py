"""LAAST -> graf düğümleri ve ilişkileri.

Bağlayıcı yalnızca LAAST şemasını görür; kaynak dilin ne olduğunu bilmez.
Kısa adla yapılan kullanımları (LReference) gerçek düğüm kimliklerine bağlar.

Çözümleme önceliği:
    1. aynı dosyadaki tanım
    2. görünür dosyalardaki tanım (import edilen dosyalar, aynı/açılan ad alanları)
    3. projede, aynı dil ailesinde o ada sahip tek bir tanım varsa o
       (TypeScript'teki axios.get, Java'daki bir get metoduna bağlanmaz; diller
       arası bağlar yalnızca bileşen katmanının calls_api kenarlarıyla kurulur).
Kural 2 ve 3'te test dosyalarındaki tanımlar yalnızca test kodundan yapılan
kullanımlara aday olur: üretim kodundaki request.getHeader() bir test
sınıfının sahte getHeader metoduna bağlanmaz.
Hiçbirine uymayanlar (print, len, console.log, dış kütüphaneler) grafa eklenmez.

Koleksiyonların ve standart kütüphanenin çok yaygın metot adları (``get``,
``append``, ``split`` …) başka bir nesne üzerinden çağrıldığında çözülmez:
``config.get("x")`` neredeyse her zaman bir sözlüktür; projede tek bir
``get`` metodu var diye ona bağlanırsa o dosya yüzlerce yerden "kullanılıyor"
görünür. Niteleyici bilinen bir sınıfın adıysa (``Settings.get()``) çözülür.

Başka bir nesne üzerinden yapılan çağrı (``service.create()``) çağıranın
kendisine çözülmez: denetleyicideki ``create`` metodu servisin aynı adlı
metodunu çağırdığında aynı dosyadaki tanım yerine servisinki bulunur.

Çağrılarda önce alıcının türüne bakılır (``receivers.TypeIndex``): ``order``
değişkeni ``Order`` türündeyse ``order.getFrom()`` yalnızca ``Order``'ın
(ve üst / alt türlerinin) ``getFrom`` metoduna bağlanır; tür proje dışındaysa
(``RestTemplateBuilder.build()``) hiç bağlanmaz. Yukarıdaki ada dayalı kurallar
yalnızca türü çıkarılamayan çağrılarda uygulanır.
"""

from __future__ import annotations

import re
from collections import defaultdict

from backend.app.laast.model import (
    SYMBOL_SEP,
    LProject,
    LType,
    RefKind,
    iter_containers,
    iter_symbols,
)
from backend.app.laast.receivers import TypeIndex

# Birbirini doğrudan çağırabilen diller
LANGUAGE_FAMILY = {"javascript": "js", "typescript": "js", "tsx": "js"}

# Nesnenin kendisini gösteren niteleyiciler: this.run() çağıranın sınıfında aranır
SELF_QUALIFIERS = {"", "this", "self", "cls"}

# Türü bilinmeyen bir nesne üzerinden çağrıldığında çözülmeyen adlar
GENERIC_METHODS = frozenset({
    # koleksiyonlar
    "get", "set", "put", "add", "remove", "pop", "append", "extend", "insert", "clear", "copy",
    "keys", "values", "items", "setdefault", "push", "shift", "unshift", "slice", "splice",
    "map", "filter", "reduce", "forEach", "some", "every", "includes", "indexOf",
    "sort", "reverse", "contains", "containsKey", "isEmpty", "size", "length", "has",
    # "find", "update", "save", "delete", "index" bilinçli olarak yok: depo / servis
    # metotlarında da çok kullanılıyor (orderRepository.find)
    # metin
    "join", "split", "replace", "strip", "trim", "format", "startswith", "endswith", "startsWith",
    "endsWith", "lower", "upper", "toLowerCase", "toUpperCase", "encode", "decode", "toString",
    "equals", "hashCode", "substring",
    # akış, söz, günlük, dosya
    "then", "catch", "finally", "log", "debug", "info", "warn", "warning", "error",
    "read", "write", "close", "open", "next", "emit", "on", "apply", "call", "bind",
})

_TEST_DIRS = {"test", "tests", "__tests__", "spec", "specs", "testing"}
_TEST_FILE_RE = re.compile(
    r"(^test_.*\.py$|_test\.py$|Tests?\.(java|cs|kt)$|\.(test|spec)\.[jt]sx?$|^conftest\.py$)"
)


def is_test_file(file_id: str) -> bool:
    """src/test/..., tests/..., *Test.java, test_*.py, *.spec.ts ..."""
    *dirs, name = file_id.split("/")
    return bool(_TEST_DIRS.intersection(dirs)) or bool(_TEST_FILE_RE.search(name))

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
    resolver = NameResolver(project, classes, functions, module_imports)
    types = TypeIndex(project, resolver)
    for module in project.modules:
        for container in iter_containers(module):
            for ref in container.references:
                if ref.kind == RefKind.CALL:
                    typed = types.call_targets(module.id, container, ref)
                    if typed is not None:  # alıcının türü biliniyor
                        for target in typed:
                            add_edge(container.id, target, "calls")
                        continue
                    if _generic_call(ref.qualifier, ref.name, resolver):
                        continue
                relation_type, types_only = RELATION_FOR[ref.kind]
                exclude = container.id if ref.qualifier not in SELF_QUALIFIERS else None
                for target in resolver.resolve(module.id, ref.name, types_only=types_only,
                                               exclude=exclude):
                    add_edge(container.id, target, relation_type)

    return {"files": files, "classes": classes, "functions": functions}, edges


def _generic_call(qualifier: str, name: str, resolver: NameResolver) -> bool:
    """``data.get()`` gibi türü bilinmeyen bir nesne üzerinden yaygın bir metot çağrısı mı?"""
    if name not in GENERIC_METHODS or qualifier in SELF_QUALIFIERS:
        return False
    owner = qualifier.rsplit(".", 1)[-1]
    return owner not in resolver.class_names


class NameResolver:
    """Bir dosyada kısa adla anılan sembolü gerçek kimliklere çevirir.

    Bağlayıcı ve veritabanı katmanı (depo -> varlık, DbSet<Order> -> Order)
    aynı görünürlük kurallarını kullanır.
    """

    def __init__(self, project: LProject, classes: list[str] | None = None,
                 functions: list[str] | None = None,
                 module_imports: dict[str, list[str]] | None = None) -> None:
        if classes is None or functions is None:
            classes, functions = [], []
            for module in project.modules:
                for _, symbol in iter_symbols(module):
                    (classes if isinstance(symbol, LType) else functions).append(symbol.id)
        if module_imports is None:
            module_imports = _resolve_imports(project)
        self.class_ids = set(classes)
        self.class_names = {short_name(c) for c in classes}
        self.by_file: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        self.by_name: dict[str, list[str]] = defaultdict(list)
        for node_id in classes + functions:
            fid = node_id.split(SYMBOL_SEP, 1)[0]
            name = short_name(node_id)
            self.by_file[fid][name].append(node_id)
            self.by_name[name].append(node_id)
        self.visible = _visible_files(project, module_imports)
        self.family = {m.id: LANGUAGE_FAMILY.get(m.language, m.language) for m in project.modules}
        self.tests = {m.id for m in project.modules if is_test_file(m.id)}

    def resolve(self, module_id: str, name: str, types_only: bool = True,
                exclude: str | None = None) -> list[str]:
        """``exclude``: aday sayılmayacak kimlik (başka nesne üzerinden çağıran metot)."""
        def keep(ids):
            return [i for i in ids if (not types_only or i in self.class_ids) and i != exclude]

        targets = keep(self.by_file.get(module_id, {}).get(name, []))
        from_test = module_id in self.tests
        if not targets:
            targets = keep([
                t for other in sorted(self.visible.get(module_id, ()))
                if from_test or other not in self.tests  # Java: src/test aynı paketi paylaşır
                for t in self.by_file.get(other, {}).get(name, [])
            ])
        if not targets:
            family = self.family.get(module_id)
            candidates = [
                c for c in keep(self.by_name.get(name, []))
                if self.family.get(fid := c.split(SYMBOL_SEP, 1)[0]) == family
                and (from_test or fid not in self.tests)
            ]
            if len(candidates) == 1:
                targets = candidates
        return targets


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
