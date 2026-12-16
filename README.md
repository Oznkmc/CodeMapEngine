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
| C# | `.cs` | yukarıdakiler + `namespace` / `using` görünürlüğü |

## Mimari

```
GitHub adresi
   │
   ▼
GitFetcher     backend/app/git_fetcher.py    repoyu geçici klasöre klonlar (depth=1)
   │
   ▼
CodeParser     backend/app/code_parser.py    Tree-sitter ile ayrıştırır → düğümler + ilişkiler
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
