"""LAAST — Dilden Bağımsız Soyut Sözdizimi Ağacı (Language-Agnostic AST).

Her dil adaptörü kendi Tree-sitter ağacını (CST) bu ortak şemaya çevirir.
Graf kurma, isim çözümleme ve ileride uç nokta / veritabanı tespiti yalnızca
bu şemayı görür; hangi dilden geldiğini bilmesine gerek kalmaz.

Ağaç yapısı:

    LProject
    └── LModule            (bir kaynak dosya)
        ├── imports        LImport
        ├── references     LReference   (dosya düzeyindeki çağrı/kullanımlar)
        ├── constants      LConstant    (string atanan değişkenler: sql = "SELECT ...")
        ├── types          LType        (class, interface, enum, struct, record)
        │   ├── fields     LField
        │   ├── annotations LAnnotation (decorator / attribute / annotation)
        │   ├── references LReference   (kalıtım, alan türleri ...)
        │   ├── types / functions       (iç içe tanımlar)
        └── functions      LFunction
            ├── parameters LParameter
            ├── annotations LAnnotation
            ├── references LReference   (çağrılar, new, tür kullanımları)
            └── types / functions       (iç içe tanımlar)

Kimlikler grafla aynıdır: dosya "src/App.tsx", sembol "src/App.tsx::Service.run".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

SYMBOL_SEP = "::"


class TypeKind(StrEnum):
    CLASS = "class"
    INTERFACE = "interface"
    ENUM = "enum"
    STRUCT = "struct"
    RECORD = "record"


class FunctionKind(StrEnum):
    FUNCTION = "function"
    METHOD = "method"
    CONSTRUCTOR = "constructor"


class RefKind(StrEnum):
    CALL = "call"                # save(), repo.save(), app.get("/x")
    INSTANTIATE = "instantiate"  # new Order()
    INHERIT = "inherit"          # class A extends B / class A(B) / class A : B
    TYPE_USE = "type_use"        # x: User, DbSet<Product>, Order o
    RENDER = "render"            # <Header />


@dataclass(kw_only=True)
class Location:
    start_line: int  # 1'den başlar
    end_line: int


@dataclass(kw_only=True)
class LArgument:
    """Çağrı ya da annotation argümanı.

    String sabitlerde ``value`` tırnaksız içeriktir ("/api/users/{id}");
    diğerlerinde kaynak koddaki metin.
    """

    value: str
    name: str | None = None  # anahtar kelimeli argüman: tags=[...], value = "/x"
    is_string: bool = False


@dataclass(kw_only=True)
class LAnnotation:
    """Python decorator, C# attribute, Java/TS annotation/decorator."""

    name: str  # "app.get", "HttpGet", "GetMapping"
    arguments: list[LArgument] = field(default_factory=list)
    line: int = 0


@dataclass(kw_only=True)
class LReference:
    """Henüz çözülmemiş bir sembol kullanımı. Bağlayıcı (linker) bunu
    kısa adına göre gerçek düğüme bağlar."""

    kind: RefKind
    name: str            # çözülecek kısa ad: "save", "Order"
    qualifier: str = ""  # addan önceki kısım: "self.repo", "axios", "app"
    line: int = 0
    # Yalnızca en az bir string sabit içeren çağrılarda doldurulur
    # (fetch("/api/x"), app.get("/x", handler) ...)
    arguments: list[LArgument] = field(default_factory=list)


@dataclass(kw_only=True)
class LImport:
    raw: str                    # kaynaktaki metin: "./models", "pkg.models", "Shop.Domain"
    target: str | None = None   # proje içindeki dosya kimliği; dış paketlerde None
    line: int = 0
    alias: str = ""             # bağlandığı ad: const router = require('./router') -> "router"


@dataclass(kw_only=True)
class LParameter:
    name: str
    type_names: list[str] = field(default_factory=list)
    type_text: str = ""  # yazıldığı gibi tür: "int", "List<Order>", "str | None"


