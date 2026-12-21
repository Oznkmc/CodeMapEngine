import { useState } from 'react';
import { KINDS, RELATIONS, methodColor, relationInfo } from '../theme.js';
import { isTopLevel } from '../graph/model.js';
import { reportUrl } from '../api.js';
import { ChangeImpact, Confidence, Queries } from './AnalysisPanels.jsx';
import { InfoTip, Section } from './Help.jsx';
import { CollapseIcon, DownloadIcon, ExpandIcon, LogoMark } from './icons.jsx';

const RELATION_ORDER = [
  'calls_api', 'handled_by', 'writes_table', 'reads_table', 'maps_to', 'foreign_key', 'calls', 'uses', 'inherits', 'imports_file', 'renders_component', 'contains'];

const fmt = (n) => (n ?? 0).toLocaleString('tr-TR');

function AnalyzeForm({ repoUrl, setRepoUrl, branch, setBranch, targetNode, setTargetNode, onAnalyze, loading, error }) {
  return (
    <form
      className="cm-form"
      onSubmit={(e) => {
        e.preventDefault();
        onAnalyze();
      }}
    >
      <label className="cm-label" htmlFor="repo-url">GitHub reposunun adresi</label>
      <input
        id="repo-url"
        className="cm-input"
        type="url"
        inputMode="url"
        placeholder="https://github.com/kullanici/proje"
        value={repoUrl}
        onChange={(e) => setRepoUrl(e.target.value)}
        autoComplete="off"
        spellCheck={false}
      />
      <details className="cm-advanced">
        <summary>Seçenekler</summary>
        <label className="cm-label" htmlFor="repo-branch">
          Dal, etiket ya da commit
          <InfoTip text="Boş bırakırsanız reponun varsayılan dalı (genellikle main) analiz edilir. Kod başka bir dalda ise adını yazın, ör. develop." />
        </label>
        <input
          id="repo-branch"
          className="cm-input"
          type="text"
          placeholder="boşsa varsayılan dal"
          value={branch}
          onChange={(e) => setBranch(e.target.value)}
          autoComplete="off"
          spellCheck={false}
        />
        <label className="cm-label" htmlFor="target-node">
          Tek bir yapıya odaklan
          <InfoTip text="Doluysa yalnızca bu yapı ve ondan etkilenenler gösterilir (ör. OrderService.create). Boş bırakıp haritada tıklamak da aynı sonucu verir." />
        </label>
        <input
          id="target-node"
          className="cm-input"
          type="text"
          placeholder="ör. OrderService.create"
          value={targetNode}
          onChange={(e) => setTargetNode(e.target.value)}
          spellCheck={false}
        />
      </details>
      <button className="cm-btn cm-btn-primary" type="submit" disabled={loading}>
        {loading ? 'Analiz ediliyor…' : 'Analiz et'}
      </button>
      {error && <div className="cm-error" role="alert">{error}</div>}
    </form>
  );
}

/** Analizden sonra form küçülür: repo adı ve "Başka repo" düğmesi. */
function RepoBar({ repoLabel, open, onToggle }) {
  return (
    <div className="cm-repobar">
      <div className="cm-repobar-text">
        <span className="cm-muted">Analiz edilen repo</span>
        <span className="cm-mono" title={repoLabel}>{repoLabel}</span>
      </div>
      <button type="button" className="cm-link-btn" onClick={onToggle}>{open ? 'Kapat' : 'Başka repo'}</button>
    </div>
  );
}

const LANG_COLORS = ['#4F46E5', '#0E7490', '#B45309', '#A21CAF', '#64748B'];

