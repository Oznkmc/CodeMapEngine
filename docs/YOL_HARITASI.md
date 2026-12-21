# CodeMap Engine & API ImpactGuard — Bitirme Projesi Yol Haritası

> Hazırlanma: 17 Aralık 2026 · Kaynaklar: `CodeMapEngine Sunum.pdf` (10 slayt), `Kaynakların Özet Tablosu.docx` (20 makale), `Makale Özetleri.docx`, depodaki kod (`ead0d6b` + commit edilmemiş değişiklikler).
> Tarihler, teslimin **Haziran 2027 başı** olduğu varsayımıyla verildi; gerçek teslim tarihine göre kaydırın.

---

## 1. Sunumda söz verilenler ve bugünkü durum

| # | Sunumdaki iddia / bileşen | Dayandığı kaynak | Koddaki durum | Faz |
|---|---|---|---|---|
| 1 | Hataya toleranslı ayrıştırma (Tree-sitter) | MLCPD, stsearch | ✅ Var. Python, JS, TS/TSX, C#, Java ayrıştırılıyor; bozuk dosya analizi durdurmuyor. | — |
| 2 | Dosya / sınıf / fonksiyon grafı, çağrı-import-kalıtım kenarları | Sadyrin vd. (ASG) | ✅ Var (`code_parser.py`, `graph/builder.py`). | — |
| 3 | Blast-radius (etki yarıçapı) ve budama | CIG fikri | ✅ Var (`backend/app/impact/`): `git diff` → değişen semboller, ağırlıklı ve sönümlenen skor, risk sınıfı, API sözleşme kırılması. | 5 |
| 4 | **LAAST** — dilden bağımsız ara temsil | Curtis 2022, Schiewe vd., LARA | ✅ Var (`backend/app/laast/`), 4 dil adaptörü. | 1 |
| 5 | Yüksek seviyeli bileşen tespiti (uç nokta, veri varlığı) | ReSSA, Schiewe | ✅ Var (`backend/app/components/`), YAML kurallarıyla 6 sunucu, 8 istemci çerçevesi. | 2 |
| 6 | Diller arası bağ (TS ön yüz → Python/Java servis) | LAAST, slayt 4 | ✅ Var: `calls_api` kenarı; Train Ticket'ta 211 servisler arası çağrının 203'ü bağlandı. | 2 |
| 7 | ORM ve SQL'den **veritabanı şeması çıkarımı** | slayt 7 | ✅ Var (`backend/app/database/`): 5 ORM, `.sql` dosyaları, koddaki SQL; tablo okuma/yazma kenarları. | 3 |
| 8 | ASG'nin **Neo4j**'e yazılması, Cypher sorguları | Sadyrin vd. | ✅ Var (`backend/app/graph/store.py`, `neo4j_store.py`): commit başına snapshot, önbellek, hazır Cypher sorguları, snapshot farkı. | 4 |
| 9 | Mimari metrikler (kuplaj, iç içelik, karmaşıklık) | Coulin vd., Nord vd. | ✅ Var (`backend/app/metrics/`): Ca/Ce/I, paket A/D, çevrimsel karmaşıklık, WMC/ATFD/TCC ile God Class. | 5 |
| 10 | Graf metrikleri (genişlik, derinlik, aracılık, kararlılık) | Hu vd. (PyPI) | ✅ Var: fan-in/out, aracılık, derinlik/genişlik, döngüler (SCC). | 5 |
| 11 | Mimari sapma (architectural drift) tespiti | Nord vd. | ✅ Var: `architecture.yml` katman kuralları, ihlaller ve iki commit arasındaki fark. | 5 |
| 12 | Akıllı budama / bilişsel yük yönetimi | CodEx, ReSSA | ✅ Var: odak düğüme göre budama, klasör / Louvain modülü grupları, "yalnızca etki yolu" modu, kenar türü filtreleri. | 6 |
| 13 | Zafiyet yayılımı, kalıntı risk (RRS) | Fritz vd., Farhad & Dass | ❌ Yok. **Kapsam dışı / ileri çalışma** önerilir (bkz. §4). | ops. |
| 14 | Değerlendirme (doğruluk, performans) | tüm makaleler | ❌ Yok. Tezin en zayıf kalacağı yer burası. | 7, 12 |

**Özet (güncel, Faz 6 sonrası):** Tezin özgün katkısı olacak üç şey de uygulandı: **LAAST**, **diller arası API ve veritabanı bağları** ve **ağırlıklı etki analizi**. Bir commit ya da PR verildiğinde değişen semboller bulunuyor, etki ön yüzden tabloya kadar skorlanıyor, kırılan API istemcileri ve çalıştırılması gereken testler listeleniyor. Metrikler ve mimari kurallar her analizde hesaplanıyor. Analizler arka planda iş olarak ilerleme göstererek çalışıyor; arayüz büyük repoları gruplu gösteriyor ve sonuçlar HTML/JSON rapor olarak indirilebiliyor. Sırada en kritik adım olan **ölçüm** (Faz 7) var; sonrası için genişletilmiş plan [VIZYON.md](VIZYON.md) dosyasında.

*İlk sürümde (Faz 0 öncesi) durum:* kod, dört katmanlı boru hattının (ORM/SQL → LAAST → ASG → Neo4j) yalnızca "Tree-sitter ile ayrıştır, grafı çiz" kısmını karşılıyordu.

### Koddaki somut gözlemler

