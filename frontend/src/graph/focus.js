/**
 * Haritanın sade görünümü: büyük bir repoda tüm dosyalar aynı anda çizilince
 * harita okunmaz hale geliyordu. Varsayılan olarak yalnızca en önemli
 * dosyalar (en çok bağı olanlar) gösterilir; seçilen yapının etki alanı,
 * elle sabitlenen ve açılan dosyalar bunlara eklenir. Test dosyaları ayrıca
 * gizlenebilir: mimariyi anlamak için gürültüdür.
 */

export const KEY_FILE_LIMIT = 40;

const TEST = /(^|\/)(tests?|__tests__|spec|specs)(\/|$)|(^|[._-])(test|spec)s?\.[a-z]+$|Tests?\.[a-z]+$|(^|\/)test_[^/]*$/i;
export const isTestFile = (fileId) => !fileId.startsWith('db:') && TEST.test(fileId);

/**
 * Dosyaların önem sırası: kullanan dosya sayısı (iki kat ağırlıklı) + kullandığı
 * dosya sayısı; HTTP uç noktası olan dosyalar ve tablolar öne alınır.
 */
export function rankFiles(model) {
  const users = new Map();
  const uses = new Map();
  const add = (map, key, value) => {
    if (!map.has(key)) map.set(key, new Set());
    map.get(key).add(value);
  };
  model.edges.forEach((e) => {
    if (e.relation === 'contains') return;
    const a = model.nodes.get(e.source)?.file;
    const b = model.nodes.get(e.target)?.file;
    if (!a || !b || a === b) return;
    add(uses, a, b);
    add(users, b, a);
  });
  const score = (f) => {
    const node = model.nodes.get(f);
    let s = 2 * (users.get(f)?.size || 0) + (uses.get(f)?.size || 0);
    if (s === 0) return 0;
    if (model.files.get(f).some((id) => model.nodes.get(id).kind === 'endpoint')) s += 6;
    if (node.kind === 'table') s += 3;
    return s;
  };
  return Array.from(model.files.keys())
    .map((f) => ({ f, s: score(f) }))
    .sort((a, b) => b.s - a.s || a.f.localeCompare(b.f))
    .map(({ f }) => f);
}

/**
 * Haritada gösterilecek dosyalar ya da null (hepsi).
 * keyOnly: yalnızca en önemli dosyalar; showTests: test dosyaları da.
 * extra: her durumda gösterilecekler (seçim, etki alanı, sabitlenen, açılan).
 */
export function visibleFilesOf(model, ranking, { keyOnly, showTests, extra }) {
  const allowed = (f) => showTests || !isTestFile(f);
  if (!keyOnly) {
    if (showTests) return null;
    return new Set(Array.from(model.files.keys()).filter((f) => allowed(f) || extra.has(f)));
  }
  const result = new Set(ranking.filter(allowed).slice(0, KEY_FILE_LIMIT));
  extra.forEach((f) => result.add(f));
  return result;
}
