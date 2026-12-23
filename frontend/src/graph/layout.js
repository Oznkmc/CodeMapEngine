/**
 * ELK "layered" algoritmasıyla yerleşim: bağımlı olan solda, bağımlı olunan
 * sağda. Açık dosyalar iç içe grup olarak yerleştirilir (hierarchyHandling).
 *
 * ELK bir Web Worker'da çalışır: büyük graflarda birkaç saniye sürse de
 * arayüz donmaz. Worker dosyası ilk yerleşimde yüklenir.
 */

import ELK from 'elkjs/lib/elk-api.js';
import elkWorkerUrl from 'elkjs/lib/elk-worker.min.js?url';

export const SIZES = {
  file: { width: 248, height: 66 },
  symbol: { width: 224, height: 50 },
  groupHeader: 52,
  groupPad: 14,
  emptyGroup: { width: 248, height: 96 },
  cluster: { width: 268, height: 76 },
  clusterHeader: 58,
  clusterPad: 18
};

let elk = null;
function getElk() {
  if (!elk) elk = new ELK({ workerFactory: () => new Worker(elkWorkerUrl) });
  return elk;
}

// NETWORK_SIMPLEX daha düzenli yerleştirir ama büyük graflarda özyinelemesi
// yığını taşırıyor ("Maximum call stack size exceeded"; Train Ticket: 675
// dosya, 2.800 kenar). Bu sınırın üstünde BRANDES_KOEPF kullanılır.
const LARGE_VIEW = { nodes: 250, edges: 800 };

const ROOT_OPTIONS = {
  'elk.algorithm': 'layered',
  'elk.direction': 'RIGHT',
  'elk.hierarchyHandling': 'INCLUDE_CHILDREN',
  'elk.layered.spacing.nodeNodeBetweenLayers': '80',
  'elk.spacing.nodeNode': '22',
  'elk.spacing.componentComponent': '48',
  'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
  'elk.aspectRatio': '1.8'
};

const GROUP_OPTIONS = {
  'elk.padding': `[top=${SIZES.groupHeader},left=${SIZES.groupPad},bottom=${SIZES.groupPad},right=${SIZES.groupPad}]`,
  'elk.spacing.nodeNode': '14',
  'elk.layered.spacing.nodeNodeBetweenLayers': '56'
};

const CLUSTER_OPTIONS = {
  'elk.padding': `[top=${SIZES.clusterHeader},left=${SIZES.clusterPad},bottom=${SIZES.clusterPad},right=${SIZES.clusterPad}]`,
  'elk.spacing.nodeNode': '18',
  'elk.layered.spacing.nodeNodeBetweenLayers': '64'
};


/*
 * Katman şeritleri: her şerit bir sütun bloğudur; şeritler soldan sağa dizilir.
 * ELK'nin bölümleme (partition) yerleşimi bağımlılık zincirlerini tek uzun
 * sıraya açıyordu (15 dosyalık bir repo bile ekrana sığınca okunmuyordu).
 * Bunun yerine her şeridin kutuları bir ızgaraya dizilir; satır sayısı tüm
 * haritanın en-boy oranı ekrana yakın olacak biçimde seçilir. Şerit içindeki
 * sıra, komşuların konumlarının ortalamasıyla (barycenter) birkaç turda
 * düzeltilir: birbirine bağlı kutular aynı yükseklikte durur, çizgiler az kesişir.
 * Açık dosyaların içi (semboller) yine ELK ile yerleştirilir.
 */
export const LANE = { header: 64, pad: 24 };
const LANE_GAP = 120; // şeritler arası boşluk (bantların dışında); çizgiler buradan geçer
const CELL_GAP = { x: 36, y: 26 };
const TARGET_ASPECT = 1.7; // tipik harita alanının en / boy oranı
const SWEEPS = 6;