- **Testler bu makinede çalışmıyor:** `python -m unittest discover -s tests -t .` → `ModuleNotFoundError: tree_sitter_c_sharp`. Global Python'da bağımlılıklar kurulu değil; bir sanal ortam (`.venv`) ve `pip install -r requirements.txt` gerekiyor. `pytest` de yok.
- **Büyük bir değişiklik commit edilmemiş:** 10 dosyada +1013/−252 satır (parser taşınması, C#/TS desteği, testler). Önce bunu güvenceye alın.
- **İsim çözümleme sezgisel:** `_resolve` içinde "projede tek tanım varsa ona bağla" kuralı ve `obj.method()` → `method` kısaltması yanlış kenar üretebilir. Bu kenarların doğruluğu ölçülmeli (Faz 7).
- **Analiz eşzamanlı:** `/api/analyze` klonlama + ayrıştırma bitene kadar isteği bekletiyor; önbellek yok, aynı repo her seferinde baştan işleniyor.
- **Ön yüzde kullanılmayan ilişki türü:** `App.jsx` `has_method` tanımlıyor, arka uç bunu hiç üretmiyor.
- **README yok;** `frontend/dist/` derleme çıktısı izleniyor olabilir — `.gitignore` kontrol edilmeli.

---

## 2. Hedef mimari

```
GitHub repo / yerel klasör / git diff
        │
        ▼
[1] Dil adaptörleri (Tree-sitter: py, js/ts, cs, java, go)
        │  her dil kendi CST'sini LAAST'a çevirir
        ▼
[2] LAAST  (dilden bağımsız: Module, Type, Function, Call, Import, Field, Annotation)
        │
        ├──▶ [3a] Bileşen tanıyıcılar (YAML kuralları, ReSSA benzeri)
        │          Endpoint, ApiClientCall, DataEntity, Table, Query
        ▼
[4] ASG  (tek, tipli, yönlü graf)  ──▶  Neo4j (kalıcı) / NetworkX (bellek)
        │
        ▼
[5] CIG motoru: diff → değişen semboller → ağırlıklı yayılım → etki skoru
    Metrikler: Ca/Ce/I, fan-in/out, aracılık, derinlik, karmaşıklık
    Mimari kurallar: architecture.yml → ihlaller (drift)
        │
        ▼
[6] FastAPI (iş kuyruğu + önbellek)  ──▶  React Flow arayüzü + rapor
```

---

## 3. Adım adım plan

### Faz 0 — Temeli sağlamlaştır (22 Ara – 4 Oca, 1–2 hafta)

1. Commit edilmemiş çalışmayı anlamlı commit'lere bölüp kaydet (parser taşıma, C#/TS desteği, testler).
2. `.venv` oluştur; `requirements.txt` sürümlerini sabitle, `requirements-dev.txt` (pytest, pytest-cov, ruff) ekle.
3. Testlerin temiz geçtiğini doğrula; `pytest --cov` ile kapsama raporu al.
4. GitHub Actions: her push'ta test + lint.
5. `README.md`: kurulum, çalıştırma (`uvicorn backend.app.main:app`, `npm run dev`), mimari şema.
6. `.gitignore`'a `frontend/dist/`, `.venv/` ekle.
7. Danışmanla kapsamı kesinleştir: §4'teki "zorunlu / isteğe bağlı" ayrımını onaylat.

**Çıktı:** Yeşil CI, README, temiz `main`.

### Faz 1 — LAAST ara katmanı (5 – 25 Oca, 3 hafta)

> ✅ **Tamamlandı (17 Ara 2026).** `backend/app/laast/`: şema, Python / JS-TS / C# / Java adaptörleri, bağlayıcı, JSON + CLI. 8 gerçek kod tabanında eski çıktıyla karşılaştırıldı: düğümler birebir aynı; JS/TS kenarları birebir aynı; farklar yalnızca bilinçli iyileştirmeler (Python kalıtım/tür ipuçları, C# dönüş türleri, fonksiyon içindeki sınıfların sahipliği).

Tezin teorik çekirdeği; Curtis (2022) ve LARA'daki "sanal AST" fikrinin bu projedeki karşılığı.

1. **Şemayı tanımla** (`backend/app/laast/model.py`, dataclass veya Pydantic):
   `LModule`, `LType` (class/interface/enum/struct/record), `LFunction`, `LParameter`, `LField`, `LCall`, `LImport`, `LAnnotation` (decorator/attribute/annotation), `LStringLiteral`.
   Her düğümde: `lang`, `file`, `start_line`, `end_line`, `qualname`, `parent`.
2. **Ayrıştırıcıyı böl:** `code_parser.py`'deki dile özgü dallanmaları (`if ctx.lang == "csharp"`) dil adaptörlerine taşı:
   `adapters/python.py`, `adapters/javascript.py` (JS/TS/TSX), `adapters/csharp.py`. Her biri `CST → list[LNode]` üretir.
3. **Graf kurucuyu LAAST'tan besle:** `GraphBuilder` artık Tree-sitter düğümü görmez, sadece LAAST görür. İsim çözümleme (`_resolve`) LAAST üzerinde ve dilden bağımsız çalışsın.
4. **Java adaptörü ekle** (`tree-sitter-java`). Neden: değerlendirmede kullanılacak *Train Ticket* benchmark'ı Java/Spring; ReSSA/LAAST makaleleriyle doğrudan kıyas yapmayı sağlar. Zaman kalırsa Go.
5. **Serileştirme:** LAAST'ı JSON olarak dışa aktar (MLCPD'nin "meta veri + düz düğüm dizisi" düzenini örnek al). Tezde "dil bağımsızlığı" kanıtı olarak aynı kodun Python ve Java hâlinin benzer LAAST ürettiğini göster.
6. **Testler:** Her adaptör için küçük örnek proje (`tests/fixtures/<dil>/`) ve "aynı yapı → aynı LAAST" testleri. Mevcut testler yeşil kalmalı.

**Çıktı:** 5 dil, ortak şema, mevcut özellikler kaybolmadan yeni katman üzerinde çalışıyor.

### Faz 2 — Bileşen tespiti ve diller arası API bağları (26 Oca – 15 Şub, 3 hafta)

