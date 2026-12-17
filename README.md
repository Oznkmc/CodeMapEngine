# CodeMap Engine & API ImpactGuard

Çok dilli kod tabanlarının bağımlılık haritasını çıkaran ve bir değişikliğin
sistemde neleri etkileyeceğini (etki yarıçapı / *blast radius*) gösteren statik
analiz aracı. Bitirme projesi.

Bir GitHub reposunun adresini verirsiniz; araç kodu Tree-sitter ile ayrıştırır,
dosya–sınıf–fonksiyon düzeyinde yönlü bir graf kurar, HTTP uç noktalarını ve
onları çağıran istemci kodunu (başka bir dilde olsa bile) birbirine bağlar,
ORM modellerinden ve SQL'den veritabanı şemasını çıkarıp kodun hangi tabloyu
okuyup yazdığını bulur ve seçtiğiniz düğüme bağımlı olan her şeyi vurgular.
Örneğin bir kolon değişikliğinin etkisi tablodan servis koduna, uç noktaya ve
oradan ön yüze kadar izlenebilir.

## Desteklenen diller

| Dil | Uzantılar | Çıkarılan ilişkiler |
|---|---|---|
| Python | `.py` | içerir, çağırır, içe aktarır, miras alır, kullanır |
| JavaScript / React | `.js` `.jsx` `.mjs` `.cjs` | yukarıdakiler + `require()`, bileşeni çizer (JSX) |
| TypeScript | `.ts` `.tsx` `.mts` `.cts` | yukarıdakiler + tür kullanımı |
| C# | `.cs` | yukarıdakiler + `namespace` / `using` görünürlüğü, attribute'lar |
| Java | `.java` | yukarıdakiler + `package` / `import` görünürlüğü, annotation'lar |

## Mimari

```
GitHub adresi
   │
   ▼
GitFetcher     backend/app/git_fetcher.py    repoyu geçici klasöre klonlar (depth=1)
   │
   ▼
Adaptörler     backend/app/laast/adapters/   dil başına Tree-sitter ağacı → LAAST
   │
   ▼
LAAST          backend/app/laast/model.py    dilden bağımsız ortak şema
   │
   ▼
Bağlayıcı      backend/app/laast/linker.py   kısa adları gerçek düğümlere bağlar → ilişkiler
   │
   ▼
Bileşenler     backend/app/components/       kurallarla uç nokta, istemci çağrısı, veri varlığı;
   │                                         çağrıları uç noktalara bağlar (diller arası)
   ▼
Veritabanı     backend/app/database/         ORM + .sql dosyaları → tablo, kolon, yabancı anahtar;
   │                                         kodun tablolara okuma/yazma erişimleri
   ▼
GraphBuilder   backend/app/graph/builder.py  NetworkX yönlü grafı, etki yarıçapı, budama
   │
   ▼
FastAPI        backend/app/main.py           POST /api/analyze
   │
   ▼
React Flow     frontend/src/App.jsx          grafı çizer, etkilenen düğümleri vurgular
```

Düğüm kimlikleri benzersizdir: `src/App.jsx` (dosya), `pkg/mod.py::Service`
(sınıf), `pkg/mod.py::Service.run` (metot), `pkg/api.py::GET /users/{id}` (uç nokta),
`db:orders` (tablo), `db:orders::status` (kolon). Varlıklar birden çok üst klasöre
(mikroservise) dağılmışsa tablolar servise göre ayrılır: `db:order-service/orders`.

### LAAST (Dilden Bağımsız Soyut Sözdizimi Ağacı)

Her dil adaptörü kendi sözdizimi ağacını aynı şemaya çevirir; sonraki
adımlar hangi dilden geldiğini bilmez:

| LAAST düğümü | Python | TypeScript | C# | Java |
|---|---|---|---|---|
| `LType` | `class` | `class`, `interface`, `enum` | `class`, `interface`, `record`, `struct`, `enum` | `class`, `interface`, `record`, `enum` |
| `LFunction` | `def` | fonksiyon, metot, `const f = () =>` | metot, constructor, yerel fonksiyon | metot, constructor |
| `LAnnotation` | `@decorator(...)` | `@Decorator(...)` | `[Attribute(...)]` | `@Annotation(...)` |
| `LField` / `LParameter` | `x: int = 0` | `x: User` | property, field | field, record bileşeni |
| `LReference` | çağrı, kalıtım, tür ipucu | çağrı, `new`, kalıtım, tür, JSX | çağrı, `new`, kalıtım, tür | çağrı, `new`, kalıtım, tür |
| `LImport` | `import` / `from` | `import` / `require` | `using` | `import` |

