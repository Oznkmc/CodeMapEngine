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

// Katman şeritleri: her şerit bir ELK bölümü (partition); bölümler soldan sağa dizilir
const LANE_OPTIONS = {
  'elk.partitioning.activate': 'true',
  'elk.aspectRatio': '1.2',
  'elk.layered.spacing.nodeNodeBetweenLayers': '120'
};
export const LANE = { header: 64, pad: 24 };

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

/** Dönüş: Map(id -> { x, y, width, height, parent }) ; çocuk konumları ebeveyne görelidir. */
export async function layoutView(view) {
  const children = view.items.map(toElk);
  if (view.layers) {
    children.forEach((c) => {
      const lane = view.layers.laneOf.get(c.id);
      if (lane !== undefined) c.layoutOptions = { ...(c.layoutOptions || {}), 'elk.partitioning.partition': String(lane) };
    });
  }

  const edges = view.edges.map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] }));
  const run = (placement) => getElk().layout({
    id: 'root',
    layoutOptions: { ...ROOT_OPTIONS, ...(view.layers ? LANE_OPTIONS : {}), 'elk.layered.nodePlacement.strategy': placement },
    children,
    edges
  });

  const nodeCount = children.reduce((n, c) => n + countNodes(c), 0);
  const large = nodeCount > LARGE_VIEW.nodes || edges.length > LARGE_VIEW.edges;
  let result;
  if (large) {
    result = await run('BRANDES_KOEPF');
  } else {
    try {
      result = await run('NETWORK_SIMPLEX');
    } catch {
      result = await run('BRANDES_KOEPF');
    }
  }

  const positions = new Map();
  const record = (n, parent) => {
    positions.set(n.id, { x: n.x, y: n.y, width: n.width, height: n.height, parent });
    (n.children || []).forEach((c) => record(c, n.id));
  };
  (result.children || []).forEach((n) => record(n, null));
  return positions;
}
