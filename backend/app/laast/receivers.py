"""Alıcı türüne dayalı çağrı çözümleme.

``order.getFrom()`` çağrısında ``order`` değişkeninin bildirilen türü
biliniyorsa çağrı yalnızca o türün (üst türleri ve onu geçersiz kılan alt
türleri dahil) ``getFrom`` metoduna bağlanır. Böylece görünür dosyalardaki
aynı adlı her metoda (``Gender.getName``, ``SeatClass.getCode`` ...) kenar
eklenmez.

Tür şu kaynaklardan çıkarılır:
    - yerel değişken ve parametre bildirimleri (``Order order``, ``for (Order o : xs)``)
    - içinde bulunulan sınıfın ve üst sınıflarının alanları (``private OrderRepository repo``)
    - ``this`` / ``self`` / ``super``, ``new Order()``, statik erişim (``StringUtils.x()``)
    - zincirler: dönüş türü bildirilmiş metotlar ve enum sabitleri
      (``traceKeys.getHttp().getHeaders()``, ``OrderStatus.PAID.getCode()``),
      Lombok erişimcileri için ``getX()`` -> ``x`` alanının türü

Sonuç üç türlüdür:
    - proje türleri: çağrı bu türlerde aranır; bulunamazsa kenar eklenmez
      (Lombok'un ürettiği ya da kütüphaneden kalıtılan bir metottur)
    - proje dışı tür (``RestTemplateBuilder``, ``System.out``): kenar eklenmez
    - bilinmiyor: bağlayıcı eski ada dayalı kurallara döner
"""

from __future__ import annotations

import re
from collections import defaultdict, deque

from backend.app.laast.model import (
    LFunction,
    LProject,
    LReference,
    LType,
    RefKind,
    TypeKind,
    _Container,
    iter_symbols,
)

EXTERNAL = "external"  # alıcı proje dışı bir türde

# Çıplak çağrısı (foo()) sınıf metoduna gidebilen diller; JS / Python'da
# çıplak çağrı modül düzeyindeki fonksiyondur
BARE_METHOD_CALLS = frozenset({"java", "csharp"})
SELF_NAMES = frozenset({"this", "self", "cls"})

_SEGMENT_RE = re.compile(r"^([A-Za-z_$][\w$]*)\s*(?:<[^()]*>)?\s*(\(.*\))?$", re.S)
_GETTER_RE = re.compile(r"^(?:get|is)([A-Z]\w*)$")
_OPEN, _CLOSE = "([{<", ")]}>"


