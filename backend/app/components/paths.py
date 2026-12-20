"""HTTP yollarını karşılaştırılabilir hâle getirme.

Sunucu ve istemci aynı adresi çok farklı yazar:

    Spring      @GetMapping("/users/{id}")
    ASP.NET     [HttpGet("{id:int}")]
    Express     router.get('/users/:id', ...)
    Flask       @app.route('/users/<int:id>')
    fetch       fetch(`/api/users/${user.id}`)
    RestTemplate getForObject("http://user-svc:8080/api/users/" + id, ...)

Hepsi iki biçime indirgenir:
    görünen yol  "/api/users/{id}"   (kullanıcıya gösterilir)
    anahtar      ("api", "users", "{}")  (eşleştirmede kullanılır)
"""

from __future__ import annotations

import re

VAR = "{}"

_LITERAL_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`(?:\\.|[^`\\])*`')
_SCHEME_HOST_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://[^/]*")
# Değişken parçalar -> {ad}
_VARIABLE_RES = [
    (re.compile(r"\$\{([^}]*)\}"), r"{\1}"),          # JS şablon: ${user.id}
    (re.compile(r"<(?:[^:>]*:)?([^>]*)>"), r"{\1}"),   # Flask: <int:id>
    (re.compile(r"\{([^}:]*):[^}]*\}"), r"{\1}"),      # ASP.NET: {id:int}
    (re.compile(r"%[sd]"), VAR),                       # String.format: %s
]
_COLON_PARAM_RE = re.compile(r"^:(\w+)\??$")           # Express/Nest: :id
_BRACE_RE = re.compile(r"\{[^}]*\}")


def literal_spans(text: str) -> list[tuple[int, int]]:
    """Metindeki dize sabitlerinin (başlangıç, bitiş) konumları."""
    return [m.span() for m in _LITERAL_RE.finditer(text)]


def literal_text(value: str, is_string: bool) -> str | None:
    """Bir argümanın yol olarak okunabilecek metni.

    String sabitler olduğu gibi döner. Birleştirmelerde ("/a/" + id + "/b")
    sabit olmayan parçalar {} olur. Dizi biçimindeki anotasyon değerlerinde
    ({"/a", "/b"}) ilk sabit alınır. Hiç sabit yoksa None.
    """
    if is_string:
        return value
    text = value.strip()
    literals = list(_LITERAL_RE.finditer(text))
    if not literals:
        return None
    if text[:1] in "{[":
        return literals[0].group(0)[1:-1]
    parts: list[str] = []
    cursor = 0
    for match in literals:
        between = text[cursor:match.start()].replace("+", "").strip()
        if between:
            parts.append(VAR)
        parts.append(match.group(0)[1:-1])
        cursor = match.end()
    if text[cursor:].replace("+", "").strip():
        parts.append(VAR)
    return "".join(parts)


def normalize(raw: str) -> str:
    """Görünen yol: "/api/users/{id}". Adres kısmı, sorgu ve sondaki / atılır."""
    path = raw.strip()
    path = _SCHEME_HOST_RE.sub("", path)
    if path.startswith(VAR) or path.startswith("{"):
        # "{BASE_URL}/users" -> "/users": baştaki değişken temel adrestir
        first_slash = path.find("/")
        if first_slash > 0 and _BRACE_RE.fullmatch(path[:first_slash]):
            path = path[first_slash:]
    path = re.split(r"[?#]", path, maxsplit=1)[0]
    for pattern, replacement in _VARIABLE_RES:
        path = pattern.sub(replacement, path)
    segments = []
    for segment in path.split("/"):
        if not segment:
            continue
        colon = _COLON_PARAM_RE.match(segment)
        if colon:
            segment = "{" + colon.group(1) + "}"
        elif segment.startswith(VAR + VAR):  # type + "" + number: art arda iki değişken tek parça
            segment = re.sub(r"^(\{\})+", VAR, segment)
        segments.append(segment)
    return "/" + "/".join(segments)


def join(*parts: str) -> str:
    """Önek ve yolu birleştirir: join("/api/users", "{id}") -> "/api/users/{id}"."""
    return normalize("/".join(p for p in parts if p))


def key(path: str) -> tuple[str, ...]:
    """Eşleştirme anahtarı: değişkenler {} olur, büyük/küçük harf yok sayılır."""
    return tuple(
        VAR if _BRACE_RE.fullmatch(s) else _BRACE_RE.sub(VAR, s).lower()
        for s in path.split("/") if s
    )


def looks_like_path(raw: str) -> bool:
    """İstemci argümanı bir HTTP yolu olabilir mi? ("/api/x", "http://h/x", "api/x")"""
    text = raw.strip()
    if not text or any(c.isspace() for c in text):
        return False
    return "/" in text and not text.startswith(("./", "../"))


def segments_match(a: tuple[str, ...], b: tuple[str, ...]) -> bool:
    return len(a) == len(b) and all(x == y or VAR in (x, y) for x, y in zip(a, b, strict=True))


def agreement(a: tuple[str, ...], b: tuple[str, ...]) -> int:
    """Sondan hizalayınca kaç parça birebir aynı türde: değişken-değişken ya da aynı sabit."""
    return sum(1 for x, y in zip(reversed(a), reversed(b), strict=False) if x == y)


def match_score(client: tuple[str, ...], server: tuple[str, ...]) -> int:
    """İstemci yolu sunucu yoluna ne kadar uyuyor? 0 = uymuyor.

    2  tam eşleşme:   /api/users/{}  ~  /api/users/{id}
    1  sonek eşleşme: istemci temel adresi de içeriyor ya da sunucu bir önek
                      altında. En az 2 ortak SABİT parça gerekir: tek ortak
                      parçada (/price/queryAll ~ .../price/{orderId}) yanlış
                      eşleşme çok sık.
    Tam eşleşmede en az bir sabit parçanın aynı olması yeter.
    """
    def literal_overlap(a, b):
        return sum(1 for x, y in zip(a, b, strict=True) if x == y and x != VAR)

    if segments_match(client, server):
        return 2 if literal_overlap(client, server) >= 1 else 0
    shorter = min(len(client), len(server))
    a, b = client[-shorter:], server[-shorter:]
    return 1 if segments_match(a, b) and literal_overlap(a, b) >= 2 else 0
