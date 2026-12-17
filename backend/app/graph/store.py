"""Graf deposu: analiz sonuçlarının (repo, commit) bazında saklanması.

    GraphStore      ortak arayüz
    NetworkXStore   bellekte; varsayılan ve testlerde kullanılır
    Neo4jStore      kalıcı; NEO4J_URI ortam değişkeni verilirse (neo4j_store.py)

Bir "snapshot", bir reponun belirli bir commit'teki grafıdır. Aynı commit
yeniden istendiğinde kod tekrar indirilip ayrıştırılmaz; graf depodan okunur.
İki snapshot karşılaştırılarak eklenen / silinen düğüm ve kenarlar bulunur.
"""

from __future__ import annotations

import copy
import logging
import os
from collections import OrderedDict
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import networkx as nx

from backend.app.graph import queries

log = logging.getLogger(__name__)

ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


@dataclass(frozen=True)
class Snapshot:
    repo: str
    commit_sha: str
    created_at: str
    nodes: int
    edges: int

    def to_dict(self) -> dict:
        return asdict(self)


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def edge_set(graph: nx.DiGraph) -> set[tuple[str, str, str]]:
    return {(s, t, d.get("relation_type", "uses")) for s, t, d in graph.edges(data=True)}


def diff_graphs(old: nx.DiGraph, new: nx.DiGraph) -> dict:
    """İki snapshot arasındaki fark: eklenen / silinen düğümler ve kenarlar."""
    old_nodes, new_nodes = set(old.nodes), set(new.nodes)
    old_edges, new_edges = edge_set(old), edge_set(new)

    def edges(items):
        return [{"source": s, "target": t, "relation_type": r} for s, t, r in sorted(items)]

    return {
        "added_nodes": sorted(new_nodes - old_nodes),
        "removed_nodes": sorted(old_nodes - new_nodes),
        "added_edges": edges(new_edges - old_edges),
        "removed_edges": edges(old_edges - new_edges),
    }


class SnapshotNotFoundError(KeyError):
    def __init__(self, repo: str, commit_sha: str | None = None):
        super().__init__(repo)
        self.repo, self.commit_sha = repo, commit_sha

    def __str__(self) -> str:
        if self.commit_sha:
            return f"'{self.repo}' için {self.commit_sha[:10]} commit'inin analizi yok."
        return f"'{self.repo}' için kayıtlı analiz yok. Önce reponun analizini çalıştırın."


class GraphStore:
    """Tüm depoların uyduğu arayüz."""

    kind = "base"

    def save(self, repo: str, commit_sha: str, graph: nx.DiGraph, meta: dict) -> Snapshot:
        raise NotImplementedError

    def load(self, repo: str, commit_sha: str) -> tuple[nx.DiGraph, dict] | None:
        """Kayıtlı grafın bir kopyası ve ek bilgileri (api / database özetleri)."""
        raise NotImplementedError

    def snapshots(self, repo: str) -> list[Snapshot]:
        """Reponun kayıtlı snapshot'ları, en yenisi önce."""
        raise NotImplementedError

    def query(self, repo: str, commit_sha: str, name: str, params: dict) -> list[dict]:
        raise NotImplementedError

    def diff(self, repo: str, old_sha: str, new_sha: str) -> dict:
        raise NotImplementedError

    def close(self) -> None:
        """Bağlantıları kapatır (bellek deposunda bir şey yapmaz)."""

    # --- Ortak yardımcılar ------------------------------------------------

    def has(self, repo: str, commit_sha: str) -> bool:
        return any(s.commit_sha == commit_sha for s in self.snapshots(repo))

    def resolve_sha(self, repo: str, commit_sha: str | None) -> str:
        """Commit verilmemişse en son kaydedilen; kısa SHA da kabul edilir."""
        snapshots = self.snapshots(repo)
        if not snapshots:
            raise SnapshotNotFoundError(repo)
        if not commit_sha:
            return snapshots[0].commit_sha
        for s in snapshots:
            if s.commit_sha.startswith(commit_sha):
                return s.commit_sha
        raise SnapshotNotFoundError(repo, commit_sha)


class NetworkXStore(GraphStore):
    """Bellekte tutulan snapshot'lar. Sunucu yeniden başlayınca kaybolur.

    Bellek büyümesin diye en son kullanılan ``max_snapshots`` kadarı tutulur.
    """

    kind = "memory"

    def __init__(self, max_snapshots: int = 8) -> None:
        self.max_snapshots = max_snapshots
        self._items: OrderedDict[tuple[str, str], tuple[nx.DiGraph, dict, Snapshot]] = OrderedDict()
        self._saved: dict[tuple[str, str], int] = {}  # kayıt sırası; aynı zaman damgasında sıralamak için

    def save(self, repo, commit_sha, graph, meta):
        snapshot = Snapshot(repo=repo, commit_sha=commit_sha, created_at=now_iso(),
                            nodes=graph.number_of_nodes(), edges=graph.number_of_edges())
        key = (repo, commit_sha)
        self._items.pop(key, None)
        self._items[key] = (copy.deepcopy(graph), copy.deepcopy(meta), snapshot)
        self._saved[key] = max(self._saved.values(), default=0) + 1
        while len(self._items) > self.max_snapshots:
            old, _ = self._items.popitem(last=False)
            self._saved.pop(old, None)
        return snapshot

    def _get(self, repo, commit_sha):
        item = self._items.get((repo, commit_sha))
        if item is not None:
            self._items.move_to_end((repo, commit_sha))
        return item

    def load(self, repo, commit_sha):
        item = self._get(repo, commit_sha)
        if item is None:
            return None
        graph, meta, _ = item
        return copy.deepcopy(graph), copy.deepcopy(meta)

    def snapshots(self, repo):
        found = [snap for (r, _), (_, _, snap) in self._items.items() if r == repo]
        return sorted(found, key=lambda s: (s.created_at, self._saved[(s.repo, s.commit_sha)]), reverse=True)

    def _graph(self, repo, commit_sha) -> nx.DiGraph:
        item = self._get(repo, commit_sha)
        if item is None:
            raise SnapshotNotFoundError(repo, commit_sha)
        return item[0]

    def query(self, repo, commit_sha, name, params):
        return queries.run_networkx(self._graph(repo, commit_sha), name, params)

    def diff(self, repo, old_sha, new_sha):
        return diff_graphs(self._graph(repo, old_sha), self._graph(repo, new_sha))


def load_env_file(path: Path = ENV_FILE) -> None:
    """Proje kökündeki .env dosyasını okur; ortamda zaten olan değişkenlere dokunmaz."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def create_store() -> GraphStore:
    """NEO4J_URI verilmişse Neo4j, değilse bellek deposu.

    Neo4j'ye bağlanılamazsa analiz yine çalışsın diye bellek deposuna düşülür.
    """
    load_env_file()
    uri = os.environ.get("NEO4J_URI", "").strip()
    if not uri:
        return NetworkXStore()
    from backend.app.graph.neo4j_store import Neo4jStore  # sürücü yalnızca gerekince yüklenir

    try:
        store = Neo4jStore(
            uri,
            os.environ.get("NEO4J_USER", "neo4j"),
            os.environ.get("NEO4J_PASSWORD", ""),
            database=os.environ.get("NEO4J_DATABASE") or None,
        )
        store.verify()
        return store
    except Exception as e:  # sürücü hatası, yanlış parola, kapalı sunucu ...
        log.warning("Neo4j'ye bağlanılamadı (%s); bellek deposu kullanılacak.", e)
        print(f"[!] Neo4j'ye bağlanılamadı ({e}); bellek deposu kullanılacak.")
        return NetworkXStore()
