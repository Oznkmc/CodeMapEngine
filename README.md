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
Graf deposu    backend/app/graph/store.py    commit başına snapshot: Neo4j (kalıcı) ya da bellek;
   │                                         aynı commit yeniden ayrıştırılmaz
   ▼
FastAPI        backend/app/main.py           analiz, sorgu, snapshot farkı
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
kolonundaki bir değişiklik ön yüzdeki `client_order_list.js`'e kadar 300 yapıyı
etkiler.

Etki tablo düzeyindedir: bir fonksiyon `orders` tablosunu kullanıyorsa,
tablonun herhangi bir kolonunun değişmesinden etkilenmiş sayılır. Bu bilinçli
bir üst kestirimdir; kolon düzeyinde inceltme ileri çalışmadır.

### Neo4j ve sorgulanabilir geçmiş

Her analiz, reponun o anki commit'i için bir **snapshot** olarak saklanır.
`NEO4J_URI` verilmişse snapshot Neo4j'ye, verilmemişse belleğe yazılır.
Neo4j'ye bağlanılamazsa backend bellek deposuyla çalışmaya devam eder.

Önbellek şöyle çalışır: aynı repo yeniden istendiğinde son commit önce
`git ls-remote` ile öğrenilir. O commit daha önce analiz edildiyse repo
indirilmez ve graf depodan okunur. Train Ticket'ta bu, analizi 17 saniyeden
2,6 saniyeye indirir.

Neo4j'deki model:

```
(:CodeNode:File | :Class | :Function | :Endpoint | :Table | :Column  [:Entity])
    id, repo, commit_sha, node_type, annotations, method, path, ...
()-[:CALLS | :USES | :CONTAINS | :HANDLED_BY | :CALLS_API | :WRITES_TABLE | :READS_TABLE ...]->()
(:Snapshot {repo, commit_sha, created_at, nodes, edges})
```

Hazır sorgular (`GET /api/queries` Cypher metinlerini döndürür):

| Sorgu | Ne bulur |
|---|---|
| `endpoints_writing_table` | Bir tabloya doğrudan ya da en fazla 6 çağrı ötede yazan uç noktalar |
| `unauthenticated_writes` | Tabloya yazan ama işleyicisinde ya da sınıfında `@PreAuthorize`, `[Authorize]`, `@login_required` gibi bir anotasyon bulunmayan uç noktalar |
| `table_users` | Bir tabloyu doğrudan okuyan ya da yazan kod |

```cypher
MATCH (e:Endpoint {repo: $repo, commit_sha: $sha})-[:HANDLED_BY]->(h)
MATCH (h)-[:CALLS*0..6]->(f)-[:WRITES_TABLE]->(t:Table {name: 'orders'})
RETURN DISTINCT e.method, e.path
```

Her sorgunun bir de düz Python (NetworkX) karşılığı vardır. Bellek deposu
bunu kullanır; testler de iki uygulamanın aynı sonucu verdiğini gerçek bir
Neo4j üzerinde doğrular.

Train Ticket'ta 58 uç nokta 20 tabloya yazar; `orders` tablosuna yazan 7 uç
noktanın ikisi `GET` isteğidir. Train Ticket yetkilendirmeyi anotasyonla değil,
yol tabanlı (`antMatchers`) yapılandırmayla yaptığı için `unauthenticated_writes`
sorgusu bu 58 uç noktanın hepsini döndürür. Yol tabanlı kurallar henüz
okunmuyor.

### Değişiklik etkisi (Change Impact Graph)

`POST /api/impact` iki commit'i ya da bir pull request'i karşılaştırır:

1. Repo bir kez, dosya içerikleri olmadan (`--filter=blob:none`) klonlanır.
   Her commit ayrı bir `git worktree`'ye açılır ve analiz edilir. Analiz
   edilmiş commit'ler depodan okunur.
2. `git diff -U0` çıktısındaki her değişiklik bloğu (hunk), satır aralığıyla
   LAAST sembollerine eşlenir. Blok bir metodu kapsıyorsa metot değişmiş
   sayılır; yalnızca metotların arasındaki satırlar değiştiyse sınıf.
   Semboller eklendi, değişti ya da silindi diye ayrılır.
