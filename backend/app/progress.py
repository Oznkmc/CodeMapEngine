"""Uzun işlemlerin ilerleme bildirimi.

Analiz kodu ``report("parse", 120, 703)`` gibi çağrılar yapar. Bir iş
(``jobs.py``) içinde çalışıyorsa bu çağrılar işin durumuna yazılır; iş
iptal edildiyse ya da süre sınırını aştıysa çağrı hata fırlatır ve analiz o
noktada durur. Bir iş dışında (senkron uç noktalar, testler, CLI) çağrılar
hiçbir şey yapmaz.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar

Reporter = Callable[[str, int | None, int | None], None]

_reporter: ContextVar[Reporter | None] = ContextVar("codemap_progress", default=None)


class AnalysisLimitError(Exception):
    """Repo, sunucunun analiz edebileceğinden büyük."""


class AnalysisInterrupted(Exception):  # noqa: N818 - iptal ve zaman aşımının ortak tabanı
    """İş dışarıdan durduruldu; genel hata yakalayıcıları bunu yutmamalı."""


class JobCancelled(AnalysisInterrupted):
    pass


class JobTimeout(AnalysisInterrupted):
    pass


def report(stage: str, done: int | None = None, total: int | None = None) -> None:
    reporter = _reporter.get()
    if reporter is not None:
        reporter(stage, done, total)


@contextmanager
def reporting(reporter: Reporter):
    token = _reporter.set(reporter)
    try:
        yield
    finally:
        _reporter.reset(token)
