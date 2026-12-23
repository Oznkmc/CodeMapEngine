/**
 * Rapor verisi: analiz modelinden, yazdırılabilir rapora ve dışa aktarımlara
 * (HTML, PDF, Markdown, CSV, JSON) giden tek, düz veri yapısı. Hesaplar arayüzün
 * kullandıklarıyla aynıdır (health.js, layers.js, impact.js); rapor ekranda
 * görülenden farklı bir şey söylemez.
 */
import { healthRules, overallStatus } from '../graph/health.js';
import { widestImpact } from '../graph/impact.js';
import { DATABASE_LANG, languageOf } from '../graph/model.js';

export const SECTIONS = [
  { key: 'summary', title: 'Yönetici özeti', hint: 'Genel durum, temel sayılar ve öne çıkan bulgular' },
  { key: 'profile', title: 'Proje profili', hint: 'Diller ve yapıların dağılımı' },
  { key: 'health', title: 'Kod sağlığı', hint: 'Sağlık dağılımı ve öncelikli dosyalar' },
  { key: 'risks', title: 'Riskli noktalar', hint: 'Risk haritası, döngüler, büyük sınıflar, karmaşık fonksiyonlar' },
  { key: 'architecture', title: 'Mimari katmanlar', hint: 'Katmanlar ve ters yöndeki bağımlılıklar' },
  { key: 'impact', title: 'Değişiklik etkisi', hint: 'Etki alanı en geniş dosyalar ve son karşılaştırma' },
  { key: 'links', title: 'API ve veri', hint: 'Uç noktalar, servisler arası çağrılar, tablolar' },
  { key: 'files', title: 'Ek: Dosya listesi', hint: 'Tüm dosyalar ve sağlık sınıfları' },
  { key: 'method', title: 'Yöntem ve terimler', hint: 'Ölçütler nasıl hesaplandı' }
];

const nameOf = (model, id) => {
  const n = model.nodes.get(id);
  return n ? (n.qualname || n.name || n.fileName || id) : String(id).split('::').pop();
};
const fileName = (model, id) => model.nodes.get(id)?.fileName || String(id).split('/').pop();

function backwardDeps(model, layers) {
  if (!layers) return [];
  const pairs = new Map();
  model.edges.forEach((e) => {
    // İçerme ve servisler arası HTTP çağrısı katman ihlali sayılmaz (haritayla aynı kural)
    if (e.relation === 'contains' || e.relation === 'calls_api' || e.relation === 'handled_by') return;
    const a = model.nodes.get(e.source)?.file;
    const b = model.nodes.get(e.target)?.file;
    if (!a || !b || a === b || !layers.isBackward(a, b)) return;
    const key = `${a}|${b}`;
    if (!pairs.has(key)) {
      pairs.set(key, { source: a, target: b, links: 0,
        from: layers.lanes[layers.laneOf.get(a)]?.label, to: layers.lanes[layers.laneOf.get(b)]?.label });
    }
    pairs.get(key).links += 1;
  });
  return Array.from(pairs.values()).sort((x, y) => y.links - x.links);
}

/** Yönetici özetindeki cümleler: sayılardan üretilir, yorum katmaz. */
function findings(d) {
  const out = [];
  const { health, metrics } = d;
  const attention = health.totals.bad.files + health.totals.warn.files;
  out.push({
    tone: d.status,
    text: `Kodun ${pctText(health.share.good)}'i sağlıklı. ${attention ? `${attention} dosya ilgi istiyor: ${health.totals.bad.files} sorunlu, ${health.totals.warn.files} dikkat.` : 'İlgi isteyen dosya yok.'}`
  });
  out.push(metrics.cycles
    ? { tone: 'bad', text: `${metrics.cycles} döngüsel bağımlılık var; ${metrics.filesInCycles} dosya birbirine karşılıklı bağlı. Bu dosyalar birlikte değişmek zorunda kalır.` }
    : { tone: 'good', text: 'Döngüsel bağımlılık yok; bağımlılıklar tek yönlü akıyor.' });
  if (d.widest[0]) {
    const w = d.widest[0];
    out.push({ tone: w.files / Math.max(1, d.profile.files) > 0.3 ? 'warn' : 'good',
      text: `Etki alanı en geniş dosya ${w.name}: değişirse ${w.files} dosya (${pctText(w.files / Math.max(1, d.profile.files))}) etkilenir.` });
  }
  if (metrics.godClasses) out.push({ tone: 'warn', text: `${metrics.godClasses} aşırı büyük sınıf var; sorumlulukları bölünebilir.` });
  if (d.architecture) {
    const n = d.architecture.backward.length;
    out.push(n
      ? { tone: 'warn', text: `Mimaride ${n} ters yönlü bağımlılık var (sağdaki katman soldakini kullanıyor).` }
      : { tone: 'good', text: `Kod ${d.architecture.lanes.length} katmana ayrıldı; katmanlar arası bağımlılıklar düzgün akıyor.` });
  }
  if (d.links.endpoints.length) {
    out.push({ tone: 'neutral',
      text: `${d.links.endpoints.length} HTTP uç noktası, ${d.links.tables.length} veritabanı tablosu ve ${d.links.calls} servisler arası çağrı bulundu.` });
  }
  if (d.change) {
    const s = d.change.summary;
    out.push({ tone: s.risk.high ? 'bad' : 'neutral',
      text: `Son karşılaştırmada ${s.changed_symbols} sembol değişti; ${s.affected} yapı etkilendi, ${s.risk.high} tanesi yüksek riskli.` });
  }
  return out;
}