function toElk(item) {
  if (item.type === 'file') return { id: item.id, ...SIZES.file };
  if (item.type === 'cluster') return { id: item.id, ...SIZES.cluster };
  if (!item.children.length) return { id: item.id, ...SIZES.emptyGroup };
  if (item.type === 'clusterGroup') {
    return { id: item.id, layoutOptions: CLUSTER_OPTIONS, children: item.children.map(toElk) };
  }
  return {
    id: item.id,
    layoutOptions: GROUP_OPTIONS,
    children: item.children.map((c) => ({ id: c, ...SIZES.symbol }))
  };
}

const countNodes = (n) => 1 + (n.children || []).reduce((s, c) => s + countNodes(c), 0);

/** ELK çalıştırır; büyük graflarda NETWORK_SIMPLEX yerine BRANDES_KOEPF. */
async function runElk(children, edges, extraOptions = {}) {
  const run = (placement) => getElk().layout({
    id: 'root',
    layoutOptions: { ...ROOT_OPTIONS, ...extraOptions, 'elk.layered.nodePlacement.strategy': placement },
    children,
    edges
  });
  const nodeCount = children.reduce((n, c) => n + countNodes(c), 0);
  if (nodeCount > LARGE_VIEW.nodes || edges.length > LARGE_VIEW.edges) return run('BRANDES_KOEPF');
  try {
    return await run('NETWORK_SIMPLEX');
  } catch {
    return run('BRANDES_KOEPF');
  }
}

function record(result) {
  const positions = new Map();
  const visit = (n, parent) => {
    positions.set(n.id, { x: n.x, y: n.y, width: n.width, height: n.height, parent });
    (n.children || []).forEach((c) => visit(c, n.id));
  };
  (result.children || []).forEach((n) => visit(n, null));
  return positions;
}

/** Her öğenin içindeki tüm kimlikler -> üst düzey öğe. */
function topLevelOf(items) {
  const top = new Map();
  const visit = (item, rootId) => {
    top.set(item.id, rootId);
    (item.children || []).forEach((c) => (typeof c === 'string' ? top.set(c, rootId) : visit(c, rootId)));
  };
  items.forEach((item) => visit(item, item.id));
  return top;
}

/** Şerit içi sıra: önce şerit içi bağımlılık derinliği, sonra komşuların ortalama konumu. */
function orderLanes(laneItems, neighbors) {
  const lanes = laneItems.map((ids) => {
    const set = new Set(ids);
    // Şerit içi derinlik: kullanan üstte, kullanılan altta (döngüler sınırlı turla kesilir)
    const depth = new Map(ids.map((id) => [id, 0]));
    for (let round = 0; round < Math.min(ids.length, 12); round += 1) {
      let changed = false;
      ids.forEach((id) => {
        (neighbors.out.get(id) || []).forEach((t) => {
          if (set.has(t) && depth.get(t) < depth.get(id) + 1) {
            depth.set(t, depth.get(id) + 1);
            changed = true;
          }
        });
      });
      if (!changed) break;
    }
    return [...ids].sort((a, b) => depth.get(a) - depth.get(b) || a.localeCompare(b));
  });

  const rank = new Map();
  const updateRank = (list) => list.forEach((id, i) => rank.set(id, list.length > 1 ? i / (list.length - 1) : 0.5));
  lanes.forEach(updateRank);
  for (let sweep = 0; sweep < SWEEPS; sweep += 1) {
    const order = sweep % 2 ? [...lanes.keys()].reverse() : [...lanes.keys()];
    order.forEach((li) => {
      const key = new Map(lanes[li].map((id) => {
        const ns = neighbors.all.get(id) || [];
        const mean = ns.length ? ns.reduce((s, n) => s + rank.get(n), 0) / ns.length : rank.get(id);
        return [id, mean];
      }));
      lanes[li] = [...lanes[li]].sort((a, b) => key.get(a) - key.get(b));
      updateRank(lanes[li]);
    });
  }
  return lanes;
}

/**
 * Bir şeridi `cols` sütuna dizer: her öğe sırayla en kısa sütunun altına
 * eklenir. Kutular aynı boydaysa bu satır satır dizmekle aynıdır; açık dosyalar
 * gibi uzun kutular ise satırın geri kalanında boşluk bırakmaz.
 */