/** Projeyi tek paragrafta anlatır: sayılar cümle içinde, anlamlarıyla. */
function describe(model, languages, totalFiles) {
  const k = model.stats.kindCounts;
  const parts = [`Bu proje ${fmt(k.file)} dosyada ${fmt(k.class)} sınıf ve ${fmt(k.function)} fonksiyon içeriyor`];
  if (languages.length) {
    parts[0] += ` (${languages.slice(0, 3).map(([l, c]) => `%${Math.round((c / totalFiles) * 100)} ${l}`).join(', ')})`;
  }
  const extra = [];
  if (k.endpoint) extra.push(`dışarıya ${fmt(k.endpoint)} HTTP uç noktası açıyor`);
  if (k.table) extra.push(`${fmt(k.table)} veritabanı tablosu kullanıyor`);
  let text = `${parts[0]}.`;
  if (extra.length) text += ` Kod ${extra.join(' ve ')}.`;
  text += ` Yapılar arasında ${fmt(model.stats.edgeCount)} bağlantı bulundu.`;
  return text;
}

function Overview({ model, onSelect, selectedId }) {
  const { kindCounts, languageCounts } = model.stats;
  const totalFiles = Object.values(languageCounts).reduce((a, b) => a + b, 0) || 1;
  const languages = Object.entries(languageCounts).sort((a, b) => b[1] - a[1]);
  const stats = [
    ['file', 'Dosya', kindCounts.file],
    ['class', 'Sınıf', kindCounts.class],
    ['function', 'Fonksiyon', kindCounts.function],
    ...(kindCounts.endpoint ? [['endpoint', 'Uç nokta', kindCounts.endpoint]] : []),
    ...(kindCounts.table ? [['table', 'Tablo', kindCounts.table]] : [])
  ].slice(0, 4);
  return (
    <>
      <Section title="Proje özeti">
        <p className="cm-summary-text">{describe(model, languages, totalFiles)}</p>
        <div className="cm-stats cm-stats-compact">
          {stats.map(([key, label, value]) => (
            <div className="cm-stat" key={key}>
              <div className="cm-stat-value">{fmt(value)}</div>
              <div className="cm-stat-label">{label}<InfoTip term={key} /></div>
            </div>
          ))}
        </div>
        <div className="cm-langbar" aria-hidden="true">
          {languages.map(([lang, count], i) => (
            <span key={lang} style={{ width: `${(count / totalFiles) * 100}%`, background: LANG_COLORS[i % LANG_COLORS.length] }} />
          ))}
        </div>
        <ul className="cm-langs">
          {languages.map(([lang, count], i) => (
            <li key={lang}>
              <span className="cm-dot" style={{ background: LANG_COLORS[i % LANG_COLORS.length] }} />
              {lang}
              <span className="cm-muted">%{Math.round((count / totalFiles) * 100)}</span>
            </li>
          ))}
        </ul>
      </Section>
      <Hotspots model={model} onSelect={onSelect} selectedId={selectedId} />
      <ReportLinks jobId={model.jobId} />
    </>
  );
}

const GROUPINGS = [['none', 'Yok'], ['folder', 'Klasör'], ['module', 'Modül']];

