import json
import traceback
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.app.code_parser import CodeParser
from backend.app.git_fetcher import CloneError, GitFetcher, HistoryRepo, InvalidRepoUrlError, RefNotFoundError
from backend.app.graph import queries
from backend.app.graph.builder import GraphBuilder, NodeNotFoundError
from backend.app.graph.store import GraphStore, SnapshotNotFoundError, create_store
from backend.app.impact.accuracy import Predictor, evaluate
from backend.app.impact.changes import impact_report, parse_unified_diff, split_patches
from backend.app.impact.cig import IMPACT_MODEL
from backend.app.jobs import JobManager
from backend.app.laast.adapters import LANGUAGES
from backend.app.metrics import compute_metrics, file_graph
from backend.app.metrics.architecture import ArchitectureError, drift, parse_architecture, violations
from backend.app.progress import AnalysisInterrupted, AnalysisLimitError, report
from backend.app.report import accuracy_report_html, analysis_report_html, impact_report_html
from backend.app.source import SourceError
from backend.app.source import cache as source_cache

# Kayıtlı snapshot'ın biçimi. Yeni öznitelikler eklendiğinde artırılır; eski
# biçimdeki snapshot'lar önbellekten okunmaz, yeniden analiz edilir.
#   2: satır aralığı, karmaşıklık, imza (Faz 5)
#   3: yaygın metot adları (data.get()) türü bilinmeyen nesnede çözülmez (Faz 6)
#   4: çağrılar alıcının bildirilen türüne göre çözülür (Faz 7, RQ2)
#   5: istemci çağrısı yolu yerel değişkenden, AngularJS $http, Node bin/ (Faz 7, RQ1)
ANALYSIS_VERSION = 5
MAX_VIOLATIONS_IN_ANALYSIS = 200

# Arka plan işlerinin süre sınırları (saniye)
ANALYZE_TIMEOUT_S = 600
IMPACT_TIMEOUT_S = 900

jobs = JobManager()

# Graf deposu: NEO4J_URI verilmişse Neo4j, değilse bellek. İlk istekte kurulur.
_store: GraphStore | None = None


def get_store() -> GraphStore:
    global _store
    if _store is None:
        _store = create_store()
        print(f"[*] Graf deposu: {_store.kind}")
    return _store


def set_store(store: GraphStore | None) -> None:
    """Testler ve yeniden yapılandırma için depoyu değiştirir."""
    global _store
    if _store is not None and _store is not store:
        _store.close()
    _store = store


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    jobs.shutdown()
    set_store(None)  # Neo4j bağlantısını kapat


app = FastAPI(
    title="CodeMap Engine API",
    description="API ImpactGuard & Statik Kod Analiz Motoru",
    version="1.0.0",
    lifespan=lifespan,
)

