# CodeMap Vizyonu: Rakipler, Farkımız ve Sonraki Fazlar

> Hazırlanma: 18 Ara 2026 (Faz 6 sonrası). Amaç: CodeMap'i bir bitirme
> prototipinden, benzer araçlarla yan yana konulduğunda öne çıkan, eksiksiz bir
> ürüne dönüştürmek için yol göstermek. Uygulanmış durum için
> [YOL_HARITASI.md](YOL_HARITASI.md) dosyasına bakın.

---

## 1. Rakip haritası

Alan 2024–2026 arasında çok kalabalıklaştı. Araçlar beş gruba ayrılıyor:

| Grup | Örnekler | Ne yapıyor | Neyi yapmıyor |
|---|---|---|---|
| **Kod kalitesi ve kurallar** | SonarQube | Kural ihlalleri, kod kokuları, kalite kapıları | Mimari / servisler arası bağ yok; etki analizi yok |
| **Mimari analiz** | NDepend (.NET), Sonargraph, Structure101, **jQAssistant** | Bağımlılık matrisi (DSM), katman kuralları. jQAssistant kodu Neo4j'e yazıp kuralları Cypher ile kontrol ediyor | Tek dil (çoğunlukla Java / .NET). Ön yüz → API → veritabanı zinciri yok. Etki skoru yok |
| **Davranışsal analiz** | **CodeScene**, CodeCharta | Git geçmişinden sıcak noktalar (çok değişen ve karmaşık dosyalar), birlikte değişen dosyalar (change coupling), bilgi dağılımı. CodeCharta metrikleri 3B "kod şehri" olarak çiziyor | Statik çağrı / API / tablo grafı yok; "bu değişiklik neyi kırar" sorusunu cevaplamıyor |
| **Kod haritası ve anlama** | GitKraken Codemaps (eski CodeSee), Sourcegraph, DeepWiki / OpenDeepWiki | Kod haritaları, PR inceleme haritaları, kod arama, LLM ile üretilmiş wiki ve diyagramlar | Haritalar ya elle düzenleniyor ya LLM üretimi. Ölçülebilir doğruluk ve ağırlıklı etki yok. CodeSee bağımsız ürün olarak kapandı |
| **2026 dalgası: yapay zekâ ajanları için kod grafı** | code-review-graph, rgctl, CodeGraphContext, codegraph, BlastRadius, CodeAtlas | Tree-sitter + graf + MCP. PR için "blast radius" (etkilenen çağıranlar, testler). Bazıları PR'a otomatik yorum bırakıyor | Etki çoğunlukla ağırlıksız erişilebilirlik (n adım). Diller arası HTTP / veritabanı bağı yok. Sözleşme kırılması yok. Doğruluk ölçümü ya yok ya zayıf: code-review-graph kendi raporunda kesinlik 0,58 veriyor |
| **Sözleşme araçları** | oasdiff, openapi-diff, Pact | OpenAPI belgeleri arasında kırıcı değişiklik tespiti (CI'da), sözleşme testleri | Elde OpenAPI belgesi ya da yazılmış sözleşme testi gerekiyor. İstemcinin kodda nerede çağırdığını bilmiyor |
| **Akademik** | Mikroservis mimari geri kazanım araçları (Bushong vd.), Microservice Dependency Matrix, regresyon test seçimi (RTS) | Train Ticket üzerinde servis haritaları, bağımlılık matrisleri, testi seçme | Prototip düzeyinde; arayüz ve etki analizi bir arada yok |

### Bizim konumumuz

Hiçbir araç şu dördünü **bir arada** yapmıyor. CodeMap bugün dördünü de yapıyor:

1. **Diller arası uçtan uca zincir, yalnızca koddan:** TS ön yüz çağrısı →
   Java/Python/C# uç noktası → servis → tablo. OpenAPI belgesi, çalışma
   zamanı izi ya da sözleşme testi gerekmiyor.
2. **Açıklamalı, ağırlıklı etki:** kenar türü ağırlıkları, uzaklık sönümlenmesi
   ve her etkilenen yapı için "neden" zinciri. Rakiplerdeki ağırlıksız n adımlık
   erişilebilirlikten farklı.
3. **Koddan sözleşme kırılması:** uç noktanın yolu ya da imzası değişince
   hangi istemcilerin kırılacağı.
4. **Commit geçmişi Neo4j'de:** mimari sapma (drift), snapshot farkı, Cypher
   sorguları.

### Zayıf yanlarımız (rakiplere göre)

| Eksik | Kimde var |
|---|---|
| Git geçmişinden davranışsal veri (sıcak nokta, birlikte değişim, sahiplik) | CodeScene |
| CI / PR entegrasyonu (PR yorumu, kalite kapısı) | code-review-graph, BlastRadius, SonarQube, oasdiff |
| Yerel klasör, özel repo, GitLab desteği | Hepsinde |
| Artımlı analiz (yalnızca değişen dosyalar) | code-review-graph (< 2 sn güncelleme iddiası) |
| Büyük graflar için ölçeklenen çizim; matris, şehir gibi alternatif görünümler | NDepend (DSM), CodeCharta (3B şehir) |
| Kaynak kodu görüntüleme ve kodda gezinme | Sourcegraph |
| Yapay zekâ ajanlarına açılan arayüz (MCP) | 2026 araçlarının neredeyse hepsi |
| **Doğruluğun ölçülmüş olması** | Kimsede tam değil. Bizim için en büyük fırsat (bkz. §2-A) |

---

## 2. Bizi ayıracak özellikler

Her özellik için: **ne**, **neden fark yaratır**, **çaba** (S ≈ birkaç gün,
M ≈ 1–2 hafta, L ≈ 3+ hafta). ⭐ işaretliler önerilen "imza özellikler".

### A. ⭐ Kendini ölçen etki analizi ("güven paneli")

- **Ne:** CodeMap, reponun geçmiş commit'lerinde kendi tahminini sınar.
  Bir commit'te değişen ilk sembolden yola çıkar, tahmin ettiği etki kümesini
  aynı PR'da gerçekten değişen dosyalarla karşılaştırır. Arayüzde
  "Bu repoda etki tahmini: kesinlik %X, duyarlılık %Y (son 200 commit)"
  yazar; her risk etiketinin yanında bu güven görünür.
- **Neden fark yaratır:** Rakiplerin hiçbiri kendi isabetini kullanıcıya
  göstermiyor. Tezin RQ3 ölçümü doğrudan bir ürün özelliğine dönüşür. Jüriye
  "aracımız ne kadar doğru" sorusunun cevabı ekranda hazır olur.
- **Çaba:** M (Faz 7'deki ölçüm altyapısıyla aynı kod).

### B. ⭐ Statik + davranışsal birleşim: "gizli bağımlılıklar"

- **Ne:** Git geçmişinden değişim sıklığı, birlikte değişen dosyalar ve
  sahiplik çıkarılır, statik grafla birleştirilir:
  - **Gizli bağımlılık:** sık birlikte değişen ama aralarında statik kenar
    olmayan dosyalar. Kuyruk mesajları, ortak config, kopyalanmış DTO'lar gibi
    statik analizin göremediği bağları ortaya çıkarır.
  - **Ölü bağımlılık:** statik kenar var ama yıllardır hiç birlikte
    değişmemiş.
  - **Sıcak nokta:** değişim sıklığı × karmaşıklık (CodeScene'in temel fikri),
    bizde ek olarak × etki genişliği.
  - **CIG ağırlıklarının kalibrasyonu:** elle seçilmiş ağırlıklar birlikte
    değişim verisinden öğrenilir. Bu, Faz 5'in bilinen sınırını kapatır.
- **Neden fark yaratır:** CodeScene yalnızca davranışsal, diğerleri yalnızca
  statik çalışıyor. İkisinin farkını göstermek özgün bir katkı.
- **Çaba:** M–L.

### C. ⭐ Kolon düzeyinde veri soy ağacı (data lineage)

- **Ne:** Tablo kolonu → ORM alanı → DTO alanı → JSON yanıt alanı → ön yüzde
  bu alanı okuyan bileşen. "`orders.price` kolonunun adını değiştirirsem hangi
  ekranlar bozulur?" sorusu cevaplanır.
- **Neden fark yaratır:** Sunumdaki demo senaryosu ("tablo kolonunu değiştir →
  ön yüze kadar kırmızı yol") tam olarak bu. Şu an etki tablo düzeyinde
  kalıyor. Hiçbir rakip veritabanı kolonundan ön yüz alanına kadar inmiyor.
- **Çaba:** L. ORM alan eşlemesi var; DTO serileştirme kuralları (Jackson,
  Pydantic, System.Text.Json) ve ön yüzde `response.data.price` erişimlerinin
  izlenmesi gerekiyor.

### D. ⭐ PR botu ve CI kalite kapısı

- **Ne:** `codemap` CLI ve GitHub Action. Her PR'da tek bir yorum bırakır:
  - risk rozeti;
  - kırılan sözleşmeler;
  - etkilenen uç noktalar ve tablolar;
  - çalıştırılması gereken testler;
  - küçük bir Mermaid etki diyagramı;
  - "haritada aç" bağlantısı.

  Kırıcı sözleşme değişikliğinde iş başarısız olur. Ayrıca GitHub Code
  Scanning için SARIF çıktısı (mimari ihlaller kod satırında görünür).
- **Neden fark yaratır:** Aracı demo olmaktan çıkarıp günlük iş akışına
  sokar. oasdiff'in yaptığını OpenAPI belgesi olmadan, istemci listesiyle
  birlikte yapar.
- **Çaba:** M.

### E. Koddan OpenAPI üretimi ve sözleşme farkı

- **Ne:** Çıkarılan uç noktalardan OpenAPI 3.1 belgesi üretilir (DTO
  şemalarıyla). İki commit'in belgeleri karşılaştırılır: alan silme, tür
  değiştirme, zorunlu parametre ekleme. Her kırıcı değişikliğin yanında, onu
  okuyan istemci kodu listelenir.
- **Neden fark yaratır:** Belgesi olmayan projeler (çoğu) için bile belge çıkar.
  Rakiplerdeki "belge var mı?" ön koşulu ortadan kalkar.
- **Çaba:** M.

### F. "Ya şöyle yapsaydım?" simülatörü

- **Ne:** Commit olmadan, haritada bir yapıya sağ tıklayıp bir değişiklik
  türü seçilir:
  - sil;
  - yeniden adlandır;
  - imzayı değiştir;
  - kolonu kaldır;
  - uç nokta yolunu değiştir.

  Değişiklik türüne göre etki ve kırılan sözleşmeler anında hesaplanır.
- **Neden fark yaratır:** Refactor'a başlamadan maliyetini görmek. Bugünkü
  seçim etkisi değişiklik türünü bilmiyor.
- **Çaba:** S–M (CIG zaten var; tür bazlı kurallar eklenir).

### G. Otomatik mimari diyagramlar (C4)

- **Ne:** Servisler, ön yüzler, veritabanları ve aralarındaki HTTP / tablo
  bağlarından C4 "Context" ve "Container" diyagramları üretilir.
  Mermaid / PlantUML / Structurizr DSL olarak dışa aktarılır ve
  `architecture.yml` taslağı önerilir.
- **Neden fark yaratır:** Belgeler her commit'te koddan yeniden üretildiği için
  eskimez. DeepWiki'nin LLM ile tahmin ettiğini biz kanıta dayalı çizeriz.
- **Çaba:** S–M.

### H. Zaman makinesi

- **Ne:** Commit zaman çizelgesi:
  - modülerlik, döngü sayısı, ihlal sayısı ve ortalama karmaşıklık için
    trend grafikleri;
  - kaydırıcıyla mimarinin evrimini izleme;
  - ihlalin ilk girdiği commit'i bulma ("drift bisect").
- **Neden fark yaratır:** Mimari sapma tezin problem tanımında var. Zaman
  içinde göstermek bu iddiayı somutlaştırır.
- **Çaba:** M. N commit örneklenir; tam geçmiş için artımlı analiz gerekir.

### I. Güvenlik ve hassas veri yolları

- **Ne:**
  - Kolonlar hassas olarak işaretlenir (otomatik: `password`, `email`,
    `tc_kimlik`, `card`…).
  - Kimlik doğrulaması olmayan uç noktalardan hassas kolona giden yollar
    listelenir.
  - Yol haritasındaki SIR zafiyet yayılımının basit hâli: "bu kütüphane
    zafiyetli olsaydı hangi uç noktalar etkilenirdi?".
- **Neden fark yaratır:** KVKK/GDPR açısından somut fayda. Sunumdaki zafiyet
  maddesini kısmen karşılar.
- **Çaba:** M.

### J. Hızlı kazanımlar (her biri S)

- **Ölü kod:**
  - istemcisi olmayan uç noktalar;
  - hiç okunmayan tablolar;
  - hiçbir giriş noktasından ulaşılamayan fonksiyonlar.
- **Test boşluğu:** etkilenen ama hiçbir testin ulaşmadığı yapılar ("test
  edilmemiş risk").
- **Önerilen gözden geçirenler:** etkilenen kodun `git blame` sahipleri.
- **Yol bulucu:** "A'dan B'ye nasıl bağımlıyım?" en kısa ve en güçlü yol.
- **Repo sağlık notu (A–F):** metriklerden tek bir not ve gerekçesi.

### K. Yapay zekâ katmanı (isteğe bağlı, deterministik çekirdeğin üstünde)

- **MCP sunucusu:** Claude Code, Cursor ve benzeri ajanlar CodeMap'e
  "bu fonksiyonu değiştirirsem ne olur?" diye sorabilir. 2026'nın standart
  beklentisi; bizdeki API'nin ince bir sarmalayıcısı. Çaba: S.
- **Doğal dille sorgu:** "Kimlik doğrulamasız sipariş yazan uç noktalar?" →
  Cypher. Çaba: M.
- **Açıklama:** etki zincirini düz Türkçe paragrafa çevirme. Skorlar her zaman
  graftan gelir; LLM yalnızca anlatır.
- Yerel model (Ollama) seçeneği ile kod dışarı çıkmadan çalışabilmeli.

### L. Kapsam ve kullanılabilirlik (ürün olmanın ön koşulları)

- Yerel klasör, GitLab, Bitbucket ve özel repo (kişisel erişim anahtarıyla).
- **Artımlı analiz:** yalnızca değişen dosyaları yeniden ayrıştırma. Etki
  hesabını 30 sn'den birkaç saniyeye indirir.
- Kalıcı iş kuyruğu (SQLite ya da Redis); sunucu yeniden başlasa da işler
  kaybolmaz.
- Daha fazla framework: Spring WebFlux, Express, NestJS, FastAPI,
  ASP.NET minimal API, Go (gin/echo) ve gRPC / mesaj kuyrukları (Kafka,
  RabbitMQ) için asenkron kenarlar.

---

## 3. Arayüz vizyonu

Hedef: ilk açılışta "bu bir öğrenci projesi değil" dedirtmek. Öneriler,
etkisi en büyükten başlayarak:

1. **Semantik yakınlaştırma.** Tek tuval, tıklama gerektirmeyen seviyeler.
   Uzaktan servis haritası, yaklaştıkça dosyalar, daha yaklaşınca sınıf ve
   fonksiyonlar akıcı biçimde açılır (Google Maps gibi). Bugünkü aç/kapa
   gruplarının doğal devamı.
2. **Etki dalgası animasyonu.** Değişiklik seçilince etki merkezden dışa doğru
   uzaklık sırasıyla yayılır; kenarlar ağırlıkla kalınlaşır, skor sayaçları
   artar. "Oynat / adım adım" kontrolü olur. Jüri demosunun yıldızı.
3. **Çoklu görünüm, aynı veri:**
   - **Graf** (bugünkü);
   - **Servis haritası** (C4);
   - **Bağımlılık matrisi (DSM):** döngüler köşegenin üstünde hemen görünür,
     binlerce dosyada okunabilir kalır;
   - **3B kod şehri:** taban = satır, yükseklik = karmaşıklık, renk = risk ya
     da değişim sıklığı;
   - **Sankey:** ön yüz → uç nokta → tablo veri akışı.
4. **WebGL çizim.** 1.000+ düğümde React Flow DOM'u yavaşlıyor. Büyük
   görünümlerde sigma.js / cosmograph benzeri GPU çizimine geçilir;
   100.000 kenar akıcı kalır.
5. **Kod görüntüleyici.** Yan panelde Monaco editör:
   - analiz edilen commit'in kaynağı;
   - satır kenarında etki ve risk işaretleri;
   - tıklayınca tanıma gitme;
   - diff görünümünde değişen satırdan etkilenenlere geçiş.
6. **Komut paleti (Ctrl+K).** Sembol, dosya, uç nokta ve tablo arama; ayrıca
   "etkiyi göster", "PR 243'ü aç", "DSM görünümü" gibi eylemler.
7. **Karşılaştırma katmanı.** İki commit üst üste gösterilir: eklenenler
   yeşil, silinenler kırmızı hayalet, değişenler sarı.
8. **Paylaşılabilir durum.**
   - Görünüm, seçim ve filtreler URL'de; bağlantıyı açan aynı ekranı görür.
   - Kaydedilmiş görünümler.
   - Düğümlere not eklenebilir.
9. **Ana sayfa panosu.**
   - Repo sağlık notu;
   - trend grafikleri;
   - en riskli 10 modül;
   - son PR'ların risk geçmişi.
10. **Cila:**
    - karanlık tema;
    - Türkçe / İngilizce;
    - klavye ile tam gezinme;
    - ilk kullanım turu;
    - boş ve hata durumları için açıklayıcı ekranlar;
    - mobilde salt okunur rapor görünümü.
11. **Demo modu.** Tek tuşla hazır senaryo: Train Ticket açılır, bir kolon
    değiştirilir, dalga ön yüze kadar akar, PR yorumu ve rapor gösterilir.
    Sunumda canlı bağlantı riski olmasın diye önbellekten çalışır.

---

## 4. Mühendislik sağlamlığı ("büyük ve düzenli proje")

Hocayı etkileyecek olan yalnızca özellik değil; projenin kendisinin iyi
yönetildiğini göstermek de:

- **Kendi aracımızla kendimizi denetlemek (dogfooding):**
  - CodeMap'in kendi `architecture.yml`'i;
  - CI'da kendi mimari kurallarını kontrol etmesi;
  - README'deki mimari diyagramın CodeMap'in ürettiği C4 diyagramı olması.
- **Mimari karar kayıtları** (`docs/adr/`): "neden en güçlü yol çarpımı?",
  "neden Louvain?", "neden NetworkX + Neo4j?". Tezin yöntem bölümüne doğrudan
  girer.
- **Ön yüz testleri:**
  - Vitest ile birim testleri (`view.js`, `impact.js`, `layout.js`);
  - Playwright ile uçtan uca (analiz → grup aç → etki raporu).
- **Tür denetimi:**
  - arka uçta `pyright` / `mypy`;
  - ön yüzde kademeli TypeScript (önce `graph/` klasörü).
- **Başarım:**
  - CI'da başarım testi: Train Ticket analiz süresi bir eşiği aşarsa uyarı;
  - bellek ölçümü.
- **Dağıtım ve sürümleme:**
  - tek komutla `docker compose up` (arka uç + ön yüz + Neo4j);
  - sürüm etiketleri ve `CHANGELOG.md`;
  - `/docs` adresinde API belgesi.
- **Güvenlik:**
  - istek hız sınırı;
  - klonlanan repo için boyut sınırı ve korumalı çalışma dizini;
  - özel repo anahtarlarının kalıcı saklanmaması.

---

## 5. Önerilen faz planı

Zaman sıkıntısı olmadığı için yol haritası genişletilebilir. Önerilen sıra ve
gerekçesi: **önce ölçüm altyapısı.** A (güven paneli), B'deki ağırlık
kalibrasyonu ve tezin değerlendirme bölümü aynı kodu kullanıyor. Sonradan
eklenen her özellik de bu altyapıyla ölçülebilir hale gelir.

| Faz | İçerik | İmza özellikler |
|---|---|---|
| **7 — Ölçüm altyapısı ve güven** | Ground truth (Train Ticket + 2–3 çok dilli repo), RQ1–RQ3 betikleri (`evaluation/`), commit geçmişinden etki isabeti, arayüzde güven paneli | A |
| **8 — Ürün temeli** | Yerel / özel / GitLab repo, artımlı analiz, kalıcı iş kuyruğu, CLI, Vitest + Playwright, tür denetimi, ADR'ler | L, §4 |
| **9 — Derin analiz** | Git davranışsal katman (sıcak nokta, birlikte değişim, gizli bağımlılık, sahiplik), ağırlık kalibrasyonu, kolon düzeyinde soy ağacı, ölü kod, test boşluğu | B, C, J |
| **10 — Sözleşmeler ve entegrasyon** | OpenAPI üretimi ve farkı, PR botu / GitHub Action, SARIF, MCP sunucusu, ya-şöyle-yapsaydım simülatörü | D, E, F, K (MCP) |
| **11 — Arayüz 2.0** | Semantik yakınlaştırma, WebGL, DSM / C4 / 3B şehir / Sankey görünümleri, kod görüntüleyici, etki dalgası, komut paleti, karşılaştırma katmanı, zaman makinesi, karanlık tema, i18n, demo modu | G, H, §3 |
| **12 — Genişletilmiş değerlendirme** | RQ4–RQ5, rakiplerle kıyas (aynı commit'lerde code-review-graph'ın ağırlıksız blast radius'u ile CIG; mimari geri kazanım çalışmasındaki Train Ticket ölçütleriyle uç nokta tespiti), 5–8 kişilik kullanıcı çalışması | — |
| **13 — Tez ve sunum** | Yazım her fazın sonunda taslak olarak ilerler; burada birleştirilir. Demo modu ve yedek video | — |

**İsteğe bağlı (vakit kalırsa):**

- güvenlik / hassas veri yolları (I);
- doğal dille sorgu ve LLM açıklamaları (K);
- VS Code eklentisi;
- gRPC / Kafka kenarları.

### Tezde bunun karşılığı

Literatür tablosunun son satırı CodeMap olur. Sütunlar şöyle düşünülebilir:

- diller arası;
- veritabanı;
- kolon düzeyi;
- ağırlıklı etki;
- sözleşme kırılması;
- davranışsal veri;
- ölçülmüş doğruluk;
- CI entegrasyonu.

Bu tabloda tüm sütunları dolduran tek araç olmak tezin ana mesajıdır. Bu
belgedeki her imza özellik o tablodaki bir sütunu doldurmak için seçildi.

---

## Kaynaklar

- CodeScene sıcak noktalar ve X-Ray belgeleri: <https://codescene.ta.philips.com/docs/guides/technical/hotspots.html>, <https://codescene.ta.philips.com/docs/guides/technical/xray.html>
- GitKraken'in CodeSee'yi satın alması: <https://www.gitkraken.com/blog/gitkraken-launches-devex-platform-acquires-codesee>, Codemaps: <https://gitkraken.com/solutions/codemaps>
- code-review-graph: <https://pypi.org/project/code-review-graph>; kesinlik / duyarlılık rakamları üçüncü taraf yazıdan: <https://www.coddykit.com/blog/code-review-graph-the-open-source-tool-that-cuts-ai-code-review-tokens-by-82x-23-512945>
- rgctl: <https://shaaf.dev/post/2026-09-07-introducing-rgctl-a-code-knowledge-graph-for-engineering-teams-and-agents/>
- CodeGraphContext etki analizi önerisi: <https://github.com/CodeGraphContext/CodeGraphContext/pull/1298>
- BlastRadius: <https://github.com/hemanth-sai29/blastradius>; CodeAtlas AI: <https://github.com/Harshsurana-hub/codeatlas-ai>; codegraph: <https://github.com/colbymchenry/codegraph>
- oasdiff: <https://github.com/Tufin/oasdiff>, <https://nordicapis.com/using-oasdiff-to-detect-breaking-changes-in-apis/>
- jQAssistant: <https://github.com/jqassistant>, <https://neo4j.com/blog/evolution-software-analytics-graph-technology>
- DeepWiki: <https://docs.devin.ai/work-with-devin/deepwiki.md>; DeepWiki-Open: <https://github.com/suhel-nz/deepwiki-open>
- CodeCharta: <https://github.com/maibornwolff/codecharta>, <https://maibornwolff.github.io/codecharta/docs/visualization>
- Mikroservis mimari geri kazanım araçlarının karşılaştırması: <https://arxiv.org/pdf/2403.06941>
- Train Ticket üzerinde statik bağlam haritaları (Bushong vd.): <https://par.nsf.gov/servlets/purl/10393890>
- Microservice Dependency Matrix: <https://arxiv.org/pdf/2309.02804>
- Train Ticket zamansal analiz (Oulu): <https://arxiv.org/html/2508.11571v1>
- Statik regresyon test seçimi (Legunsen vd.): <https://mir.cs.illinois.edu/~marinov/publications/LegunsenETAL16StaticRTS.pdf>

SonarQube, NDepend, Sonargraph, Structure101 ve Sourcegraph satırları genel
bilgiye dayanıyor; bu araştırmada ayrıca doğrulanmadı.
