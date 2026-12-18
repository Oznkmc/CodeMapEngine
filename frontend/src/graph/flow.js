import { MarkerType } from 'reactflow';
import { IMPACT_COLOR, relationInfo } from '../theme.js';

/**
 * Görünüm + yerleşim + etki bilgisini React Flow düğüm/kenarlarına çevirir.
 * Konumlar değişmeden yalnızca vurgu değişebilsin diye ayrı tutulur.
 */
export function toFlow({ model, view, positions, impact, selectedId, onToggle }) {
  const stateOf = (id) => {
    if (!impact) return 'normal';
    if (id === selectedId) return 'selected';
    if (impact.seeds.has(id)) return 'seed';
    if (impact.distance.has(id)) return 'affected';
    return 'dim';
  };
  const riskOf = (id) => (impact ? impact.risk.get(id) || null : null);
  // Dosya / grup: içindeki en yüksek risk
  const RANK = { high: 3, medium: 2, low: 1 };
  const maxRisk = (ids) => ids.reduce((best, id) => {
    const r = riskOf(id);
    return r && (!best || RANK[r] > RANK[best]) ? r : best;
  }, null);

  const nodes = [];
  view.items.forEach((item) => {
    const pos = positions.get(item.id);
    if (!pos) return;
    const info = model.nodes.get(item.id);
    const common = { info, focus: model.focusIds.has(item.id), onToggle };

    if (item.type === 'file') {
      const symbols = model.files.get(item.id);
      const affectedInside = impact ? symbols.filter((s) => impact.distance.has(s)).length : 0;
      let state = stateOf(item.id);
      if (state === 'dim' && affectedInside > 0) state = 'affected';
      if (state === 'dim' && symbols.includes(selectedId)) state = 'selected';
      nodes.push({
        id: item.id,
        type: 'file',
        position: { x: pos.x, y: pos.y },
        style: { width: pos.width, height: pos.height },
        data: { ...common, state, symbolCount: item.symbolCount, affectedInside,
          risk: riskOf(item.id) || (impact ? maxRisk(symbols) : null) }
      });
      return;
    }

    nodes.push({
      id: item.id,
      type: 'fileGroup',
      position: { x: pos.x, y: pos.y },
      style: { width: pos.width, height: pos.height },
      data: {
        ...common,
        state: stateOf(item.id),
        risk: riskOf(item.id) || (impact ? maxRisk(model.files.get(item.id)) : null),
        symbolCount: item.symbolCount,
        visibleCount: item.children.length
      }
    });
    item.children.forEach((childId) => {
      const cpos = positions.get(childId);
      if (!cpos) return;
      nodes.push({
        id: childId,
        type: 'symbol',
        parentNode: item.id,
        extent: 'parent',
        position: { x: cpos.x, y: cpos.y },
        style: { width: cpos.width, height: cpos.height },
        data: {
          info: model.nodes.get(childId),
          focus: model.focusIds.has(childId),
          state: stateOf(childId),
          risk: riskOf(childId)
        }
      });
    });
  });

  const edges = view.edges.map((e) => {
    const hot = !!impact && e.members.some((m) => impact.hotEdges.has(m));
    const single = e.relations.size === 1 ? e.relations.values().next().value : null;
    let color = single ? relationInfo(single).color : '#94A3B8';
    let opacity = 0.6;
    if (impact) {
      color = hot ? IMPACT_COLOR : '#CBD2DC';
      opacity = hot ? 1 : 0.18;
    }
    const width = (hot ? 2 : 1.2) + Math.min(2, Math.log2(e.members.length) * 0.5);
    return {
      id: e.id,
      source: e.source,
      target: e.target,
      zIndex: hot ? 20 : 5,
      animated: hot,
      data: { relations: Array.from(e.relations), count: e.members.length },
      style: { stroke: color, strokeWidth: width, opacity },
      markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 }
    };
  });

  return { nodes, edges };
}