Aynı program dört dilde yazıldığında aynı LAAST ve aynı graf üretildiği
`tests/test_laast.py::LanguageAgnosticTests` ile doğrulanır.

Bir klasörün LAAST'ını görmek için:

```powershell
python -m backend.app.laast <klasör>                # özet istatistik
python -m backend.app.laast <klasör> -o laast.json  # tam LAAST (JSON)
```

### Uç noktalar ve diller arası API bağları

Kurallar `backend/app/components/rules/*.yml` dosyalarındadır; her kural bir
LAAST desenini (anotasyon, çağrı, kalıtım) bir bileşene eşler. Yeni bir
çerçeveyi desteklemek çoğu zaman yalnızca bir kural eklemektir.

| | Python | JS / TS | C# | Java |
|---|---|---|---|---|
| Sunucu uç noktası | FastAPI, Flask (`APIRouter` / `Blueprint` öneki) | Express, NestJS | ASP.NET Core (`[Route]`, `[HttpGet]`, minimal API) | Spring (`@RequestMapping` öneki) |
| İstemci çağrısı | `requests`, `httpx` | `fetch`, `axios`, `$.ajax`, `HttpClient` | `HttpClient` | `RestTemplate`, `WebClient` |
| Veri varlığı | Pydantic, SQLAlchemy, Django, `@dataclass` | TypeORM / Mongoose | `record`, `[Table]` | `@Entity`, `record` |

Yollar karşılaştırılmadan önce normalleştirilir: `{id}`, `:id`, `<int:id>`,
`${id}`, `"/users/" + id` hepsi aynı değişken parçaya iner; adres ve sorgu
kısmı atılır. Bir çağrı, HTTP metodu uyan ve yolu tam (ya da en az iki sabit
parçayla sonek olarak) eşleşen uç noktaya bağlanır.

Grafa eklenenler:

```
dosya     --contains-->   uç nokta
uç nokta  --handled_by--> işleyici fonksiyon
çağıran   --calls_api-->  uç nokta
```

Böylece bir işleyiciyi değiştirmenin etkisi uç noktaya, oradan da onu çağıran
ön yüz ya da başka bir servisteki koda yayılır. Örnek: `tests/fixtures/polyglot`
(TypeScript ön yüz + FastAPI, Spring, ASP.NET, Express servisleri).

