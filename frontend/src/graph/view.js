import { parentSymbolOf } from './model.js';

export const GROUP_PREFIX = 'group:';
export const isGroupId = (id) => typeof id === 'string' && id.startsWith(GROUP_PREFIX);

/**
 * Dosyaların gruplanması (bilişsel yük yönetimi; CodEx'teki hiyerarşik görünüm):
 *   none    gruplama yok
 *   folder  klasör: tüm dosyaların ortak öneki atıldıktan sonraki ilk klasör
 *           (Train Ticket'ta her mikroservis bir grup)
 *   module  Louvain modül kümeleri (sunucudaki metrics.modules); kümeye
 *           girmeyen dosyalar grupsuz kalır
 * Dönüş: Map(grup kimliği -> { id, label, kind, files: [...] }) ve dosya -> grup.
 */
export function buildGroups(model, grouping) {
  const groups = new Map();
  const groupOf = new Map();
  if (!model || grouping === 'none') return { groups, groupOf };

  const add = (fileId, key, label, kind) => {
    const id = `${GROUP_PREFIX}${key}`;
    if (!groups.has(id)) groups.set(id, { id, label, kind, files: [] });
    groups.get(id).files.push(fileId);
    groupOf.set(fileId, id);
  };

  const sourceFiles = Array.from(model.files.keys()).filter((f) => model.nodes.get(f).kind === 'file');
  if (grouping === 'folder') {
    const dirs = sourceFiles.map((f) => model.nodes.get(f).dir.split('/').filter(Boolean));
    let common = 0;
    if (dirs.length) {
      const first = dirs[0];
      while (common < first.length && dirs.every((d) => d.length > common + 1 && d[common] === first[common])) {
        common += 1;
      }
    }
    sourceFiles.forEach((f, i) => {
      const parts = dirs[i];
      if (parts.length <= common) return; // ortak klasörün kendisindeki dosyalar grupsuz
      const key = parts.slice(0, common + 1).join('/');
      add(f, `folder:${key}`, key, 'folder');
    });
  } else if (grouping === 'module') {
    const names = new Map((model.metrics?.modules || []).map((m) => [m.id, m.name]));
    sourceFiles.forEach((f) => {
      const m = model.nodes.get(f).metrics?.module;
      if (m === undefined) return;
      add(f, `module:${m}`, names.get(m) || `Modül ${m + 1}`, 'module');
    });
  }
  // Tek dosyalık grup gereksiz bir katmandır
  groups.forEach((g, id) => {
    if (g.files.length < 2) {
      g.files.forEach((f) => groupOf.delete(f));
      groups.delete(id);
    }
  });
  return { groups, groupOf };
}

/**
 * Modelden ekranda gösterilecek düğüm ve kenarları seçer.
 *
 * - Kapalı grup (klasör / modül) tek bir kutudur; içindeki dosyaların bütün
 *   kenarları o kutuya taşınır. Açık grup dosyalarını içeren bir çerçevedir.
 * - Kapalı dosya tek bir kutudur; içindeki tüm sembollerin kenarları o kutuya taşınır.
 * - Açık dosya bir çerçevedir; sembolleri içinde ayrı kutulardır.
 * - Gizlenen türdeki semboller (ör. fonksiyonlar) en yakın görünür ebeveynine
 *   (sınıfına, yoksa dosyasına) katlanır.
 * - Aynı iki kutu arasındaki kenarlar tek kenarda birleştirilir.
 * - onlyFiles verilirse yalnızca o dosyalar gösterilir ("yalnızca etki yolu").
 *
 * Seçenekler: expanded (açık dosyalar), hiddenKinds, hiddenRelations, showIsolated,
 * keepIds, grouping ({ groups, groupOf }), openGroups, onlyFiles, visibleFiles
 */
