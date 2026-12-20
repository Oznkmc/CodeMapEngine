"""Arka planda çalışan analiz işleri.

Büyük bir repoyu analiz etmek ya da iki commit'i karşılaştırmak dakikalar
sürebilir. İstek hemen bir iş kimliği döndürür; arayüz ``GET /api/jobs/{id}``
ile aşamayı ve ilerlemeyi sorgular, iş bitince sonucu alır.

- İşler sınırlı sayıda iş parçacığında çalışır (aynı anda en fazla
  ``MAX_WORKERS``); fazlası kuyrukta bekler.
- Aynı türde ve aynı anahtarla (ör. aynı repo) çalışan bir iş varsa yenisi
  açılmaz, o işin kimliği döner.
- İptal ve süre sınırı işbirliğiyle uygulanır: analiz kodu her ilerleme
  bildiriminde (``progress.report``) durumu kontrol eder.
- Biten işler ``RESULT_TTL_S`` boyunca saklanır.
"""

from __future__ import annotations

import threading
import time
import traceback
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from fastapi import HTTPException

from backend.app.progress import JobCancelled, JobTimeout, reporting

MAX_WORKERS = 2
RESULT_TTL_S = 30 * 60
MAX_FINISHED = 50

# Aşamaların kullanıcıya gösterilen adları
STAGES = {
    "queued": "Sırada bekliyor",
    "remote": "Son commit öğreniliyor",
    "cache": "Önbellekten okunuyor",
    "clone": "Repo indiriliyor",
    "checkout": "Commit çıkarılıyor",
    "scan": "Dosyalar taranıyor",
    "parse": "Kod ayrıştırılıyor",
    "link": "İsimler çözümleniyor",
    "components": "Uç noktalar ve veritabanı bulunuyor",
    "graph": "Graf kuruluyor",
    "save": "Depoya yazılıyor",
    "metrics": "Metrikler hesaplanıyor",
    "diff": "Değişiklikler eşleniyor",
    "impact": "Etki yayılıyor",
    "history": "Commit geçmişi okunuyor",
    "evaluate": "Tahminler geçmişle sınanıyor",
    "branches": "Kod içeren dallar aranıyor",
    "done": "Tamamlandı",
}


@dataclass
class Job:
    id: str
    kind: str
    key: str
    timeout_s: float
    status: str = "queued"          # queued | running | done | failed | cancelled
    stage: str = "queued"
    step: str = ""                  # çok aşamalı işlerde alt başlık: "base", "head"
    done: int | None = None
    total: int | None = None
    result: dict | None = None
    error: dict | None = None
    created: float = field(default_factory=time.time)
    started: float | None = None
    finished: float | None = None
    cancel_requested: bool = False

    @property
    def active(self) -> bool:
        return self.status in {"queued", "running"}

    def public(self, with_result: bool = True) -> dict:
        now = self.finished or time.time()
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "stage": self.stage,
            "stage_label": STAGES.get(self.stage, self.stage),
            "step": self.step,
            "done": self.done,
            "total": self.total,
            "elapsed": round(now - (self.started or self.created), 1),
            "error": self.error,
            "result": self.result if with_result and self.status == "done" else None,
        }


class JobManager:
    def __init__(self, max_workers: int = MAX_WORKERS) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="codemap-job")
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def submit(self, kind: str, key: str, fn: Callable[[], dict], timeout_s: float) -> Job:
        with self._lock:
            self._prune()
            for job in self._jobs.values():
                if job.kind == kind and job.key == key and job.active and not job.cancel_requested:
                    return job
            job = Job(id=uuid.uuid4().hex[:16], kind=kind, key=key, timeout_s=timeout_s)
            self._jobs[job.id] = job
        self._executor.submit(self._run, job, fn)
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def cancel(self, job_id: str) -> Job | None:
        job = self.get(job_id)
        if job is not None and job.active:
            job.cancel_requested = True
            if job.status == "queued":  # henüz başlamadı: hemen iptal
                self._finish(job, "cancelled", error={"status_code": 499, "detail": "İş iptal edildi."})
        return job

    def shutdown(self) -> None:
        for job in list(self._jobs.values()):
            job.cancel_requested = True
        self._executor.shutdown(wait=False, cancel_futures=True)

    # --- iç işleyiş -------------------------------------------------------

    def _reporter(self, job: Job):
        def report(stage: str, done: int | None = None, total: int | None = None) -> None:
            if job.cancel_requested:
                raise JobCancelled
            if job.started and time.time() - job.started > job.timeout_s:
                raise JobTimeout
            if stage.startswith("step:"):
                job.step = stage[5:]
                return
            job.stage, job.done, job.total = stage, done, total
        return report

    def _run(self, job: Job, fn: Callable[[], dict]) -> None:
        if job.status != "queued":  # kuyruktayken iptal edildi
            return
        job.status, job.started = "running", time.time()
        try:
            with reporting(self._reporter(job)):
                result = fn()
        except JobCancelled:
            self._finish(job, "cancelled", error={"status_code": 499, "detail": "İş iptal edildi."})
        except JobTimeout:
            self._finish(job, "failed", error={
                "status_code": 504,
                "detail": f"Analiz {int(job.timeout_s)} saniyelik süre sınırını aştı."})
        except HTTPException as e:
            self._finish(job, "failed", error={"status_code": e.status_code, "detail": e.detail})
        except Exception:
            traceback.print_exc()
            self._finish(job, "failed", error={"status_code": 500,
                                               "detail": "Analiz sırasında beklenmeyen bir hata oluştu."})
        else:
            job.stage, job.done, job.total = "done", None, None
            job.result = result
            self._finish(job, "done")

    def _finish(self, job: Job, status: str, error: dict | None = None) -> None:
        job.status, job.error, job.finished = status, error, time.time()

    def _prune(self) -> None:
        now = time.time()
        finished = sorted((j for j in self._jobs.values() if not j.active), key=lambda j: j.finished or 0)
        for i, job in enumerate(finished):
            if now - (job.finished or now) > RESULT_TTL_S or i < len(finished) - MAX_FINISHED:
                del self._jobs[job.id]