> ✅ **Tamamlandı (17 Ara 2026).** `backend/app/components/`: YAML kural motoru (`rules/server.yml`, `client.yml`, `entities.yml`), yol normalleştirme, `(metot, yol)` eşleştirmesi; grafa `endpoint` düğümü ile `handled_by` ve `calls_api` kenarları. Desteklenen: FastAPI, Flask, Express, NestJS, ASP.NET Core, Spring; `fetch`, `axios`, `$.ajax`, `requests`, `HttpClient`, `RestTemplate`, `WebClient`. Train Ticket (703 dosya, 4 sn): 263 uç nokta, 211 `RestTemplate` çağrısının 203'ü bağlandı, belirsiz eşleşme yok. Arayüz: uç nokta düğümü, "API bağları" paneli; büyük graflar için ELK Web Worker'da ve güvenli yerleşim stratejisiyle.
>
> Bilinen sınırlar: değişkende tutulan adresler (`fetch(url)`), Express'te `app.use("/api", router)` ile verilen dosyalar arası önekler, FastAPI `include_router(prefix=...)` önekleri ve Feign istemcileri çözülmüyor. Sonek eşleşmesi bunların bir kısmını telafi ediyor.

"API ImpactGuard" adının karşılığı. ReSSA'nın kural tabanlı yaklaşımı + PolyglotPiranha'nın bildirimsel kural fikri.

1. **Kural formatı** (`rules/*.yml`): bir LAAST desenini bileşene eşler. Örnek:
   ```yaml
   - id: fastapi-endpoint
     match: { kind: function, annotation: "app.(get|post|put|delete|patch)" }
     emit: { component: Endpoint, method: "$1", path: "annotation.arg[0]" }
   ```
2. **Sunucu uç noktaları:** FastAPI/Flask (decorator), Express (`app.get`, `router.post`), ASP.NET (`[HttpGet]`, `MapGet`), Spring (`@GetMapping`, `@RequestMapping` sınıf öneki ile birleşik yol).
3. **İstemci çağrıları:** `fetch`, `axios.*`, `HttpClient.GetAsync`, `RestTemplate`, `requests.*`. URL'deki sabit kısmı çıkar; şablon değişkenlerini normalleştir (`/api/users/${id}` → `/api/users/{}`).
4. **Eşleştirme:** `(HTTP metodu, normalleştirilmiş yol)` ile istemci çağrısını uç noktaya bağla → `calls_api` kenarı. Bu, TS ön yüz ile Python/Java arka uç arasındaki **diller arası** kenardır; slayt 4'ün somut kanıtı.
5. **Veri varlıkları:** Python `@dataclass`/Pydantic, C# `record`, Java `@Entity`/DTO → `DataEntity`. Endpoint ↔ istek/yanıt gövdesi tipi kenarı.
6. **Arayüz:** düğüm türü olarak Endpoint/Entity, kenar olarak `calls_api` göster.

**Çıktı:** Bir ön yüz bileşeninden arka uç fonksiyonuna kadar tek grafta yol bulunabiliyor.

### Faz 3 — Veritabanı şeması çıkarımı (16 Şub – 8 Mar, 3 hafta)

