/**
 * API yanıtını arayüzün kullandığı modele çevirir.
 *
 * Düğüm kimlikleri:  "src/App.jsx"  (dosya)  ·  "pkg/mod.py::Service.run"  (sembol)
 *                    "pkg/api.py::GET /users/{id}"  (uç nokta)
 *                    "db:orders" / "db:order-service/orders"  (tablo)  ·  "db:orders::status"  (kolon)
 * Tablolar dosya gibi en üst düzey kaplardır; kolonları da sembolleri gibi içlerindedir.
 * Kenar yönü:        kaynak -> hedef  =  "kaynak, hedefe bağımlıdır"
 */

export const SEP = '::';
const DB = 'db:';
export const DATABASE_LANG = 'Veritabanı';

/** Dosya ya da tablo: başka bir düğümün içinde olmayan en üst düzey düğüm. */
export const isTopLevel = (n) => n.id === n.file;

const LANG_BY_EXT = {
  py: 'Python',
  js: 'JavaScript', jsx: 'JavaScript', mjs: 'JavaScript', cjs: 'JavaScript',
  ts: 'TypeScript', tsx: 'TypeScript', mts: 'TypeScript', cts: 'TypeScript',
  cs: 'C#',
  java: 'Java'
};

export function fileOf(id) {
  const i = id.indexOf(SEP);
  return i >= 0 ? id.slice(0, i) : id;
}

export function languageOf(fileId) {
  if (fileId.startsWith(DB)) return DATABASE_LANG;
  const ext = fileId.split('.').pop().toLowerCase();
  return LANG_BY_EXT[ext] || 'Diğer';
}

/** "pkg/mod.py::Service.run" -> sınıf ise üyesi olduğu sınıfın kimliği. */
export function parentSymbolOf(id) {
  const sep = id.indexOf(SEP);
  if (sep < 0) return null;
  if (id.includes(' ', sep)) return null; // uç nokta: "GET /api/v1.0/x" noktaları ayraç değil
  const dot = id.lastIndexOf('.');
  return dot > sep ? id.slice(0, dot) : null;
}

// Sunucunun düğüm özniteliklerinden detay panelinde gösterilen metrikler
const METRIC_KEYS = [
  'complexity', 'loc', 'line', 'end_line', 'signature', 'fan_in', 'fan_out',
  'ca', 'ce', 'instability', 'betweenness', 'lines',
  'wmc', 'atfd', 'tcc', 'god_class', 'abstract', 'methods', 'fields', 'module', 'complexity_total'
];

function metricsOf(attrs) {
  const result = {};
  METRIC_KEYS.forEach((k) => {
    if (attrs[k] !== undefined && attrs[k] !== null) result[k] = attrs[k];
  });
  return result;
}

function describe(id, attrs = {}) {
  const node = describeNode(id, attrs);
  node.metrics = metricsOf(attrs);
  return node;
}

function describeNode(id, attrs) {
  const type = attrs.node_type;
  const file = fileOf(id);
  const isFile = file === id;
  const isDb = file.startsWith(DB);
  const path = isDb ? file.slice(DB.length) : file;
  const slash = path.lastIndexOf('/');
  const fileName = slash >= 0 ? path.slice(slash + 1) : path;
  const dir = slash >= 0 ? path.slice(0, slash) : '';
  if (isDb && isFile) {
    const name = attrs.name || fileName;
    return {
      id, kind: 'table', file, name, qualname: name, fileName: name, dir, lang: DATABASE_LANG,
      store: attrs.store || 'sql', framework: attrs.framework || '', inferred: Boolean(attrs.inferred)
    };
  }
  if (isDb) {
    const name = attrs.name || id.slice(id.indexOf(SEP) + SEP.length);
    return {
      id, kind: 'column', file, name, qualname: name, fileName, dir, lang: DATABASE_LANG, role: null,
      columnType: attrs.type || '', primaryKey: Boolean(attrs.primary_key)
    };
  }
  if (isFile) {
    return { id, kind: 'file', file, name: fileName, qualname: fileName, fileName, dir, lang: languageOf(file) };
  }
  const qualname = id.slice(id.indexOf(SEP) + SEP.length);
  const base = { id, file, qualname, fileName, dir, lang: languageOf(file), role: attrs.role || null };
  if (type === 'endpoint') {
    return {
      ...base, kind: 'endpoint', name: qualname,
      method: attrs.method || 'ANY', path: attrs.path || qualname, framework: attrs.framework || ''
    };
  }
  const kind = type === 'class' || type === 'function' ? type : 'unknown';
  return { ...base, kind, name: qualname.split('.').pop() };
}