export const pctText = (x) => `%${Math.round((x || 0) * 100)}`;

export function buildReport({ model, health, layers, repoLabel, report, accuracy }) {
  const m = model.metrics || {};
  const s = m.summary || {};
  const { kindCounts, languageCounts, edgeCount } = model.stats;
  const languages = Object.entries(languageCounts).sort((a, b) => b[1] - a[1]);
  const sourceFiles = languages.reduce((t, [, c]) => t + c, 0);

  const files = Array.from(health.files, ([id, h]) => {
    const n = model.nodes.get(id);
    return { id, name: n.fileName, dir: n.dir || '', lang: languageOf(id), ...h,
      layer: layers ? layers.lanes[layers.laneOf.get(id)]?.label || '' : '' };
  }).filter((f) => f.lang !== DATABASE_LANG);
  const order = { bad: 0, warn: 1, good: 2 };
  const priority = files.filter((f) => f.status !== 'good')
    .sort((a, b) => order[a.status] - order[b.status] || b.risk - a.risk || b.maxComplexity - a.maxComplexity);

  const endpoints = [];
  const tables = [];
  model.nodes.forEach((n) => {
    if (n.kind === 'endpoint') {
      const h = model.outgoing.get(n.id).find((e) => e.relation === 'handled_by');
      endpoints.push({ method: n.method, path: n.path, file: n.fileName,
        handler: h ? nameOf(model, h.target) : '',
        callers: new Set(model.incoming.get(n.id).filter((e) => e.relation === 'calls_api').map((e) => e.source)).size });
    } else if (n.kind === 'table') {
      const inc = model.incoming.get(n.id);
      const count = (rel) => inc.filter((e) => e.relation === rel).length;
      tables.push({ name: n.name, store: n.store || 'sql', columns: model.files.get(n.id).length,
        writers: count('writes_table'), readers: count('reads_table'),
        entities: inc.filter((e) => e.relation === 'maps_to').map((e) => nameOf(model, e.source)) });
    }
  });
  endpoints.sort((a, b) => a.path.localeCompare(b.path) || a.method.localeCompare(b.method));
  tables.sort((a, b) => a.name.localeCompare(b.name));

  const widest = widestImpact(model, 8);
  const data = {
    meta: {
      repo: repoLabel,
      sha: model.snapshot?.commit_sha || '',
      ref: model.snapshot?.ref || '',
      generatedAt: new Date().toISOString()
    },
    status: overallStatus(health.share),
    rules: healthRules(health.limit),
    health: { share: health.share, totals: health.totals, lines: health.lines, limit: health.limit },
    profile: {
      files: sourceFiles, lines: health.lines, edges: edgeCount,
      languages: languages.map(([name, count]) => ({ name, count })),
      kinds: { class: kindCounts.class, function: kindCounts.function, endpoint: kindCounts.endpoint, table: kindCounts.table }
    },
    metrics: {
      cycles: s.cycles || 0, filesInCycles: s.files_in_cycles || 0, godClasses: s.god_classes || 0,
      complexFunctions: s.complex_functions || 0
    },
    files,
    priority,
    risky: (m.risky_files || []).slice(0, 10).map((r) => ({ name: fileName(model, r.id), path: r.id, score: r.score, ca: r.ca, complexity: r.complexity })),
    cycles: (m.cycles || []).slice(0, 10).map((c) => ({ size: c.size, members: c.members.map((id) => fileName(model, id)) })),
    godClasses: (m.god_classes || []).slice(0, 10).map((c) => ({ name: nameOf(model, c.id), file: fileName(model, c.id), wmc: c.wmc, atfd: c.atfd, tcc: c.tcc })),
    complexFunctions: (m.hotspots?.complexity || []).filter((h) => h.value > health.limit).slice(0, 12)
      .map((h) => ({ name: nameOf(model, h.id), file: fileName(model, h.id), value: h.value })),
    architecture: layers ? {
      source: layers.source,
      lanes: layers.lanes.map((l) => ({ label: l.label, hint: l.hint, files: l.files })),
      backward: backwardDeps(model, layers).map((b) => ({ ...b, source: fileName(model, b.source), target: fileName(model, b.target) }))
    } : null,
    widest,
    links: { endpoints, tables, calls: model.edges.filter((e) => e.relation === 'calls_api').length },
    change: report ? {
      source: report.pr !== null && report.pr !== undefined ? `PR #${report.pr}` : 'Commit karşılaştırması',
      base: report.base, head: report.head, summary: report.summary,
      affected: report.affected.slice(0, 15).map((a) => ({ name: nameOf(model, a.id), risk: a.risk, score: a.score, distance: a.distance, breaking: !!a.breaking })),
      contracts: report.contracts.map((c) => ({ method: c.method, path: c.path, change: c.change, clients: c.clients.length })),
      tests: report.tests.length,
      precision: accuracy?.calibration?.high?.precision ?? null
    } : null
  };
  data.findings = findings(data);
  return data;
}
