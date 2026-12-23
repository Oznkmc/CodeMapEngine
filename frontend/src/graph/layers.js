/**
 * Katman şeritleri: her dosya bir mimari katmana atanır; harita katmanları
 * soldan sağa sütunlar halinde dizer (bağımlı olan solda, bağımlı olunan sağda).
 *
 * Reponun architecture.yml dosyası varsa katmanlar ve sıraları oradan gelir
 * (sunucudaki metrics/architecture.py ile aynı glob kuralı). Yoksa katman
 * otomatik çıkarılır; sırayla:
 *   1. test yolu / adı                         -> Testler
 *   2. veritabanı tablosu                      -> Veritabanı
 *   3. dosyada HTTP uç noktası var             -> Giriş (API)
 *   4. ön yüz uzantısı (.jsx .tsx .vue ...)    -> Arayüz
 *   5. dosya adındaki, sonra klasördeki sözcük -> ilgili katman
 *   6. tabloya yazan/okuyan -> Veri erişimi; tabloya eşlenen -> Model
 *   7. hiçbiri: grafta komşularının katmanından (kullananların bir sağı,
 *      kullandıklarının bir solu)
 *   8. yine hiçbiri: başka dosya kullanıyorsa İş mantığı, yalnızca
 *      kullanılıyorsa Altyapı; hiç bağı yoksa Diğer
 * Sağdan sola giden bağımlılık (ör. Model -> Servis) "ters yönde" sayılır.
 */

export const AUTO_LANES = [
  { key: 'test', label: 'Testler', hint: 'Diğer her şeyi kullanan test kodu' },
  { key: 'ui', label: 'Arayüz', hint: 'Ön yüz bileşenleri ve sayfalar' },
  { key: 'api', label: 'Giriş (API)', hint: 'Controller, router: dışarıdan gelen istekleri karşılar' },
  { key: 'service', label: 'İş mantığı', hint: 'Servisler: uygulamanın kuralları' },
  { key: 'data', label: 'Veri erişimi', hint: 'Repository, DAO: veritabanıyla konuşan kod' },
  { key: 'model', label: 'Model', hint: 'Varlıklar, DTO ve veri tipleri' },
  { key: 'infra', label: 'Altyapı', hint: 'Yapılandırma, yardımcılar, ortak kod' },
  { key: 'db', label: 'Veritabanı', hint: 'Tablolar' }
];
const OTHER = { key: 'other', label: 'Diğer', hint: 'Hiçbir katmana eşleşmeyen dosyalar' };

const TEST = /(^|\/)(tests?|__tests__|spec|specs)(\/|$)|(^|[._-])(test|spec)s?\.[a-z]+$|Tests?\.[a-z]+$|^test_/i;
const UI_EXT = /\.(jsx|tsx|vue|svelte|html|css|scss)$/i;
const UI_DIR = new Set(['components', 'component', 'pages', 'screens', 'ui', 'frontend', 'client', 'web', 'views', 'layouts', 'hooks']);

// Sözcük -> katman (dosya adında da klasörde de aranır)
const WORDS = [
  ['api', ['controller', 'controllers', 'resource', 'resources', 'router', 'routers', 'route', 'routes', 'handler',
    'handlers', 'endpoint', 'endpoints', 'api', 'apis', 'rest', 'views', 'view', 'urls', 'graphql', 'web']],
  ['service', ['service', 'services', 'usecase', 'usecases', 'interactor', 'manager', 'managers', 'logic',
    'application', 'workflow', 'facade', 'validator', 'validators', 'formatter', 'formatters']],
  ['data', ['repository', 'repositories', 'repo', 'repos', 'dao', 'daos', 'mapper', 'mappers', 'store', 'stores',
    'persistence', 'crud', 'database', 'db', 'migration', 'migrations', 'query', 'queries', 'dbcontext', 'context']],
  ['model', ['model', 'models', 'entity', 'entities', 'domain', 'dto', 'dtos', 'schema', 'schemas', 'vo', 'type',
    'types', 'enum', 'enums', 'record', 'records', 'pojo', 'bean', 'beans']],
  ['infra', ['config', 'configuration', 'configs', 'settings', 'setting', 'util', 'utils', 'utility', 'helper',
    'helpers', 'common', 'core', 'shared', 'lib', 'libs', 'middleware', 'middlewares', 'exception', 'exceptions',
    'error', 'errors', 'exc', 'constant', 'constants', 'security', 'auth', 'system', 'support', 'infrastructure', 'infra']]
];
const WORD_LANE = new Map(WORDS.flatMap(([lane, words]) => words.map((w) => [w, lane])));