[Train Ticket](https://github.com/FudanSELab/train-ticket) mikroservis sisteminde
(703 dosya) 263 uç nokta bulunur. Servisler arası 211 `RestTemplate` çağrısının
203'ü doğru uç noktaya bağlanır. Ön yüzdeki `$.ajax` çağrılarının çoğu
eşleşmez; bunlar arka uçta artık bulunmayan eski adreslere gidiyor.

### Veritabanı şeması ve tablo erişimleri

| | Python | JS / TS | C# | Java |
|---|---|---|---|---|
| Şema | SQLAlchemy (`__tablename__`, `Column`, `mapped_column`), Django (`models.Model`, `Meta.db_table`) | TypeORM (`@Entity`, `@Column`) | EF Core (`DbSet<T>`, `[Table]`, `ToTable`, `[Key]`, `[ForeignKey]`) | JPA (`@Entity`, `@Table`, `@Column`, `@JoinColumn`), Spring Data MongoDB (`@Document`) |
| Erişim | `Model.objects.*`, `execute("SQL")` | `Repository<T>`, SQL metinleri | `_context.Orders.Add/Where`, SQL metinleri | Spring Data depoları (`orderRepository.save`), `@Query`, `JdbcTemplate` |

Ayrıca `.sql` dosyalarındaki `CREATE TABLE` / `ALTER TABLE` ifadeleri
[sqlglot](https://github.com/tobymao/sqlglot) ile okunur. Koddaki SQL metinleri
(`"SELECT ... FROM orders"`, `sql = "..."; cursor.execute(sql)`, `@Query` içindeki
JPQL) hangi tabloların okunup hangilerinin yazıldığını verir.

ORM'in varsayılan adlandırması uygulanır: JPA'da `OrderItem` → `order_item`,
Django'da `shop/models.py::Order` → `shop_order`, EF Core'da `DbSet` özelliğinin adı.
Aynı tablo hem bir varlıktan hem bir migration dosyasından geliyorsa tek düğümde
birleşir; örneğin kolon türü SQL'den, eşlendiği sınıf ORM'den gelir.

Grafa eklenenler:

```
tablo     --contains-->     kolon
kolon     --foreign_key-->  başka tablonun kolonu
varlık    --maps_to-->      tablo
fonksiyon --reads_table-->  tablo
fonksiyon --writes_table--> tablo
```

Örnek: `tests/fixtures/fullstack` (TypeScript ön yüz + Spring/JPA, SQLAlchemy,
Django, EF Core ve TypeORM servisleri). Orada `orders.status` kolonunun etkisi
`OrderService.placeOrder` → `POST /api/orders` → ön yüzdeki `placeOrder`
zinciriyle ön yüze ulaşır.

Train Ticket'ta 28 tablo ve 190 kolon bulunur; 27 JPA varlığının hepsi tablosuna
eşlenir. Kod 150 yerde tablolara yazar, 445 yerde okur. `orders.status`
kolonundaki bir değişiklik ön yüzdeki `client_order_list.js`'e kadar 157 yapıyı
etkiler.

Etki tablo düzeyindedir: bir fonksiyon `orders` tablosunu kullanıyorsa,
tablonun herhangi bir kolonunun değişmesinden etkilenmiş sayılır. Bu bilinçli
bir üst kestirimdir; kolon düzeyinde inceltme Faz 5'in konusudur.

## Kurulum

Gerekenler: Python 3.11+, Node.js 20+, Git.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

```powershell
cd frontend
npm install
```

## Çalıştırma

### Tek komutla

Proje klasöründeki `baslat.cmd` dosyasına çift tıklayın ya da:

```powershell
.\baslat.cmd
```

Betik (`baslat.ps1`) eksikse kurulumu yapar, backend ile frontend'i ayrı
pencerelerde başlatır ve hazır olunca tarayıcıyı açar. Durdurmak için açılan
"CodeMap backend" ve "CodeMap frontend" pencerelerini kapatın.

### Elle

İki ayrı terminalde:

```powershell
# 1) Backend — proje kök klasöründe, .venv etkinken
uvicorn backend.app.main:app --reload
```

```powershell
# 2) Frontend — frontend klasöründe
npm run dev
```

Tarayıcıda <http://localhost:5173> adresini açın. Vite, `/api` isteklerini
`http://127.0.0.1:8000` adresindeki backend'e yönlendirir.

### API

`POST /api/analyze`

```json
{ "repo_url": "https://github.com/kullanici/proje", "target_node": "Service.run" }
```

`target_node` boş bırakılırsa tüm graf döner; doluysa yalnızca o düğüm ve ona
bağımlı olanlar kalır. Yanıttaki `api` alanı uç noktaları, istemci çağrılarını
(bağlandıkları uç noktalarla), veri varlıklarını ve özet sayıları içerir.
`database` alanı tabloları (kolonlarıyla), yabancı anahtarları ve kodun
tablolara erişimlerini içerir. Hata kodları: `400` geçersiz adres, `404` düğüm yok,
`502` repo indirilemedi.

Yalnızca herkese açık `https://github.com/...` adresleri kabul edilir.

## Geliştirme

```powershell
pytest --cov          # testler + kapsama
ruff check backend tests
```

```powershell
cd frontend
npm run lint
npm run build
```

Her push'ta GitHub Actions aynı kontrolleri çalıştırır (`.github/workflows/ci.yml`).

## Yol haritası

Tamamlananlar: temel altyapı (Faz 0), LAAST ara temsili (Faz 1), uç nokta
tespiti ve diller arası API bağları (Faz 2), veritabanı şeması çıkarımı (Faz 3).
Planlanan çalışmalar (Neo4j, ağırlıklı etki grafı, değerlendirme) için
[docs/YOL_HARITASI.md](docs/YOL_HARITASI.md) dosyasına bakın.
