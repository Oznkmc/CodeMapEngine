# Değerlendirme (Faz 7, 12)

Tezin sayısal sonuçlarını üreten, tekrar çalıştırılabilir betikler. Hepsi
proje kökünden, `.venv` etkinken çalıştırılır. Sonuçlar `results/`, elle
hazırlanan veriler `data/` altındadır.

| Soru | Betik | Durum |
|---|---|---|
| RQ1 — Uç nokta ve istemci çağrısı tespitinin doğruluğu | `endpoint_accuracy.py` | Ölçüldü; düzeltme sonrası uç nokta F1 %99,6, istemci F1 %83 → %93 |
| RQ2 — Çağrı grafı / isim çözümleme kesinliği | `edge_precision.py` | Ölçüldü; düzeltme sonrası `calls` %71 → %93 |
| RQ3 — Etki tahmininin isabeti | `impact_accuracy.py` | Dört repoda ölçüldü (hızlı ve kesin mod) |
| RQ4 — Hata toleransı | (Faz 12) | — |
| RQ5 — Başarım | (Faz 12) | — |

## RQ1 — Uç nokta ve istemci çağrısı tespiti

```powershell
# Aday listesi: CodeMap'in buldukları + bağımsız metin taraması (yerel checkout üzerinde)
python -m evaluation.endpoint_accuracy candidates <checkout> --scope "ts-*" --commit <sha> `
    --out evaluation/data/train-ticket/endpoints.csv
