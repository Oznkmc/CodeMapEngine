import { MarkerType } from 'reactflow';
import { IMPACT_COLOR, relationInfo } from '../theme.js';
import { LANE } from './layout.js';

export const LANE_PREFIX = 'lane:';
const BACKWARD_COLOR = '#D92D20';
const NETWORK_RELATIONS = new Set(['calls_api', 'handled_by']);

/** Şerit bantları: her şeridin kutularını kapsayan, tüm yükseklikte arka plan. */
function laneBands(view, positions) {
  const { lanes, laneOf } = view.layers;
  const box = new Map();
  let y0 = Infinity;
  let y1 = -Infinity;
  view.items.forEach((item) => {
    const p = positions.get(item.id);
    const lane = laneOf.get(item.id);
    if (!p || lane === undefined) return;
    const b = box.get(lane) || { x0: Infinity, x1: -Infinity, count: 0 };
    b.x0 = Math.min(b.x0, p.x);
    b.x1 = Math.max(b.x1, p.x + p.width);
    b.count += 1;
    box.set(lane, b);
    y0 = Math.min(y0, p.y);
    y1 = Math.max(y1, p.y + p.height);
  });
  return Array.from(box, ([lane, b]) => ({
    id: `${LANE_PREFIX}${lane}`,
    type: 'lane',
    position: { x: b.x0 - LANE.pad, y: y0 - LANE.header },
    style: { width: b.x1 - b.x0 + 2 * LANE.pad, height: y1 - y0 + LANE.header + LANE.pad },
    zIndex: -1,
    selectable: false,
    draggable: false,
    focusable: false,
    data: { ...lanes[lane], index: lane, shown: b.count }
  }));
}

const RANK = { high: 3, medium: 2, low: 1 };
// Bundan yakın iki kutu "bitişik" sayılır (arada başka kutu sığmaz)
const NEAR_GAP = 40;

/**
 * Görünüm + yerleşim + etki bilgisini React Flow düğüm/kenarlarına çevirir.
 * Konumlar değişmeden yalnızca vurgu değişebilsin diye ayrı tutulur.
 * Ebeveyn düğüm her zaman çocuklarından önce gelir (React Flow bunu ister).
 */