def split_chain(text: str) -> list[str] | None:
    """``a.b(x.y).c`` -> ``["a", "b(x.y)", "c"]``; parantezler dengesizse None."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth < 0:
                return None
        elif ch == "." and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1
    if depth:
        return None
    parts.append(text[start:].strip())
    return parts if all(parts) else None


class TypeIndex:
    """Projedeki türler, üyeleri ve kalıtım ilişkileri."""

    def __init__(self, project: LProject, resolver) -> None:
        self.resolver = resolver
        self.types: dict[str, LType] = {}
        self.functions: dict[str, LFunction] = {}
        self.module_of: dict[str, str] = {}
        self.language: dict[str, str] = {m.id: m.language for m in project.modules}
        self.parent: dict[str, _Container] = {}
        self.methods: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        self.fields: dict[str, dict[str, str]] = defaultdict(dict)

        for module in project.modules:
            for parent, symbol in iter_symbols(module):
                self.parent[symbol.id] = parent
                self.module_of[symbol.id] = module.id
                if isinstance(symbol, LType):
                    self.types[symbol.id] = symbol
                    for f in symbol.fields:
                        if f.type_names:
                            self.fields[symbol.id][f.name] = f.type_names[0]
                else:
                    self.functions[symbol.id] = symbol
                    if isinstance(parent, LType):
                        self.methods[parent.id][symbol.name].append(symbol.id)

        # Kalıtım: tür -> üst türler; proje dışı bir üst türü olanlar ayrıca
        self.supers: dict[str, list[str]] = defaultdict(list)
        self.subs: dict[str, list[str]] = defaultdict(list)
        self.external_super: set[str] = set()
        for type_id, ltype in self.types.items():
            for ref in ltype.references:
                if ref.kind != RefKind.INHERIT:
                    continue
                found = [t for t in resolver.resolve(self.module_of[type_id], ref.name, types_only=True)
                         if t != type_id]
                if not found:
                    self.external_super.add(type_id)
                for parent_id in found:
                    if parent_id not in self.supers[type_id]:
                        self.supers[type_id].append(parent_id)
                        self.subs[parent_id].append(type_id)
        self._cache: dict[tuple[str, str], list[str] | str | None] = {}

    # --- Tür hiyerarşisi --------------------------------------------------

    def _walk(self, start: list[str], edges: dict[str, list[str]]) -> list[str]:
        seen, order, queue = set(start), list(start), deque(start)
        while queue:
            for nxt in edges.get(queue.popleft(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    order.append(nxt)
                    queue.append(nxt)
        return order

    def ancestors(self, type_ids: list[str]) -> list[str]:
        return self._walk(type_ids, self.supers)

    def descendants(self, type_ids: list[str]) -> list[str]:
        return self._walk(type_ids, self.subs)[len(type_ids):]

    def methods_named(self, type_ids: list[str], name: str) -> list[str]:
        """Türlerde ve üst türlerinde bu adlı metotlar."""
        return [m for t in self.ancestors(type_ids) for m in self.methods[t].get(name, ())]

    def has_external_super(self, type_ids: list[str]) -> bool:
        return any(t in self.external_super for t in self.ancestors(type_ids))

    def resolve_type(self, module_id: str, name: str) -> list[str] | str:
        found = self.resolver.resolve(module_id, name, types_only=True)
        return found or EXTERNAL

    def enclosing_types(self, container_id: str) -> list[str]:
        """İçinden çağrı yapılan kapsayıcının sınıfı ve dış sınıfları, içten dışa."""
        result, current = [], container_id
        while current in self.parent or current in self.types:
            if current in self.types:
                result.append(current)
            parent = self.parent.get(current)
            if parent is None:
                break
            current = parent.id
        return result

    # --- İfadelerin türü --------------------------------------------------

    def _variable_type(self, container: _Container, name: str) -> str | None:
        if isinstance(container, LFunction):
            if name in container.variables:
                return container.variables[name]
            for p in container.parameters:
                if p.name == name and p.type_names:
                    return p.type_names[0]
        return None

    def _field(self, type_ids: list[str], name: str) -> list[str] | str | None:
        """Alanın türü (alanı bildiren dosyada çözülmüş)."""
        for t in self.ancestors(type_ids):
            type_name = self.fields[t].get(name)
            if type_name:
                return self.resolve_type(self.module_of[t], type_name)
        return None

    def _call_result(self, type_ids: list[str], name: str) -> list[str] | str | None:
        """``recv.name()`` ifadesinin türü: metodun dönüş türü ya da Lombok erişimcisinin alanı."""
        for method_id in self.methods_named(type_ids, name):
            func = self.functions[method_id]
            if func.return_type:
                return self.resolve_type(self.module_of[method_id], func.return_type)
        getter = _GETTER_RE.match(name)
        if getter:
            field = getter.group(1)
            return self._field(type_ids, field[0].lower() + field[1:])
        return None

    def receiver(self, module_id: str, container: _Container, qualifier: str):
        """Niteleyicinin türü: proje tür kimlikleri, EXTERNAL ya da None (bilinmiyor)."""
        key = (container.id, qualifier)
        if key not in self._cache:
            self._cache[key] = self._evaluate(module_id, container, qualifier)
        return self._cache[key]

    def _evaluate(self, module_id: str, container: _Container, qualifier: str):
        segments = split_chain(qualifier)
        if not segments:
            return None
        enclosing = self.enclosing_types(container.id)
        current: list[str] | str | None = None
        for index, segment in enumerate(segments):
            is_new = segment.startswith("new ")
            match = _SEGMENT_RE.match(segment[4:].strip() if is_new else segment)
            if match is None:
                return None  # dizi erişimi, tür dönüşümü, lambda ...
            name, is_call = match.group(1), match.group(2) is not None
            if index == 0:
                current = self._first(module_id, container, enclosing, name, is_call, is_new)
            elif current == EXTERNAL:
                return EXTERNAL
            elif is_call:
                current = self._call_result(current, name)
            else:
                field = self._field(current, name)
                if field is not None:
                    current = field
                elif not any(self.types[t].kind == TypeKind.ENUM for t in current):
                    return None
                # enum sabiti (OrderStatus.PAID): tür değişmez
            if current is None:
                return None
        return current

    def _first(self, module_id, container, enclosing, name, is_call, is_new):
        if is_new:
            return self.resolve_type(module_id, name)
        if is_call:  # helper().run(): içinde bulunulan sınıfın metodu
            return self._call_result(enclosing[:1], name) if enclosing else None
        if name in SELF_NAMES:
            return enclosing[:1] or None
        if name == "super":
            return (self.supers.get(enclosing[0]) or EXTERNAL) if enclosing else None
        declared = self._variable_type(container, name)
        if declared:
            return self.resolve_type(module_id, declared)
        for type_id in enclosing:
            field = self._field([type_id], name)
            if field is not None:
                return field
        if name[:1].isupper():  # statik erişim: StringUtils.x(), System.out
            return self.resolve_type(module_id, name)
        return None

    # --- Çağrı hedefleri --------------------------------------------------

    def call_targets(self, module_id: str, container: _Container, ref: LReference) -> list[str] | None:
        """Türden çözülen hedefler; None: tür bilinmiyor, ada dayalı kurallar uygulanır."""
        qualifier = ref.qualifier
        if qualifier == "":
            if self.language.get(module_id) not in BARE_METHOD_CALLS:
                return None
            return self._self_call(container, ref.name, outer=True)
        if qualifier in SELF_NAMES:
            return self._self_call(container, ref.name, outer=False)

        receiver = self.receiver(module_id, container, qualifier)
        if receiver is None:
            return None
        if receiver == EXTERNAL:
            return []
        found = self.methods_named(receiver, ref.name)
        # Arayüz / üst sınıf üzerinden çağrı alt türdeki uygulamaya da gider
        found += [m for t in self.descendants(receiver) for m in self.methods[t].get(ref.name, ())]
        return list(dict.fromkeys(found))

    def _self_call(self, container: _Container, name: str, outer: bool) -> list[str] | None:
        enclosing = self.enclosing_types(container.id)
        if not enclosing:
            return None
        for type_id in enclosing if outer else enclosing[:1]:
            found = self.methods_named([type_id], name)
            if found:
                return found
            if self.has_external_super([type_id]):
                return []  # büyük olasılıkla kütüphaneden kalıtılan bir metot
        return None
