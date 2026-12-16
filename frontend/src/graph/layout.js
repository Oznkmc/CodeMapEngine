/**
 * ELK "layered" algoritmasıyla yerleşim: bağımlı olan solda, bağımlı olunan
 * sağda. Açık dosyalar iç içe grup olarak yerleştirilir (hierarchyHandling).
 */

export const SIZES = {
  file: { width: 248, height: 66 },
  symbol: { width: 224, height: 50 },
  groupHeader: 52,
  groupPad: 14,
  emptyGroup: { width: 248, height: 96 }
};

// ELK büyük bir kütüphane: ilk analizde yüklenir, sayfa açılışını yavaşlatmaz
let elkPromise = null;
function getElk() {
  if (!elkPromise) {
    elkPromise = import('elkjs/lib/elk.bundled.js').then(({ default: ELK }) => new ELK());
  }
  return elkPromise;
}

const ROOT_OPTIONS = {
  'elk.algorithm': 'layered',
  'elk.direction': 'RIGHT',
  'elk.hierarchyHandling': 'INCLUDE_CHILDREN',
  'elk.layered.spacing.nodeNodeBetweenLayers': '80',
  'elk.spacing.nodeNode': '22',
  'elk.spacing.componentComponent': '48',
  'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
  'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
  'elk.aspectRatio': '1.8'
};

const GROUP_OPTIONS = {
  'elk.padding': `[top=${SIZES.groupHeader},left=${SIZES.groupPad},bottom=${SIZES.groupPad},right=${SIZES.groupPad}]`,
  'elk.spacing.nodeNode': '14',
  'elk.layered.spacing.nodeNodeBetweenLayers': '56'
};

/** Dönüş: Map(id -> { x, y, width, height, parent }) ; çocuk konumları gruba görelidir. */
export async function layoutView(view) {
  const children = view.items.map((item) => {
    if (item.type === 'file') return { id: item.id, ...SIZES.file };
    if (!item.children.length) return { id: item.id, ...SIZES.emptyGroup };
    return {
      id: item.id,
      layoutOptions: GROUP_OPTIONS,
      children: item.children.map((c) => ({ id: c, ...SIZES.symbol }))
    };
  });

  const elk = await getElk();
  const result = await elk.layout({
    id: 'root',
    layoutOptions: ROOT_OPTIONS,
    children,
    edges: view.edges.map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] }))
  });

  const positions = new Map();
  (result.children || []).forEach((n) => {
    positions.set(n.id, { x: n.x, y: n.y, width: n.width, height: n.height, parent: null });
    (n.children || []).forEach((c) => {
      positions.set(c.id, { x: c.x, y: c.y, width: c.width, height: c.height, parent: n.id });
    });
  });
  return positions;
}
