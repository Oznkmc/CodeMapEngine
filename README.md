# CodeMap Engine & API ImpactGuard

Çok dilli kod tabanlarının bağımlılık haritasını çıkaran ve bir değişikliğin
sistemde neleri etkileyeceğini (etki yarıçapı / *blast radius*) gösteren statik
analiz aracı. Bitirme projesi.

Bir GitHub reposunun adresini verirsiniz; araç kodu Tree-sitter ile ayrıştırır,
dosya–sınıf–fonksiyon düzeyinde yönlü bir graf kurar ve isterseniz seçtiğiniz
düğüme bağımlı olan her şeyi vurgular.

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
GraphBuilder   backend/app/graph/builder.py  NetworkX yönlü grafı, etki yarıçapı, budama
   │
   ▼
FastAPI        backend/app/main.py           POST /api/analyze
   │
   ▼
React Flow     frontend/src/App.jsx          grafı çizer, etkilenen düğümleri vurgular
```

Düğüm kimlikleri benzersizdir: `src/App.jsx` (dosya), `pkg/mod.py::Service`
(sınıf), `pkg/mod.py::Service.run` (metot).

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
bağımlı olanlar kalır. Hata kodları: `400` geçersiz adres, `404` düğüm yok,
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

Planlanan çalışmalar (LAAST ara temsili, diller arası API bağları, veritabanı
şeması çıkarımı, Neo4j, ağırlıklı etki grafı, değerlendirme) için
[docs/YOL_HARITASI.md](docs/YOL_HARITASI.md) dosyasına bakın.
