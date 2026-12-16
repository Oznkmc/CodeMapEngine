"""LAAST'ı JSON'a çevirir.

Biçim MLCPD'deki düzene benzer: proje meta verisi + dosya başına iç içe
düğüm ağacı. Boş listeler ve varsayılan değerler yer kaplamasın diye atlanır.
"""

from __future__ import annotations

import dataclasses
import json
from collections import Counter
from enum import Enum

from backend.app.laast.model import LFunction, LProject, LType, iter_containers, iter_symbols

SCHEMA_VERSION = "1.0"


# Okunabilirlik için iç içe listeler en sona
_LAST = ("imports", "references", "types", "functions")


def _default(f: dataclasses.Field):
    if f.default is not dataclasses.MISSING:
        return f.default
    if f.default_factory is not dataclasses.MISSING:
        return f.default_factory()
    return dataclasses.MISSING  # zorunlu alan: her zaman yazılır


def _compact(value):
    if dataclasses.is_dataclass(value):
        result = {}
        fields = {f.name: f for f in dataclasses.fields(value)}
        order = [n for n in fields if n not in _LAST] + [n for n in _LAST if n in fields]
        for name in order:
            raw = getattr(value, name)
            if raw == _default(fields[name]):  # varsayılan değerleri atla
                continue
            result[name] = _compact(raw)
        return result
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, list):
        return [_compact(v) for v in value]
    return value


def project_stats(project: LProject) -> dict:
    languages = Counter(m.language for m in project.modules)
    types = functions = references = annotations = 0
    for module in project.modules:
        for _, symbol in iter_symbols(module):
            if isinstance(symbol, LType):
                types += 1
            elif isinstance(symbol, LFunction):
                functions += 1
            annotations += len(symbol.annotations)
        references += sum(len(c.references) for c in iter_containers(module))
    return {
        "modules": len(project.modules),
        "languages": dict(sorted(languages.items())),
        "lines": sum(m.line_count for m in project.modules),
        "modules_with_errors": sum(m.has_errors for m in project.modules),
        "types": types,
        "functions": functions,
        "references": references,
        "annotations": annotations,
        "imports": sum(len(m.imports) for m in project.modules),
    }


def to_dict(project: LProject) -> dict:
    return {
        "schema": "laast",
        "version": SCHEMA_VERSION,
        "stats": project_stats(project),
        "modules": [_compact(m) for m in project.modules],
    }


def to_json(project: LProject, indent: int | None = 2) -> str:
    return json.dumps(to_dict(project), ensure_ascii=False, indent=indent)