export function buildView(model, {
  expanded, hiddenKinds, hiddenRelations, showIsolated, keepIds,
  grouping = null, openGroups = new Set(), onlyFiles = null, visibleFiles = null, layers = null
}) {
  const groups = grouping?.groups ?? new Map();
  const groupOf = grouping?.groupOf ?? new Map();
  const closedGroupOf = (fileId) => {
    if (onlyFiles) return null; // etki yolu modunda gruplar açılır: yol görünsün
    const g = groupOf.get(fileId);
    return g && !openGroups.has(g) ? g : null;
  };
  // onlyFiles: "yalnızca etki yolu"; visibleFiles: sade görünüm (graph/focus.js)
  const shown = onlyFiles ? (fileId) => onlyFiles.has(fileId) : (fileId) => !visibleFiles || visibleFiles.has(fileId);

  const visibleSymbol = (id) => {
    const node = model.nodes.get(id);
    return expanded.has(node.file) && !hiddenKinds.has(node.kind) && !closedGroupOf(node.file);
  };

  const repCache = new Map();
  const rep = (id) => {
    if (repCache.has(id)) return repCache.get(id);
    const node = model.nodes.get(id);
    let result = closedGroupOf(node.file) || node.file;
    if (result === node.file && node.id !== node.file && expanded.has(node.file)) {
      let current = id;
      while (current && !visibleSymbol(current)) current = parentSymbolOf(current);
      if (current && model.nodes.has(current)) result = current;
    }
    if (!shown(node.file)) result = null;
    repCache.set(id, result);
    return result;
  };
  const fileOf = (id) => model.nodes.get(id)?.file;

  // Kenarları görünür kutular arasında birleştir
  const merged = new Map();
  model.edges.forEach((e) => {
    if (hiddenRelations.has(e.relation)) return;
    const source = rep(e.source);
    const target = rep(e.target);
    if (!source || !target || source === target) return;
    // Çerçeve ile kendi içindeki kutu arasında kenar çizilmez
    if (fileOf(source) === target || fileOf(target) === source) return;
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

  let hiddenFiles = 0;
  const fileItem = (fileId) => {
    const symbols = model.files.get(fileId);
    if (expanded.has(fileId)) {
      return { id: fileId, type: 'group', children: symbols.filter(visibleSymbol), symbolCount: symbols.length };
    }
    if (!showIsolated && !connected.has(fileId) && !keepIds.has(fileId) && !onlyFiles) {
      hiddenFiles += 1;
      return null;
    }
    return { id: fileId, type: 'file', symbolCount: symbols.length };
  };

  const items = [];
  const placedGroups = new Set();
  Array.from(model.files.keys())
    .sort((a, b) => a.localeCompare(b))
    .forEach((fileId) => {
      if (!shown(fileId)) return;
      const groupId = onlyFiles ? null : groupOf.get(fileId);
      if (!groupId) {
        const item = fileItem(fileId);
        if (item) items.push(item);
        return;
      }
      if (placedGroups.has(groupId)) return;
      placedGroups.add(groupId);
      const group = groups.get(groupId);
      const members = group.files.filter(shown);
      const symbolCount = members.reduce((n, f) => n + model.files.get(f).length, 0);
      if (!openGroups.has(groupId)) {
        if (!showIsolated && !connected.has(groupId) && !members.some((f) => keepIds.has(f))) {
          hiddenFiles += members.length;
          return;
        }
        items.push({ id: groupId, type: 'cluster', group, fileCount: members.length, symbolCount });
        return;
      }
      const children = members.map(fileItem).filter(Boolean);
      items.push({ id: groupId, type: 'clusterGroup', group, children, fileCount: members.length, symbolCount });
    });

  const visibleIds = new Set();
  const visit = (item) => {
    visibleIds.add(item.id);
    (item.children || []).forEach((c) => (typeof c === 'string' ? visibleIds.add(c) : visit(c)));
  };
  items.forEach(visit);

  return {
    items,
    edges: edges.filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target)),
    rep,
    groups,
    hiddenFiles,
    nodeCount: visibleIds.size,
    layers // katman şeritleri (graph/layers.js) ya da null
  };
}