export function buildModel(data) {
  const graph = data.graph_data;
  if (!graph || !Array.isArray(graph.node_list)) {
    throw new Error(data.message || 'Sunucu yanıtında graf verisi yok.');
  }

  const nodes = new Map();
  graph.node_list.forEach(([id, attrs]) => nodes.set(String(id), describe(String(id), attrs || {})));

  const edges = [];
  const seen = new Set();
  (graph.edge_list || []).forEach(([s, t, attrs]) => {
    const source = String(s);
    const target = String(t);
    const relation = attrs?.relation_type ?? 'uses';
    const key = `${source}|${target}|${relation}`;
    if (source === target || seen.has(key)) return;
    seen.add(key);
    [source, target].forEach((id) => {
      if (!nodes.has(id)) nodes.set(id, describe(id));
    });
    edges.push({ source, target, relation });
  });

  // Dosyalar ve içerdikleri semboller (dosya düğümü gelmemiş olsa bile)
  const files = new Map();
  nodes.forEach((n) => {
    if (!files.has(n.file)) files.set(n.file, []);
    if (!isTopLevel(n)) files.get(n.file).push(n.id);
  });
  files.forEach((_, fileId) => {
    if (!nodes.has(fileId)) nodes.set(fileId, describe(fileId));
  });

  const outgoing = new Map();
  const incoming = new Map();
  nodes.forEach((_, id) => {
    outgoing.set(id, []);
    incoming.set(id, []);
  });
  edges.forEach((e) => {
    outgoing.get(e.source).push(e);
    incoming.get(e.target).push(e);
  });

  // Özet
  const kindCounts = { file: 0, class: 0, function: 0, endpoint: 0, table: 0, column: 0, unknown: 0 };
  nodes.forEach((n) => { kindCounts[n.kind] += 1; });
  const relationCounts = {};
  edges.forEach((e) => { relationCounts[e.relation] = (relationCounts[e.relation] || 0) + 1; });
  const languageCounts = {};
  files.forEach((_, fileId) => {
    const lang = languageOf(fileId);
    if (lang === DATABASE_LANG) return; // dil çubuğu yalnızca kaynak dosyaları gösterir
    languageCounts[lang] = (languageCounts[lang] || 0) + 1;
  });

  // En çok bağımlı olunan yapılar ("içerir" hariç)
  const hotspots = Array.from(nodes.values())
    .map((n) => ({
      id: n.id,
      dependents: new Set(incoming.get(n.id).filter((e) => e.relation !== 'contains').map((e) => e.source)).size
    }))
    .filter((h) => h.dependents > 0)
    .sort((a, b) => b.dependents - a.dependents || a.id.localeCompare(b.id))
    .slice(0, 6);

  return {
    nodes,
    edges,
    files,
    outgoing,
    incoming,
    focusIds: new Set((data.focus_nodes || []).map(String)),
    api: data.api || null,
    database: data.database || null,
    metrics: data.metrics || null,
    architecture: data.architecture || null,
    impactModel: data.impact_model || null,
    snapshot: data.snapshot || null,
    notice: data.notice || null, // ör. varsayılan dalda kaynak kod yok; kodu olan dallar
    jobId: data.jobId || null,
    stats: { kindCounts, relationCounts, languageCounts, edgeCount: edges.length },
    hotspots
  };
}

/** Bir düğüm ve onun içindekiler: dosya -> tüm sembolleri, sınıf -> üyeleri. */
export function membersOf(model, id) {
  const node = model.nodes.get(id);
  if (!node) return [id];
  if (isTopLevel(node)) return [id, ...model.files.get(id)];
  const prefix = `${id}.`;
  return [id, ...model.files.get(node.file).filter((s) => s.startsWith(prefix))];
}
