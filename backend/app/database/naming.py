"""Tablo ve kolon adlarının karşılaştırılması.

ORM'ler sınıf ve alan adlarından tablo adı türetir; SQL'de aynı tablo farklı
yazılabilir. Karşılaştırma bu farkları yok sayan bir anahtarla yapılır:

    OrderItem, order_item, "ORDER_ITEM", `shop`.`order_item`, [dbo].[OrderItem]
        -> "orderitem"
"""

from __future__ import annotations

import re

_QUOTES = "`\"[]"
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def unquote(name: str) -> str:
    """`shop`.`orders` -> orders (şema / veritabanı öneki atılır)."""
    name = name.strip()
    last = name.rsplit(".", 1)[-1]
    return last.strip(_QUOTES).strip()


def table_key(name: str) -> str:
    return unquote(name).replace("_", "").lower()


def column_key(name: str) -> str:
    return name.strip(_QUOTES).replace("_", "").lower()


def snake_case(name: str) -> str:
    """OrderItem -> order_item, userID -> user_id (Spring Boot / TypeORM varsayılanı)."""
    return _CAMEL_RE.sub("_", name).lower()


def lower_camel(name: str) -> str:
    """OrderItem -> orderItem (Spring Data MongoDB koleksiyon varsayılanı)."""
    return name[:1].lower() + name[1:]
