"""Yüksek seviyeli bileşen tespiti (Faz 2): uç noktalar, istemci çağrıları,
veri varlıkları ve aralarındaki diller arası bağlar."""

from backend.app.components.engine import (
    ClientCall,
    Components,
    Endpoint,
    detect_components,
    graph_parts,
)

__all__ = ["ClientCall", "Components", "Endpoint", "detect_components", "graph_parts"]
