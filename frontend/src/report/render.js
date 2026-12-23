/**
 * Rapor belgesi: build.js'in verisinden tek başına açılan bir HTML belgesi.
 * Ekrandaki önizleme, PDF (tarayıcının yazdırma motoru, vektör ve seçilebilir
 * metin) ve indirilen HTML aynı belgedir. Dış kaynak yoktur: yazı tipi sistemden,
 * grafikler satır içi SVG.
 *
 * Ayrıca: Markdown (wiki / README için) ve CSV (dosya tablosu, Excel için).
 */
import { HEALTH } from '../graph/health.js';
import { pctText } from './build.js';

const BRAND = '#4F46E5';
const RISK = { high: ['Yüksek', '#B42318', '#FEE4E2'], medium: ['Orta', '#B54708', '#FEF0C7'], low: ['Düşük', '#475467', '#F2F4F7'] };
const TONE = { good: HEALTH.good.color, warn: HEALTH.warn.color, bad: HEALTH.bad.color, neutral: '#98A2B3' };

const e = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const n = (v) => (v ?? 0).toLocaleString('tr-TR');
const date = (iso, time = true) => {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('tr-TR', time ? { dateStyle: 'long', timeStyle: 'short' } : { dateStyle: 'long' });
};
// Uzun klasör yolları tablolarda son iki klasöre kısalır; tam yol CSV/JSON'da
const dirOf = (dir) => {
  const parts = String(dir || '').split('/').filter(Boolean);
  return parts.length > 2 ? `…/${parts.slice(-2).join('/')}` : parts.join('/');
};
const short = (sha) => (sha ? String(sha).slice(0, 7) : '—');

/* ------------------------------------------------------------------ */
/*  Grafikler (SVG)                                                    */
/* ------------------------------------------------------------------ */

/** Halka: sağlıklı / dikkat / sorunlu satır payı; ortada sağlıklı oranı. */
function donut(share, size = 132) {
  const r = 52;
  const c = 2 * Math.PI * r;
  let offset = 0;
  const arcs = ['good', 'warn', 'bad'].map((k) => {
    const len = (share[k] || 0) * c;
    const arc = len > 0.5 ? `<circle r="${r}" cx="66" cy="66" fill="none" stroke="${HEALTH[k].color}" stroke-width="14"
      stroke-dasharray="${len} ${c - len}" stroke-dashoffset="${-offset}" transform="rotate(-90 66 66)"/>` : '';
    offset += len;
    return arc;
  }).join('');
  return `<svg class="donut" width="${size}" height="${size}" viewBox="0 0 132 132" role="img" aria-label="Sağlıklı kod ${pctText(share.good)}">
    <circle r="${r}" cx="66" cy="66" fill="none" stroke="#F2F4F7" stroke-width="14"/>${arcs}
    <text x="66" y="66" text-anchor="middle" class="donut-num">${pctText(share.good)}</text>
    <text x="66" y="84" text-anchor="middle" class="donut-label">sağlıklı kod</text></svg>`;
}

/** Yığılmış çubuk: satır payları ve dosya sayıları. */
function stackBar(health) {
  const parts = ['good', 'warn', 'bad'].filter((k) => health.share[k] > 0);
  return `<div class="stack">${parts.map((k) => `<span style="width:${health.share[k] * 100}%;background:${HEALTH[k].color}"></span>`).join('')}</div>
  <div class="stack-legend">${['good', 'warn', 'bad'].map((k) => `<span><i style="background:${HEALTH[k].color}"></i>${HEALTH[k].label}
    <b>${pctText(health.share[k])}</b><em>${n(health.totals[k].files)} dosya</em></span>`).join('')}</div>`;
}

/** Yatay çubuklar: [{label, value, sub?}] */
function bars(rows, { color = BRAND, unit = '', max } = {}) {
  const top = max || Math.max(1, ...rows.map((r) => r.value));
  return `<div class="bars">${rows.map((r) => `<div class="bar-row">
    <span class="bar-label" title="${e(r.label)}">${e(r.label)}</span>
    <span class="bar-track"><span style="width:${(r.value / top) * 100}%;background:${r.color || color}"></span></span>
    <span class="bar-value">${n(r.value)}${unit}${r.sub ? `<em>${e(r.sub)}</em>` : ''}</span></div>`).join('')}</div>`;
}

