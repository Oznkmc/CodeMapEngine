"""Kural motoru: LAAST'tan yüksek seviyeli bileşenleri çıkarır.

    sunucu uç noktaları   @GetMapping("/users/{id}"), router.get("/x", ...)
    istemci çağrıları     fetch("/api/x"), restTemplate.getForObject(...)
    veri varlıkları       Pydantic modelleri, @Entity sınıfları, record'lar

Ardından her istemci çağrısını (HTTP metodu, normalleştirilmiş yol) ile bir
uç noktaya bağlar. Bu bağ dilden bağımsızdır: TypeScript ön yüzdeki bir
fetch, Python ya da Java arka uçtaki işleyiciye ulaşır.

Grafa katkısı:
    dosya     --contains-->   uç nokta
    uç nokta  --handled_by--> işleyici fonksiyon (ya da rotayı tanımlayan kapsam)
    çağıran   --calls_api-->  uç nokta
Kenarlar "bağımlı olan -> bağımlı olunan" yönündedir; işleyici değişirse
etki uç noktaya, oradan da onu çağıran istemci koduna yayılır.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field

from backend.app.components import paths
from backend.app.components.rules import Rule, default_rules
from backend.app.laast.model import (
    SYMBOL_SEP,
    LAnnotation,
    LArgument,
    LFunction,
    LModule,
    LProject,
    LReference,
    LType,
    RefKind,
    iter_containers,
    iter_symbols,
)

ANY = "ANY"
VERB_RE = re.compile(r"\b(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)\b", re.I)


@dataclass(kw_only=True)
class Endpoint:
    id: str
    method: str
    path: str
    handler: str      # işleyici fonksiyonun ya da rotayı tanımlayan kapsamın kimliği
    file: str
    framework: str
    rule: str
    line: int = 0


@dataclass(kw_only=True)
class ClientCall:
    source: str       # çağrıyı yapan fonksiyon / sınıf / dosya
    method: str
    path: str
    raw: str          # kaynaktaki yol metni
    file: str
    framework: str
    rule: str
    line: int = 0
    matches: list[str] = field(default_factory=list)  # bağlandığı uç nokta kimlikleri


@dataclass(kw_only=True)
class Components:
    endpoints: list[Endpoint] = field(default_factory=list)
    client_calls: list[ClientCall] = field(default_factory=list)
    entities: dict[str, str] = field(default_factory=dict)  # tür kimliği -> çerçeve

    def summary(self) -> dict:
        matched = sum(1 for c in self.client_calls if c.matches)
        return {
            "endpoints": [asdict(e) for e in self.endpoints],
            "client_calls": [asdict(c) for c in self.client_calls],
            "entities": [{"id": k, "framework": v} for k, v in self.entities.items()],
            "stats": {
                "endpoints": len(self.endpoints),
                "client_calls": len(self.client_calls),
                "matched_calls": matched,
                "entities": len(self.entities),
            },
        }


# --- Argümanlardan yol ve metot okuma -------------------------------------------


def _split_args(args: list[LArgument]) -> tuple[list[LArgument], dict[str, LArgument]]:
    positional = [a for a in args if a.name is None]
    named = {a.name: a for a in args if a.name}
    return positional, named


def _pick_path(rule: Rule, args: list[LArgument]) -> str | None:
    positional, named = _split_args(args)
    for spec in rule.path:
        if isinstance(spec, int):
            arg = positional[spec] if spec < len(positional) else None
        else:
            arg = named.get(spec)
        if arg is not None:
            text = paths.literal_text(arg.value, arg.is_string)
            if text is not None:
                return text
    if rule.path_pattern is not None:
        # $.ajax({ type: "post", url: "/api/x/" + id })
        m = rule.path_pattern.search(" ".join(a.value for a in args))
        if m:
            return paths.literal_text(m.group("path"), False)
    return None


def _methods(rule: Rule, matches: list[re.Match | None], args: list[LArgument]) -> list[str]:
    for m in matches:
        if m is not None and m.groupdict().get("method"):
            return [m.group("method").upper()]
    _, named = _split_args(args)
    for name in rule.method_args:
        if name in named:
            verbs = [v.upper() for v in VERB_RE.findall(named[name].value)]
            if verbs:
                return list(dict.fromkeys(verbs))
    if rule.method_pattern is not None:
        m = rule.method_pattern.search(" ".join(a.value for a in args))
        if m:
            return [m.group("method").upper()]
    return [rule.method or ANY]


def _match(pattern: re.Pattern | None, text: str) -> re.Match | None | bool:
    """Desen yoksa her şey uyar (True); varsa tam eşleşme ya da None."""
    return True if pattern is None else pattern.fullmatch(text)


def _match_call(rule: Rule, ref: LReference):
    """Kural çağrıya uyuyorsa (ad eşleşmesi, niteleyici eşleşmesi), yoksa None."""
    if ref.kind != RefKind.CALL or len(ref.arguments) < rule.min_args:
        return None
    name_m = _match(rule.call, ref.name)
    qual_m = _match(rule.qualifier, ref.qualifier)
    if not name_m or not qual_m:
        return None
    return [m for m in (name_m, qual_m) if isinstance(m, re.Match)]


# --- Motor ------------------------------------------------------------------


class ComponentDetector:
    def __init__(self, rules=None) -> None:
        rules = list(default_rules() if rules is None else rules)
        self._by = defaultdict(list)
        for rule in rules:
            for language in rule.languages:
                self._by[(rule.kind, rule.target, language)].append(rule)

    def rules(self, kind: str, target: str, language: str) -> list[Rule]:
        return self._by.get((kind, target, language), [])

    # Uç noktalar -------------------------------------------------------------

    def _annotation_prefix(self, annotations: list[LAnnotation], language: str) -> str | None:
        for ann in annotations:
            for rule in self.rules("prefix", "type", language):
                if rule.annotation is not None and rule.annotation.fullmatch(ann.name):
                    found = _pick_path(rule, ann.arguments)
                    if found is not None:
                        return found
        return None

    def _module_prefix(self, module: LModule) -> str:
        """APIRouter(prefix="/users") / Blueprint(..., url_prefix="/x")."""
        for ref in module.references:
            for rule in self.rules("prefix", "call", module.language):
                if _match_call(rule, ref) is not None:
                    found = _pick_path(rule, ref.arguments)
                    if found is not None:
                        return found
        return ""

    def _function_endpoint(self, function: LFunction, language: str):
        """Bir fonksiyonun anotasyonlarından (metotlar, yol, kural) çıkarır.

        [HttpGet] + [Route("x")] gibi birden çok anotasyon birleştirilir:
        metot birinden, yol ötekinden gelebilir.
        """
        found = []
        for ann in function.annotations:
            for rule in self.rules("endpoint", "function", language):
                m = rule.annotation.fullmatch(ann.name) if rule.annotation else None
                if m is None:
                    continue
                path = _pick_path(rule, ann.arguments)
                if path is None and rule.path_required:
                    continue
                found.append((rule, path or "", _methods(rule, [m], ann.arguments), ann.line))
        if not found:
            return None
        path = next((p for _, p, _, _ in found if p), "")
        methods = [m for _, _, ms, _ in found for m in ms if m != ANY]
        rule = next((r for r, _, ms, _ in found if ANY not in ms), found[0][0])
        return list(dict.fromkeys(methods)) or [ANY], path, rule, found[0][3]

    @staticmethod
    def _expand_placeholders(path: str, type_name: str, function_name: str) -> str:
        # ASP.NET: [Route("api/[controller]")], [Route("[action]")]
        controller = re.sub(r"Controller$", "", type_name)
        return path.replace("[controller]", controller).replace("[action]", function_name)

    def detect(self, project: LProject) -> Components:
        result = Components()
        endpoint_ids: dict[str, Endpoint] = {}

        def add_endpoint(module, method, path, handler, rule, line):
            path = paths.normalize(path)
            endpoint_id = f"{module.id}{SYMBOL_SEP}{method} {path}"
            if endpoint_id not in endpoint_ids:
                endpoint = Endpoint(id=endpoint_id, method=method, path=path, handler=handler,
                                    file=module.id, framework=rule.framework, rule=rule.id, line=line)
                endpoint_ids[endpoint_id] = endpoint
                result.endpoints.append(endpoint)

        for module in project.modules:
            language = module.language
            module_prefix = self._module_prefix(module)
            type_prefix: dict[str, str] = {}

            for parent, symbol in iter_symbols(module):
                if isinstance(symbol, LType):
                    prefix = self._annotation_prefix(symbol.annotations, language)
                    type_prefix[symbol.id] = prefix or ""
                    framework = self._entity(symbol, language)
                    if framework:
                        result.entities[symbol.id] = framework
                    continue

                endpoint = self._function_endpoint(symbol, language)
                if endpoint is None:
                    continue
                methods, path, rule, line = endpoint
                if isinstance(parent, LType):
                    prefix, type_name = type_prefix.get(parent.id, ""), parent.name
                else:
                    prefix, type_name = (module_prefix if isinstance(parent, LModule) else ""), ""
                if path.startswith("~/"):  # ASP.NET: denetleyici önekini yok say
                    prefix, path = "", path[1:]
                full = self._expand_placeholders(paths.join(prefix, path), type_name, symbol.name)
                for method in methods:
                    add_endpoint(module, method, full, symbol.id, rule, line)

            for container in iter_containers(module):
                for ref in container.references:
                    if self._call_endpoint(module, container.id, ref, add_endpoint):
                        continue
                    call = self._client_call(module, container.id, ref)
                    if call is not None:
                        result.client_calls.append(call)

        _link_calls(result)
        return result

    def _call_endpoint(self, module, container_id, ref, add_endpoint) -> bool:
        """router.get("/x", handler), app.MapGet("/x", ...)"""
        for rule in self.rules("endpoint", "call", module.language):
            groups = _match_call(rule, ref)
            if groups is None:
                continue
            path = _pick_path(rule, ref.arguments)
            if path is None or (rule.path_starts_with_slash and not path.startswith("/")):
                continue
            for method in _methods(rule, groups, ref.arguments):
                add_endpoint(module, method, path, container_id, rule, ref.line)
            return True
        return False

    def _client_call(self, module, container_id, ref) -> ClientCall | None:
        for rule in self.rules("client", "call", module.language):
            groups = _match_call(rule, ref)
            if groups is None:
                continue
            raw = _pick_path(rule, ref.arguments)
            if raw is None or not paths.looks_like_path(raw):
                continue
            return ClientCall(
                source=container_id, method=_methods(rule, groups, ref.arguments)[0],
                path=paths.normalize(raw), raw=raw, file=module.id,
                framework=rule.framework, rule=rule.id, line=ref.line,
            )
        return None

    # Veri varlıkları -----------------------------------------------------------

    def _entity(self, ltype: LType, language: str) -> str | None:
        parents = [r.name for r in ltype.references if r.kind == RefKind.INHERIT]
        for rule in self.rules("entity", "type", language):
            if rule.annotation is not None and not any(
                rule.annotation.fullmatch(a.name) for a in ltype.annotations
            ):
                continue
            if rule.inherits is not None and not any(rule.inherits.fullmatch(p) for p in parents):
                continue
            if rule.type_kind and ltype.kind not in rule.type_kind:
                continue
            return rule.framework
        return None


# --- Eşleştirme -------------------------------------------------------------


def _methods_compatible(a: str, b: str) -> bool:
    return a == b or ANY in (a, b)


def _link_calls(components: Components) -> None:
    """Her istemci çağrısını en iyi uyan uç nokta(lar)a bağlar."""
    keyed = [(e, paths.key(e.path)) for e in components.endpoints]
    for call in components.client_calls:
        call_key = paths.key(call.path)
        best, chosen = (0, 0), []
        for endpoint, endpoint_key in keyed:
            if not _methods_compatible(call.method, endpoint.method):
                continue
            score = paths.match_score(call_key, endpoint_key)
            if not score:
                continue
            # Eşitlikte yapısı daha çok uyan kazanır: /contacts/{} -> /contacts/{id}, /welcome değil
            rank = (score, paths.agreement(call_key, endpoint_key))
            if rank > best:
                best, chosen = rank, [endpoint.id]
            elif rank == best:
                chosen.append(endpoint.id)
        call.matches = chosen


def detect_components(project: LProject, rules=None) -> Components:
    return ComponentDetector(rules).detect(project)


def graph_parts(components: Components) -> tuple[list[dict], list[dict]]:
    """Grafa eklenecek uç nokta düğümleri ve kenarlar."""
    nodes = [
        {"id": e.id, "method": e.method, "path": e.path, "framework": e.framework}
        for e in components.endpoints
    ]
    edges: list[dict] = []
    seen: set[tuple[str, str, str]] = set()

    def add(source, target, relation):
        key = (source, target, relation)
        if source != target and key not in seen:
            seen.add(key)
            edges.append({"source": source, "target": target, "relation_type": relation})

    for e in components.endpoints:
        add(e.file, e.id, "contains")
        # Rota dosya düzeyindeyse (Express) işleyici dosyanın kendisidir
        add(e.id, e.handler, "handled_by")
    for call in components.client_calls:
        for endpoint_id in call.matches:
            add(call.source, endpoint_id, "calls_api")
    return nodes, edges