3. Değişen her sembolden bağımlılık kenarları tersine yürünür. Bir yapının
   skoru, ona ulaşan en güçlü yolun skorudur:

   ```
   skor(yol) = Π ağırlık(kenar türü) × λ^uzunluk        λ = 0,85
   skor(düğüm) = 1 − Π (1 − skor_i)                     birden çok değişiklik için
   ```

   | Kenar | Ağırlık |
   |---|---|
   | `calls_api`, `handled_by`, `contains` (yalnızca kolon → tablo) | 1,0 |
   | `writes_table`, `reads_table`, `inherits` | 0,9 |
   | `calls`, `renders_component`, `maps_to` | 0,8 |
   | `foreign_key` | 0,6 |
   | `uses` | 0,5 |
   | `imports_file` | 0,3 |

   Risk sınıfı: skor ≥ 0,5 yüksek, ≥ 0,25 orta, gerisi düşük. 0,05'in altı
   yayılmaz. Bir kurucunun değişmesi, sınıfı `new` ile örnekleyen yerlere de
   yayılır.
4. **API sözleşmesi:** İstemcisi olan bir uç nokta kaldırıldıysa ya da yolu
   değiştiyse, veya işleyicisinin imzası değiştiyse, ona `calls_api` ile bağlı
   istemciler `breaking` olarak işaretlenir ve yüksek riskli sayılır.
   Parametre adının değişmesi (`{id}` → `<uid>`) kırılma sayılmaz.
5. Test dosyalarındaki etkilenen fonksiyonlar `tests` listesinde ayrıca
   verilir; risk sayılarına katılmaz. Bunlar, değişiklikten sonra
   çalıştırılması gereken testlerdir.

Yanıtta etkilenen her yapı için skor, risk, uzaklık, açıklama zinciri
(`chain`: etkilenen yapıdan değişen sembole kadar), etkilenen uç noktalar,
değişen kodun dokunduğu tablolar (`touched_tables`) ve mimari kurallar varsa
iki commit arasındaki ihlal farkı (`architecture_drift`) bulunur.

Arayüzde haritada bir yapı seçildiğinde aynı model kullanılır: etkilenenler
skorlarıyla, riske ya da uzaklığa göre listelenir; haritada risk sınıfına göre
kırmızı, turuncu ya da sarı görünür.

Train Ticket'ta (her commit ilk kez yaklaşık 30 sn, sonra 3,7 sn):