# "label" (gerçek mi) ve "details_ok" (yöntem + yol doğru mu) doldurulduktan sonra
python -m evaluation.endpoint_accuracy score evaluation/data/train-ticket/endpoints.csv
```

Doğru cevap listesi iki kaynağın birleşimidir: CodeMap'in bulduğu uç nokta ve
istemci çağrıları ile ayrıştırıcı kullanmayan, bilerek geniş tutulmuş bir
düzenli ifade taraması (her `*Mapping` anotasyonu, Express / Flask / Tornado /
Go rotaları; her `RestTemplate` metodu, `$.ajax`, AngularJS `$http`, `axios`,
`fetch`, `requests`, `urllib`). Tarama yalnızca aday üretir; her satır kaynak
koda bakılarak etiketlendi. Kapsam: `ts-*` servis klasörleri; test dosyaları,
`old-docs/` ve küçültülmüş / üçüncü parti JavaScript kütüphaneleri dışarıda.
Birim: uç nokta için (yöntem, yol), istemci için çağrı yeri (dosya, satır).

**Etiketleme kuralı:** `label` 1 = gerçek bir HTTP uç noktası / istemci
çağrısı. `details_ok` (yalnızca tespit edilenlerde) 1 = yöntem ve yol kaynakla
aynı; yol bir kısmı değişkenden gelip eksik okunmuşsa 0. Kesinlik: tespit
edilenlerden gerçek ve ayrıntısı doğru olanlar. Duyarlılık: gerçek olanlardan
doğru tespit edilenler.

### Önce: analiz sürümü 4 (Train Ticket, `313886e9`)

| Tür | Gerçek | Tespit | Doğru tespit | Kesinlik (%95 GA) | Duyarlılık (%95 GA) | F1 |
|---|---|---|---|---|---|---|
| Uç nokta | 272 | 263 | 263 | 100 (98,6 – 100) | 96,7 (93,8 – 98,2) | 98,3 |
| İstemci çağrısı | 320 | 230 | 227 | 98,7 (96,2 – 99,6) | 70,9 (65,7 – 75,6) | 82,5 |

Kaçırılan 9 uç noktanın 7'si Express (`ts-ticket-office-service/bin/router.js`:
`bin/` klasörü .NET derleme çıktısı sayılıp hiç okunmuyordu), 1'i Tornado, 1'i
Go. Hiç bulunmayan 90 istemci çağrısının nedenleri:

| Neden | Adet | Örnek |
|---|---|---|
| AngularJS `$http({method, url})` için kural yok | 37 | `admin_config.js` |
| URL önce yerel değişkende kuruluyor | 27 | `String url = base + "/api/..."; restTemplate.exchange(url, ...)` |
| Yol fonksiyon parametresinden geliyor | 25 | `$.ajax({url: path})` |
| Python `urllib.request` için kural yok | 1 | `ts-voucher-service` |

Yolu eksik okunan 3 çağrı: yolun başı değişkenden geliyordu
(`USER_SERVICE_IP_URI + "/register"` → `/register`).

### Sonra: analiz sürümü 5

Düzeltmeler:

- **Yerel değişkendeki URL:** çağrıya geçirilen değişken aynı fonksiyonda (ya da
  dosya düzeyinde) string ile bildirildiyse değeri yerine konur, iç içe de olsa
  (`url = base + "/api/v1/users"`, `exchange(url + "/" + id)` →
  `/api/v1/users/{}`). Bunun için yalnızca string içeren argümanları saklayan
  adaptör, string değişken geçirilen çağrıların argümanlarını da saklıyor.
- **AngularJS `$http({method, url})`** kuralı (`client.yml`).
- **`bin/` ve `obj/`** yalnızca .NET derleme izi (Debug / Release, `.dll`,
  `.pdb`) varsa atlanıyor; Node projelerindeki `bin/` okunuyor.
- **Express bağlama öneki:** `app.use('/office', router)` ve
  `const router = require('./bin/router')` (ya da `import users from ...`)
  ile bağlanan dosyadaki rotalara önek veriliyor (`LImport.alias`).

| Tür | Gerçek | Tespit | Doğru tespit | Kesinlik (%95 GA) | Duyarlılık (%95 GA) | F1 |
|---|---|---|---|---|---|---|
| Uç nokta | 272 | 270 | 270 | **100** (98,6 – 100) | **99,3** (97,4 – 99,8) | **99,6** |
| İstemci çağrısı | 320 | 278 | 278 | **100** (98,6 – 100) | **86,9** (82,7 – 90,1) | **93,0** |

Yeni bulunan 48 çağrı ve 7 uç nokta, taramanın okuduğu yolla, Java'da yolun
taramada okunamadığı 16 çağrıda kaynak kodla ve bağlandığı uç noktayla
karşılaştırıldı; yanlış tespit yok. Bir çağrının yolu daha kesinleşti: `configName` değişkeni
çözüldüğü için `/configs/{}` yerine `/configs/DirectTicketAllocationProportion`.

Karşılaştırma: ReSSA ve LAAST makaleleri Train Ticket'ta uç nokta / çağrı
tespitinde %92–100 aralığı bildiriyor. CodeMap iki ölçütte de bu aralıkta.

**Hâlâ kaçırılanlar:** uç noktada Tornado (`/getVoucher`) ve Go
(`ts-news-service`); istemci çağrısında

| Neden | Adet |
|---|---|
| Yol fonksiyon parametresinden geliyor (`$.ajax({url: path})`, `$http({url: url})`) | 30 |
| URL `if / else` dallarında bildirimsiz atanıyor (bir çağrı, iki olası hedef) | 11 |
| Python `urllib.request` | 1 |

İlk grup fonksiyonlar arası izleme, ikincisi bir çağrının birden çok hedefe
bağlanmasını gerektirir.

**Uç noktaya bağlama:** doğru tespit edilen 278 çağrının 197'si bir uç noktaya
bağlandı (önce 227'nin 141'i). Bağlanmayan 81 çağrının 79'unun hedefi kodda
yok: arayüzün eski sürüm yolları (`/login`, `/assurance/findAll`; servisler
artık `/api/v1/...` altında), var olmayan `/api/v1/contactservice/preserve` ve
proje dışı `rest-service-external/greet`. Kalan 2'si Tornado uç noktasına
(`/getVoucher`) gidiyor. Hedefi kodda olan çağrılarda bağlama duyarlılığı
197 / 199 (%99,0); bağlanan kenarların doğruluğu RQ2'de ölçüldü
(`calls_api` 50 / 50).

## RQ3 — Etki tahmininin isabeti

```powershell
python -m evaluation.impact_accuracy https://github.com/FudanSELab/train-ticket
python -m evaluation.impact_accuracy https://github.com/FudanSELab/train-ticket --exact
```

**Yöntem.** Geçmişteki her uygun commit'te (birleştirme değil, grafta bulunan
2–20 kaynak dosya değişmiş) değişen her dosya sırayla "değişiklik" kabul edilir.
Yöntem diğer dosyaları sıralar; doğru cevap aynı commit'te değişen diğer
dosyalardır. Ölçütler sorgu başına hesaplanıp ortalanır.

| Yöntem | Açıklama |
|---|---|
| Ağırlıklı etki (CodeMap) | CIG skoru; dosya skoru içindeki düğümlerin en yükseği |
| Ağırlıksız erişilebilirlik | Aynı kenarlarda yalnızca uzaklık ("blast radius" araçlarının yaptığı) |
| Yalnızca import grafı | Dosyalar arası import kenarları |
| Aynı klasör | Graf kullanmayan taban: ortak yol öneki uzun olan önce |

- **Varsayılan mod** reponun son analizinin grafını kullanır; arayüzdeki
  "Tahmin güveni" paneliyle aynıdır. Hızlıdır ama eski commit'ler bugünkü
  yapıyla sınanır.
- **`--exact`** her commit'i kendi ebeveyninin grafıyla sınar. Ebeveynler
  yalnızca bellekte tutulur; `--persist` ile Neo4j'e de yazılır.

**Yorum için önemli.** Birlikte değişim, etkinin alt sınırıdır: etkilenen ama
değişmesi gerekmeyen dosyalar "yanlış" sayılır. Ayrıca her birlikte değişen
çift grafla ilişkisine göre sınıflanır (etki yönünde / ters yönde / kardeş /
bağsız). Statik etki analizi yalnızca ilkini bulabilir; gerisi commit geçmişi
analizi gerektirir (Faz 9).

### İlk sonuçlar: Train Ticket (son analizin grafı, 18 Ara 2026)

279 commit okundu, 44 commit ölçüldü, 387 sorgu. Değerler yüzde.

| Yöntem | P@1 | P@5 | MAP | MRR | Kapsama |
|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 18,4 | 12,4 | 6,6 | 25,4 | 12,0 |
| Ağırlıksız erişilebilirlik | 16,3 | 12,9 | 6,5 | 24,5 | 12,2 |
| Yalnızca import grafı | 10,6 | 5,2 | 2,4 | 13,4 | 3,3 |
| Aynı klasör | 44,7 | 39,1 | 27,4 | 53,2 | 100 |

| Risk sınıfı (CIG) | Tahmin | Birlikte değişen | Oran |
|---|---|---|---|
| Yüksek | 2026 | 275 | 13,6 |
| Orta | 1210 | 95 | 7,8 |
| Düşük | 1299 | 31 | 2,4 |

| Birlikte değişen çiftin grafla ilişkisi | Oran |
|---|---|
| Etki yönünde (tohuma bağımlı) | 9,1 |
| Ters yönde (tohumun bağımlılığı) | 11,7 |
| Kardeş (ortak bağımlılık / bağımlı) | 36,6 |
| Bağsız | 42,7 |

### Kesin mod: her commit kendi ebeveyninin grafıyla (`--exact`)

40 commit, 284 sorgu; 48 ebeveyn commit ayrıca analiz edildi. Ön eleme
(2–20 kaynak dosya) ebeveyn analizinden önce yapıldığı için elenen commit'ler
tabloda "grafı yok" olarak sayılır.

| Yöntem | P@1 | P@5 | MAP | MRR | Kapsama |
|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 23,2 | 14,7 | 8,6 | 29,8 | 13,7 |
| Ağırlıksız erişilebilirlik | 23,9 | 15,0 | 8,6 | 29,9 | 13,7 |
| Yalnızca import grafı | 8,8 | 3,8 | 2,2 | 9,7 | 2,6 |
| Aynı klasör | 34,2 | 30,3 | 28,3 | 40,5 | 100 |

| Risk sınıfı (CIG) | Tahmin | Birlikte değişen | Oran |
|---|---|---|---|
| Yüksek | 1061 | 195 | 18,4 |
| Orta | 652 | 92 | 14,1 |
| Düşük | 510 | 28 | 5,5 |

Birlikte değişen çiftler: %10,9 etki yönünde, %11,8 ters yönde, %28,7 kardeş,
%48,7 bağsız.

### Bağlayıcı düzeltmesinden sonra (analiz sürümü 4, 20 Ara 2026)

Alıcı türüne dayalı çözümleme (RQ2) yanlış çağrı kenarlarını temizledi; aynı
commit'ler ve sorgularla yeniden ölçüldü. Kesin mod:

| Yöntem | P@1 | P@5 | MAP | MRR | Kapsama |
|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 26,1 (23,2) | 14,8 (14,7) | 8,9 (8,6) | 32,0 (29,8) | 13,8 (13,7) |
| Ağırlıksız erişilebilirlik | 25,7 (23,9) | 15,3 (15,0) | 8,9 (8,6) | 31,4 (29,9) | 13,8 (13,7) |

Parantez içi: düzeltmeden önce. Risk sınıfı isabeti: yüksek %19,3, orta %14,4,
düşük %4,4 (önce 18,4 / 14,1 / 5,5): sınıflar arasındaki fark büyüdü.
Hızlı modda değişim küçük (P@1 18,4 → 18,1, MAP 6,6 → 6,8).

- Daha az ama doğru kenarla tahmin sayısı neredeyse aynı kaldı (ortalama 7,8 →
  8,0), ilk sıradaki isabet 3 puan arttı. Ağırlıklı yöntem P@1'de artık
  ağırlıksızın önünde (26,1 / 25,7), ama fark 284 sorguda yaklaşık bir sorgu.
- "Kardeş" ilişkisindeki birlikte değişim oranı %28,7'den %17,8'e indi:
  önceki kardeş bağlarının bir kısmı yanlış çağrı kenarlarından geliyordu.

**Okuma:**

- Risk sınıfları iki modda da anlamlı ve sıralı: yüksek riskli tahminler
  düşük risklilere göre 3–6 kat daha sık birlikte değişiyor.
- Ağırlıklandırma, ağırlıksız erişilebilirlikten ayırt edilemiyor: hızlı
  modda P@1'de 2 puan önde, kesin modda 0,7 puan geride; MAP iki modda da eşit.
  Ağırlıklar elle seçildi ve bu ölçütte bir kazanç sağlamıyor. Faz 9'da
  birlikte değişim verisinden öğrenilmeleri gerekiyor.
- Kesin modda graf yöntemleri daha iyi (P@1 23 / 18) ve "aynı klasör" ile
  arası kapanıyor (34 / 45): bugünkü grafla eski commit'leri sınamak graf
  yöntemlerini cezalandırıyordu. Tez tablosunda kesin mod esas alınmalı.
- "Aynı klasör" açık ara önde, çünkü bu repoda birlikte değişimin yalnızca
  %9'u etki yönünde. Çoğu, aynı düzeltmenin birkaç servise paralel
  uygulanması (ör. "fix: send email exception" üç servisi birlikte
  değiştiriyor).
- Bu, statik grafın davranışsal veriyle (birlikte değişim geçmişi)
  birleştirilmesi gerektiğini ölçümle gösteriyor: Faz 9'un gerekçesi.
- Train Ticket'ın geçmişi kısa (279 commit). Daha uzun geçmişli 2–3 çok dilli
  repoyla tekrarlanmalı.

### Dört repoda tekrar (analiz sürümü 5, 21 Ara 2026)

Train Ticket'a ek olarak üç çok dilli repo: `fastapi/full-stack-fastapi-template`
(Python + TypeScript), `spring-petclinic/spring-petclinic-microservices`
(Java + JavaScript), `dotnet/eShop` (C# + JavaScript). Tüm sonuçlar
`results/impact_<sahip>_<repo>[_exact].{md,json}` dosyalarında. Kesin mod:

| Repo | Commit / sorgu | P@1 CodeMap | P@1 ağırlıksız | P@1 import | P@1 aynı klasör | MRR CodeMap | MRR aynı klasör |
|---|---|---|---|---|---|---|---|
| fastapi template | 59 / 226 | 19,5 | 19,0 | 19,5 | 31,9 | 24,7 | 43,9 |
| petclinic | 112 / 583 | 18,7 | 17,3 | 7,7 | 48,7 | 22,9 | 61,8 |
| eShop | 69 / 410 | 20,2 | 20,0 | 0,2 | 32,9 | 24,2 | 42,3 |
| Train Ticket | 40 / 284 | 24,3 | 25,7 | 8,8 | 34,2 | 30,8 | 40,5 |

Tahmin kümesinin kesinliği ve büyüklüğü (kesin mod):

| Repo | Kesinlik CodeMap | Ort. tahmin CodeMap | Kesinlik aynı klasör | Ort. tahmin aynı klasör |
|---|---|---|---|---|
| fastapi template | 15,4 | 5,2 | 3,8 | 121 |
| petclinic | 14,6 | 3,5 | 11,7 | 74 |
| eShop | 18,1 | 2,4 | 1,4 | 532 |
| Train Ticket | 15,3 | 8,4 | 1,3 | 833 |

Risk sınıfı isabeti (CodeMap, kesin mod; yüksek / orta / düşük): fastapi
17,8 / 14,6 / 4,8; petclinic 24,8 / 18,0 / 11,9; eShop 22,8 / 21,9 / 4,0;
Train Ticket 17,9 / 13,9 / 4,3.

Birlikte değişen çiftlerin grafla ilişkisi (kesin mod; etki yönü / kardeş /
bağsız): fastapi 15,2 / 38,1 / 28,4; petclinic 10,7 / 24,4 / 53,5; eShop
6,4 / 18,7 / 67,1; Train Ticket 11,1 / 17,8 / 59,0.

**Okuma:**

- **Diller arası graf, yalnızca import grafından açıkça iyi.** Fark, kodun
  servisler arasında HTTP ile konuştuğu repolarda büyüyor: eShop'ta P@1
  20,2'ye 0,2, petclinic'te 18,7'ye 7,7. Tek servisli fastapi template'te
  import grafı aynı sonucu veriyor (19,5 / 19,5): bağımlılıkların çoğu
  zaten import.
- **Risk sınıfları dört repoda da sıralı:** yüksek riskli tahminlerin
  birlikte değişme oranı düşük risklilerin 2–6 katı.
- **Ağırlıklandırmanın katkısı yok:** CodeMap ile ağırlıksız erişilebilirlik
  arasındaki fark P@1'de −1,4 ile +1,4 puan arasında, MRR'de en çok 0,8
  puan. Train Ticket'taki önceki küçük üstünlük de kayboldu.
- **"Aynı klasör" taban çizgisi P@1 ve MRR'de dört repoda da önde.** Bu
  yöntem her sorguda tüm dosyaları sıralıyor (ortalama 74–833 tahmin,
  kesinlik %1–12); CodeMap 2–8 dosya öneriyor ve kesinliği %14,6–18,1. Daha
  önemlisi ölçüt, statik etkiyi değil birlikte değişimi ölçüyor:
  birlikte değişen çiftlerin %28–67'si arasında hiçbir graf bağı yok,
  yalnızca %6–15'i etki yönünde. Bu çiftler çoğunlukla aynı klasördeki eş
  dosyalar (aynı düzeltmenin paralel uygulanması, birlikte eklenen dosyalar).
  Statik bir etki analizi bunları ilke olarak bulamaz; birlikte değişim
  geçmişinden öğrenen bir bileşen gerekir (Faz 9).
- **Train Ticket'ta v5, v4'e göre hafif geride** (P@1 26,1 → 24,3, MRR
  32,0 → 30,8; 284 sorguda yaklaşık 5 sorgu). v5'in değişiklikleri istemci
  çağrısı tespitindeydi: yeni `calls_api` kenarları tahmin kümesini
  biraz büyüttü (ortalama 8,0 → 8,4). Fark gürültü düzeyinde, ama yeni API
  kenarlarının sıralamada daha düşük ağırlık alması denenebilir.
- **Hızlı modla kesin mod arasındaki fark** repoya göre değişiyor
  (petclinic'te hızlı mod daha iyi, eShop ve Train Ticket'ta kesin mod).
  Tez tablosunda kesin mod esas alınmalı; hızlı mod yalnızca arayüzdeki
  güven paneli için.

## RQ2 — Çağrı grafı kesinliği

```powershell
python -m evaluation.edge_precision sample https://github.com/FudanSELab/train-ticket
# data/train-ticket/edges_sample.csv dosyasında "label" sütununu doldurun: 1 doğru, 0 yanlış
python -m evaluation.edge_precision score evaluation/data/train-ticket/edges_sample.csv
# bağlayıcı değiştikten sonra: aynı commit yeniden analiz edilir, önce / sonra
python -m evaluation.edge_precision recheck evaluation/data/train-ticket/edges_sample.csv
```

Örneklem kenar türüne göre katmanlıdır (200 `calls`, 50 `calls_api`,
30 `inherits`) ve sabit tohumla üretilir. Her satırda çağrının bulunduğu satır
ve kod parçası vardır; çoğu satır dosya açmadan etiketlenebilir. Kesinlik
Wilson %95 güven aralığıyla verilir.

**Etiketleme kuralı:** kaynak, hedefteki bu sembolü gerçekten çağırıyor /
kullanıyor mu? Aynı adlı başka bir sınıfın metoduna gitmesi gerekiyorsa 0.
Ayrıntılar:

- `calls`: alıcının bildirilen türündeki metot, bu metodun üst türdeki
  bildirimi (arayüz) ya da alt türdeki bir uygulaması (dinamik bağlama) ise 1.
  `new X(...)` sınıf düğümüne doğru kenardır. JDK / Spring / tarayıcı metodu
  projedeki aynı adlı metoda bağlanmışsa 0.
- `calls_api`: istemcideki URL kalıbı ve HTTP yöntemi uç noktayla eşleşiyorsa 1.
  Testteki Mockito taslakları (`when(restTemplate.exchange(url, ...))`) da uç
  noktaya bağımlılık sayılır.
- `inherits`: `extends` / `implements` edilen tür, paket ve importlara göre
  hedef sınıfsa 1.

Satırlar kod okunarak etiketlendi; `note` sütunu her kararın gerekçesini verir.
Bir `calls` satırı küçültülmüş (minified) kod yüzünden karara bağlanamadı.

### Önce: ada dayalı çözümleme (analiz sürümü 3)

| Kenar türü | Etiketli | Doğru | Kesinlik | %95 güven aralığı |
|---|---|---|---|---|
| calls | 199 | 142 | 71,4 | 64,7 – 77,2 |
| calls_api | 50 | 50 | 100 | 92,9 – 100 |
| inherits | 30 | 30 | 100 | 88,6 – 100 |

Örneklem katmanlı olduğu için tür başına değerler esas alınmalıdır; "toplam"
graftaki tüm kenarların kesinliği değildir.

57 yanlış `calls` kenarının nedenleri:

| Neden | Adet | Örnek |
|---|---|---|
| Alıcının türü kodda belli, aynı adlı başka bir proje sınıfına bağlanmış | 31 | `Config c; c.getName()` → `Gender.getName` |
| Kütüphane / JDK / tarayıcı metodu projedeki aynı adlı metoda bağlanmış | 18 | `RestTemplateBuilder.build()` → `Item.SpanBuilder.build` |
| Zincirli ifadede ya da enum sabitinde dönüş türü izlenmemiş | 4 | `OrderStatus.PAID.getCode()` → `Gender.getCode` |
| Diğer (`this` kapsamı, iç sınıf, alan ataması, minified dosya) | 4 | `this.getParent()` → modül düzeyindeki `getParent` |

Kök neden: Java'da `import paket.*` ile görünen dosyalarda aynı adlı birden çok
metot varsa (`getName`, `getCode`) alıcının türü bilinmediği için hepsine kenar
ekleniyordu. Lombok'un ürettiği erişimciler kodda olmadığından `Config c;
c.getName()` tek görünür `getName`'e bağlanabiliyordu.

### Sonra: alıcı türüne dayalı çözümleme (analiz sürümü 4)

`backend/app/laast/receivers.py`: çağrının alıcısının türü yerel değişken /
parametre / alan bildirimlerinden, `this` / `super` / `new X()` / statik
erişimden ve zincirlerden (dönüş türü, enum sabiti, Lombok `getX()` → `x`
alanı) çıkarılır. Tür proje içindeyse çağrı yalnızca o türün, üst türlerinin ve
onu geçersiz kılan alt türlerin metotlarına bağlanır; bulunamazsa (Lombok,
kütüphaneden kalıtılan metot) ya da tür proje dışındaysa kenar eklenmez. Türü
çıkarılamayan çağrılarda eski ada dayalı kurallar sürer.

Aynı commit (`313886e9`) yeni bağlayıcıyla yeniden analiz edildi (`recheck`):

| Kenar türü | Önce | Doğru kenar kaldı | Yanlış kenar kaldı | Sonra |
|---|---|---|---|---|
| calls | 71,4 (64,7 – 77,2) | 140 / 142 | 11 / 57 | **92,7** (87,4 – 95,9) |
| calls_api | 100 (92,9 – 100) | 50 / 50 | 0 / 0 | 100 (92,9 – 100) |
| inherits | 100 (88,6 – 100) | 30 / 30 | 0 / 0 | 100 (88,6 – 100) |

- Graftaki `calls` kenarı 7345'ten 6276'ya indi: 1315 kenar kalktı, 246 kenar
  eklendi. Kalkanlardan örneklemde olanların 46 / 48'i yanlıştı.
- Örneklem eski kenarlardan düzgün seçildiği için kalan satırlar, yeni graftaki
  eski kenarların düzgün bir örneklemidir. Yeni eklenen 246 kenardan rastgele
  40'ı gözden geçirildi, 12'si kaynak kodda doğrulandı; yanlış kenar
  görülmedi (çoğu arayüz → uygulama ve türü artık bilinen yaygın adlı
  metotlar, ör. `Sampler.isSampled` → `AlwaysSampler.isSampled`). Eklenen
  kenarlar toplamın %3,9'u olduğundan `calls` kesinliği ≈ %93 sayılabilir;
  tezde bu kenarlar için ayrı bir etiketli örneklem eklenmelidir.
- Kaybolan iki doğru kenar: kütüphane arayüzü (`SuccessCallback`) üzerinden
  projedeki uygulamaya giden çağrı ve Mockito zinciri içindeki
  `when(repo).deleteById(...)`.
- Kalan 11 yanlışın 7'si JavaScript'te (tür bilgisi yok: global `alert`,
  jQuery `.html()`, `Array.concat`); 4'ü Java'da tür dönüşümü
  (`((HandlerMethod) h).getMethod()`), Lombok `builder()` zinciri ve kalıtılan
  kütüphane metodunun dönüşü.