export function toFlow({ model, view, positions, impact, selectedId, onToggle, onToggleGroup }) {
  const stateOf = (id) => {
    if (!impact) return 'normal';
    if (id === selectedId) return 'selected';
    if (impact.seeds.has(id)) return 'seed';
    if (impact.distance.has(id)) return 'affected';
    return 'dim';
  };
  const riskOf = (id) => (impact ? impact.risk.get(id) || null : null);
  // Kapsayıcı (dosya / grup): içindeki en yüksek risk
  const maxRisk = (ids) => ids.reduce((best, id) => {
    const r = riskOf(id);
    return r && (!best || RANK[r] > RANK[best]) ? r : best;
  }, null);
  // Bir kapsayıcının durumu: kendisi ilgisizse içindekilere bakılır
  const containerState = (id, members) => {
    let state = stateOf(id);
    if (state === 'dim' && members.some((s) => impact.distance.has(s))) state = 'affected';
    if (state === 'dim' && members.some((s) => s === selectedId || impact.seeds.has(s))) state = 'selected';
    return state;
  };

  const nodes = view.layers ? laneBands(view, positions) : [];
  const place = (id, parent) => {
    const pos = positions.get(id);
    if (!pos) return null;
    return {
      id,
      position: { x: pos.x, y: pos.y },
      style: { width: pos.width, height: pos.height },
      ...(parent ? { parentNode: parent, extent: 'parent' } : {})
    };
  };

  const addFile = (item, parent) => {
    const base = place(item.id, parent);
    if (!base) return;
    const info = model.nodes.get(item.id);
    const common = { info, focus: model.focusIds.has(item.id), onToggle };
    const symbols = model.files.get(item.id);

    if (item.type === 'file') {
      const affectedInside = impact ? symbols.filter((s) => impact.distance.has(s)).length : 0;
      let state = stateOf(item.id);
      if (state === 'dim' && affectedInside > 0) state = 'affected';
      if (state === 'dim' && symbols.includes(selectedId)) state = 'selected';
      nodes.push({
        ...base,
        type: 'file',
        data: { ...common, state, symbolCount: item.symbolCount, affectedInside,
          risk: riskOf(item.id) || (impact ? maxRisk(symbols) : null) }
      });
      return;
    }

    nodes.push({
      ...base,
      type: 'fileGroup',
      data: {
        ...common,
        state: stateOf(item.id),
        risk: riskOf(item.id) || (impact ? maxRisk(symbols) : null),
        symbolCount: item.symbolCount,
        visibleCount: item.children.length
      }
    });
    item.children.forEach((childId) => {
      const child = place(childId, item.id);
      if (!child) return;
      nodes.push({
        ...child,
        type: 'symbol',
        data: {
          info: model.nodes.get(childId),
          focus: model.focusIds.has(childId),
          state: stateOf(childId),
          risk: riskOf(childId)
        }
      });
    });
  };

  view.items.forEach((item) => {
    if (item.type !== 'cluster' && item.type !== 'clusterGroup') {
      addFile(item, null);
      return;
    }
    const base = place(item.id, null);
    if (!base) return;
    const members = item.group.files.flatMap((f) => [f, ...model.files.get(f)]);
    const affectedInside = impact ? members.filter((s) => impact.distance.has(s)).length : 0;
    nodes.push({
      ...base,
      type: item.type,
      data: {
        group: item.group,
        open: item.type === 'clusterGroup',
        fileCount: item.fileCount,
        symbolCount: item.symbolCount,
        affectedInside,
        state: impact ? containerState(item.id, members) : 'normal',
        risk: impact ? maxRisk(members) : null,
        onToggleGroup
      }
    });
    (item.children || []).forEach((child) => addFile(child, item.id));
  });

  // Mutlak konum (çocuk konumları ebeveyne göreli)
  const absCache = new Map();
  const absOf = (id) => {
    if (absCache.has(id)) return absCache.get(id);
    const p = positions.get(id);
    if (!p) return null;
    const parent = p.parent ? absOf(p.parent) : null;
    const box = { x: p.x + (parent?.x || 0), y: p.y + (parent?.y || 0), width: p.width, height: p.height };
    absCache.set(id, box);
    return box;
  };
  // Kenarın uçları: hedef sağdaysa sağdan sola, soldaysa soldan sağa (ters yön).
  // Aynı sütunda: hemen altındaki/üstündeki kutuya dik çizgi; arada başka kutu
  // varsa çizgi kutuların üstünden geçmesin diye sütunun sağından dolaşır.
  const handlesOf = (source, target) => {
    const a = absOf(source);
    const b = absOf(target);
    if (!a || !b) return {};
    if (b.x >= a.x + a.width) return { sourceHandle: 's-right', targetHandle: 't-left' };
    if (b.x + b.width <= a.x) return { sourceHandle: 's-left', targetHandle: 't-right' };
    const below = b.y > a.y;
    const gap = below ? b.y - (a.y + a.height) : a.y - (b.y + b.height);
    if (gap > NEAR_GAP) {
      // Uzak olan daha dışarıdan dolaşır: iç içe yaylar üst üste binmez
      const offset = 12 + Math.min(24, Math.round(gap / 25));
      return { sourceHandle: 's-right', targetHandle: 't-right', type: 'smoothstep', pathOptions: { offset, borderRadius: 10 } };
    }
    return below
      ? { sourceHandle: 's-bottom', targetHandle: 't-top' }
      : { sourceHandle: 's-top', targetHandle: 't-bottom' };
  };

  const fileOf = (id) => model.nodes.get(id)?.file;
  // Çok kenarlı haritada çizgiler kutuları örtmesin
  const baseOpacity = view.edges.length > 1500 ? 0.22 : view.edges.length > 500 ? 0.38 : 0.6;
  const edges = view.edges.map((e) => {
    const hot = !!impact && e.members.some((m) => impact.hotEdges.has(m));
    const single = e.relations.size === 1 ? e.relations.values().next().value : null;
    // Ters yön: sağdaki katmandan soldakine (ör. Model -> Servis) ya da kural ihlali
    // Başka bir servisin API'sini HTTP ile çağırmak katman ihlali değildir (mikroservisler böyle konuşur)
    const crossService = Array.from(e.relations).every((r) => NETWORK_RELATIONS.has(r));
    const backward = !!view.layers && !crossService && view.layers.isBackward(fileOf(e.source), fileOf(e.target));
    let color = single ? relationInfo(single).color : '#94A3B8';
    let opacity = baseOpacity;
    if (backward) {
      color = BACKWARD_COLOR;
      opacity = baseOpacity < 0.6 ? 0.6 : 0.9;
    }
    if (impact) {
      color = hot ? IMPACT_COLOR : '#CBD2DC';
      opacity = hot ? 1 : 0.18;
    }
    const width = (hot ? 2 : 1.2) + Math.min(2, Math.log2(e.members.length) * 0.5);
    return {
      id: e.id,
      source: e.source,
      target: e.target,
      ...handlesOf(e.source, e.target),
      zIndex: hot ? 20 : backward ? 10 : 5,
      animated: hot,
      data: { relations: Array.from(e.relations), count: e.members.length, backward },
      style: { stroke: color, strokeWidth: width, opacity, ...(backward ? { strokeDasharray: '6 4' } : {}) },
      markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 }
    };
  });

  return { nodes, edges };
}