@dataclass(kw_only=True)
class LField:
    """Sınıf alanı / özelliği.

    ORM eşlemesi için alanın anotasyonları ve ilk değeri de tutulur:
        @Column(name = "user_name") private String name;      -> annotations
        email = Column(String, unique=True)                   -> initializer (çağrı)
        __tablename__ = "users"                               -> value (string sabit)
    """

    name: str
    type_names: list[str] = field(default_factory=list)
    type_text: str = ""  # kaynaktaki tür: "int", "List<Order>" (ilkel türler type_names'e girmez)
    line: int = 0
    annotations: list[LAnnotation] = field(default_factory=list)
    initializer: LAnnotation | None = None  # ilk değer bir çağrıysa: ad + argümanlar
    value: LArgument | None = None          # ilk değer bir string sabitse
    static: bool = False


@dataclass(kw_only=True)
class LConstant:
    """String sabit atanan yerel ya da dosya düzeyindeki değişken.

        sql = "SELECT * FROM voucher WHERE order_id = %s"     (sonra cur.execute(sql))
        String q = "SELECT * FROM orders WHERE id = " + id;
    Sınıf alanları LField'dadır; burada yalnızca fonksiyon ve dosya kapsamı.
    """

    name: str
    value: LArgument
    line: int = 0


@dataclass(kw_only=True)
class _Container:
    """İçinde tanım ve kullanım barındırabilen her şey (dosya, tür, fonksiyon)."""

    id: str
    types: list[LType] = field(default_factory=list)
    functions: list[LFunction] = field(default_factory=list)
    references: list[LReference] = field(default_factory=list)
    constants: list[LConstant] = field(default_factory=list)


@dataclass(kw_only=True)
class LFunction(_Container):
    name: str
    qualname: str
    kind: FunctionKind
    location: Location
    parameters: list[LParameter] = field(default_factory=list)
    annotations: list[LAnnotation] = field(default_factory=list)
    # McCabe çevrimsel karmaşıklığı: 1 + karar noktası (if, döngü, catch, case, &&, ||, ?:)
    complexity: int = 1
    # Bildirilen dönüş türünün adı (Java, C#): "Order"; bilinmiyorsa boş
    return_type: str = ""
    # Gövdedeki türü yazılmış yerel değişkenler: ad -> tür adı ("order" -> "Order").
    # Bağlayıcı, order.getFrom() çağrısını Order türünün metoduna çözmek için kullanır.
    variables: dict[str, str] = field(default_factory=dict)


@dataclass(kw_only=True)
class LType(_Container):
    name: str
    qualname: str
    kind: TypeKind
    location: Location
    fields: list[LField] = field(default_factory=list)
    annotations: list[LAnnotation] = field(default_factory=list)
    abstract: bool = False  # arayüz ya da abstract sınıf


@dataclass(kw_only=True)
class LModule(_Container):
    path: str
    language: str  # "python" | "javascript" | "typescript" | "tsx" | "csharp" | "java"
    line_count: int = 0
    has_errors: bool = False  # Tree-sitter sözdizimi hatası buldu (yine de ayrıştırıldı)
    namespace: str | None = None  # C# namespace, Java package
    # Bu dosyanın gördüğü ad alanları (C# using, Java import'larının paketleri)
    visible_namespaces: list[str] = field(default_factory=list)
    imports: list[LImport] = field(default_factory=list)


@dataclass(kw_only=True)
class LProject:
    modules: list[LModule] = field(default_factory=list)
    # .sql dosyaları (migration, şema): dosya kimliği -> metin. LAAST'a
    # çevrilmez; veritabanı katmanı CREATE TABLE ifadelerini buradan okur.
    sql_scripts: dict[str, str] = field(default_factory=dict)


Symbol = LType | LFunction


def iter_symbols(container: _Container):
    """Bir kapsayıcıdaki tüm türleri ve fonksiyonları (iç içe olanlar dahil)
    kaynak sırasıyla, ebeveynleriyle birlikte döndürür: (ebeveyn, sembol)."""
    children: list[Symbol] = sorted(
        [*container.types, *container.functions],
        key=lambda s: (s.location.start_line, s.location.end_line),
    )
    for child in children:
        yield container, child
        yield from iter_symbols(child)


def iter_containers(container: _Container):
    """Kapsayıcının kendisi ve içindeki tüm türler/fonksiyonlar."""
    yield container
    for _, symbol in iter_symbols(container):
        yield symbol
