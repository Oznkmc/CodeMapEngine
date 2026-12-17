import traceback

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.app.code_parser import CodeParser
from backend.app.git_fetcher import CloneError, GitFetcher, InvalidRepoUrlError
from backend.app.graph.builder import GraphBuilder, NodeNotFoundError

app = FastAPI(
    title="CodeMap Engine API",
    description="API ImpactGuard & Statik Kod Analiz Motoru",
    version="1.0.0"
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


# ==========================================
# API UÇ NOKTALARI (Endpoints)
# ==========================================
@app.get("/api/health")
def health_check():
    """Sunucu durumunu kontrol eder."""
    return {"status": "ok", "message": "CodeMap Engine API başarıyla çalışıyor!"}


@app.post("/api/analyze")
def analyze_impact(request: AnalyzeRequest):
    repo_path = None
    try:
        # 1. Projeyi İndir
        repo_path = GitFetcher.clone_repository(request.repo_url)

        # 2. Gerçek Kodları Tree-sitter ile Oku
        parsed_data, relationships = CodeParser().parse_directory(repo_path)

        # 3. Grafiği Oluştur
        builder = GraphBuilder()
        builder.add_parsed_data(parsed_data)
        for rel in relationships:
            builder.add_relationship(rel["source"], rel["target"], rel["relation_type"])

        # 4. Kullanıcı bir düğüm hedeflediyse budama yap
        focus_nodes = []
        target = request.target_node.strip()
        if target:
            focus_nodes = builder.find_nodes(target)
            builder.prune_unaffected_nodes(focus_nodes)

        return {
            "message": "Repo başarıyla analiz edildi!",
            "focus_nodes": focus_nodes,
            "graph_data": builder.get_graph_summary(),
            "api": parsed_data.get("api", {}),
            "database": parsed_data.get("database", {}),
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
    finally:
        # Klonlanan repo artık gerekmiyor; diskte birikmesin
        if repo_path:
            GitFetcher.cleanup(repo_path)