/** Risk haritası: x = bağlı dosya, y = toplam karmaşıklık (karekök ölçek). */
function riskMap(files) {
  const W = 640;
  const H = 260;
  const P = { l: 44, r: 14, t: 12, b: 34 };
  const pts = files.filter((f) => f.dependents || f.complexity);
  const mx = Math.max(1, ...pts.map((f) => f.dependents));
  const my = Math.max(1, ...pts.map((f) => f.complexity));
  const sx = (v) => P.l + (Math.sqrt(v) / Math.sqrt(mx)) * (W - P.l - P.r);
  const sy = (v) => H - P.b - (Math.sqrt(v) / Math.sqrt(my)) * (H - P.t - P.b);
  const zx = sx(mx / 4);
  const zy = sy(my / 4);
  const ord = { good: 0, warn: 1, bad: 2 };
  const label = [...pts].sort((a, b) => b.dependents * b.complexity - a.dependents * a.complexity).slice(0, 5);
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Risk haritası">
    <rect x="${zx}" y="${P.t}" width="${W - P.r - zx}" height="${zy - P.t}" fill="#FEF3F2"/>
    <text x="${W - P.r - 6}" y="${zy - 6}" text-anchor="end" class="zone">Değiştirmesi riskli bölge</text>
    <line x1="${P.l}" y1="${H - P.b}" x2="${W - P.r}" y2="${H - P.b}" class="axis"/>
    <line x1="${P.l}" y1="${P.t}" x2="${P.l}" y2="${H - P.b}" class="axis"/>
    ${[0, mx / 4, mx].map((v) => `<text x="${sx(v)}" y="${H - P.b + 14}" text-anchor="middle" class="tick">${Math.round(v)}</text>`).join('')}
    ${[0, my / 4, my].map((v) => `<text x="${P.l - 6}" y="${sy(v) + 3}" text-anchor="end" class="tick">${Math.round(v)}</text>`).join('')}
    <text x="${(P.l + W) / 2}" y="${H - 4}" text-anchor="middle" class="axis-label">Bu dosyaya bağlı dosya sayısı →</text>
    <text transform="translate(11 ${(P.t + H - P.b) / 2}) rotate(-90)" text-anchor="middle" class="axis-label">Toplam karmaşıklık →</text>
    ${[...pts].sort((a, b) => ord[a.status] - ord[b.status]).map((f) => `<circle cx="${sx(f.dependents)}" cy="${sy(f.complexity)}"
      r="${Math.max(3, Math.min(9, Math.sqrt(f.lines) / 3.4))}" fill="${HEALTH[f.status].color}" fill-opacity="0.78" stroke="#fff" stroke-width="1"/>`).join('')}
    ${label.map((f) => {
    const right = sx(f.dependents) > W * 0.72;
    return `<text x="${sx(f.dependents) + (right ? -8 : 8)}" y="${sy(f.complexity) + 3}" text-anchor="${right ? 'end' : 'start'}" class="pt-label">${e(f.name)}</text>`;
  }).join('')}
  </svg>`;
}

/** Katman akışı: soldan sağa kutular. */
function laneFlow(lanes) {
  return `<div class="lanes">${lanes.map((l, i) => `<div class="lane${i ? '' : ' first'}" title="${e(l.hint)}">
    <span class="lane-i">${i + 1}</span><b>${e(l.label)}</b><em>${n(l.files)} dosya</em></div>`).join('')}</div>
    <div class="lanes-axis"><span>bağımlı olan</span><span>bağımlılıklar bu yönde akar →</span><span>bağımlı olunan</span></div>`;
}

/* ------------------------------------------------------------------ */
/*  Yapı taşları                                                       */
/* ------------------------------------------------------------------ */

const pill = (status) => `<span class="pill" style="color:${HEALTH[status].text};background:${HEALTH[status].soft}"><i style="background:${HEALTH[status].color}"></i>${HEALTH[status].label}</span>`;
const risk = (r) => `<span class="pill" style="color:${RISK[r][1]};background:${RISK[r][2]}">${RISK[r][0]}</span>`;
const kpi = (label, value, sub, tone) => `<div class="kpi${tone ? ` is-${tone}` : ''}"><span>${e(label)}</span><b>${value}</b>${sub ? `<em>${e(sub)}</em>` : ''}</div>`;
const empty = (text) => `<p class="empty">${e(text)}</p>`;

function table(cols, rows, { cls = '' } = {}) {
  if (!rows.length) return '';
  return `<table class="${cls}"><thead><tr>${cols.map((c) => `<th${c.num ? ' class="num"' : ''}${c.w ? ` style="width:${c.w}"` : ''}>${e(c.label)}</th>`).join('')}</tr></thead>
  <tbody>${rows.map((r) => `<tr>${cols.map((c) => `<td${c.num ? ' class="num"' : ''}>${c.html ? c.html(r) : e(c.get(r))}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
}

function section(no, s, intro, body) {
  return `<section class="sec" id="${s.key}">
    <header class="sec-head"><span class="sec-no">${String(no).padStart(2, '0')}</span><div><h2>${e(s.title)}</h2>${intro ? `<p class="lead">${intro}</p>` : ''}</div></header>
    ${body}</section>`;
}

/* ------------------------------------------------------------------ */
/*  Bölümler                                                           */
/* ------------------------------------------------------------------ */

const BODY = {
  summary(d, opt) {
    const p = d.profile;
    return {
      intro: 'Analizin tek sayfalık özeti. Ayrıntılar sonraki bölümlerdedir.',
      html: `<div class="summary">
        <div class="summary-chart">${donut(d.health.share)}<div class="summary-status">Genel durum ${pill(d.status)}</div></div>
        <div class="kpis">
          ${kpi('Kaynak dosya', n(p.files), `${n(p.lines)} satır`)}
          ${kpi('İlgi isteyen dosya', n(d.health.totals.bad.files + d.health.totals.warn.files), `${d.health.totals.bad.files} sorunlu`, d.health.totals.bad.files ? 'bad' : '')}
          ${kpi('Döngüsel bağımlılık', n(d.metrics.cycles), d.metrics.cycles ? `${d.metrics.filesInCycles} dosyada` : 'yok', d.metrics.cycles ? 'bad' : 'good')}
          ${kpi('Karmaşık fonksiyon', n(d.metrics.complexFunctions), `eşik ${d.health.limit}`, d.metrics.complexFunctions ? 'warn' : '')}
          ${kpi('HTTP uç noktası', n(p.kinds.endpoint), `${n(d.links.calls)} çağrı`)}
          ${kpi('Veritabanı tablosu', n(p.kinds.table), `${n(d.links.tables.reduce((t, x) => t + x.writers + x.readers, 0))} erişim`)}
        </div></div>
        <h3>Öne çıkan bulgular</h3>
        <ul class="findings">${d.findings.map((f) => `<li><i style="background:${TONE[f.tone] || TONE.neutral}"></i>${e(f.text)}</li>`).join('')}</ul>
        ${opt.note ? `<h3>Değerlendirme notu</h3><blockquote>${e(opt.note).replace(/\n/g, '<br>')}</blockquote>` : ''}
        ${d.priority.length ? `<h3>Önce bunlara bakın</h3>${table([
          { label: 'Dosya', html: (f) => `<b>${e(f.name)}</b><small title="${e(f.dir)}">${e(dirOf(f.dir))}</small>` },
          { label: 'Durum', w: '84px', html: (f) => pill(f.status) },
          { label: 'Neden', get: (f) => f.reasons.join(', ') }
        ], d.priority.slice(0, 5))}` : ''}`
    };
  },
  profile(d) {
    const p = d.profile;
    return {
      intro: 'Projede hangi dillerin ve hangi yapıların bulunduğu.',
      html: `<div class="grid-2">
        <div><h3>Diller</h3>${bars(p.languages.map((l) => ({ label: l.name, value: l.count, sub: pctText(l.count / Math.max(1, p.files)) })), { unit: ' dosya' })}</div>
        <div><h3>Yapılar</h3><dl class="facts">
          <div><dt>Dosya</dt><dd>${n(p.files)}</dd></div><div><dt>Satır</dt><dd>${n(p.lines)}</dd></div>
          <div><dt>Sınıf</dt><dd>${n(p.kinds.class)}</dd></div><div><dt>Fonksiyon / metot</dt><dd>${n(p.kinds.function)}</dd></div>
          <div><dt>HTTP uç noktası</dt><dd>${n(p.kinds.endpoint)}</dd></div><div><dt>Tablo</dt><dd>${n(p.kinds.table)}</dd></div>
          <div><dt>Bağımlılık (kenar)</dt><dd>${n(p.edges)}</dd></div>
        </dl></div></div>`
    };
  },
  health(d) {
    return {
      intro: `Her dosya sabit ölçütlerle üç sınıftan birine girer. <b>Sorunlu:</b> ${e(d.rules.bad.toLowerCase())}. <b>Dikkat:</b> ${e(d.rules.warn.toLowerCase())}.`,
      html: `<h3>Satırların dağılımı</h3>${stackBar(d.health)}
        <h3>Öncelikli dosyalar <span class="count">${d.priority.length}</span></h3>
        ${d.priority.length ? table([
          { label: 'Dosya', html: (f) => `<b>${e(f.name)}</b><small title="${e(f.dir)}">${e(dirOf(f.dir))}</small>` },
          { label: 'Durum', w: '84px', html: (f) => pill(f.status) },
          { label: 'Neden', get: (f) => f.reasons.join(', ') },
          { label: 'Satır', num: true, get: (f) => n(f.lines) },
          { label: 'En karmaşık', num: true, get: (f) => f.maxComplexity || '—' },
          { label: 'Bağlı dosya', num: true, get: (f) => f.dependents }
        ], d.priority.slice(0, 25)) + (d.priority.length > 25 ? `<p class="more">+${d.priority.length - 25} dosya daha: Ek'teki dosya listesinde.</p>` : '')
          : empty('İlgi isteyen dosya yok.')}`
    };
  },
  risks(d) {
    return {
      intro: 'Hem çok kullanılan hem karmaşık dosyalar değiştirmesi en riskli yerlerdir (sağ üst bölge).',
      html: `<figure>${riskMap(d.files)}<figcaption>Her nokta bir dosya; renk sağlık sınıfı, büyüklük satır sayısıdır.</figcaption></figure>
        <div class="grid-2">
          <div><h3>En riskli dosyalar</h3>${d.risky.length ? table([
            { label: 'Dosya', get: (r) => r.name },
            { label: 'Bağlı', num: true, get: (r) => r.ca },
            { label: 'Karmaşıklık', num: true, get: (r) => r.complexity },
            { label: 'Puan', num: true, get: (r) => n(r.score) }
          ], d.risky.slice(0, 8), { cls: 'compact' }) : empty('Riskli dosya bulunmadı.')}</div>
          <div><h3>Karmaşık fonksiyonlar</h3>${d.complexFunctions.length ? table([
            { label: 'Fonksiyon', html: (f) => `<b>${e(f.name)}</b><small>${e(f.file)}</small>` },
            { label: 'Karmaşıklık', num: true, get: (f) => f.value }
          ], d.complexFunctions.slice(0, 8), { cls: 'compact' }) : empty(`Karmaşıklığı ${d.health.limit}'u aşan fonksiyon yok.`)}</div>
        </div>
        <div class="grid-2">
          <div><h3>Döngüsel bağımlılıklar</h3>${d.cycles.length
            ? `<ul class="plain">${d.cycles.map((c) => `<li><b>${c.size} dosya:</b> ${e(c.members.slice(0, 5).join(' ↔ '))}${c.size > 5 ? ' …' : ''}</li>`).join('')}</ul>`
            : empty('Döngü yok; bağımlılıklar tek yönlü akıyor.')}</div>
          <div><h3>Aşırı büyük sınıflar</h3>${d.godClasses.length ? table([
            { label: 'Sınıf', html: (c) => `<b>${e(c.name)}</b><small>${e(c.file)}</small>` },
            { label: 'WMC', num: true, get: (c) => c.wmc },
            { label: 'ATFD', num: true, get: (c) => c.atfd },
            { label: 'TCC', num: true, get: (c) => c.tcc }
          ], d.godClasses, { cls: 'compact' }) : empty('Aşırı büyük sınıf yok.')}</div>
        </div>`
    };
  },
  architecture(d) {
    const a = d.architecture;
    if (!a) return { intro: '', html: empty('Katman bilgisi yok.') };
    return {
      intro: a.source === 'architecture'
        ? 'Katmanlar reponun architecture.yml dosyasından okundu. Bağımlılıklar soldan sağa akmalıdır.'
        : 'Katmanlar dosya adı, klasör, uç nokta ve tablo erişiminden otomatik çıkarıldı. Sağlıklı bir mimaride bağımlılıklar soldan sağa akar.',
      html: `${laneFlow(a.lanes)}
        <h3>Ters yöndeki bağımlılıklar <span class="count">${a.backward.length}</span></h3>
        ${a.backward.length ? table([
          { label: 'Kullanan', get: (b) => b.source },
          { label: 'Kullanılan', get: (b) => b.target },
          { label: 'Yön', get: (b) => `${b.from} → ${b.to}` },
          { label: 'Bağlantı', num: true, get: (b) => b.links }
        ], a.backward.slice(0, 15)) : empty('Ters yönde bağımlılık yok; katmanlar düzgün akıyor.')}`
    };
  },
  impact(d) {
    const c = d.change;
    return {
      intro: 'Bir dosya değişirse grafta ona bağlı olan her şey etkilenebilir. Etki alanı geniş dosyalar dikkatli değiştirilmelidir.',
      html: `<h3>Etki alanı en geniş dosyalar</h3>
        ${d.widest.length ? bars(d.widest.map((w) => ({ label: w.name, value: w.files, sub: `${w.high} yüksek risk`, color: '#D92D20' })), { unit: ' dosya' }) : empty('Etki hesaplanacak bağımlılık yok.')}
        ${c ? `<h3>Son karşılaştırma: ${e(c.source)} <span class="mono">${short(c.base)} → ${short(c.head)}</span></h3>
          <div class="kpis kpis-4">
            ${kpi('Değişen sembol', n(c.summary.changed_symbols))}
            ${kpi('Etkilenen yapı', n(c.summary.affected))}
            ${kpi('Yüksek risk', n(c.summary.risk.high), '', c.summary.risk.high ? 'bad' : '')}
            ${kpi('Çalıştırılacak test', n(c.tests))}
          </div>
          ${c.precision != null ? `<p class="note">Bu repoda geçmişle ölçüldü: yüksek riskli tahminlerin ${pctText(c.precision)}'i aynı commit'te gerçekten değişti.</p>` : ''}
          ${c.contracts.length ? `<h4>Kırılan API sözleşmeleri</h4>${table([
            { label: 'Uç nokta', html: (x) => `<span class="mono">${e(x.method)} ${e(x.path)}</span>` },
            { label: 'Değişiklik', get: (x) => (x.change === 'removed' ? 'kaldırıldı' : 'imza değişti') },
            { label: 'Etkilenen istemci', num: true, get: (x) => x.clients }
          ], c.contracts)}` : ''}
          ${c.affected.length ? `<h4>En çok etkilenen yapılar</h4>${table([
            { label: 'Yapı', get: (x) => x.name },
            { label: 'Risk', w: '80px', html: (x) => risk(x.risk) },
            { label: 'Uzaklık', num: true, get: (x) => `${x.distance}. derece` },
            { label: 'Skor', num: true, get: (x) => x.score.toFixed(2) }
          ], c.affected)}` : ''}`
          : '<p class="note">Bu raporda bir sürüm karşılaştırması yok. "Değişiklik etkisi" sayfasında iki commit ya da bir PR karşılaştırılırsa sonucu buraya eklenir.</p>'}`
    };
  },
  links(d) {
    const l = d.links;
    if (!l.endpoints.length && !l.tables.length) return { intro: '', html: empty('Bu projede HTTP uç noktası ya da veritabanı tablosu bulunamadı.') };
    return {
      intro: `${n(l.endpoints.length)} uç nokta, ${n(l.tables.length)} tablo ve ${n(l.calls)} servisler arası çağrı.`,
      html: `${l.endpoints.length ? `<h3>HTTP uç noktaları</h3>${table([
          { label: 'Yöntem', w: '70px', html: (x) => `<span class="method">${e(x.method)}</span>` },
          { label: 'Yol', html: (x) => `<span class="mono">${e(x.path)}</span>` },
          { label: 'Karşılayan', html: (x) => `${e(x.handler)}<small>${e(x.file)}</small>` },
          { label: 'Çağıran', num: true, get: (x) => x.callers }
        ], l.endpoints.slice(0, 60))}${l.endpoints.length > 60 ? `<p class="more">+${l.endpoints.length - 60} uç nokta daha (JSON çıktısında tamamı var).</p>` : ''}` : ''}
        ${l.tables.length ? `<h3>Veritabanı tabloları</h3>${table([
          { label: 'Tablo', html: (x) => `<span class="mono">${e(x.name)}</span>` },
          { label: 'Eşlenen varlık', get: (x) => x.entities.join(', ') || '—' },
          { label: 'Kolon', num: true, get: (x) => x.columns },
          { label: 'Yazan', num: true, get: (x) => x.writers },
          { label: 'Okuyan', num: true, get: (x) => x.readers }
        ], l.tables)}` : ''}`
    };
  },
  files(d) {
    const order = { bad: 0, warn: 1, good: 2 };
    const rows = [...d.files].sort((a, b) => order[a.status] - order[b.status] || a.dir.localeCompare(b.dir) || a.name.localeCompare(b.name));
    return {
      intro: `Analiz edilen ${n(rows.length)} kaynak dosyanın tamamı. Tablonun düzenlenebilir hali CSV olarak indirilebilir.`,
      html: table([
        { label: 'Dosya', html: (f) => `<b>${e(f.name)}</b><small title="${e(f.dir)}">${e(dirOf(f.dir))}</small>` },
        { label: 'Katman', get: (f) => f.layer || '—' },
        { label: 'Durum', w: '84px', html: (f) => pill(f.status) },
        { label: 'Satır', num: true, get: (f) => n(f.lines) },
        { label: 'Karm.', num: true, get: (f) => f.maxComplexity || '—' },
        { label: 'Bağlı', num: true, get: (f) => f.dependents }
      ], rows, { cls: 'compact dense' })
    };
  },
  method(d) {
    return {
      intro: 'Rapordaki sayıların nasıl üretildiği.',
      html: `<dl class="terms">
        <div><dt>Statik analiz</dt><dd>Kod çalıştırılmadan ayrıştırılır (Python, JavaScript/TypeScript, Java, C#). Dosyalar, sınıflar, fonksiyonlar, uç noktalar ve tablolar bir bağımlılık grafında birleştirilir.</dd></div>
        <div><dt>Karmaşıklık</dt><dd>Fonksiyonun bağımsız yol sayısı (McCabe). Eşik ${d.health.limit}; bunu aşan fonksiyon dikkat, iki katını aşan sorunlu sayılır.</dd></div>
        <div><dt>Bağlı dosya (Ca)</dt><dd>Bu dosyayı kullanan farklı dosya sayısı. Yüksekse dosyadaki bir değişiklik geniş alana yayılır.</dd></div>
        <div><dt>Risk puanı</dt><dd>Bağlı dosya sayısı × toplam karmaşıklık. Hem çok kullanılan hem karmaşık dosyaları öne çıkarır.</dd></div>
        <div><dt>Döngüsel bağımlılık</dt><dd>Birbirini doğrudan ya da dolaylı kullanan dosyalar; ayrı ayrı değiştirilemez ve test edilemez.</dd></div>
        <div><dt>Aşırı büyük sınıf</dt><dd>Lanza–Marinescu ölçütü: yüksek toplam karmaşıklık (WMC), başka sınıfların verisine çok erişim (ATFD) ve düşük iç uyum (TCC).</dd></div>
        <div><dt>Etki alanı</dt><dd>Değişiklik etki grafında, değişen yapıya bağımlılık zinciriyle ulaşılan her yapı. Risk, uzaklık ve ilişki türüne göre puanlanır.</dd></div>
        <div><dt>Katmanlar</dt><dd>Varsa architecture.yml'den; yoksa dosya adı, klasör, uç nokta ve tablo erişiminden çıkarılır. Sağdaki katmanın soldakini kullanması ters yön sayılır.</dd></div>
        <div><dt>Sağlıklı kod oranı</dt><dd>Sağlıklı sınıftaki dosyaların satır sayısının tüm satırlara oranı.</dd></div>
      </dl>`
    };
  }
};

/* ------------------------------------------------------------------ */
/*  Belge                                                              */
/* ------------------------------------------------------------------ */

const STYLE = `
@page { size: A4; margin: 16mm 15mm 18mm;
  @bottom-left { content: var(--foot); font: 8pt system-ui, sans-serif; color: #98A2B3; }
  @bottom-right { content: "Sayfa " counter(page) " / " counter(pages); font: 8pt system-ui, sans-serif; color: #98A2B3; } }
@page :first { margin: 0; @bottom-left { content: none; } @bottom-right { content: none; } }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; font: 10pt/1.5 "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif; color: #1D2939; background: #E9ECF1; }
.sheet { width: 210mm; margin: 0 auto 10mm; padding: 16mm 15mm 18mm; background: #fff; box-shadow: 0 1px 2px rgba(16,24,40,.06), 0 8px 24px rgba(16,24,40,.08); }
.sheet.doc { padding-top: 12mm; }
b { font-weight: 650; color: #101828; }
small { display: block; color: #667085; font-size: 8pt; }
h3 { margin: 18px 0 8px; font-size: 10.5pt; color: #101828; }
h4 { margin: 14px 0 6px; font-size: 9.5pt; color: #344054; }
.mono, code { font-family: "Cascadia Mono", Consolas, ui-monospace, monospace; font-size: 8.6pt; }

/* Kapak */
.cover { position: relative; height: 297mm; padding: 0; overflow: hidden; display: flex; flex-direction: column; }
.cover-band { padding: 22mm 18mm 16mm; color: #fff; background: #0B1424; position: relative; }
.cover-band::after { content: ""; position: absolute; left: 0; right: 0; bottom: 0; height: 4px; background: linear-gradient(90deg, ${BRAND}, #0E7490 55%, #12B76A); }
.brand { display: flex; align-items: center; gap: 10px; font-size: 11pt; font-weight: 700; letter-spacing: .02em; color: #C7D2FE; }
.brand svg { flex: none; }
.cover-kicker { margin-top: 26mm; font-size: 9pt; font-weight: 600; letter-spacing: .14em; text-transform: uppercase; color: #A5B4FC; }
.cover h1 { margin: 6px 0 0; font-size: 30pt; line-height: 1.12; letter-spacing: -.02em; color: #fff; }
.cover-repo { margin-top: 10px; font-size: 13pt; color: #D0D5DD; word-break: break-all; }
.cover-body { flex: 1; padding: 14mm 18mm 0; display: flex; flex-direction: column; }
.cover-meta { display: grid; grid-template-columns: repeat(3, 1fr); gap: 0; border: 1px solid #EAECF0; border-radius: 10px; }
.cover-meta div { padding: 10px 14px; border-right: 1px solid #EAECF0; }
.cover-meta div:nth-child(3n) { border-right: 0; }
.cover-meta div:nth-child(n+4) { border-top: 1px solid #EAECF0; }
.cover-meta dt { font-size: 7.5pt; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: #667085; }
.cover-meta dd { margin: 3px 0 0; font-size: 10pt; font-weight: 600; color: #101828; }
.cover-status { display: flex; align-items: center; gap: 22px; margin-top: 12mm; }
.cover-status p { margin: 6px 0 0; color: #475467; max-width: 105mm; }
.toc { margin-top: 12mm; }
.toc h3 { margin: 0 0 6px; font-size: 8pt; letter-spacing: .12em; text-transform: uppercase; color: #667085; }
.toc ol { margin: 0; padding: 0; list-style: none; columns: 2; column-gap: 10mm; }
.toc li { display: flex; align-items: baseline; gap: 10px; padding: 6px 0; border-bottom: 1px solid #F2F4F7; break-inside: avoid; white-space: nowrap; }
.toc li span { font-weight: 700; color: ${BRAND}; font-variant-numeric: tabular-nums; }
.toc li em { margin-left: auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; font-style: normal; font-size: 8pt; color: #98A2B3; }
.cover-foot { margin-top: auto; padding: 8mm 18mm; font-size: 8pt; color: #98A2B3; border-top: 1px solid #F2F4F7; display: flex; justify-content: space-between; }

/* Bölüm */
.sec { padding-top: 4mm; }
.sec + .sec { margin-top: 8mm; border-top: 1px solid #EAECF0; padding-top: 7mm; }
.sec.page-break { break-before: page; }
.sec-head { display: flex; gap: 14px; align-items: flex-start; margin-bottom: 6px; break-after: avoid; }
.sec-no { flex: none; font-size: 22pt; font-weight: 750; line-height: 1; color: ${BRAND}; opacity: .9; font-variant-numeric: tabular-nums; }
.sec-head h2 { margin: 1px 0 0; font-size: 16pt; letter-spacing: -.015em; color: #101828; }
.lead { margin: 4px 0 0; color: #475467; }
h3, h4 { break-after: avoid; }
.count { display: inline-block; margin-left: 4px; padding: 0 7px; font-size: 8pt; color: #475467; background: #F2F4F7; border-radius: 99px; vertical-align: 1px; }

/* Özet */
.summary { display: flex; gap: 22px; align-items: center; margin-top: 10px; padding: 14px 16px; border: 1px solid #EAECF0; border-radius: 12px; background: #FCFCFD; break-inside: avoid; }
.summary-chart { flex: none; text-align: center; }
.summary-status { margin-top: 4px; font-size: 8.5pt; color: #475467; }
.donut-num { font-size: 22px; font-weight: 750; fill: #101828; }
.donut-label { font-size: 9.5px; fill: #667085; }
.kpis { flex: 1; display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.kpis-4 { grid-template-columns: repeat(4, 1fr); margin-top: 6px; }
.kpi { padding: 9px 11px; background: #fff; border: 1px solid #EAECF0; border-radius: 9px; break-inside: avoid; }
.kpi span { display: block; font-size: 7.8pt; color: #667085; }
.kpi b { display: block; margin-top: 2px; font-size: 16pt; line-height: 1.15; font-variant-numeric: tabular-nums; }
.kpi em { font-style: normal; font-size: 7.8pt; color: #98A2B3; }
.kpi.is-bad b { color: #D92D20; } .kpi.is-warn b { color: #DC6803; } .kpi.is-good b { color: #079455; }
.findings { margin: 0; padding: 0; list-style: none; }
.findings li { position: relative; padding: 6px 0 6px 18px; border-bottom: 1px solid #F2F4F7; break-inside: avoid; }
.findings li i { position: absolute; left: 2px; top: 12px; width: 8px; height: 8px; border-radius: 50%; }
blockquote { margin: 0; padding: 10px 14px; color: #344054; background: #F5F7FF; border-left: 3px solid ${BRAND}; border-radius: 0 8px 8px 0; }

/* Grafikler */
.stack { display: flex; height: 14px; overflow: hidden; border-radius: 99px; background: #F2F4F7; }
.stack span { display: block; height: 100%; }
.stack-legend { display: flex; gap: 22px; margin-top: 8px; font-size: 9pt; color: #475467; }
.stack-legend i { display: inline-block; width: 9px; height: 9px; margin-right: 6px; border-radius: 3px; }
.stack-legend b { margin-left: 6px; } .stack-legend em { margin-left: 6px; font-style: normal; color: #98A2B3; }
.bars { display: flex; flex-direction: column; gap: 6px; }
.bar-row { display: grid; grid-template-columns: 34% 1fr auto; gap: 10px; align-items: center; font-size: 9pt; break-inside: avoid; }
.bar-label { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; color: #344054; }
.bar-track { height: 9px; background: #F2F4F7; border-radius: 99px; overflow: hidden; }
.bar-track span { display: block; height: 100%; border-radius: 99px; }
.bar-value { min-width: 62px; text-align: right; font-weight: 650; color: #101828; font-variant-numeric: tabular-nums; }
.bar-value em { display: block; font-style: normal; font-weight: 400; font-size: 7.5pt; color: #98A2B3; }
figure { margin: 10px 0 0; break-inside: avoid; }
figcaption { margin-top: 2px; font-size: 8pt; color: #98A2B3; text-align: center; }
.chart { width: 100%; height: auto; }
.chart .axis { stroke: #D0D5DD; } .chart .tick { font-size: 9px; fill: #98A2B3; }
.chart .axis-label { font-size: 9.5px; fill: #667085; } .chart .zone { font-size: 9.5px; font-weight: 600; fill: #D92D20; }
.chart .pt-label { font-size: 9px; fill: #344054; paint-order: stroke; stroke: #fff; stroke-width: 3px; }
.lanes { display: flex; margin-top: 10px; break-inside: avoid; }
.lane { flex: 1 1 0; min-width: 0; position: relative; padding: 8px 6px 8px 16px; margin-left: -6px; background: #EEF2FF;
  clip-path: polygon(0 0, calc(100% - 10px) 0, 100% 50%, calc(100% - 10px) 100%, 0 100%, 10px 50%); }
.lane.first { margin-left: 0; padding-left: 9px; clip-path: polygon(0 0, calc(100% - 10px) 0, 100% 50%, calc(100% - 10px) 100%, 0 100%); }
.lane:nth-child(even) { background: #E0E7FF; }
.lane b { display: block; font-size: 8.4pt; line-height: 1.2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.lane em { display: block; font-style: normal; font-size: 7.5pt; color: #475467; }
.lane-i { display: inline-flex; align-items: center; justify-content: center; width: 15px; height: 15px; margin-bottom: 3px; font-size: 7pt; font-weight: 700; color: #fff; background: #3730A3; border-radius: 4px; }
.lanes-axis { display: flex; justify-content: space-between; margin-top: 4px; font-size: 7.5pt; color: #98A2B3; }

/* Tablolar */
table { width: 100%; border-collapse: collapse; font-size: 8.8pt; }
thead { display: table-header-group; }
th { padding: 6px 8px; text-align: left; font-size: 7.5pt; font-weight: 650; letter-spacing: .04em; text-transform: uppercase; color: #667085; background: #F9FAFB; border-bottom: 1px solid #EAECF0; }
td { padding: 6px 8px; vertical-align: top; border-bottom: 1px solid #F2F4F7; overflow-wrap: anywhere; }
tr { break-inside: avoid; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
table.compact td { padding: 4px 8px; }
table.dense { font-size: 8pt; } table.dense small { display: inline; margin-left: 6px; }
.pill { display: inline-flex; align-items: center; gap: 5px; padding: 1px 8px; font-size: 7.8pt; font-weight: 650; border-radius: 99px; white-space: nowrap; }
.pill i { width: 6px; height: 6px; border-radius: 50%; }
.method { display: inline-block; padding: 0 6px; font: 600 7.5pt "Cascadia Mono", Consolas, monospace; color: #3538CD; background: #EEF4FF; border-radius: 4px; }
.grid-2 { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 0 9mm; }
.facts { display: grid; grid-template-columns: 1fr 1fr; gap: 0 14px; margin: 0; }
.facts div { display: flex; justify-content: space-between; padding: 5px 0; border-bottom: 1px solid #F2F4F7; }
.facts dt { color: #667085; } .facts dd { margin: 0; font-weight: 650; font-variant-numeric: tabular-nums; }
.plain { margin: 0; padding-left: 16px; } .plain li { margin: 3px 0; }
.terms { margin: 6px 0 0; } .terms div { display: grid; grid-template-columns: 38mm 1fr; gap: 12px; padding: 7px 0; border-bottom: 1px solid #F2F4F7; break-inside: avoid; }
.terms dt { font-weight: 650; color: #101828; } .terms dd { margin: 0; color: #475467; }
.empty { margin: 4px 0; color: #667085; font-style: italic; }
.note { margin: 8px 0 0; padding: 8px 12px; font-size: 9pt; color: #475467; background: #F9FAFB; border-radius: 8px; }
.more { margin: 6px 0 0; font-size: 8.5pt; color: #667085; }

@media print {
  body { background: #fff; }
  .sheet { width: auto; margin: 0; padding: 0; box-shadow: none; }
  .cover { height: 297mm; break-after: page; }
  .sheet.doc { padding: 0; }
}
`;

const LOGO = `<svg width="26" height="26" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="${BRAND}"/>
  <circle cx="10" cy="11" r="3" fill="#fff"/><circle cx="22" cy="11" r="3" fill="#C7D2FE"/><circle cx="16" cy="22" r="3" fill="#fff"/>
  <path d="M10 11 L16 22 L22 11" stroke="#fff" stroke-width="1.6" fill="none" opacity=".75"/></svg>`;

/**
 * opt: { title, author, note, sections: Set(anahtar), pageBreaks: bool }
 */
export function renderHtml(d, sections, opt = {}) {
  const chosen = sections.filter((s) => opt.sections.has(s.key));
  const title = opt.title || 'Kod analizi raporu';
  const foot = `"CodeMap · ${d.meta.repo.replace(/"/g, '')} · ${short(d.meta.sha)}"`;
  const status = d.status;
  const body = chosen.map((s, i) => {
    const { intro, html } = BODY[s.key](d, opt);
    const brk = opt.pageBreaks && i > 0 ? s : null;
    return section(i + 1, s, intro, html).replace('<section class="sec"', `<section class="sec${brk ? ' page-break' : ''}"`);
  }).join('');
  return `<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${e(opt.fileTitle || title)}</title>
<style>${STYLE.replace('var(--foot)', foot)}</style></head><body>
<div class="sheet cover">
  <div class="cover-band">
    <div class="brand">${LOGO}CodeMap · API ImpactGuard</div>
    <div class="cover-kicker">Statik analiz raporu</div>
    <h1>${e(title)}</h1>
    <div class="cover-repo">${e(d.meta.repo)}</div>
  </div>
  <div class="cover-body">
    <dl class="cover-meta">
      <div><dt>Commit</dt><dd class="mono">${short(d.meta.sha)}</dd></div>
      <div><dt>Dal</dt><dd>${e(d.meta.ref || 'varsayılan')}</dd></div>
      <div><dt>Hazırlayan</dt><dd>${e(opt.author || '—')}</dd></div>
      <div><dt>Diller</dt><dd>${d.profile.languages.map((l) => e(l.name)).join(', ') || '—'}</dd></div>
      <div><dt>Rapor tarihi</dt><dd>${date(d.meta.generatedAt)}</dd></div>
      <div><dt>Kapsam</dt><dd>${n(d.profile.files)} dosya · ${n(d.profile.lines)} satır</dd></div>
    </dl>
    <div class="cover-status">${donut(d.health.share, 150)}
      <div><div>Genel durum ${pill(status)}</div>
        <p>${e(d.findings[0]?.text || '')} ${e(d.findings[1]?.text || '')}</p></div></div>
    <div class="toc"><h3>İçindekiler</h3><ol>
      ${chosen.map((s, i) => `<li><span>${String(i + 1).padStart(2, '0')}</span>${e(s.title)}<em>${e(s.hint.split(',')[0])}</em></li>`).join('')}
    </ol></div>
  </div>
  <div class="cover-foot"><span>CodeMap Engine · ${d.profile.languages.map((l) => e(l.name)).join(', ')}</span><span>${date(d.meta.generatedAt, false)}</span></div>
</div>
<div class="sheet doc">${body}</div>
</body></html>`;
}

/* ------------------------------------------------------------------ */
/*  Markdown ve CSV                                                    */
/* ------------------------------------------------------------------ */

const mdRow = (cells) => `| ${cells.map((c) => String(c ?? '').replace(/\|/g, '\\|')).join(' | ')} |`;
const mdTable = (head, rows) => (rows.length ? [mdRow(head), mdRow(head.map(() => '---')), ...rows.map(mdRow)].join('\n') : '_Yok._');

export function renderMarkdown(d, sections, opt = {}) {
  const on = (k) => opt.sections.has(k);
  const out = [`# ${opt.title || 'Kod analizi raporu'}`, '',
    `**Repo:** ${d.meta.repo}  `, `**Commit:** \`${short(d.meta.sha)}\` · **Dal:** ${d.meta.ref || 'varsayılan'}  `,
    `**Rapor tarihi:** ${date(d.meta.generatedAt)}${opt.author ? `  \n**Hazırlayan:** ${opt.author}` : ''}`, ''];
  let no = 0;
  const h = (k) => { no += 1; return `## ${no}. ${sections.find((s) => s.key === k).title}`; };
  if (on('summary')) {
    out.push(h('summary'), '', `**Genel durum:** ${HEALTH[d.status].label} · sağlıklı kod ${pctText(d.health.share.good)}`, '',
      ...d.findings.map((f) => `- ${f.text}`), '');
    if (opt.note) out.push('> ' + opt.note.replace(/\n/g, '\n> '), '');
  }
  if (on('profile')) {
    out.push(h('profile'), '', mdTable(['Dil', 'Dosya'], d.profile.languages.map((l) => [l.name, l.count])), '',
      `Sınıf ${d.profile.kinds.class} · fonksiyon ${d.profile.kinds.function} · uç nokta ${d.profile.kinds.endpoint} · tablo ${d.profile.kinds.table} · bağımlılık ${d.profile.edges}`, '');
  }
  if (on('health')) {
    out.push(h('health'), '', ['good', 'warn', 'bad'].map((k) => `${HEALTH[k].label}: ${pctText(d.health.share[k])} (${d.health.totals[k].files} dosya)`).join(' · '), '',
      mdTable(['Dosya', 'Durum', 'Neden', 'Satır', 'En karmaşık', 'Bağlı'],
        d.priority.slice(0, 25).map((f) => [`${f.dir}/${f.name}`, HEALTH[f.status].label, f.reasons.join(', '), f.lines, f.maxComplexity, f.dependents])), '');
  }
  if (on('risks')) {
    out.push(h('risks'), '', '### En riskli dosyalar', '', mdTable(['Dosya', 'Bağlı', 'Karmaşıklık', 'Puan'], d.risky.map((r) => [r.name, r.ca, r.complexity, r.score])), '',
      '### Döngüsel bağımlılıklar', '', d.cycles.length ? d.cycles.map((c) => `- ${c.members.join(' ↔ ')}`).join('\n') : '_Yok._', '',
      '### Aşırı büyük sınıflar', '', mdTable(['Sınıf', 'WMC', 'ATFD', 'TCC'], d.godClasses.map((c) => [c.name, c.wmc, c.atfd, c.tcc])), '',
      '### Karmaşık fonksiyonlar', '', mdTable(['Fonksiyon', 'Dosya', 'Karmaşıklık'], d.complexFunctions.map((f) => [f.name, f.file, f.value])), '');
  }
  if (on('architecture') && d.architecture) {
    out.push(h('architecture'), '', d.architecture.lanes.map((l) => `${l.label} (${l.files})`).join(' → '), '',
      mdTable(['Kullanan', 'Kullanılan', 'Yön', 'Bağlantı'], d.architecture.backward.map((b) => [b.source, b.target, `${b.from} → ${b.to}`, b.links])), '');
  }
  if (on('impact')) {
    out.push(h('impact'), '', mdTable(['Dosya', 'Etkilenen dosya', 'Yüksek risk'], d.widest.map((w) => [w.name, w.files, w.high])), '');
    if (d.change) {
      const s = d.change.summary;
      out.push(`**Son karşılaştırma** (${d.change.source}, \`${short(d.change.base)}\` → \`${short(d.change.head)}\`): ${s.changed_symbols} değişen sembol, ${s.affected} etkilenen, ${s.risk.high} yüksek risk, ${d.change.tests} test.`, '');
    }
  }
  if (on('links')) {
    out.push(h('links'), '', mdTable(['Yöntem', 'Yol', 'Karşılayan', 'Çağıran'], d.links.endpoints.map((x) => [x.method, `\`${x.path}\``, x.handler, x.callers])), '',
      mdTable(['Tablo', 'Varlık', 'Kolon', 'Yazan', 'Okuyan'], d.links.tables.map((t) => [t.name, t.entities.join(', '), t.columns, t.writers, t.readers])), '');
  }
  if (on('files')) {
    out.push(h('files'), '', mdTable(['Dosya', 'Katman', 'Durum', 'Satır', 'Karmaşıklık', 'Bağlı'],
      d.files.map((f) => [`${f.dir ? `${f.dir}/` : ''}${f.name}`, f.layer, HEALTH[f.status].label, f.lines, f.maxComplexity, f.dependents])), '');
  }
  out.push('---', '_CodeMap Engine ile üretildi._', '');
  return out.join('\n');
}

export function renderCsv(d) {
  const q = (v) => {
    const s = String(v ?? '');
    return /[";\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  // Türkçe Excel ondalık ayıracı virgül olduğundan alan ayıracı noktalı virgül
  const head = ['Dosya', 'Klasör', 'Dil', 'Katman', 'Durum', 'Nedenler', 'Satır', 'En yüksek karmaşıklık', 'Toplam karmaşıklık', 'Bağlı dosya', 'Risk puanı'];
  const rows = d.files.map((f) => [f.name, f.dir, f.lang, f.layer, HEALTH[f.status].label, f.reasons.join(', '),
    f.lines, f.maxComplexity, f.complexity, f.dependents, f.risk]);
  return `\uFEFF${[head, ...rows].map((r) => r.map(q).join(';')).join('\r\n')}\r\n`;
}