> ✅ **Tamamlandı (18 Ara 2026).** `backend/app/database/`:
> - **Şema kaynakları:** JPA, Spring Data MongoDB, SQLAlchemy, Django, EF Core ve TypeORM varlıkları (her ORM'in varsayılan adlandırmasıyla) ve sqlglot ile `.sql` dosyalarındaki `CREATE`/`ALTER TABLE`.
> - **Birleştirme:** Aynı tablo ORM'den ve SQL'den geliyorsa tek düğüm olur.
> - **Erişim:** Spring Data / TypeORM depoları, EF `DbSet`, Django `objects`; çağrı argümanlarında, `@Query`'de, sabitlerde ve yerel değişkenlerde (`sql = "..."`) duran SQL.
> - **Graf:** `table`/`column` düğümleri; `maps_to`, `foreign_key`, `reads_table`, `writes_table` kenarları.
> - **Kapsam:** Mikroservislerde tablolar servise göre ayrılır.
> - **LAAST eklemeleri:** alan anotasyonları, ilk değer ve tür metni; string atanan değişkenler için `LConstant`.
> - **Train Ticket (0,3 sn):** 28 tablo, 190 kolon; 27 varlığın tümü eşlendi; 150 yazma, 445 okuma erişimi. `orders.status` kolonunun etkisi ön yüze (`client_order_list.js`) kadar 157 yapıya ulaşıyor (Faz 4'teki bağlayıcı düzeltmesinden sonra 300).
> - **Arayüz:** tablo/kolon düğümleri ve "Veritabanı" paneli.
> - **Yan düzeltmeler:**
>   - Bağlayıcının "projede tek tanım" eşleşmesi artık aynı dil ailesiyle sınırlı. Önceden TS'teki `axios.get` Java'daki bir `get` metoduna bağlanabiliyordu.
>   - Etkilenenler ekrana sığmadığında seçilen yapı ortalanıyor.
>
> **Bilinen sınırlar:**
> - Etki tablo düzeyinde (kolon düzeyi Faz 5).
> - SQLAlchemy ORM sorguları (`session.query(User)`, `select(User)`) erişim olarak sayılmıyor; yalnızca ham SQL sayılıyor.
> - Prisma, Sequelize ve Mongoose desteklenmiyor.
> - Tablo adı çalışma anında kurulan SQL çözülmüyor.
> - C#'taki özel depo arayüzleri (`IOrderRepository`) yalnızca çağrı grafı üzerinden tabloya ulaşıyor.

Slayt 7'deki "araç parçalanmışlığını giderme" iddiası.

1. **ORM modelleri → tablo/kolon düğümleri:**
   - SQLAlchemy (`__tablename__`, `Column`, `relationship`), Django (`models.Model`, `ForeignKey`)
   - EF Core (`DbSet<T>`, `[Table]`, `[Key]`, `OnModelCreating` içindeki basit `HasOne/HasMany`)
   - JPA (`@Entity`, `@Table`, `@Column`, `@OneToMany`)
   - (isteğe bağlı) Prisma şeması, Sequelize `define`
2. **Ham SQL:** `.sql` migration dosyaları ve koddaki SQL string literal'leri `sqlglot` ile ayrıştır → `CREATE TABLE` ile şema, `SELECT/INSERT/UPDATE/DELETE` ile `reads_table`/`writes_table` kenarları.
3. **Bağlar:** `Entity —maps_to→ Table`, `Table —fk→ Table`, `Function —reads/writes→ Table`.
4. **Sonuç zinciri:** `UI bileşeni → calls_api → Endpoint → calls → Servis → writes_table → Table`. Bir kolon değişikliğinin ön yüze kadar etkisi gösterilebilir — sunumda vurgulanacak demo senaryosu.

**Çıktı:** ER diyagramı + kod grafı tek grafta.

### Faz 4 — ASG kalıcılığı ve Neo4j (9 – 22 Mar, 2 hafta)

1. `GraphStore` arayüzü: `NetworkXStore` (varsayılan, testlerde) ve `Neo4jStore`.
2. `docker-compose.yml`: Neo4j + backend.
3. Düğüm etiketleri: `:File :Type :Function :Endpoint :Entity :Table`; kenarlar `:CALLS :IMPORTS :CALLS_API :WRITES ...`; her snapshot için `repo`, `commit_sha` özelliği.
4. Tezde kullanılacak **örnek Cypher sorguları** (Sadyrin vd.'nin yaklaşımının genellenmesi):
   - Bir tabloya yazan tüm uç noktalar
   - Kimlik doğrulama dekoratörü olmayan ama tabloya yazan uç noktalar (güvenlik örneği)
   - İki commit arasında eklenen/silinen kenarlar
5. Analiz sonuçlarını `commit_sha` ile önbelleğe al; aynı commit tekrar ayrıştırılmasın.

**Çıktı:** Kalıcı graf, sorgulanabilir geçmiş.

> ✅ **Tamamlandı (18 Ara 2026).**
> - **Depolar:**
>   - `GraphStore` arayüzü.
>   - `NetworkXStore`: bellekte, varsayılan; en son kullanılan 8 snapshot tutulur.
>   - `Neo4jStore`: `NEO4J_URI` verilirse kullanılır. Neo4j'ye ulaşılamazsa bellek deposuna düşülür.
> - **Neo4j modeli:**
>   - Her düğüm `:CodeNode` ile birlikte `:File`, `:Class`, `:Function`, `:Endpoint`, `:Table`, `:Column` ya da `:Entity` etiketlerinden birini alır.
>   - Grafın her ilişkisi aynı adlı bir Neo4j ilişkisi olur (`:CALLS`, `:WRITES_TABLE` …).
>   - Düğümler `repo` ve `commit_sha` taşır; snapshot'ın kendisi `:Snapshot` düğümüdür ve API/veritabanı özetlerini de saklar.
>   - Toplu yazma 2000'lik `UNWIND` gruplarıyla yapılır. Aynı commit yeniden yazılırsa eskisi silinir.
> - **Önbellek:** `git ls-remote` ile son commit, indirmeden öğrenilir. Aynı commit depodan okunur; Train Ticket'ta 17 sn yerine 2,6 sn sürüyor. `refresh` ile atlanabilir.
> - **Sorgular** (`backend/app/graph/queries.py`): `endpoints_writing_table`, `unauthenticated_writes`, `table_users`.
>   - Her birinin Cypher metni ve NetworkX karşılığı var; testler gerçek Neo4j'de ikisinin aynı sonucu verdiğini doğruluyor.
>   - Kimlik doğrulama sorgusu için sembollerin anotasyon adları grafa taşındı.
> - **Fark:** `GET /api/diff` iki commit arasında eklenen ve silinen düğüm ve kenarları verir. Neo4j'de bu Cypher'la hesaplanır.
> - **API:** `/api/snapshots`, `/api/queries`, `/api/query`, `/api/diff`; analiz yanıtına `snapshot` alanı eklendi.
> - **Altyapı:** `docker-compose.yml` (Neo4j + backend), `Dockerfile`, `.env.example`. CI'da Neo4j servisi var, Neo4j testleri her push'ta çalışıyor.
> - **Train Ticket sonuçları:**
>   - 5.713 düğüm ve 17.470 kenar Neo4j'ye yazıldı.
>   - 58 uç nokta 20 tabloya yazıyor. `orders` tablosuna yazan 7 uç noktanın ikisi `GET` isteği; HTTP anlamına aykırı bir bulgu.
> - **Yan düzeltme (bağlayıcı):** `service.create()` gibi başka bir nesne üzerinden yapılan çağrı, çağıran metotla aynı adı taşıyorsa çağıranın kendisine çözülüp öz-döngü diye atılıyordu. Train Ticket'taki denetleyicilerin çoğu bu desende.
>   - Düzeltmeyle 377 çağrı kenarı eklendi.
>   - Tabloya yazan uç nokta sayısı 29'dan 58'e çıktı.
>   - `orders.status` etkisi 157'den 300 yapıya çıktı.
>
> **Bilinen sınırlar:**
> - Kimlik doğrulama yalnızca anotasyonlardan okunuyor. Train Ticket gibi yol tabanlı güvenlik (`antMatchers`) kullanan projelerde sorgu tüm yazan uç noktaları döndürüyor.
> - Snapshot'lar her commit için tam kopya; graflar arasında ortak düğüm paylaşılmıyor. Bu, birkaç düzine commit için sorun değil.
> - Önbellek varsayılan dalın son commit'ine bakıyor; eski bir commit'i analiz etmek henüz mümkün değil.
> - ~~Arayüzde snapshot listesi ve sorgu paneli yok.~~ Faz 6'da eklendi.

### Faz 5 — CIG, metrikler ve mimari sapma (23 Mar – 19 Nis, 4 hafta)

Projenin "analiz" tarafı; tezin sonuç bölümünü besleyen kısım.

1. **Değişiklik girdisi:** iki commit veya PR verildiğinde `git diff`'ten değişen satır aralıklarını al → LAAST satır bilgisiyle **değişen sembollere** eşle (sadece "düğüm adı yaz" değil).
2. **Ağırlıklı yayılım (Change Impact Graph):**
   - Kenar türüne göre ağırlık (`calls_api` ve `writes_table` > `calls` > `imports` > `uses`)
   - Mesafeye göre sönümlenme: `skor = Σ ağırlık × λ^mesafe`
   - Çıktı: etkilenen düğümler, skor, risk sınıfı (yüksek/orta/düşük), etkilenen uç nokta ve tablo listesi
   - **API sözleşme kırılması:** uç noktanın yolu/metodu/parametresi değiştiyse ona `calls_api` ile bağlı istemcileri "kırılır" diye işaretle
3. **Metrikler** (`backend/app/metrics/`):
   - Modül düzeyi: afferent/efferent kuplaj (Ca, Ce), kararsızlık `I = Ce/(Ca+Ce)` (Nord vd.'nin kullandığı kararlılık metrikleri)
   - Graf düzeyi: fan-in/fan-out, aracılık (betweenness), derinlik ve genişlik (Hu vd.)
   - Fonksiyon düzeyi: çevrimsel karmaşıklık (Tree-sitter'da dal düğümleri sayılarak), satır sayısı
   - Sınıf düzeyi: basit God Class sezgiseli (WMC, ATFD, TCC eşikleri; Sharma & Chhabra'ya atıf — meta-sezgisel eşik türetme kapsam dışı)
4. **Mimari sapma:** `architecture.yml` ile hedef katmanlar ve yasak bağımlılıklar:
   ```yaml
   layers:
     domain: "src/domain/**"
     api: "src/api/**"
   forbidden:
     - from: domain
       to: api
   ```
   İhlalleri listele; iki commit arasında ihlal sayısının değişimini "drift" olarak raporla.
5. **Döngüsel bağımlılıkları** (`nx.simple_cycles` / güçlü bağlı bileşenler) raporla.

**Çıktı:** `POST /api/impact` (diff → etki raporu), `GET /api/metrics`, `GET /api/violations`.

> ✅ **Tamamlandı (18 Ara 2026).**
> - **Değişiklik girdisi** (`backend/app/impact/changes.py`, `git_fetcher.HistoryRepo`):
>   - Repo içeriksiz (`--filter=blob:none`) klonlanır; her commit bir `git worktree`'ye açılıp analiz edilir ve snapshot olarak saklanır.
>   - İki commit, dal, etiket, `HEAD~n` ya da PR numarası (PR'ın dal ayrım noktasıyla) verilebilir.
>   - `git diff -U0` blokları satır aralığıyla sembollere eşlenir: en içteki sembol; aynı blokta bir alt sembol değiştiyse kapsayan sınıf sayılmaz. Eklendi / değişti / silindi ayrımı; silinen semboller eski commit'in grafında yayılır.
> - **CIG** (`backend/app/impact/cig.py`): kenar türü ağırlıkları, λ = 0,85 sönümlenme, düğüm başına en güçlü yol (en-iyi-önce arama), birden çok değişiklik için `1 − Π(1 − s)`. Risk eşikleri 0,5 / 0,25. Her etkilenen yapı için açıklama zinciri. Kurucu değişikliği, sınıfın örneklendiği yerlere yayılır.
>   - Sunumdaki `Σ ağırlık × λ^mesafe` toplamı yerine en güçlü yolun çarpımı kullanıldı: toplam, çok yollu düğümlerde 1'i aşıyor ve skor olasılık gibi okunamıyordu.
> - **Sözleşme kırılması:** istemcisi olan uç nokta kaldırıldıysa ya da yolu değiştiyse veya işleyicinin imzası (parametre türleri dahil) değiştiyse istemciler `breaking` ve yüksek risk.
> - **Testler:** etkilenen test fonksiyonları ayrı listelenir ("çalıştırılması gereken testler").
> - **Metrikler** (`backend/app/metrics/`): çevrimsel karmaşıklık (4 dilde dal düğümleri + mantıksal operatörler), LOC, fan-in/out, Ca/Ce/I, aracılık, paket A/I/D, derinlik/genişlik, SCC döngüleri, WMC/ATFD/TCC ile God Class. Soyutluk için LAAST'a `abstract` (arayüz, `abstract` sınıf, Python `ABC`/`Protocol`) eklendi.
> - **Mimari sapma** (`backend/app/metrics/architecture.py`): `architecture.yml` (katman globları, `forbidden`, `allowed`), dosya düzeyinde ihlaller ve iki commit arasındaki drift.
> - **API:** `POST /api/impact`, `GET /api/metrics`, `GET`/`POST /api/violations`; analiz yanıtına `metrics`, `architecture`, `impact_model`.
> - **Arayüz:** seçime göre ağırlıklı skor ve risk (sunucuyla aynı model); riske / uzaklığa göre liste; haritada risk renkleri; düğüm metrikleri paneli; kenar çubuğunda "Mimari ve metrikler" (döngüler, God Class'lar, karmaşık fonksiyonlar, ana diziden uzak paketler, kural ihlalleri).
> - **Yan düzeltme (bağlayıcı):** test dosyalarındaki semboller artık yalnızca test dosyalarından çağrılabilir. Train Ticket'ta üretim kodu Java'nın aynı paket görünürlüğü yüzünden test sahtelerine bağlanıyor, 47 dosyalık sahte bir döngü oluşuyordu.
> - **Train Ticket sonuçları:**
>   - Metrikler 0,14 sn: 7 döngü (63 dosya; en büyüğü `old-docs` altındaki 42 dosyalık eski kütüphane, ardından servisler arası 9 dosyalık bir REST döngüsü), 3 God Class (`TraceTranslator` WMC 210, `TFilter`, `RebookServiceImpl`), CC > 10 olan 82 fonksiyon, derinlik 19.
>   - `313886e` (#243): 17 değişen sembol → 67 etkilenen yapı (25 yüksek), 17 uç nokta, 47 test. `2ab3207` (#171): 9 sembol → 11 yapı, 4 uç nokta, 7 test.
>   - Bir commit çifti ilk kez ~30 sn (iki tam analiz), önbellekten 3,7 sn.
>
> **Bilinen sınırlar:**
> - Alan erişimi yalnızca alan üzerinden yapılan çağrılardan çıkarılıyor (`repo.save()`); düz okuma/yazma (`this.count++`) görülmüyor. TCC bu yüzden olduğundan düşük, ATFD ise yalnızca erişimci çağrılarına dayalı bir yaklaşım.
> - Paket = klasör kabul ediliyor; Ca/Ce dosya düzeyinde. Tablo etkisi hâlâ tablo düzeyinde.
> - Ağırlıklar ve λ elle seçildi; Faz 7'de gerçek değişikliklerle ayarlanacak.
> - Diff analizi iki commit'i baştan ayrıştırıyor; artımlı ayrıştırma yok.

### Faz 6 — Arka uç olgunluğu ve arayüz (20 Nis – 3 May, 2 hafta)

1. **Asenkron iş:** `/api/analyze` iş kimliği döndürsün; ilerleme `/api/jobs/{id}` ile sorgulansın (FastAPI `BackgroundTasks` yeterli). Repo boyutu ve süre sınırları.
2. **Bilişsel yük yönetimi (CodEx'ten esinle):**
   - Hiyerarşik görünüm: klasör → dosya → sınıf → fonksiyon; tıklayınca açılan/kapanan gruplar
   - Topluluk tespiti (Louvain, `networkx.community`) ile otomatik modül kümeleri
   - Kenar türü filtreleri; "yalnızca etki yolu" modu
3. **Etki görünümü:** skor ısı haritası, etkilenen uç nokta/tablo listesi, diff yan yana.
4. **Metrik paneli:** en riskli 10 modül, ihlaller, döngüler.
5. **Rapor dışa aktarma:** JSON + tek sayfa HTML/PDF (tez ekleri ve demo için).
6. `App.jsx` 650 satır — bileşenlere bölün (`GraphView`, `SidePanel`, `ImpactReport`, `api.js`).

**Çıktı:** Jüriye canlı gösterilebilecek demo.

> ✅ **Tamamlandı (18 Ara 2026).**
> - **İş kuyruğu** (`backend/app/jobs.py`, `progress.py`): `BackgroundTasks` yerine 2 iş parçacıklı havuz; ilerleme, iptal ve süre sınırı için analiz kodu `progress.report(aşama, i, n)` çağırıyor. Aynı istek için çalışan iş yeniden kullanılıyor. `POST /api/jobs/analyze`, `POST /api/jobs/impact`, `GET`/`DELETE /api/jobs/{id}`, `GET /api/jobs/{id}/report`.
> - **Sınırlar:** en fazla 10.000 kaynak dosya (`CODEMAP_MAX_FILES`, aşılırsa 413), analiz 600 sn, etki 900 sn (aşılırsa 504).
> - **Modül kümeleri** (`metrics.modules`): yönsüz, ağırlıklı dosya grafında Louvain; küme adı, boyutu, iç/dış bağlantıları ve bağlılık oranı. Train Ticket'ta 23 küme, Q = 0,69; kümeler büyük ölçüde mikroservislerle örtüşüyor.
> - **Riskli dosyalar:** `Ca × toplam CC`; en riskli 10 dosya kenar çubuğunda ve raporda.
> - **Rapor dışa aktarma** (`backend/app/report.py`): tek sayfa, bağımsız HTML (yazdırma stiliyle PDF'e dönüşüyor) ve JSON; analiz ve etki için ayrı.
> - **Arayüz:**
>   - İlerleme kartı aşama, dosya sayısı ve iptal düğmesiyle.
>   - Klasör / modül grupları iç içe ELK yerleşimiyle; 150'den büyük repolar gruplu ve kapalı açılıyor (Train Ticket: 703 dosya → 74 kutu).
>   - "Yalnızca etki yolu" modu.
>   - Değişiklik etkisi paneli: commit / PR girişi, raporda etkilenenler, değişenler, testler ve yan yana diff sekmeleri, haritada risk ısı haritası.
>   - Snapshot listesi ve hazır sorgular paneli (Faz 4'ün eksik kalan arayüz kısmı).
>   - `App.jsx` zaten Faz 1'de bölünmüştü; yeni parçalar `ImpactReport.jsx` ve `AnalysisPanels.jsx`.
> - **Yan düzeltme (bağlayıcı):** `get`, `add`, `split` gibi yaygın metot adları, alıcının türü bilinmiyorsa projedeki aynı adlı metoda bağlanmıyor. Riskli dosya sıralamasında `dict.get()` çağrılarının `JobManager.get`'e bağlandığı görülünce fark edildi. Train Ticket'ta döngüler 7 (63 dosya) → 10 (37 dosya), derinlik 19 → 18 oldu; `313886e` etki sonuçları değişmedi.
>
> **Bilinen sınırlar:**
> - İş durumu bellekte; sunucu yeniden başlayınca kaybolur (sonuçlar snapshot olarak saklandığı için analiz tekrarı önbellekten gelir). Birden çok sunucu süreci için Redis/RQ gibi bir kuyruk gerekir.
> - İptal işbirlikçi: dosya ya da aşama arasında duruyor; tek bir uzun `git clone` sürerken anında durmaz.
> - Etki raporu haritada son analiz edilen commit'in grafı üzerinde gösteriliyor; eski commit'te silinen semboller yalnızca listede görünür.
> - Modül adları klasör yollarından türetiliyor; anlamlı adlandırma yok.

> **Faz 7 ve sonrası yeniden planlandı (18 Ara 2026).** Rakip araştırması ve gerekçeler: [VIZYON.md](VIZYON.md). Eski "Faz 7 — Değerlendirme" ikiye bölündü: ölçüm altyapısı ve etki isabeti (RQ1–RQ3) Faz 7'ye, hata toleransı, başarım, rakip kıyası ve kullanıcı çalışması Faz 12'ye. Eski "Faz 8 — Tez" artık Faz 13.

### Faz 7 — Ölçüm altyapısı ve güven paneli ⚠️ en kritik faz

Makalelerin hepsi sayısal sonuç veriyor; tezin de vermesi gerekir. Ölçüm ilk yapılır, çünkü sonraki her özellik aynı altyapıyla ölçülecek.

1. **Etki isabeti (RQ3):** commit geçmişinden. Bir commit'te değişen bir dosya tohum alınır; tahmin edilen etki kümesi aynı commit'te gerçekten değişen diğer dosyalarla kıyaslanır → precision@k, recall@k, MRR. Taban çizgileri: (a) yalnızca import grafı, (b) ağırlıksız erişilebilirlik (`ancestors`, rakiplerdeki "blast radius"), (c) ağırlıklı CIG. Ağırlıklı CIG'nin daha iyi olduğunu göstermek ana sonuç olur.
2. **Güven paneli:** aynı ölçüm arayüzde, analiz edilen repo için: "Bu repoda etki tahmini: kesinlik %X, duyarlılık %Y (son N commit)".
3. **Bileşen tespiti doğruluğu (RQ1):**
   - Veri: **Train Ticket** (Java/Spring, ~40 mikroservis) — ReSSA ve LAAST makaleleriyle aynı benchmark; ek olarak 2–3 çok dilli açık kaynak proje.
   - Uç noktalar ve istemci çağrıları için **ground truth** dosyası; precision/recall/F1. Kıyas: makalelerdeki %92–100 aralığı.
4. **Çağrı grafı doğruluğu (RQ2):** rastgele 200 kenar örneklenir, elle doğru/yanlış etiketlenir → precision. Etiketleme için CSV üretilir.
5. Sonuçlar `evaluation/` klasöründe tekrar üretilebilir betikler ve tablolar olarak.

**Çıktı:** RQ1–RQ3 tabloları, `POST /api/impact/accuracy`, arayüzde güven paneli.

> 🟡 **Devam ediyor (18 Ara 2026).**
> - **RQ3 ve güven paneli tamam:** `backend/app/impact/accuracy.py`, `POST /api/jobs/accuracy`, kenar çubuğunda "Tahmin güveni", etki raporunda risk sınıfı isabeti, `evaluation/impact_accuracy.py` (`--exact`: her commit ebeveyninin grafıyla).
> - **İlk bulgu (Train Ticket, kesin mod, 40 commit / 284 sorgu):** risk sınıfları anlamlı ve sıralı (yüksek / orta / düşük riskli tahminlerin %18,4 / %14,1 / %5,5'i birlikte değişiyor). Elle seçilmiş ağırlıklar ağırlıksız erişilebilirlikten ayırt edilemiyor (P@1 23,2 / 23,9; MAP eşit). "Aynı klasör" tabanı önde (P@1 34,2), çünkü birlikte değişimin yalnızca %11'i etki yönünde; %29'u kardeş, %49'u bağsız dosyalarda. Hızlı modda (bugünkü grafla) graf yöntemleri daha kötü çıkıyor; tezde kesin mod esas alınmalı. Statik grafın davranışsal veriyle birleştirilmesi (Faz 9) ölçümle gerekçelendi. Ayrıntı: `evaluation/README.md`.
> - **RQ2 tamam:** `evaluation/edge_precision.py` 280 kenarlık katmanlı örneklem (`evaluation/data/train-ticket/edges_sample.csv`), etiketlendi. Önce: `calls` %71,4 (142/199), `calls_api` %100 (50/50), `inherits` %100 (30/30). 57 yanlış çağrının 49'u alıcının türü dikkate alınmadığı için. Düzeltme: alıcı türüne dayalı çözümleme (`backend/app/laast/receivers.py`, analiz sürümü 4). Sonra (`edge_precision recheck`, aynı commit): `calls` **%92,7** (87,4–95,9); 142 doğru kenarın 140'ı kaldı, 57 yanlışın 46'sı gitti. Kalan yanlışların çoğu tür bilgisi olmayan JavaScript'te.
> - **RQ1 tamam:** `evaluation/endpoint_accuracy.py`, CodeMap + bağımsız metin taramasından 593 aday, kaynakla etiketlendi (`evaluation/data/train-ticket/endpoints.csv`). Önce: uç nokta F1 98,3, istemci çağrısı F1 82,5 (duyarlılık %70,9). Düzeltmeler (analiz sürümü 5): yerel değişkendeki URL'nin çözülmesi, AngularJS `$http` kuralı, Node `bin/` klasörünün okunması, Express `app.use` öneki. Sonra: uç nokta kesinlik %100 / duyarlılık %99,3 (F1 99,6), istemci çağrısı kesinlik %100 / duyarlılık %86,9 (F1 93,0). Hedefi kodda olan çağrıların %99'u doğru uç noktaya bağlanıyor. Kalan eksikler fonksiyonlar arası izleme gerektiriyor.
> - **RQ3 düzeltme sonrası (kesin mod):** P@1 23,2 → 26,1, MRR 29,8 → 32,0; risk sınıfları arasındaki fark büyüdü (yüksek %19,3, düşük %4,4).
> - **RQ3 dört repoda tamam (21 Ara 2026):** fastapi template, petclinic microservices, eShop, Train Ticket; kesin modda P@1 %18,7–24,3. Diller arası graf, yalnızca import grafını servisler arası konuşan repolarda açıkça geçiyor (eShop 20,2 / 0,2). Risk sınıfları dört repoda da sıralı. Ağırlıklandırma ağırlıksız erişilebilirlikten ayırt edilemiyor. "Aynı klasör" taban çizgisi P@1'de önde; birlikte değişen çiftlerin %28–67'sinin graf bağı yok. Bu, Faz 9'un (birlikte değişim verisiyle öğrenen ağırlıklar) ölçülmüş gerekçesi.
> - **Arayüz (21 Ara 2026):** kenar çubuğu sekmelere bölündü, terimlere "?" açıklamaları, Sözlük ve "Harita nasıl okunur?" rehberi eklendi.
> - **Kalan:** RQ1–RQ2'nin ikinci bir repoda tekrarı isteğe bağlı; Faz 7 kapanabilir.

### Faz 8 — Ürün temeli

Yerel klasör / özel repo / GitLab desteği, artımlı analiz (yalnızca değişen dosyalar), kalıcı iş kuyruğu, `codemap` CLI, ön yüz testleri (Vitest + Playwright), tür denetimi, mimari karar kayıtları (`docs/adr/`), CodeMap'in kendi `architecture.yml`'i.

### Faz 9 — Derin analiz

Git davranışsal katman: değişim sıklığı, birlikte değişen dosyalar, **gizli bağımlılıklar** (birlikte değişen ama statik bağı olmayan), sahiplik ve önerilen gözden geçirenler. CIG ağırlıklarının birlikte değişim verisinden kalibrasyonu. **Kolon düzeyinde veri soy ağacı** (kolon → ORM alanı → DTO → JSON → ön yüz). Ölü kod, test boşluğu.

### Faz 10 — Sözleşmeler ve entegrasyon

Koddan OpenAPI üretimi ve iki commit arasında sözleşme farkı; PR botu / GitHub Action ve kalite kapısı; SARIF çıktısı; MCP sunucusu; "ya şöyle yapsaydım?" simülatörü (sil / yeniden adlandır / imza değiştir).

### Faz 11 — Arayüz 2.0

Semantik yakınlaştırma, büyük graflar için WebGL, ek görünümler (servis haritası / C4, bağımlılık matrisi, 3B kod şehri, Sankey), kod görüntüleyici, etki dalgası animasyonu, komut paleti, iki commit karşılaştırma katmanı, zaman makinesi, karanlık tema, Türkçe/İngilizce, demo modu.

### Faz 12 — Genişletilmiş değerlendirme

1. **Hata toleransı (RQ4):** dosyalara yapay sözdizimi hataları enjekte edilir; çıkarılan düğüm/kenar oranının ne kadar korunduğu ölçülür.
2. **Başarım (RQ5):** 1K / 10K / 100K+ satır projelerde süre ve bellek; dil başına dağılım; artımlı analizin kazancı.
3. **Rakip kıyası:** aynı commit'lerde ağırlıksız blast radius araçları ile CIG; Train Ticket üzerinde mimari geri kazanım çalışmalarının ölçütleriyle uç nokta tespiti.
4. 5–8 kişilik kullanıcı çalışması: "Bu değişiklik neyi etkiler?" sorusunu araçla / araçsız cevaplama süresi ve doğruluğu (CodEx'teki gibi).

### Faz 13 — Tez yazımı ve sunum (her fazın sonunda taslak)

Yazımı sona bırakmayın; her fazın sonunda ilgili bölümün taslağını yazın.

| Tez bölümü | Beslendiği faz |
|---|---|
| 1. Giriş, problem (drift, rework) | Sunum slayt 2–3 (hazır) |
| 2. Literatür ve araç karşılaştırması | Kaynak tablosu + [VIZYON.md](VIZYON.md) §1; sütunlar: diller arası, DB, kolon düzeyi, ağırlıklı etki, sözleşme, davranışsal veri, ölçülmüş doğruluk, CI; son satır CodeMap |
| 3. Yöntem: LAAST şeması, kurallar, DB çıkarımı | Faz 1–3, 9 |
| 4. Uygulama: mimari, Neo4j, API, arayüz | Faz 4, 6, 8, 10, 11 |
| 5. CIG ve metrikler (formüller) | Faz 5, 9 |
| 6. Değerlendirme (RQ1–RQ5) | Faz 7, 12 |
| 7. Sınırlılıklar ve ileri çalışma | §4'teki kapsam dışı maddeler |

Sunum için 5 dakikalık **canlı demo senaryosu**: tablo kolonunu değiştir → diff ver → ön yüzdeki etkilenen bileşene kadar kırmızı yol + risk skoru + güven paneli.

---

## 4. Kapsam önerisi

**Zorunlu (tezin iddiası bunlara dayanıyor):** Faz 0, 1, 2, 3, 5, 7, 12.
**Güçlü tavsiye:** Faz 4 (Neo4j sunumda açıkça vaat edildi), Faz 6'nın asenkron iş + hiyerarşik görünüm kısımları.

**İleri çalışmaya bırakılması önerilenler** (sunumda anılıyor ama tek kişilik bitirme projesi için ağır):
- Kod dil modelleriyle **Residual Risk Scoring** (CodeBERT/UniXCoder) — ayrı bir araştırma projesi büyüklüğünde.
- **SIR tabanlı zafiyet yayılım simülasyonu** — istenirse Faz 5'teki yayılım motoruna "bir düğümü zafiyetli işaretle, yayılımı göster" şeklinde basit bir mod olarak eklenebilir (1–2 gün).
- stsearch/STMatch tarzı kısmi kodla arama.
- Meta-sezgisel eşik türetme (God Class).

Bu maddeler tezin "Sınırlılıklar ve İleri Çalışmalar" bölümünde, ilgili kaynağa atıfla açıkça yazılmalı; sunumda söz verilip yapılmamış görünmemeleri için.

---

## 5. Riskler ve önlemler

| Risk | Etki | Önlem |
|---|---|---|
| İsim çözümleme yanlış kenar üretir | Etki analizi şişer, güven düşer | Faz 7 RQ2 ile ölç; "belirsiz" kenarları ayrı tür olarak işaretle, skorda düşük ağırlık ver |
| Dinamik URL'ler (`baseUrl + path`) eşleşmez | Diller arası kenar eksik kalır | Basit sabit yayılımı (aynı fonksiyondaki string birleştirme); eşleşmeyenleri raporda göster |
| Framework çeşitliliği sonsuz | Faz 2–3 uzar | Her dil için **bir** framework'ü tam destekle, gerisini kural dosyasıyla genişletilebilir bırak |
| Ground truth hazırlamak uzun sürer | Faz 7 kısalır | Train Ticket'ın belgelenmiş API listesini kullan; etiketlemeye Faz 2'de başla |
| Neo4j kurulum sorunları | Demo riski | NetworkX varsayılan kalsın; Neo4j isteğe bağlı arka uç |
| Büyük repolarda bellek/süre | Demo yavaş | Commit SHA önbelleği, dosya boyutu sınırı (mevcut), iş kuyruğu |

---

## 6. Sıradaki adımlar

1. Faz 7: etki isabeti ölçümü ve güven paneli.
2. Faz 7: Train Ticket için uç nokta ground truth'u ve kenar etiketleme örneklemi.
3. Her faz sonunda ilgili tez bölümünün taslağı.