# ==========================================
# CORS GÜVENLİK AYARLARI
# ==========================================
# Geliştirmede Vite proxy kullanıldığı için CORS'a gerek kalmıyor; frontend
# doğrudan backend'e istek atarsa diye bilinen adreslere izin veriyoruz.
ORIGINS = [
    "http://localhost:5173",  # React geliştirme sunucusu
    "http://127.0.0.1:5173",  # React geliştirme sunucusu (alternatif)
    "http://localhost:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


# ==========================================
# PYDANTIC ŞEMALARI (Gelen Veri Kalıpları)
# ==========================================
class AnalyzeRequest(BaseModel):
    repo_url: str
    target_node: str = ""  # Kullanıcı boş bırakabilir
    refresh: bool = False  # True: önbellekteki analizi yok say, yeniden ayrıştır
    ref: str = ""  # Dal, etiket ya da commit; boşsa varsayılan dal


class QueryRequest(BaseModel):
    repo_url: str
    name: str
    commit_sha: str = ""  # boşsa en son analiz
    params: dict[str, str] = {}


class ImpactRequest(BaseModel):
    repo_url: str
    base: str = ""          # dal, etiket, SHA ya da HEAD~3
    head: str = ""          # boşsa varsayılan dalın son commit'i
    pr: int | None = None   # verilirse base/head PR'dan alınır
    limit: int = 200        # raporda en fazla bu kadar etkilenen düğüm


class AccuracyRequest(BaseModel):
    repo_url: str
    commit_sha: str = ""    # boşsa son analiz; geçmiş bu commit'ten geriye okunur
    commits: int = 300      # en fazla bu kadar commit sınanır


class ViolationsRequest(BaseModel):
    repo_url: str
    commit_sha: str = ""
    compare: str = ""       # verilirse bu commit'e göre sapma da hesaplanır
    rules: str = ""         # architecture.yml metni; boşsa repodakini kullanır


# ==========================================
# API UÇ NOKTALARI (Endpoints)
# ==========================================
@app.get("/api/health")
def health_check():
    """Sunucu durumunu kontrol eder."""
    return {"status": "ok", "message": "CodeMap Engine API başarıyla çalışıyor!",
            "store": get_store().kind}


def build_graph(dir_path: str) -> tuple[GraphBuilder, dict]:
    """Klasörü ayrıştırıp grafı ve saklanacak ek bilgileri üretir."""
    parsed_data, relationships = CodeParser().parse_directory(dir_path)
    report("graph")
    builder = GraphBuilder()
    builder.add_parsed_data(parsed_data)
    for rel in relationships:
        builder.add_relationship(rel["source"], rel["target"], rel["relation_type"])
    meta = {
        "version": ANALYSIS_VERSION,
        "api": parsed_data.get("api", {}),
        "database": parsed_data.get("database", {}),
        "architecture": parsed_data.get("architecture"),
    }
    return builder, meta


def _cached(store: GraphStore, repo: str, sha: str | None, refresh: bool):
    if not sha or refresh:
        return None
    loaded = store.load(repo, sha)
    if loaded is None or loaded[1].get("version") != ANALYSIS_VERSION:
        return None  # eski biçim: yeniden analiz edilir (ve üzerine yazılır)
    return loaded


def _save(store: GraphStore, repo: str, sha: str | None, builder: GraphBuilder, meta: dict) -> None:
    if not sha:
        return
    report("save")
    try:
        store.save(repo, sha, builder.graph, meta)
    except Exception:  # depo yazılamasa da analiz sonucu kullanıcıya dönsün
        traceback.print_exc()


def _analyze_repo(repo_url: str, refresh: bool, ref: str = "") -> tuple[GraphBuilder, dict, dict]:
    """Reponun (ya da ``ref`` dalının / commit'inin) grafı: aynı commit daha önce
    analiz edildiyse depodan, değilse indirip ayrıştırarak (ve depoya kaydederek)."""
    store = get_store()
    repo = GitFetcher.repo_key(repo_url)
    ref = ref.strip()
    report("remote")
    sha = GitFetcher.remote_head(repo_url, ref)

    def info(commit_sha, cached):
        return {"repo": repo, "commit_sha": commit_sha, "ref": ref, "cached": cached, "store": store.kind}

    builder = GraphBuilder()
    loaded = _cached(store, repo, sha, refresh)
    if loaded is not None:
        report("cache")
        builder.graph, meta = loaded
        return builder, meta, info(sha, True)

    if ref:  # varsayılan dal dışı: geçmişli (içeriksiz) klon, ref çözülüp commit çıkarılır
        report("clone")
        with HistoryRepo(repo_url) as history:
            sha = history.resolve(ref)
            builder, meta, cached = _analyze_commit(history, repo, sha, refresh)
        return builder, meta, info(sha, cached)

    report("clone")
    repo_path = GitFetcher.clone_repository(repo_url)
    try:
        sha = GitFetcher.commit_of(repo_path) or sha
        builder, meta = build_graph(repo_path)
    finally:
        GitFetcher.cleanup(repo_path)  # klonlanan repo artık gerekmiyor; diskte birikmesin
    _save(store, repo, sha, builder, meta)
    return builder, meta, info(sha, False)


def _analyze_commit(history: HistoryRepo, repo: str, sha: str,
                    refresh: bool = False) -> tuple[GraphBuilder, dict, bool]:
    """Belirli bir commit'in grafı (önbellekten ya da commit çıkarılıp ayrıştırılarak)."""
    store = get_store()
    loaded = _cached(store, repo, sha, refresh)
    if loaded is not None:
        builder = GraphBuilder()
        builder.graph, meta = loaded
        return builder, meta, True
    report("checkout")
    path = history.checkout(sha)
    try:
        builder, meta = build_graph(path)
    finally:
        GitFetcher.cleanup(path)
    _save(store, repo, sha, builder, meta)
    return builder, meta, False


def _architecture(graph, rules: str | None, deps=None) -> dict | None:
    """Kurallar varsa ihlaller; kurallar geçersizse hata mesajı."""
    if not rules:
        return None
    try:
        return violations(graph, parse_architecture(rules), deps)
    except ArchitectureError as e:
        return {"error": str(e)}


def analysis_extras(graph, meta: dict) -> tuple[dict, dict, dict | None]:
    """Metrikler (düğüm başına değerler ayrı), mimari ihlaller."""
    report("metrics")
    metrics = compute_metrics(graph)
    per_node = metrics.pop("nodes")
    architecture = _architecture(graph, meta.get("architecture"))
    if architecture and "violations" in architecture:
        architecture["truncated"] = len(architecture["violations"]) > MAX_VIOLATIONS_IN_ANALYSIS
        architecture["violations"] = architecture["violations"][:MAX_VIOLATIONS_IN_ANALYSIS]
    return metrics, per_node, architecture


@app.post("/api/analyze")
def analyze_impact(request: AnalyzeRequest):
    """Senkron analiz: sonuç gelene kadar bekler. Arayüz /api/jobs/analyze kullanır."""
    return run_analysis(request)


def run_analysis(request: AnalyzeRequest) -> dict:
    try:
        builder, meta, snapshot = _analyze_repo(request.repo_url, request.refresh, request.ref)
        notice = _empty_notice(request.repo_url, snapshot) if builder.graph.number_of_nodes() == 0 else None
        metrics, per_node, architecture = analysis_extras(builder.graph, meta)

        # Kullanıcı bir düğüm hedeflediyse budama yap
        focus_nodes = []
        target = request.target_node.strip()
        if target:
            focus_nodes = builder.find_nodes(target)
            builder.prune_unaffected_nodes(focus_nodes)

        return {
            "message": notice["message"] if notice else "Repo başarıyla analiz edildi!",
            "notice": notice,
            "focus_nodes": focus_nodes,
            "graph_data": _with_metrics(builder.get_graph_summary(), per_node),
            "api": meta.get("api", {}),
            "database": meta.get("database", {}),
            "metrics": metrics,
            "architecture": architecture,
            "impact_model": IMPACT_MODEL,
            "snapshot": snapshot,
        }
    except InvalidRepoUrlError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except NodeNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except RefNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except CloneError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    except AnalysisLimitError as e:
        raise HTTPException(status_code=413, detail=str(e)) from e
    except AnalysisInterrupted:
        raise  # iş iptal edildi ya da süresi doldu: iş yöneticisi raporlar
    except Exception:
        traceback.print_exc()  # Hatayı tüm detaylarıyla terminale yazar
        raise HTTPException(status_code=500, detail="Analiz sırasında beklenmeyen bir hata oluştu.") from None


def _empty_notice(repo_url: str, snapshot: dict) -> dict:
    """Grafta hiç düğüm yok: desteklenen kaynak dosya bulunamadı. Kodu olan
    dallar varsa (ör. kod henüz varsayılan dala birleştirilmemişse) önerilir."""
    where = f"'{snapshot['ref']}' dalında" if snapshot.get("ref") else "Varsayılan dalda"
    exts = sorted(LANGUAGES)
    branches: list[dict] = []
    report("branches")
    try:
        with HistoryRepo(repo_url) as history:
            branches = [b for b in history.branch_sources(exts)
                        if b["sources"] and b["name"] != snapshot.get("ref")]
    except Exception:  # öneri bulunamasa da boş sonuç ve açıklaması dönsün
        traceback.print_exc()
    message = f"{where} desteklenen kaynak dosya bulunamadı."
    if branches:
        message += " Kod başka dallarda görünüyor; aşağıdan bir dal seçin."
    return {"kind": "no_sources", "message": message, "extensions": exts, "branches": branches[:8]}


def _with_metrics(summary: dict, per_node: dict) -> dict:
    """Düğüm başına metrikleri (Ca, Ce, WMC, fan-in ...) düğüm özniteliklerine ekler."""
    summary["node_list"] = [(n, {**a, **per_node[n]}) if n in per_node else (n, a)
                            for n, a in summary["node_list"]]
    return summary


def _repo_key(repo_url: str) -> str:
    try:
        return GitFetcher.repo_key(repo_url)
    except InvalidRepoUrlError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/snapshots")
def list_snapshots(repo_url: str):
    """Reponun kayıtlı analizleri (commit başına bir tane), en yenisi önce."""
    repo = _repo_key(repo_url)
    return {"repo": repo, "store": get_store().kind,
            "snapshots": [s.to_dict() for s in get_store().snapshots(repo)]}


@app.get("/api/queries")
def list_queries():
    """Adlandırılmış sorgular ve Neo4j'de çalışan Cypher metinleri."""
    return {"queries": [
        {"name": q.name, "title": q.title, "description": q.description,
         "params": q.params, "cypher": q.cypher.strip()}
        for q in queries.QUERIES.values()
    ]}


@app.post("/api/query")
def run_query(request: QueryRequest):
    repo = _repo_key(request.repo_url)
    if request.name not in queries.QUERIES:
        raise HTTPException(status_code=404, detail=f"'{request.name}' adında bir sorgu yok.")
    store = get_store()
    try:
        sha = store.resolve_sha(repo, request.commit_sha)
        rows = store.query(repo, sha, request.name, request.params)
    except SnapshotNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return {"repo": repo, "commit_sha": sha, "name": request.name, "store": store.kind, "rows": rows}


@app.get("/api/diff")
def diff_snapshots(repo_url: str, old: str, new: str = ""):
    """İki commit'in grafları arasındaki fark (new boşsa en son analiz)."""
    repo = _repo_key(repo_url)
    store = get_store()
    try:
        old_sha, new_sha = store.resolve_sha(repo, old), store.resolve_sha(repo, new)
        diff = store.diff(repo, old_sha, new_sha)
    except SnapshotNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return {"repo": repo, "old": old_sha, "new": new_sha,
            "summary": {k: len(v) for k, v in diff.items()}, **diff}


@app.get("/api/source")
def get_source(repo_url: str, path: str, commit_sha: str = ""):
    """Analiz edilen commit'teki bir kaynak dosyanın metni (kod görüntüleyici).

    Yalnızca snapshot'ın grafında dosya olarak bulunan yollar okunur.
    """
    repo = _repo_key(repo_url)
    store = get_store()
    try:
        sha = store.resolve_sha(repo, commit_sha)
        loaded = store.load(repo, sha)
    except SnapshotNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    if loaded is None:
        raise HTTPException(status_code=404, detail=str(SnapshotNotFoundError(repo, sha)))
    attrs = loaded[0].nodes.get(path)
    if attrs is None or attrs.get("node_type") != "file":
        raise HTTPException(status_code=404, detail=f"'{path}' bu analizde bir kaynak dosya değil.")
    try:
        text = source_cache.get(repo, sha, path)
    except SourceError as e:
        raise HTTPException(status_code=e.status, detail=str(e)) from e
    owner_repo = repo.removeprefix("github.com/")
    return {"repo": repo, "commit_sha": sha, "path": path, "text": text,
            "html_url": f"https://github.com/{owner_repo}/blob/{sha}/{path}"}


def _load_snapshot(repo_url: str, commit: str):
    repo = _repo_key(repo_url)
    store = get_store()
    try:
        sha = store.resolve_sha(repo, commit)
        loaded = store.load(repo, sha)
    except SnapshotNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    if loaded is None:
        raise HTTPException(status_code=404, detail=str(SnapshotNotFoundError(repo, sha)))
    if loaded[1].get("version") != ANALYSIS_VERSION:
        raise HTTPException(status_code=409, detail=(
            "Bu analiz eski bir sürümle yapılmış; metrikler için reponun analizini yenileyin."))
    return repo, sha, loaded[0], loaded[1]


@app.get("/api/metrics")
def get_metrics(repo_url: str, commit_sha: str = "", include_nodes: bool = False):
    """Mimari metrikler: modül kuplajı, graf derinliği / genişliği, döngüler, God Class."""
    repo, sha, graph, _ = _load_snapshot(repo_url, commit_sha)
    metrics = compute_metrics(graph)
    if not include_nodes:
        metrics.pop("nodes")
    return {"repo": repo, "commit_sha": sha, **metrics}


def _violations(request: ViolationsRequest):
    repo, sha, graph, meta = _load_snapshot(request.repo_url, request.commit_sha)
    rules = request.rules or meta.get("architecture")
    if not rules:
        raise HTTPException(status_code=404, detail=(
            "Repoda architecture.yml yok. Kuralları 'rules' alanında gönderebilirsiniz."))
    try:
        arch = parse_architecture(rules)
    except ArchitectureError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    result = {"repo": repo, "commit_sha": sha, **violations(graph, arch, file_graph(graph))}
    if request.compare:
        _, old_sha, old_graph, _ = _load_snapshot(request.repo_url, request.compare)
        result["compare"] = old_sha
        result["drift"] = drift(violations(old_graph, arch), result)
    return result


@app.get("/api/violations")
def get_violations(repo_url: str, commit_sha: str = "", compare: str = ""):
    """Reponun architecture.yml kurallarına göre ihlaller (ve compare verilirse sapma)."""
    return _violations(ViolationsRequest(repo_url=repo_url, commit_sha=commit_sha, compare=compare))


@app.post("/api/violations")
def post_violations(request: ViolationsRequest):
    """Kuralları istekle göndererek ihlaller."""
    return _violations(request)


@app.post("/api/impact")
def change_impact(request: ImpactRequest):
    """İki commit (ya da bir PR) arasındaki değişikliğin ağırlıklı etki raporu."""
    return run_impact(request)


def run_impact(request: ImpactRequest) -> dict:
    repo = _repo_key(request.repo_url)
    if request.pr is None and not request.base.strip():
        raise HTTPException(status_code=400, detail="'base' (dal / commit) ya da 'pr' verilmeli.")
    try:
        report("clone")
        with HistoryRepo(request.repo_url) as history:
            if request.pr is not None:
                base, head = history.pull_request(request.pr)
            else:
                base = history.resolve(request.base)
                head = history.resolve(request.head or "HEAD")
            report("step:base")
            old, old_meta, old_cached = _analyze_commit(history, repo, base)
            report("step:head")
            new, new_meta, new_cached = _analyze_commit(history, repo, head)
            report("step:")
            report("diff")
            diff_text = history.diff(base, head)
            patches = split_patches(history.diff(base, head, context=3))
    except InvalidRepoUrlError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RefNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except CloneError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    except AnalysisLimitError as e:
        raise HTTPException(status_code=413, detail=str(e)) from e

    report("impact")
    result = impact_report(parse_unified_diff(diff_text), old.graph, new.graph,
                           limit=max(1, min(request.limit, 2000)))
    for entry in result["files"]:
        entry["patch"] = patches.get(entry["new_path"] or entry["old_path"], "")
    rules = new_meta.get("architecture") or old_meta.get("architecture")
    architecture = None
    if rules:
        before, after = _architecture(old.graph, rules), _architecture(new.graph, rules)
        architecture = after if "error" in after else drift(before, after)
    return {"repo": repo, "base": base, "head": head, "pr": request.pr,
            "cached": {"base": old_cached, "head": new_cached},
            **result, "architecture_drift": architecture}


MAX_ACCURACY_COMMITS = 2000
ACCURACY_TIMEOUT_S = 900
_accuracy_cache: dict[tuple[str, str, int], dict] = {}
_ACCURACY_CACHE_SIZE = 20


def run_accuracy(request: AccuracyRequest) -> dict:
    """Etki tahminini reponun geçmişiyle sınar (güven paneli).

    Son analizin grafı kullanılır; geçmiş commit'lerde birlikte değişen
    dosyalar doğru cevap sayılır (bkz. ``impact.accuracy``).
    """
    repo, sha, graph, _ = _load_snapshot(request.repo_url, request.commit_sha)
    limit = max(10, min(request.commits, MAX_ACCURACY_COMMITS))
    key = (repo, sha, limit)
    if key in _accuracy_cache:
        return _accuracy_cache[key]
    try:
        report("clone")
        with HistoryRepo(request.repo_url) as history:
            report("history")
            commits = history.log(sha, limit)
    except InvalidRepoUrlError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RefNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except CloneError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    predictor = Predictor(graph)
    result = {"repo": repo, "commit_sha": sha, "mode": "current_graph",
              **evaluate(commits, lambda _commit: predictor)}
    if len(_accuracy_cache) >= _ACCURACY_CACHE_SIZE:
        _accuracy_cache.pop(next(iter(_accuracy_cache)))
    _accuracy_cache[key] = result
    return result


@app.post("/api/impact/accuracy")
def impact_accuracy(request: AccuracyRequest):
    return run_accuracy(request)


# ==========================================
# ARKA PLAN İŞLERİ
# ==========================================
@app.post("/api/jobs/analyze", status_code=202)
def start_analysis(request: AnalyzeRequest):
    """Analizi arka planda başlatır; ilerleme ve sonuç /api/jobs/{id} ile alınır."""
    repo = _repo_key(request.repo_url)
    key = f"{repo}|{request.ref.strip()}|{request.target_node.strip()}|{request.refresh}"
    return jobs.submit("analyze", key, lambda: run_analysis(request), ANALYZE_TIMEOUT_S).public()


@app.post("/api/jobs/impact", status_code=202)
def start_impact(request: ImpactRequest):
    """İki commit / PR karşılaştırmasını arka planda başlatır."""
    repo = _repo_key(request.repo_url)
    if request.pr is None and not request.base.strip():
        raise HTTPException(status_code=400, detail="'base' (dal / commit) ya da 'pr' verilmeli.")
    key = f"{repo}|{request.base}|{request.head}|{request.pr}|{request.limit}"
    return jobs.submit("impact", key, lambda: run_impact(request), IMPACT_TIMEOUT_S).public()


@app.post("/api/jobs/accuracy", status_code=202)
def start_accuracy(request: AccuracyRequest):
    """Etki isabeti ölçümünü arka planda başlatır."""
    repo = _repo_key(request.repo_url)
    key = f"{repo}|{request.commit_sha}|{request.commits}"
    return jobs.submit("accuracy", key, lambda: run_accuracy(request), ACCURACY_TIMEOUT_S).public()


def _job(job_id: str):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Böyle bir iş yok ya da süresi dolduğu için silindi.")
    return job


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    return _job(job_id).public()


@app.delete("/api/jobs/{job_id}")
def cancel_job(job_id: str):
    jobs.cancel(job_id)
    return _job(job_id).public(with_result=False)


@app.get("/api/jobs/{job_id}/report")
def job_report(job_id: str, format: str = "html"):  # noqa: A002 - sorgu parametresinin adı
    """Biten işin raporu: tek sayfa HTML (yazdırılıp PDF yapılabilir) ya da JSON."""
    job = _job(job_id)
    if job.status != "done":
        raise HTTPException(status_code=409, detail="İş henüz tamamlanmadı.")
    name = {"impact": "codemap-etki", "accuracy": "codemap-guven"}.get(job.kind, "codemap-analiz")
    if format == "json":
        body = json.dumps(job.result, ensure_ascii=False, indent=1)
        return Response(body, media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    if format != "html":
        raise HTTPException(status_code=400, detail="format 'html' ya da 'json' olmalı.")
    renderers = {"impact": impact_report_html, "accuracy": accuracy_report_html}
    render = renderers.get(job.kind, analysis_report_html)
    return Response(render(job.result), media_type="text/html; charset=utf-8")


# ==========================================
# ÖN YÜZ (derlenmiş React uygulaması)
# ==========================================
# Docker imajında frontend/dist bulunur; varsa kök adresten sunulur. API
# uçları yukarıda tanımlandığı için önce onlar eşleşir.
_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=_FRONTEND_DIST, html=True), name="frontend")
