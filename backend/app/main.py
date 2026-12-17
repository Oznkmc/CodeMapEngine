import traceback
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.app.code_parser import CodeParser
from backend.app.git_fetcher import CloneError, GitFetcher, InvalidRepoUrlError
from backend.app.graph import queries
from backend.app.graph.builder import GraphBuilder, NodeNotFoundError
from backend.app.graph.store import GraphStore, SnapshotNotFoundError, create_store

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
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


# ==========================================
# PYDANTIC ŞEMALARI (Gelen Veri Kalıpları)
# ==========================================
class AnalyzeRequest(BaseModel):
    repo_url: str
    target_node: str = ""  # Kullanıcı boş bırakabilir
    refresh: bool = False  # True: önbellekteki analizi yok say, yeniden ayrıştır


class QueryRequest(BaseModel):
    repo_url: str
    name: str
    commit_sha: str = ""  # boşsa en son analiz
    params: dict[str, str] = {}


# ==========================================
# API UÇ NOKTALARI (Endpoints)
# ==========================================
@app.get("/api/health")
def health_check():
    """Sunucu durumunu kontrol eder."""
    return {"status": "ok", "message": "CodeMap Engine API başarıyla çalışıyor!",
            "store": get_store().kind}


def _analyze_repo(repo_url: str, refresh: bool) -> tuple[GraphBuilder, dict, dict]:
    """Reponun grafı: aynı commit daha önce analiz edildiyse depodan, değilse
    indirip ayrıştırarak (ve depoya kaydederek)."""
    store = get_store()
    repo = GitFetcher.repo_key(repo_url)
    sha = GitFetcher.remote_head(repo_url)

    builder = GraphBuilder()
    loaded = store.load(repo, sha) if sha and not refresh else None
    if loaded is not None:
        builder.graph, meta = loaded
        return builder, meta, {"repo": repo, "commit_sha": sha, "cached": True, "store": store.kind}

    repo_path = GitFetcher.clone_repository(repo_url)
    try:
        sha = GitFetcher.commit_of(repo_path) or sha
        parsed_data, relationships = CodeParser().parse_directory(repo_path)
    finally:
        GitFetcher.cleanup(repo_path)  # klonlanan repo artık gerekmiyor; diskte birikmesin

    builder.add_parsed_data(parsed_data)
    for rel in relationships:
        builder.add_relationship(rel["source"], rel["target"], rel["relation_type"])
    meta = {"api": parsed_data.get("api", {}), "database": parsed_data.get("database", {})}
    if sha:
        try:
            store.save(repo, sha, builder.graph, meta)
        except Exception:  # depo yazılamasa da analiz sonucu kullanıcıya dönsün
            traceback.print_exc()
    return builder, meta, {"repo": repo, "commit_sha": sha, "cached": False, "store": store.kind}


@app.post("/api/analyze")
def analyze_impact(request: AnalyzeRequest):
    try:
        builder, meta, snapshot = _analyze_repo(request.repo_url, request.refresh)

        # Kullanıcı bir düğüm hedeflediyse budama yap
        focus_nodes = []
        target = request.target_node.strip()
        if target:
            focus_nodes = builder.find_nodes(target)
            builder.prune_unaffected_nodes(focus_nodes)

        return {
            "message": "Repo başarıyla analiz edildi!",
            "focus_nodes": focus_nodes,
            "graph_data": builder.get_graph_summary(),
            "api": meta.get("api", {}),
            "database": meta.get("database", {}),
            "snapshot": snapshot,
        }
    except InvalidRepoUrlError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except NodeNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except CloneError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    except Exception:
        traceback.print_exc()  # Hatayı tüm detaylarıyla terminale yazar
        raise HTTPException(status_code=500, detail="Analiz sırasında beklenmeyen bir hata oluştu.") from None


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
