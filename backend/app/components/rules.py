"""Bileşen kurallarının yüklenmesi ve doğrulanması.

Kurallar ``rules/*.yml`` dosyalarındadır; alanların anlamı ``rules/server.yml``
başındaki açıklamada. Yeni bir çerçeve desteklemek çoğu zaman yalnızca bir
kural eklemek demektir.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import yaml

RULES_DIR = Path(__file__).parent / "rules"

KINDS = {"endpoint", "prefix", "client", "entity"}
TARGETS = {"function", "type", "call"}


class RuleError(ValueError):
    """Kural dosyasında geçersiz bir alan var."""


@dataclass(frozen=True, kw_only=True)
class Rule:
    id: str
    framework: str
    kind: str
    target: str
    languages: frozenset[str]
    annotation: re.Pattern | None = None
    call: re.Pattern | None = None
    qualifier: re.Pattern | None = None
    inherits: re.Pattern | None = None
    type_kind: frozenset[str] = frozenset()
    method: str | None = None
    method_args: tuple[str, ...] = ()
    method_pattern: re.Pattern | None = None
    path: tuple[int | str, ...] = ()
    path_pattern: re.Pattern | None = None
    path_required: bool = False
    path_starts_with_slash: bool = False
    min_args: int = 0
    extra: dict = field(default_factory=dict)


def _regex(rule_id: str, name: str, value) -> re.Pattern | None:
    if value is None:
        return None
    try:
        return re.compile(str(value))
    except re.error as e:
        raise RuleError(f"{rule_id}: '{name}' geçerli bir düzenli ifade değil ({e})") from e


def parse_rule(raw: dict) -> Rule:
    rule_id = raw.get("id")
    if not rule_id:
        raise RuleError(f"Kuralın 'id' alanı yok: {raw}")
    kind, target = raw.get("kind"), raw.get("target")
    if kind not in KINDS:
        raise RuleError(f"{rule_id}: 'kind' şunlardan biri olmalı: {sorted(KINDS)}")
    if target not in TARGETS:
        raise RuleError(f"{rule_id}: 'target' şunlardan biri olmalı: {sorted(TARGETS)}")
    if target == "call" and "call" not in raw:
        raise RuleError(f"{rule_id}: 'target: call' kurallarında 'call' gerekir")
    if raw.get("path_pattern") and "(?P<path>" not in raw["path_pattern"]:
        raise RuleError(f"{rule_id}: 'path_pattern' bir (?P<path>...) grubu içermeli")
    if not raw.get("languages"):
        raise RuleError(f"{rule_id}: 'languages' boş olamaz")

    known = {f for f in Rule.__dataclass_fields__ if f != "extra"}
    method = raw.get("method")
    return Rule(
        id=rule_id,
        framework=raw.get("framework", rule_id),
        kind=kind,
        target=target,
        languages=frozenset(raw["languages"]),
        annotation=_regex(rule_id, "annotation", raw.get("annotation")),
        call=_regex(rule_id, "call", raw.get("call")),
        qualifier=_regex(rule_id, "qualifier", raw.get("qualifier")),
        inherits=_regex(rule_id, "inherits", raw.get("inherits")),
        type_kind=frozenset(raw.get("type_kind", ())),
        method=method.upper() if method else None,
        method_args=tuple(raw.get("method_args", ())),
        method_pattern=_regex(rule_id, "method_pattern", raw.get("method_pattern")),
        path=tuple(raw.get("path", ())),
        path_pattern=_regex(rule_id, "path_pattern", raw.get("path_pattern")),
        path_required=bool(raw.get("path_required", False)),
        path_starts_with_slash=bool(raw.get("path_starts_with_slash", False)),
        min_args=int(raw.get("min_args", 0)),
        extra={k: v for k, v in raw.items() if k not in known},
    )


def load_rules(directory: Path | str = RULES_DIR) -> list[Rule]:
    rules: list[Rule] = []
    for path in sorted(Path(directory).glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        if not isinstance(data, list):
            raise RuleError(f"{path.name}: kural dosyası bir liste olmalı")
        rules.extend(parse_rule(item) for item in data)
    ids = [r.id for r in rules]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise RuleError(f"Aynı id'ye sahip kurallar: {sorted(duplicates)}")
    return rules


@cache
def default_rules() -> tuple[Rule, ...]:
    return tuple(load_rules())
