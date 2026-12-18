"""LAAST'tan düğüm öznitelikleri: satır aralığı, karmaşıklık, imza, sınıf uyumu.

Bu öznitelikler analiz sırasında graf düğümlerine yazılır ve snapshot'la
birlikte saklanır; metrikler ve değişiklik etkisi daha sonra yalnızca graftan
hesaplanabilir.

    dosya      language, lines
    sınıf      line, end_line, loc, kind, abstract, methods, fields, tcc
    fonksiyon  line, end_line, loc, kind, complexity, signature
"""

from __future__ import annotations

from itertools import combinations

from backend.app.laast.model import FunctionKind, LFunction, LProject, LType, iter_symbols

SELF_NAMES = {"this", "self"}


def _signature(func: LFunction) -> str:
    params = ", ".join(
        f"{p.type_text or ' '.join(p.type_names)} {p.name}".strip() for p in func.parameters
    )
    return f"{func.name}({params})"


def fields_used(func: LFunction, field_names: set[str]) -> set[str]:
    """Metodun eriştiği sınıf alanları: ``repo.save()``, ``this.repo.save()``,
    ``self._db.execute()``, ``_context.Orders.Add()``.

    LAAST çağrı ve tür kullanımlarını tutar, düz alan okumalarını tutmaz; bu
    yüzden erişim, alan üzerinden yapılan çağrılardan çıkarılır.
    """
    used = set()
    for ref in func.references:
        parts = [p for p in ref.qualifier.split(".") if p]
        if parts and parts[0] in SELF_NAMES:
            parts = parts[1:]
        if parts and parts[0] in field_names:
            used.add(parts[0])
    return used


def tight_class_cohesion(ltype: LType) -> float | None:
    """TCC (Bieman & Kang): en az bir ortak alana erişen metot çiftlerinin oranı.

    Kurucular sayılmaz. İkiden az metot varsa tanımsızdır (None).
    """
    field_names = {f.name for f in ltype.fields}
    methods = [f for f in ltype.functions if f.kind != FunctionKind.CONSTRUCTOR]
    if len(methods) < 2:
        return None
    usage = [fields_used(m, field_names) for m in methods]
    pairs = list(combinations(usage, 2))
    connected = sum(1 for a, b in pairs if a & b)
    return round(connected / len(pairs), 3)


def symbol_attributes(project: LProject) -> dict[str, dict]:
    """Kimlik -> öznitelikler. Aynı kimliği paylaşan aşırı yüklemeler birleştirilir."""
    attrs: dict[str, dict] = {}
    for module in project.modules:
        attrs[module.id] = {"language": module.language, "lines": module.line_count}
        for _, symbol in iter_symbols(module):
            loc = symbol.location
            entry = {"line": loc.start_line, "end_line": loc.end_line,
                     "loc": loc.end_line - loc.start_line + 1, "kind": str(symbol.kind)}
            if isinstance(symbol, LType):
                entry.update(
                    abstract=symbol.abstract,
                    methods=sum(1 for f in symbol.functions if f.kind != FunctionKind.CONSTRUCTOR),
                    fields=len(symbol.fields),
                )
                tcc = tight_class_cohesion(symbol)
                if tcc is not None:
                    entry["tcc"] = tcc
            else:
                entry.update(complexity=symbol.complexity, signature=_signature(symbol))

            previous = attrs.get(symbol.id)
            if previous is not None and "line" in previous:  # aşırı yükleme: tek düğüm
                entry["line"] = min(entry["line"], previous["line"])
                entry["end_line"] = max(entry["end_line"], previous["end_line"])
                entry["loc"] += previous["loc"]
                if "complexity" in entry:
                    entry["complexity"] += previous["complexity"]
                    entry["signature"] = f"{previous['signature']} | {entry['signature']}"
            attrs[symbol.id] = entry
    return attrs