| Commit | Değişen sembol | Etkilenen (yüksek / orta / düşük) | Uç nokta | Test |
|---|---|---|---|---|
| `313886e` (#243, sipariş hatası düzeltmesi) | 17 | 67 (25 / 25 / 17) | 17 | 47 |
| `2ab3207` (#171, toplu yemek siparişi) | 9 | 11 (3 / 4 / 4) | 4 | 7 |
| `32686be` (`Order` kurucusu) | 6 | 4 (4 / 0 / 0) | 0 | 45 |

### Metrikler

Her analizde hesaplanır; düğüm metrikleri grafın düğümlerine yazılır ve
detay panelinde görünür.

| Düzey | Metrik |
|---|---|
| Fonksiyon | Çevrimsel karmaşıklık (dal düğümleri ve `&&` / `||` / `??` / `and` / `or` sayılır; `default` sayılmaz), satır sayısı, fan-in / fan-out, imza |
| Sınıf | WMC (metot karmaşıklıkları toplamı), ATFD (başka sınıfların `get`/`set`/`is`/`has` erişimcilerinin çağrılması), TCC (ortak alan kullanan metot çiftlerinin oranı) |
| Dosya | Ca, Ce, kararsızlık `I = Ce / (Ca + Ce)`, aracılık (betweenness) |
| Paket (klasör) | Ca, Ce, I, soyutluk A, ana diziye uzaklık `D = |A + I − 1|` |
| Graf | Bağımlılık derinliği ve genişliği (döngüler tek düğüme indirgenerek), yoğunluk, döngüsel bağımlılıklar (güçlü bağlı bileşenler) |

God Class: WMC ≥ 47, ATFD > 5 ve TCC < 1/3 koşullarının üçü birden.

Dosya grafı ayrıca Louvain topluluk tespitiyle (`networkx`, yönsüz ve
ağırlıklı, sabit tohum) **modül kümelerine** ayrılır; her kümenin boyutu, iç /
dış bağlantı sayısı ve iç bağlılık oranı verilir. **Riskli dosyalar**
`Ca × dosyadaki toplam karmaşıklık` skoruna göre sıralanır: çok kullanılan ve
karmaşık dosyalar önce gelir.

Train Ticket (703 dosya): 10 döngü (37 dosya), 3 God Class, karmaşıklığı 10'u
geçen 82 fonksiyon, ortalama karmaşıklık 2,17, bağımlılık derinliği 18;
23 modül kümesi, modülerlik Q = 0,69 (kümeler büyük ölçüde servislerle
örtüşüyor). Riskli dosyaların başında arayüzdeki `vue.js` ve ortak
`Item.java` (Ca 141) var.

### Mimari kurallar ve sapma

Repo kökünde `architecture.yml` (ya da `.codemap/architecture.yml`) varsa
analizde okunur:

```yaml
layers:                       # ilk eşleşen katman geçerlidir
  domain: "src/domain/**"
  api: ["src/api/**", "src/web"]   # yalnızca klasör adı, içindekilerin hepsi
  infra: "**/infra/*.py"
forbidden:                    # bu bağımlılıklar yasak
  - from: domain
    to: [api, infra]
allowed:                      # verilirse katman yalnızca bunlara bağımlı olabilir
  api: [domain]
```

İhlaller dosya düzeyinde raporlanır: hangi dosya hangi dosyaya, hangi kural
yüzünden, kaç bağlantıyla ve örnek kenarlarıyla. İki commit karşılaştırılınca
(`compare` ya da `/api/impact`) yeni eklenen ve giderilen ihlaller "drift"
olarak verilir. Kural dosyası olmayan repolar için kurallar istekle de
gönderilebilir.

Bağlayıcıda bir düzeltme: Java'da `src/main` ile `src/test` aynı paketi
paylaştığı için üretim kodu, test sahtelerinin (`FakeRequest.getHeader`)
metotlarına bağlanabiliyordu. Artık test dosyalarındaki semboller yalnızca
test dosyalarından çağrılabilir. Train Ticket'taki 47 dosyalık sahte döngü bu
yüzdendi.

İkinci düzeltme: `data.get()`, `list.add()`, `str.split()` gibi yaygın metot
adları, nesnenin türü bilinmiyorsa artık projedeki aynı adlı bir metoda
bağlanmıyor (sınıf adıyla yapılan `Settings.get()` çağrıları bağlanmaya devam
ediyor). Bu sahte bağlar risk sıralamasını ve döngüleri bozuyordu.

Üçüncü düzeltme (Faz 7, `backend/app/laast/receivers.py`): çağrılar alıcının
bildirilen türüne göre çözülür. `Config c; c.getName()` artık görünür
dosyalardaki her `getName`'e değil yalnızca `Config`'in (üst ve alt türleri
dahil) metoduna bağlanır; `RestTemplateBuilder.build()` gibi proje dışı türdeki
çağrılar hiç bağlanmaz. Tür; yerel değişken, parametre ve alan bildirimlerinden,
`this` / `super` / `new X()` ifadelerinden ve zincirlerden (dönüş türü, enum
sabiti, Lombok `getX()`) çıkarılır. Train Ticket'ta elle etiketlenmiş
örneklemde `calls` kesinliği %71,4'ten %92,7'ye çıktı (RQ2,
`evaluation/README.md`). Analiz sürümü 4'e yükseldi; kayıtlı snapshot'lar ilk
istekte yeniden analiz edilir.

Dördüncü düzeltme (Faz 7, RQ1): istemci çağrısının yolu önce yerel bir
değişkende kuruluyorsa (`String url = base + "/api/v1/users"; exchange(url, ...)`)
değişkenin değeri kullanılır; AngularJS `$http({method, url})` çağrıları
tanınır; `bin/` klasörü yalnızca .NET derleme çıktısıysa atlanır; Express'te
`app.use('/office', router)` ile bağlanan dosyadaki rotalar öneki alır. Train
Ticket'ta istemci çağrısı duyarlılığı %70,9'dan %86,9'a, uç nokta duyarlılığı
%96,7'den %99,3'e çıktı; kesinlik ikisinde de %100 (analiz sürümü 5).

### Arayüz ve uzun işler

- **Arka planda analiz:** analiz ve değişiklik etkisi iş olarak çalışır.
  Arayüz aşamayı ("Kod ayrıştırılıyor · 423 / 704 dosya") gösterir ve işi
  iptal edebilir. Varsayılan süre sınırları 600 sn (analiz) ve 900 sn (etki);
  en fazla `CODEMAP_MAX_FILES` (varsayılan 10.000) kaynak dosya analiz edilir.
- **Gruplama:** dosyalar klasöre ya da Louvain modüllerine göre kutulara
  toplanır; kutuya tıklayınca açılır. 150'den fazla dosyalı repolar klasörlere
  göre gruplu ve kapalı açılır (Train Ticket'ta 703 dosya yerine 74 kutu).
- **Yalnızca etki yolu:** seçimden ya da değişiklik raporundan etkilenmeyen
  her şey gizlenir.
- **Değişiklik etkisi paneli:** iki commit ya da PR numarası girilir; rapor
  etkilenenler, değişen semboller, testler ve dosya dosya yan yana diff
  sekmeleriyle açılır, harita risk renklerine boyanır.
- **Geçmiş ve sorgular:** reponun analiz edilmiş commit'leri ve hazır Neo4j
  sorguları kenar çubuğundan çalıştırılabilir.
- **Paylaşılabilir bağlantı:** repo, dal, sayfa, seçim ve harita görünümü adres
  çubuğunda durur; "Paylaş" düğmesi analiz edilen commit'e sabitlenmiş
  bağlantıyı kopyalar.
- **Rapor:** analiz ve etki sonuçları tek sayfalık HTML (tarayıcıdan PDF
  olarak yazdırılabilir) ya da JSON olarak indirilir.

### Tahmin güveni (Faz 7)

Kenar çubuğundaki "Tahmin güveni" paneli, etki tahminini reponun kendi commit
geçmişiyle sınar: bir dosya değiştiğinde aynı commit'te değişen diğer
dosyaları ne kadar doğru buluyor? CodeMap'in ağırlıklı etkisi; ağırlıksız
erişilebilirlik, yalnızca import grafı ve "aynı klasör" taban çizgileriyle aynı
sorgularda karşılaştırılır. Risk sınıflarının isabeti ("yüksek riskli
tahminlerin %13,6'sı gerçekten değişti") değişiklik etkisi raporunda da
gösterilir. Yöntem, Train Ticket sonuçları ve tez betikleri:
[evaluation/README.md](evaluation/README.md).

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

Neo4j isteğe bağlıdır. Kullanmak için Docker gerekir:

```powershell
copy .env.example .env
docker compose up -d neo4j
```

Backend, proje kökündeki `.env` dosyasından `NEO4J_URI`, `NEO4J_USER` ve
`NEO4J_PASSWORD` değerlerini okur. Neo4j Browser'a <http://localhost:7474>
adresinden erişilir. `docker compose up -d` komutu backend'i de konteynerde
başlatır.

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
bağımlı olanlar kalır. `"refresh": true` önbelleği yok sayar ve repoyu
yeniden ayrıştırır. `"ref"` (dal, etiket ya da commit) verilirse varsayılan dal
yerine o analiz edilir; bulunamazsa `404`. Analiz edilen dalda desteklenen dilde
hiç dosya yoksa yanıttaki `notice` alanı bunu söyler ve kod içeren dalları
(`branches`: ad ve kaynak dosya sayısı) önerir. Yanıttaki `api` alanı uç noktaları, istemci çağrılarını
(bağlandıkları uç noktalarla), veri varlıklarını ve özet sayıları içerir.
`database` alanı tabloları (kolonlarıyla), yabancı anahtarları ve kodun
tablolara erişimlerini içerir. Hata kodları: `400` geçersiz adres, `404` düğüm yok,
`502` repo indirilemedi. `snapshot` alanı analiz edilen commit'i, sonucun önbellekten
gelip gelmediğini ve deponun türünü (`neo4j` / `memory`) verir. `metrics`
alanı metrik özetini, `architecture` alanı (kural dosyası varsa) ihlalleri,
`impact_model` alanı arayüzün kullandığı ağırlıkları ve eşikleri verir.
Format değiştiğinde önceki sürümle kaydedilmiş snapshot'lar yeniden analiz edilir.

Uzun süren işler için aynı istekler iş olarak da gönderilebilir:

| | |
|---|---|
| `POST /api/jobs/analyze` | `/api/analyze` gövdesi; `202` ve iş bilgisi döner. Aynı repo için çalışan bir iş varsa o döner |
| `POST /api/jobs/impact` | `/api/impact` gövdesi (`base` ya da `pr` zorunlu) |
| `GET /api/jobs/{id}` | Durum (`queued` / `running` / `done` / `failed` / `cancelled`), aşama, ilerleme, hata ve bittiğinde sonuç |
| `POST /api/jobs/accuracy` | `{"repo_url", "commit_sha"?, "commits"?}`: etki tahmininin geçmişle ölçülmesi (güven paneli); eşzamanlı sürümü `POST /api/impact/accuracy` |
| `DELETE /api/jobs/{id}` | İşi iptal eder (bir sonraki aşama ya da dosyada durur) |
| `GET /api/jobs/{id}/report?format=html\|json` | Biten işin raporu |

Hata kodları: `413` dosya sınırı aşıldı, `499` iptal edildi, `504` süre
sınırı aşıldı. Biten işler 30 dakika saklanır.

Diğer uç noktalar:

| | |
|---|---|
| `GET /api/snapshots?repo_url=...` | Reponun kayıtlı analizleri, en yenisi önce |
| `GET /api/queries` | Hazır sorgular ve Cypher metinleri |
| `POST /api/query` | `{"repo_url", "name", "commit_sha"?, "params"?}`: sorguyu çalıştırır (commit verilmezse son analiz) |
| `GET /api/diff?repo_url=...&old=<sha>&new=<sha>` | İki commit'in grafları arasında eklenen / silinen düğüm ve kenarlar (kısa SHA olur; `new` boşsa son analiz) |
| `POST /api/impact` | `{"repo_url", "base"?, "head"?, "pr"?, "limit"?}`: iki commit (dal, etiket, `HEAD~3` da olur) ya da PR numarası için değişiklik etkisi raporu. `head` boşsa varsayılan dal; `pr` verilirse PR'ın dal ayrım noktasıyla karşılaştırılır |
| `GET /api/metrics?repo_url=...&commit_sha=...` | Özet, paketler, döngüler, God Class'lar ve sıcak noktalar; `include_nodes=true` ile düğüm başına metrikler |
| `GET /api/violations?repo_url=...&commit_sha=...` | Repodaki `architecture.yml`'e göre ihlaller |
| `POST /api/violations` | `{"repo_url", "commit_sha"?, "rules"?, "compare"?}`: istekle verilen kurallar ve/veya başka bir commit'le karşılaştırma (drift) |

Yalnızca herkese açık `https://github.com/...` adresleri kabul edilir.

## Yapay zekâ ajanlarına bağlama (MCP)

Claude Code, Cursor gibi ajanlar CodeMap'e "bu fonksiyonu değiştirirsem ne
olur?" diye sorabilir. Web arayüzünü ya da backend'i başlatmak gerekmez; ajan
`codemap_mcp.py` sürecini kendisi açar. Ajanın ayar dosyasına (Claude Code'da
projenin kökündeki `.mcp.json`, Cursor'da `.cursor/mcp.json`) tam yollarla:

```json
{
  "mcpServers": {
    "codemap": {
      "command": "C:/yol/CodeMapEngine/.venv/Scripts/python.exe",
      "args": ["C:/yol/CodeMapEngine/codemap_mcp.py"]
    }
  }
}
```

| Araç | Ne döndürür |
|---|---|
| `impact_of` | Bir yapı değişirse etkilenenler: risk skoru, bağımlılık zinciri, uç noktalar, çalıştırılacak testler |
| `find_symbols` | Adının bir parçasıyla dosya, sınıf, fonksiyon, uç nokta, tablo arama |
| `analyze_project` | Özet: sayılar, en çok bağımlı olunan dosyalar, uç noktalar, tablolar |
| `change_impact` | GitHub'daki bir PR'ın ya da iki commit'in etkisi ve kırılan API istemcileri |

`project` olarak yerel klasör ya da herkese açık GitHub reposu verilir. Yerel
klasör commit edilmemiş değişikliklerle birlikte okunur ve dosyalar değişince
yeniden ayrıştırılır; kod bilgisayardan dışarı çıkmaz. (CodeMap dışarıya kod
göndermez; ajanın aldığı yanıtı kendi modeline iletmesi ajanın ayarıdır.)

## Geliştirme

```powershell
pytest --cov          # testler + kapsama
ruff check backend tests
```

Neo4j testleri yalnızca bir test veritabanı verildiğinde çalışır. Her test
kendi rastgele repo adıyla yazar ve iş bitince yazdığını siler:

```powershell
$env:NEO4J_TEST_URI = "bolt://localhost:7687"; $env:NEO4J_TEST_PASSWORD = "codemap-dev"; pytest tests/test_store.py
```

```powershell
cd frontend
npm run lint
npm run build
```

Her push'ta GitHub Actions aynı kontrolleri, Neo4j testleri dahil, çalıştırır
(`.github/workflows/ci.yml`).

## Yol haritası

Tamamlananlar: temel altyapı (Faz 0), LAAST ara temsili (Faz 1), uç nokta
tespiti ve diller arası API bağları (Faz 2), veritabanı şeması çıkarımı (Faz 3),
Neo4j ve commit bazlı geçmiş (Faz 4), ağırlıklı etki grafı, metrikler ve mimari
sapma (Faz 5), arka plan işleri, gruplu görünüm ve raporlar (Faz 6).
Devam eden: ölçüm altyapısı ve tahmin güveni (Faz 7). Sonraki fazlar ve rakip
araştırması için [docs/VIZYON.md](docs/VIZYON.md), ayrıntılı plan için
[docs/YOL_HARITASI.md](docs/YOL_HARITASI.md) dosyasına bakın.
