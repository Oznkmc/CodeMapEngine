import { parentSymbolOf } from './model.js';

/**
 * Modelden ekranda gösterilecek düğüm ve kenarları seçer.
 *
 * - Kapalı dosya tek bir kutudur; içindeki tüm sembollerin kenarları o kutuya taşınır.
 * - Açık dosya bir gruptur; sembolleri grubun içinde ayrı kutulardır.
 * - Gizlenen türdeki semboller (ör. fonksiyonlar) en yakın görünür ebeveynine
 *   (sınıfına, yoksa dosyasına) katlanır.
 * - Aynı iki kutu arasındaki kenarlar tek kenarda birleştirilir.
 *
 * Seçenekler: expanded (açık dosyalar), hiddenKinds, hiddenRelations, showIsolated, keepIds
 */
export function buildView(model, { expanded, hiddenKinds, hiddenRelations, showIsolated, keepIds }) {
  const visibleSymbol = (id) => {
    const node = model.nodes.get(id);
    return expanded.has(node.file) && !hiddenKinds.has(node.kind);
  };

  const repCache = new Map();
  const rep = (id) => {
    if (repCache.has(id)) return repCache.get(id);
    const node = model.nodes.get(id);
    let result = node.file;
    if (node.id !== node.file && expanded.has(node.file)) {
      let current = id;
      while (current && !visibleSymbol(current)) current = parentSymbolOf(current);
      if (current && model.nodes.has(current)) result = current;
    }
    repCache.set(id, result);
    return result;
  };

  // Kenarları görünür kutular arasında birleştir
  const merged = new Map();
  model.edges.forEach((e) => {
    if (hiddenRelations.has(e.relation)) return;
    const source = rep(e.source);
    const target = rep(e.target);
    if (source === target) return;
    // Grup ile kendi içindeki sembol arasında kenar çizilmez
    if (model.nodes.get(source).file === target || model.nodes.get(target).file === source) return;
    const key = `${source}|${target}`;
    if (!merged.has(key)) merged.set(key, { id: key, source, target, relations: new Set(), members: [] });
    const m = merged.get(key);
    m.relations.add(e.relation);
    m.members.push(`${e.source}|${e.target}|${e.relation}`);
  });
  const edges = Array.from(merged.values());

  const connected = new Set();
  edges.forEach((e) => {
    connected.add(e.source);
    connected.add(e.target);
  });

  const items = [];
  let hiddenFiles = 0;
  Array.from(model.files.keys())
    .sort((a, b) => a.localeCompare(b))
    .forEach((fileId) => {
      const symbols = model.files.get(fileId);
      if (expanded.has(fileId)) {
        const children = symbols.filter(visibleSymbol);
        items.push({ id: fileId, type: 'group', children, symbolCount: symbols.length });
        return;
      }
      if (!showIsolated && !connected.has(fileId) && !keepIds.has(fileId)) {
        hiddenFiles += 1;
        return;
      }
      items.push({ id: fileId, type: 'file', symbolCount: symbols.length });
    });

  const visibleIds = new Set();
  items.forEach((item) => {
    visibleIds.add(item.id);
    (item.children || []).forEach((c) => visibleIds.add(c));
  });

  return {
    items,
    edges: edges.filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target)),
    rep,
    hiddenFiles,
    nodeCount: visibleIds.size
  };
}