// "OwnerController" -> ["owner", "controller"]; "user_service" -> ["user", "service"]
const tokens = (name) => name.replace(/\.[^.]+$/, '').replace(/([a-z0-9])([A-Z])/g, '$1 $2')
  .split(/[^A-Za-z0-9]+/).filter(Boolean).map((t) => t.toLowerCase());

function byWords(node) {
  // Dosya adının son sözcüğü en güçlü ipucu: "OwnerController" bir controller'dır
  const nameTokens = tokens(node.fileName);
  for (let i = nameTokens.length - 1; i >= 0; i -= 1) {
    const lane = WORD_LANE.get(nameTokens[i]);
    if (lane) return lane;
  }
  const dirs = (node.dir || '').split('/').filter(Boolean).map((d) => d.toLowerCase());
  for (let i = dirs.length - 1; i >= 0; i -= 1) {
    const lane = WORD_LANE.get(dirs[i]);
    if (lane) return lane;
  }
  return null;
}

/** architecture.yml'deki glob (sunucudaki glob_to_regex ile aynı). */
function globToRegex(pattern) {
  const p = pattern.trim().replace(/^\.\//, '').replace(/\/+$/, '') || '**';
  let out = '';
  for (let i = 0; i < p.length;) {
    if (p.startsWith('**/', i)) { out += '(?:.*/)?'; i += 3; } else if (p.startsWith('**', i)) { out += '.*'; i += 2; } else if (p[i] === '*') { out += '[^/]*'; i += 1; } else if (p[i] === '?') { out += '[^/]'; i += 1; } else { out += p[i].replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); i += 1; }
  }
  return new RegExp(`^${out}(?:/.*)?$`);
}

/** Dosya düzeyinde bağımlılıklar: a -> b (a, b'yi kullanır). */
function fileDeps(model) {
  const out = new Map();
  const inc = new Map();
  model.edges.forEach((e) => {
    if (e.relation === 'contains') return;
    const a = model.nodes.get(e.source)?.file;
    const b = model.nodes.get(e.target)?.file;
    if (!a || !b || a === b) return;
    if (!out.has(a)) out.set(a, new Set());
    if (!inc.has(b)) inc.set(b, new Set());
    out.get(a).add(b);
    inc.get(b).add(a);
  });
  return { out, inc };
}

const median = (xs) => {
  const s = [...xs].sort((a, b) => a - b);
  return s[Math.floor((s.length - 1) / 2)];
};

/**
 * Dönüş: { lanes: [{ key, label, hint, files }], laneOf: Map(dosya -> şerit sırası),
 *          source: 'architecture' | 'auto', isBackward(a, b) }
 * Yalnızca dosyası olan şeritler döner; sıra soldan sağa.
 */