function ViewOptions({ model, filters, actions, hiddenFiles, hasImpact }) {
  const { hiddenKinds, hiddenRelations, showIsolated, grouping, impactOnly } = filters;
  const hasModules = (model.metrics?.modules || []).length > 0;
  const relations = RELATION_ORDER.filter((r) => model.stats.relationCounts[r])
    .concat(Object.keys(model.stats.relationCounts).filter((r) => !RELATIONS[r]));
  return (
    <Section
      title="Haritada ne görünsün?"
      intro="Kalabalık bir haritayı sadeleştirmek için gruplayın ya da ilgilenmediğiniz türleri kapatın."
      aside={
        <div className="cm-icon-group">
          <button type="button" className="cm-icon-btn" onClick={actions.expandAll} title="Tüm dosyaları aç" aria-label="Tüm dosyaları aç">
            <ExpandIcon size={15} />
          </button>
          <button type="button" className="cm-icon-btn" onClick={actions.collapseAll} title="Tüm dosyaları kapat" aria-label="Tüm dosyaları kapat">
            <CollapseIcon size={15} />
          </button>
        </div>
      }
    >
      <div className="cm-subhead">Dosyaları grupla<InfoTip term="grouping" /></div>
      <div className="cm-segment">
        {GROUPINGS.map(([key, label]) => (
          <button key={key} type="button" className={grouping === key ? 'is-active' : ''}
            disabled={key === 'module' && !hasModules}
            title={key === 'module' ? 'Birbirine yoğun bağlı dosyalar bir arada' : key === 'folder' ? 'Aynı klasördeki dosyalar bir arada' : 'Her dosya ayrı kutu'}
            onClick={() => actions.setGrouping(key)}>
            {label}
          </button>
        ))}
      </div>
      <label className="cm-check" style={{ marginTop: 8 }}>
        <input type="checkbox" checked={impactOnly} disabled={!hasImpact} onChange={actions.toggleImpactOnly} />
        Yalnızca seçilen yapıdan etkilenenleri göster
      </label>

      <div className="cm-subhead">Açılan dosyaların içinde</div>
      <div className="cm-chips">
        {[
          ...(model.stats.kindCounts.endpoint ? ['endpoint'] : []),
          'class', 'function',
          ...(model.stats.kindCounts.column ? ['column'] : [])
        ].map((k) => (
          <button
            key={k}
            type="button"
            className={`cm-chip${hiddenKinds.has(k) ? '' : ' is-on'}`}
            aria-pressed={!hiddenKinds.has(k)}
            onClick={() => actions.toggleKind(k)}
          >
            <span className="cm-dot" style={{ background: KINDS[k].color }} />
            {KINDS[k].label}
          </button>
        ))}
      </div>

      <details className="cm-advanced">
        <summary>Çizgi türleri ({relations.length})</summary>
        <ul className="cm-toggles">
          {relations.map((r) => {
            const info = relationInfo(r);
            return (
              <li key={r}>
                <label className="cm-check">
                  <input type="checkbox" checked={!hiddenRelations.has(r)} onChange={() => actions.toggleRelation(r)} />
                  <span className="cm-line" style={{ background: info.color }} />
                  {info.label}
                  <span className="cm-muted">{fmt(model.stats.relationCounts[r])}</span>
                </label>
              </li>
            );
          })}
        </ul>
      </details>

      <label className="cm-check cm-isolated">
        <input type="checkbox" checked={showIsolated} onChange={actions.toggleIsolated} />
        Hiçbir şeye bağlı olmayan dosyaları da göster
        {!showIsolated && hiddenFiles > 0 && <span className="cm-muted">{hiddenFiles} gizli</span>}
      </label>
    </Section>
  );
}