function gridOf(ids, cols, size) {
  const colW = new Array(cols).fill(0);
  const colH = new Array(cols).fill(0);
  const placed = ids.map((id) => {
    const s = size.get(id);
    let c = 0;
    for (let i = 1; i < cols; i += 1) if (colH[i] < colH[c] - 1) c = i;
    const cell = { id, col: c, y: colH[c] };
    colH[c] += s.height + CELL_GAP.y;
    colW[c] = Math.max(colW[c], s.width);
    return cell;
  });
  const colX = [];
  colW.reduce((x, w, c) => { colX[c] = x; return x + w + CELL_GAP.x; }, 0);
  const cells = placed.map(({ id, col, y }) => ({ id, x: colX[col] + (colW[col] - size.get(id).width) / 2, y }));
  const width = colW.reduce((a, b) => a + b, 0) + CELL_GAP.x * (cols - 1);
  const height = Math.max(...colH) - CELL_GAP.y;
  return { cells, width, height };
}

async function layoutLanes(view) {
  const { lanes, laneOf } = view.layers;
  const top = topLevelOf(view.items);

  // Açık dosyaların içi ELK ile (yalnızca kendi içindeki kenarlarla)
  const containers = view.items.filter((item) => item.children?.length);
  const containerIds = new Set(containers.map((c) => c.id));
  const positions = new Map();
  if (containers.length) {
    const inner = view.edges
      .filter((e) => top.get(e.source) === top.get(e.target) && containerIds.has(top.get(e.source)))
      .map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] }));
    record(await runElk(containers.map(toElk), inner)).forEach((p, id) => positions.set(id, p));
  }
  const size = new Map(view.items.map((item) => {
    const p = positions.get(item.id);
    return [item.id, p ? { width: p.width, height: p.height } : toElk(item)];
  }));

  // Üst düzey öğeler arası komşuluk
  const neighbors = { out: new Map(), all: new Map() };
  const push = (map, a, b) => { if (!map.has(a)) map.set(a, []); map.get(a).push(b); };
  view.edges.forEach((e) => {
    const a = top.get(e.source);
    const b = top.get(e.target);
    if (!a || !b || a === b) return;
    push(neighbors.out, a, b);
    push(neighbors.all, a, b);
    push(neighbors.all, b, a);
  });

  const laneItems = lanes.map(() => []);
  view.items.forEach((item) => {
    const lane = laneOf.get(item.id);
    laneItems[lane === undefined ? lanes.length - 1 : lane].push(item.id);
  });
  const ordered = orderLanes(laneItems, neighbors).filter((ids) => ids.length);

  // Satır sayısı: tüm haritanın en-boy oranı hedefe en yakın olan
  const tallest = Math.max(...ordered.map((ids) => ids.length));
  let best = null;
  for (let rows = 1; rows <= tallest; rows += 1) {
    const grids = ordered.map((ids) => gridOf(ids, Math.ceil(ids.length / rows), size));
    const width = grids.reduce((s, g) => s + g.width + 2 * LANE.pad, 0) + LANE_GAP * (grids.length - 1);
    const height = Math.max(...grids.map((g) => g.height)) + LANE.header + LANE.pad;
    const score = Math.abs(Math.log(width / height / TARGET_ASPECT));
    if (!best || score < best.score) best = { score, grids };
  }

  let x = 0;
  best.grids.forEach((g) => {
    g.cells.forEach((c) => {
      positions.set(c.id, { x: x + LANE.pad + c.x, y: c.y, ...size.get(c.id), parent: null });
    });
    x += g.width + 2 * LANE.pad + LANE_GAP;
  });
  return positions;
}

/** Dönüş: Map(id -> { x, y, width, height, parent }) ; çocuk konumları ebeveyne görelidir. */
export async function layoutView(view) {
  if (view.layers && view.items.length) return layoutLanes(view);
  const edges = view.edges.map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] }));
  return record(await runElk(view.items.map(toElk), edges));
}