export function assignLayers(model) {
  const fileIds = Array.from(model.files.keys());
  const arch = model.architecture;
  const keyOf = new Map();
  let defs;
  let source;

  if (arch?.layers?.length) {
    source = 'architecture';
    defs = [...arch.layers.map((l) => ({ key: l.name, label: l.name, hint: l.patterns.join(', ') })), OTHER];
    const rules = arch.layers.map((l) => [l.name, l.patterns.map(globToRegex)]);
    fileIds.forEach((f) => {
      const hit = rules.find(([, rs]) => rs.some((r) => r.test(f)));
      keyOf.set(f, hit ? hit[0] : 'other');
    });
  } else {
    source = 'auto';
    defs = [...AUTO_LANES.slice(0, 7), OTHER, AUTO_LANES[7]];
    const index = new Map(AUTO_LANES.map((l, i) => [l.key, i]));
    const { out, inc } = fileDeps(model);
    const touches = (fileId, relations) => model.files.get(fileId).some((id) =>
      model.outgoing.get(id).some((e) => relations.includes(e.relation)));

    fileIds.forEach((f) => {
      const n = model.nodes.get(f);
      let lane;
      if (n.kind === 'table') lane = 'db';
      else if (TEST.test(f)) lane = 'test';
      else if (model.files.get(f).some((id) => model.nodes.get(id).kind === 'endpoint')) lane = 'api';
      else if (UI_EXT.test(f) || (n.dir || '').split('/').some((d) => UI_DIR.has(d.toLowerCase()) && /\.(js|ts)$/.test(f))) lane = 'ui';
      else lane = byWords(n);
      if (!lane && touches(f, ['writes_table', 'reads_table'])) lane = 'data';
      if (!lane && touches(f, ['maps_to'])) lane = 'model';
      if (lane) keyOf.set(f, lane);
    });

    // Bilinmeyenler: komşuların katmanından (iki tur; zincirler de yerleşsin)
    for (let round = 0; round < 2; round += 1) {
      fileIds.forEach((f) => {
        if (keyOf.has(f)) return;
        // Altyapı her katmandan kullanılır: onu kullanmak katman hakkında bir şey söylemez
        const lanesOf = (set, skip) => Array.from(set || []).map((x) => keyOf.get(x))
          .filter((k) => k && !skip.includes(k)).map((k) => index.get(k));
        const users = lanesOf(inc.get(f), ['test', 'db']);
        const uses = lanesOf(out.get(f), ['test', 'db', 'infra']);
        let i = null;
        if (users.length && uses.length) i = Math.round((median(users) + median(uses)) / 2);
        else if (users.length) i = median(users) + 1;
        else if (uses.length) i = median(uses) - 1;
        if (i !== null) keyOf.set(f, AUTO_LANES[Math.max(1, Math.min(6, i))].key);
      });
    }
    // Hâlâ bilinmeyenler (adlandırması ipucu vermeyen kütüphane kodu): başka
    // kaynak dosyalarını kullanıyorsa İş mantığı, yalnızca kullanılıyorsa Altyapı
    const isSource = (x) => keyOf.get(x) !== 'test' && model.nodes.get(x)?.kind !== 'table';
    fileIds.forEach((f) => {
      if (keyOf.has(f) || model.nodes.get(f).kind === 'table') return;
      if (Array.from(out.get(f) || []).some(isSource)) keyOf.set(f, 'service');
      else if (Array.from(inc.get(f) || []).some(isSource)) keyOf.set(f, 'infra');
    });
    fileIds.forEach((f) => { if (!keyOf.has(f)) keyOf.set(f, 'other'); });
  }

  const counts = new Map();
  keyOf.forEach((k) => counts.set(k, (counts.get(k) || 0) + 1));
  const lanes = defs.filter((d) => counts.get(d.key)).map((d) => ({ ...d, files: counts.get(d.key) }));
  const position = new Map(lanes.map((l, i) => [l.key, i]));
  const laneOf = new Map(fileIds.map((f) => [f, position.get(keyOf.get(f))]));

  // Ters yön: otomatik modda sağdaki katmandan soldakine bağımlılık (Testler ve
  // Diğer hariç); architecture.yml varsa sunucunun bulduğu kural ihlalleri
  const violations = new Set((arch?.violations || []).map((v) => `${v.source}|${v.target}`));
  const isBackward = source === 'architecture'
    ? (a, b) => violations.has(`${a}|${b}`)
    : (a, b) => {
      const ka = keyOf.get(a);
      const kb = keyOf.get(b);
      if (!ka || !kb || ['test', 'other'].includes(ka) || ['test', 'other'].includes(kb)) return false;
      return position.get(ka) > position.get(kb);
    };
  return { lanes, laneOf, keyOf, source, isBackward };
}