function Hotspots({ model, onSelect, selectedId }) {
  if (!model.hotspots.length) return null;
  const max = model.hotspots[0].dependents;
  return (
    <Section title="Nereden başlamalı?" help="dependents"
      intro="En çok kullanılan yapılar. Bunları değiştirmek en fazla yeri etkiler; projeyi anlamak için iyi bir başlangıç noktasıdır.">
      <ul className="cm-hotspots">
        {model.hotspots.slice(0, 6).map(({ id, dependents }) => {
          const n = model.nodes.get(id);
          const kind = KINDS[n.kind] || KINDS.unknown;
          return (
            <li key={id}>
              <button
                type="button"
                className={`cm-hotspot${selectedId === id ? ' is-active' : ''}`}
                onClick={() => onSelect(id)}
                title={id}
              >
                <span className="cm-kind-badge" style={{ color: kind.color, background: kind.bg }}>{kind.short}</span>
                <span className="cm-hotspot-text">
                  <span className="cm-mono">{isTopLevel(n) ? n.fileName : n.qualname}</span>
                  <span className="cm-bar"><span style={{ width: `${(dependents / max) * 100}%` }} /></span>
                </span>
                <span className="cm-hotspot-count" title={`${dependents} yapı bunu kullanıyor`}>{dependents}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <p className="cm-hint cm-hint-small">Sağdaki sayı: bu yapıyı kullanan yapı sayısı.</p>
    </Section>
  );
}

function ApiLinks({ model, onSelect, selectedId }) {
  const stats = model.api?.stats;
  if (!stats || (!stats.endpoints && !stats.client_calls)) return null;
  const endpoints = Array.from(model.nodes.values())
    .filter((n) => n.kind === 'endpoint')
    .map((n) => ({
      n,
      callers: new Set(model.incoming.get(n.id).filter((e) => e.relation === 'calls_api').map((e) => e.source)).size
    }))
    .sort((a, b) => b.callers - a.callers || a.n.path.localeCompare(b.n.path))
    .slice(0, 10);
  const unmatched = stats.client_calls - stats.matched_calls;
  return (
    <Section title="API bağları" help="endpoint">
      <p className="cm-intro">
        Kod dışarıya <strong>{stats.endpoints} uç nokta</strong> açıyor ve <strong>{stats.client_calls} yerde</strong>
        <InfoTip term="client_call" /> HTTP isteği gönderiyor. Bu isteklerin {stats.matched_calls} tanesi projedeki bir
        uç noktaya bağlandı{unmatched ? `; ${unmatched} tanesi dış bir servise ya da adresi çözülemeyen bir yere gidiyor` : ''}.
      </p>
      <ul className="cm-hotspots">
        {endpoints.map(({ n, callers }) => (
          <li key={n.id}>
            <button
              type="button"
              className={`cm-hotspot${selectedId === n.id ? ' is-active' : ''}`}
              onClick={() => onSelect(n.id)}
              title={n.id}
            >
              <span className="cm-method" style={{ color: methodColor(n.method), borderColor: methodColor(n.method) }}>
                {n.method}
              </span>
              <span className="cm-hotspot-text">
                <span className="cm-mono">{n.path}</span>
                <span className="cm-link-meta">{n.fileName}</span>
              </span>
              <span className="cm-hotspot-count" title="Bu uç noktayı çağıran yapı sayısı">{callers}</span>
            </button>
          </li>
        ))}
      </ul>
      <p className="cm-hint cm-hint-small">Sağdaki sayı: bu uç noktaya istek gönderen yapı sayısı.</p>
    </Section>
  );
}

function DatabaseLinks({ model, onSelect, selectedId }) {
  const stats = model.database?.stats;
  if (!stats || !stats.tables) return null;
  const tables = Array.from(model.nodes.values())
    .filter((n) => n.kind === 'table')
    .map((n) => {
      const incoming = model.incoming.get(n.id);
      const by = (relation) => new Set(incoming.filter((e) => e.relation === relation).map((e) => e.source)).size;
      return { n, writers: by('writes_table'), readers: by('reads_table') };
    })
    .sort((a, b) => b.writers + b.readers - (a.writers + a.readers) || a.n.name.localeCompare(b.n.name))
    .slice(0, 10);
  return (
    <Section title="Veritabanı" help="table">
      <p className="cm-intro">
        <strong>{stats.tables} tablo</strong> ve {stats.columns} kolon bulundu. {stats.mapped_entities} sınıf bir
        tabloya karşılık geliyor<InfoTip term="entity" />. Kod {stats.writes} yerde tabloya yazıyor, {stats.reads} yerde okuyor.
      </p>
      <ul className="cm-hotspots">
        {tables.map(({ n, writers, readers }) => (
          <li key={n.id}>
            <button
              type="button"
              className={`cm-hotspot${selectedId === n.id ? ' is-active' : ''}`}
              onClick={() => onSelect(n.id)}
              title={n.id}
            >
              <span className="cm-kind-badge" style={{ color: KINDS.table.color, background: KINDS.table.bg }}>
                {KINDS.table.short}
              </span>
              <span className="cm-hotspot-text">
                <span className="cm-mono">{n.name}</span>
                <span className="cm-link-meta">{writers} yazan · {readers} okuyan</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function ItemButton({ model, id, onSelect, selectedId, count, countTitle, meta }) {
  const n = model.nodes.get(id);
  if (!n) return null;
  const kind = KINDS[n.kind] || KINDS.unknown;
  return (
    <button
      type="button"
      className={`cm-hotspot${selectedId === id ? ' is-active' : ''}`}
      onClick={() => onSelect(id)}
      title={id}
    >
      <span className="cm-kind-badge" style={{ color: kind.color, background: kind.bg }}>{kind.short}</span>
      <span className="cm-hotspot-text">
        <span className="cm-mono">{isTopLevel(n) ? n.fileName : n.qualname}</span>
        <span className="cm-link-meta">{meta ?? (isTopLevel(n) ? n.dir || 'kök dizin' : n.fileName)}</span>
      </span>
      {count !== undefined && <span className="cm-hotspot-count" title={countTitle}>{count}</span>}
    </button>
  );
}

const fileName = (id) => id.slice(id.lastIndexOf('/') + 1);

function Group({ title, help, intro, children }) {
  return (
    <>
      <div className="cm-arch-sub">{title}{help && <InfoTip term={help} label={title} />}</div>
      {intro && <p className="cm-hint cm-hint-small">{intro}</p>}
      {children}
    </>
  );
}

function Quality({ model, onSelect, selectedId }) {
  const metrics = model.metrics;
  const arch = model.architecture;
  if (!metrics) return <p className="cm-intro">Bu analizde kalite ölçümleri yok.</p>;
  const s = metrics.summary;
  const limit = metrics.thresholds?.complex_function ?? 10;
  const complex = (metrics.hotspots?.complexity || []).filter((h) => h.value > limit).slice(0, 5);
  const unstable = (metrics.packages || []).filter((p) => p.ca + p.ce > 0).slice(0, 4);
  const risky = (metrics.risky_files || []).slice(0, 6);
  const stat = (label, value, term, warn = false) => (
    <div className={`cm-metric${warn ? ' is-warn' : ''}`}>
      <dt>{label}<InfoTip term={term} label={label} /></dt>
      <dd>{value}</dd>
    </div>
  );
  const problems = s.cycles + s.god_classes + s.complex_functions + (arch?.summary.violations || 0);
  return (
    <Section title="Kod kalitesi"
      intro={problems
        ? 'Bakımı zorlaştırabilecek yerler. Kırmızı kutular dikkat edilmesi gereken bulgulardır.'
        : 'Belirgin bir kalite sorunu bulunmadı. Aşağıdaki sayılar projenin yapısını özetler.'}>
      <dl className="cm-arch-stats">
        {stat('Döngüsel bağımlılık', s.cycles, 'cycle', s.cycles > 0)}
        {stat('Aşırı büyük sınıf', s.god_classes, 'god_class', s.god_classes > 0)}
        {stat(`Karmaşık fonksiyon (>${limit})`, s.complex_functions, 'complexity', s.complex_functions > 0)}
        {stat('Ort. karmaşıklık', s.avg_complexity, 'complexity')}
        {stat('Bağımlılık derinliği', s.depth, 'depth')}
        {s.modules !== undefined && stat('Modül kümesi', s.modules, 'module')}
        {arch && stat('Kural ihlali', arch.summary.violations, 'violation', arch.summary.violations > 0)}
      </dl>

      {risky.length > 0 && (
        <Group title="Değiştirmesi en riskli dosyalar" help="risky_file">
          <ul className="cm-hotspots">
            {risky.map((r) => (
              <li key={r.id}>
                <ItemButton model={model} id={r.id} onSelect={onSelect} selectedId={selectedId}
                  meta={`${r.ca} dosya buna bağlı · karmaşıklık ${r.complexity}`} count={r.score}
                  countTitle="Risk puanı = bağlı dosya × toplam karmaşıklık" />
              </li>
            ))}
          </ul>
        </Group>
      )}

      {arch && arch.violations.length > 0 && (
        <Group title="Kural ihlalleri" help="violation">
          <ul className="cm-hotspots">
            {arch.violations.slice(0, 5).map((v) => (
              <li key={`${v.source}|${v.target}`}>
                <ItemButton model={model} id={v.source} onSelect={onSelect} selectedId={selectedId}
                  meta={`${v.from_layer} → ${v.to_layer}: ${fileName(v.target)}`} count={v.links}
                  countTitle={`${v.links} bağlantı · ${v.rule}`} />
              </li>
            ))}
          </ul>
        </Group>
      )}

      {metrics.cycles.length > 0 && (
        <Group title="Döngüsel bağımlılıklar" help="cycle">
          <ul className="cm-hotspots">
            {metrics.cycles.slice(0, 4).map((c) => (
              <li key={c.members[0]}>
                <ItemButton model={model} id={c.members[0]} onSelect={onSelect} selectedId={selectedId}
                  meta={`${c.size} dosya birbirine bağlı · ${c.members.slice(1, 3).map(fileName).join(', ')}${c.size > 3 ? '…' : ''}`}
                  count={c.size} countTitle={c.members.join('\n')} />
              </li>
            ))}
          </ul>
        </Group>
      )}

      {metrics.god_classes.length > 0 && (
        <Group title="Aşırı büyük sınıflar" help="god_class">
          <ul className="cm-hotspots">
            {metrics.god_classes.slice(0, 4).map((c) => (
              <li key={c.id}>
                <ItemButton model={model} id={c.id} onSelect={onSelect} selectedId={selectedId}
                  meta={`toplam karmaşıklık ${c.wmc} · başka sınıflardan ${c.atfd} veri`} count={c.wmc}
                  countTitle={`WMC ${c.wmc} · ATFD ${c.atfd} · TCC ${c.tcc}`} />
              </li>
            ))}
          </ul>
        </Group>
      )}

      {complex.length > 0 && (
        <Group title="En karmaşık fonksiyonlar" help="complexity">
          <ul className="cm-hotspots">
            {complex.map((h) => (
              <li key={h.id}>
                <ItemButton model={model} id={h.id} onSelect={onSelect} selectedId={selectedId}
                  count={h.value} countTitle="Karar noktası sayısı (döngüsel karmaşıklık)" />
              </li>
            ))}
          </ul>
        </Group>
      )}

      {unstable.length > 0 && (
        <details className="cm-advanced">
          <summary>İleri düzey: paket dengesi</summary>
          <Group title="Ana diziden en uzak paketler" help="distance"
            intro="0 ideal, 1 en kötü. I: kararsızlık, A: soyutluk.">
            <ul className="cm-hotspots">
              {unstable.map((p) => (
                <li key={p.name} className="cm-hotspot" title={`Ca ${p.ca} · Ce ${p.ce} · A ${p.abstractness ?? '-'}`}>
                  <span className="cm-hotspot-text">
                    <span className="cm-mono">{p.name || 'kök dizin'}</span>
                    <span className="cm-link-meta">I {p.instability} · A {p.abstractness ?? '–'} · {p.files} dosya</span>
                  </span>
                  <span className="cm-hotspot-count" title="D = |A + I - 1|">{p.distance ?? '–'}</span>
                </li>
              ))}
            </ul>
          </Group>
        </details>
      )}
    </Section>
  );
}

function ReportLinks({ jobId }) {
  if (!jobId) return null;
  return (
    <div className="cm-btn-row cm-report-links">
      <a className="cm-btn-ghost" href={reportUrl(jobId, 'html')} target="_blank" rel="noreferrer"
        title="Tek sayfa rapor; tarayıcıdan PDF olarak yazdırılabilir">
        <DownloadIcon size={14} /> Raporu indir
      </a>
      <a className="cm-btn-ghost" href={reportUrl(jobId, 'json')} title="Ham veri (JSON)">
        <DownloadIcon size={14} /> JSON
      </a>
    </div>
  );
}

const TABS = [
  ['overview', 'Genel'],
  ['impact', 'Etki'],
  ['links', 'API · Veri'],
  ['quality', 'Kalite'],
  ['view', 'Görünüm']
];

export default function Sidebar(props) {
  const { model, repoLabel, filters, actions, hiddenFiles, onSelect, selectedId, impactProps, hasImpact,
    accuracy, setAccuracy } = props;
  const [tab, setTab] = useState('overview');
  const [formOpen, setFormOpen] = useState(false);
  const hasLinks = !!(model && ((model.api?.stats.endpoints || model.api?.stats.client_calls) || model.database?.stats.tables));
  const tabs = TABS.filter(([key]) => key !== 'links' || hasLinks);

  // Yeni analiz gelince Genel sekmesine dönülür ve form kapanır
  const [seenModel, setSeenModel] = useState(model);
  if (seenModel !== model) {
    setSeenModel(model);
    setTab('overview');
    setFormOpen(false);
  }
  const current = tabs.some(([key]) => key === tab) ? tab : 'overview';

  return (
    <aside className="cm-sidebar">
      <header className="cm-brand">
        <LogoMark />
        <div>
          <div className="cm-brand-name">CodeMap</div>
          <div className="cm-brand-sub">Kod haritası ve değişiklik etkisi</div>
        </div>
      </header>
      {model ? (
        <>
          <div className="cm-sidebar-top">
            <RepoBar repoLabel={repoLabel} open={formOpen} onToggle={() => setFormOpen((v) => !v)} />
            {formOpen && <AnalyzeForm {...props} />}
            {!formOpen && props.error && <div className="cm-error" role="alert">{props.error}</div>}
            <nav className="cm-navtabs" role="tablist" aria-label="Analiz bölümleri">
              {tabs.map(([key, label]) => (
                <button key={key} type="button" role="tab" aria-selected={current === key}
                  className={current === key ? 'is-active' : ''} onClick={() => setTab(key)}>
                  {label}
                </button>
              ))}
            </nav>
          </div>
          <div className="cm-sidebar-scroll" role="tabpanel">
            {current === 'overview' && <Overview model={model} onSelect={onSelect} selectedId={selectedId} />}
            {current === 'impact' && (
              <>
                <ChangeImpact {...impactProps} />
                <Confidence repoUrl={impactProps.repoUrl} snapshotSha={impactProps.snapshotSha}
                  result={accuracy} onResult={setAccuracy} />
              </>
            )}
            {current === 'links' && (
              <>
                <ApiLinks model={model} onSelect={onSelect} selectedId={selectedId} />
                <DatabaseLinks model={model} onSelect={onSelect} selectedId={selectedId} />
              </>
            )}
            {current === 'quality' && (
              <>
                <Quality model={model} onSelect={onSelect} selectedId={selectedId} />
                <details className="cm-advanced cm-section">
                  <summary>İleri düzey: hazır graf sorguları</summary>
                  <Queries repoUrl={impactProps.repoUrl} model={model} onSelect={onSelect} />
                </details>
              </>
            )}
            {current === 'view' && (
              <ViewOptions model={model} filters={filters} actions={actions} hiddenFiles={hiddenFiles}
                hasImpact={hasImpact} />
            )}
          </div>
        </>
      ) : (
        <div className="cm-sidebar-scroll">
          <Section title="Bir repo analiz edin"
            intro="Herkese açık bir GitHub reposunun adresini yapıştırın. Analiz birkaç saniye ile birkaç dakika sürer.">
            <AnalyzeForm {...props} />
          </Section>
        </div>
      )}
    </aside>
  );
}
