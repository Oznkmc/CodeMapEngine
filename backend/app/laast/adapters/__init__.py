"""Dil adaptörleri: Tree-sitter CST -> LAAST.

Yeni bir dil eklemek için ``LanguageAdapter`` alt sınıfı yazıp aşağıdaki
iki sözlüğe kaydetmek yeterlidir; bağlayıcı ve graf kodu değişmez.
"""

from __future__ import annotations

from collections.abc import Callable

from backend.app.laast.adapters.base import LanguageAdapter
from backend.app.laast.adapters.csharp import CSharpAdapter
from backend.app.laast.adapters.java import JavaAdapter
from backend.app.laast.adapters.javascript import JavaScriptAdapter
from backend.app.laast.adapters.python import PythonAdapter

# Dosya uzantısı -> dil
LANGUAGES: dict[str, str] = {
    ".py": "python",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".tsx": "tsx",
    ".cs": "csharp",
    ".java": "java",
}

ADAPTER_FACTORIES: dict[str, Callable[[], LanguageAdapter]] = {
    "python": PythonAdapter,
    "javascript": lambda: JavaScriptAdapter("javascript"),
    "typescript": lambda: JavaScriptAdapter("typescript"),
    "tsx": lambda: JavaScriptAdapter("tsx"),
    "csharp": CSharpAdapter,
    "java": JavaAdapter,
}

__all__ = ["ADAPTER_FACTORIES", "LANGUAGES", "LanguageAdapter"]
