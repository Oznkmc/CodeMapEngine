import { KINDS, RELATIONS, methodColor, relationInfo } from '../theme.js';
import { isTopLevel } from '../graph/model.js';
import { reportUrl } from '../api.js';
import { ChangeImpact, Confidence, Queries } from './AnalysisPanels.jsx';
import { CollapseIcon, DownloadIcon, ExpandIcon, LogoMark } from './icons.jsx';

const RELATION_ORDER = [
  'calls_api', 'handled_by', 'writes_table', 'reads_table', 'maps_to', 'foreign_key', 'calls', 'uses', 'inherits', 'imports_file', 'renders_component', 'contains'];

function Section({ title, children, aside }) {
  return (
    <section className="cm-section">
      <div className="cm-section-head">
        <h2>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

function AnalyzeForm({ repoUrl, setRepoUrl, branch, setBranch, targetNode, setTargetNode, onAnalyze, loading, error }) {
  return (
    <form
      className="cm-form"
      onSubmit={(e) => {
        e.preventDefault();
        onAnalyze();
      }}
    >
      <label className="cm-label" htmlFor="repo-url">GitHub reposu</label>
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
      <label className="cm-label" htmlFor="repo-branch">Dal, etiket ya da commit</label>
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
      <details className="cm-advanced">
        <summary>Gelişmiş</summary>
        <label className="cm-label" htmlFor="target-node">Analizi bir yapıya odakla</label>
        <input
          id="target-node"
          className="cm-input"
          type="text"
          placeholder="örn. Service.run"
          value={targetNode}
          onChange={(e) => setTargetNode(e.target.value)}
          spellCheck={false}
        />
        <p className="cm-hint">
          Doluysa sunucu yalnızca bu yapıyı ve ondan etkilenenleri döndürür. Boş bırakıp haritada seçim
          yapmak da aynı bilgiyi verir.
        </p>
      </details>
      <button className="cm-btn cm-btn-primary" type="submit" disabled={loading}>
        {loading ? 'Analiz ediliyor…' : 'Analiz et'}
      </button>
      {error && <div className="cm-error" role="alert">{error}</div>}
    </form>
  );
}

function Summary({ model, repoLabel }) {
  const { kindCounts, languageCounts, edgeCount } = model.stats;
  const totalFiles = Object.values(languageCounts).reduce((a, b) => a + b, 0) || 1;
  const languages = Object.entries(languageCounts).sort((a, b) => b[1] - a[1]);
  const LANG_COLORS = ['#4F46E5', '#0E7490', '#B45309', '#A21CAF', '#64748B'];
  return (
    <Section title="Özet" aside={<span className="cm-repo-label" title={repoLabel}>{repoLabel}</span>}>
      <div className="cm-stats">
        {[
          ['Dosya', kindCounts.file],
          ['Sınıf', kindCounts.class],
          ['Fonksiyon', kindCounts.function],
          ['Bağlantı', edgeCount],
          ...(kindCounts.endpoint ? [['Uç nokta', kindCounts.endpoint], ['Veri varlığı', model.api?.stats.entities ?? 0]] : []),
          ...(kindCounts.table ? [['Tablo', kindCounts.table], ['Kolon', kindCounts.column]] : [])
        ].map(([label, value]) => (
          <div className="cm-stat" key={label}>
            <div className="cm-stat-value">{value.toLocaleString('tr-TR')}</div>
            <div className="cm-stat-label">{label}</div>
          </div>
        ))}
      </div>
      <div className="cm-langbar" aria-hidden="true">
        {languages.map(([lang, count], i) => (
          <span
            key={lang}
            style={{ width: `${(count / totalFiles) * 100}%`, background: LANG_COLORS[i % LANG_COLORS.length] }}
          />
        ))}
      </div>
      <ul className="cm-langs">
        {languages.map(([lang, count], i) => (
          <li key={lang}>
            <span className="cm-dot" style={{ background: LANG_COLORS[i % LANG_COLORS.length] }} />
            {lang}
            <span className="cm-muted">{Math.round((count / totalFiles) * 100)}%</span>
          </li>
        ))}
      </ul>
    </Section>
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
      title="Görünüm"
      aside={
        <div className="cm-icon-group">
          <button type="button" className="cm-icon-btn" onClick={actions.expandAll} title="Tüm dosyaları aç">
            <ExpandIcon size={15} />
          </button>
          <button type="button" className="cm-icon-btn" onClick={actions.collapseAll} title="Tüm dosyaları kapat">
            <CollapseIcon size={15} />
          </button>
        </div>
      }
    >
      <div className="cm-subhead">Dosyaları grupla</div>
      <div className="cm-segment">
        {GROUPINGS.map(([key, label]) => (
          <button key={key} type="button" className={grouping === key ? 'is-active' : ''}
            disabled={key === 'module' && !hasModules}
            title={key === 'module' ? 'Birbirine yoğun bağlı dosyalar (Louvain topluluk tespiti)' : undefined}
            onClick={() => actions.setGrouping(key)}>
            {label}
          </button>
        ))}
      </div>
      <label className="cm-check" style={{ marginTop: 8 }}>
        <input type="checkbox" checked={impactOnly} disabled={!hasImpact} onChange={actions.toggleImpactOnly} />
        Yalnızca etki yolunu göster
      </label>

      <div className="cm-subhead">Açık dosyalarda göster</div>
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

      <div className="cm-subhead">Bağlantı türleri</div>
      <ul className="cm-toggles">
        {relations.map((r) => {
          const info = relationInfo(r);
          return (
            <li key={r}>
              <label className="cm-check">
                <input type="checkbox" checked={!hiddenRelations.has(r)} onChange={() => actions.toggleRelation(r)} />
                <span className="cm-line" style={{ background: info.color }} />
                {info.label}
                <span className="cm-muted">{model.stats.relationCounts[r].toLocaleString('tr-TR')}</span>
              </label>
            </li>
          );
        })}
      </ul>

      <label className="cm-check cm-isolated">
        <input type="checkbox" checked={showIsolated} onChange={actions.toggleIsolated} />
        Bağlantısız dosyaları göster
        {!showIsolated && hiddenFiles > 0 && <span className="cm-muted">{hiddenFiles} gizli</span>}
      </label>
    </Section>
  );
}

function Hotspots({ model, onSelect, selectedId }) {
  if (!model.hotspots.length) return null;
  const max = model.hotspots[0].dependents;
  return (
    <Section title="En çok bağımlı olunanlar">
      <p className="cm-hint">Değiştirildiğinde en fazla yapıyı doğrudan etkileyenler.</p>
      <ul className="cm-hotspots">
        {model.hotspots.map(({ id, dependents }) => {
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
                <span className="cm-hotspot-count">{dependents}</span>
              </button>
            </li>
          );
        })}
      </ul>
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
    <Section title="API bağları">
      <p className="cm-hint">
        {stats.endpoints} uç nokta, {stats.client_calls} istemci çağrısı. {stats.matched_calls} çağrı projedeki bir
        uç noktaya bağlandı{unmatched ? `; ${unmatched} çağrı dış servise ya da çözülemeyen bir adrese gidiyor` : ''}.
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
    <Section title="Veritabanı">
      <p className="cm-hint">
        {stats.tables} tablo, {stats.columns} kolon{stats.foreign_keys ? `, ${stats.foreign_keys} yabancı anahtar` : ''}.
        {' '}{stats.mapped_entities} varlık sınıfı tablolara eşlendi; kod {stats.writes} yerde yazıyor, {stats.reads} yerde okuyor.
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
                <span className="cm-link-meta">{n.dir || n.framework || 'veritabanı'}</span>
              </span>
              <span className="cm-hotspot-count" title={`${writers} yapı yazıyor, ${readers} yapı okuyor`}>
                {writers}/{readers}
              </span>
            </button>
          </li>
        ))}
      </ul>
      <p className="cm-hint cm-hint-small">Sayılar: yazan / okuyan yapı.</p>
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

function Architecture({ model, onSelect, selectedId }) {
  const metrics = model.metrics;
  const arch = model.architecture;
  if (!metrics) return null;
  const s = metrics.summary;
  const complex = (metrics.hotspots?.complexity || [])
    .filter((h) => h.value > (metrics.thresholds?.complex_function ?? 10)).slice(0, 5);
  const unstable = (metrics.packages || []).filter((p) => p.ca + p.ce > 0).slice(0, 4);
  const risky = (metrics.risky_files || []).slice(0, 6);
  const stat = (label, value, title, warn = false) => (
    <div className={`cm-metric${warn ? ' is-warn' : ''}`} title={title}>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
  return (
    <Section title="Mimari ve metrikler">
      <dl className="cm-arch-stats">
        {stat('Döngü', s.cycles, `${s.files_in_cycles} dosya karşılıklı bağımlılık halkasında`, s.cycles > 0)}
        {stat('God Class', s.god_classes, 'WMC, ATFD ve TCC eşiklerinin üçünü de aşan sınıflar', s.god_classes > 0)}
        {stat('Karmaşık fonksiyon', s.complex_functions, `Döngüsel karmaşıklığı ${metrics.thresholds?.complex_function ?? 10} üstü`)}
        {stat('Ort. karmaşıklık', s.avg_complexity, 'Fonksiyon başına ortalama CC')}
        {stat('Bağımlılık derinliği', s.depth, 'Döngüler tek düğüme indirgendikten sonra en uzun bağımlılık zinciri')}
        {stat('Genişlik', s.width, 'Aynı derinlikteki en fazla dosya')}
        {s.modules !== undefined && stat('Modül kümesi', s.modules,
          `Louvain topluluk tespiti; modülerlik Q = ${s.modularity}`)}
        {arch && stat('Kural ihlali', arch.summary.violations, 'architecture.yml kurallarına aykırı dosya bağımlılıkları',
          arch.summary.violations > 0)}
      </dl>

      {risky.length > 0 && (
        <>
          <div className="cm-arch-sub">Değişmesi en riskli dosyalar</div>
          <ul className="cm-hotspots">
            {risky.map((r) => (
              <li key={r.id}>
                <ItemButton model={model} id={r.id} onSelect={onSelect} selectedId={selectedId}
                  meta={`Ca ${r.ca} · toplam CC ${r.complexity}`} count={r.score}
                  countTitle="Risk = Ca × toplam karmaşıklık" />
              </li>
            ))}
          </ul>
        </>
      )}

      {arch && arch.violations.length > 0 && (
        <>
          <div className="cm-arch-sub">Kural ihlalleri</div>
          <ul className="cm-hotspots">
            {arch.violations.slice(0, 5).map((v) => (
              <li key={`${v.source}|${v.target}`}>
                <ItemButton model={model} id={v.source} onSelect={onSelect} selectedId={selectedId}
                  meta={`${v.from_layer} → ${v.to_layer}: ${fileName(v.target)}`} count={v.links}
                  countTitle={`${v.links} bağlantı · ${v.rule}`} />
              </li>
            ))}
          </ul>
        </>
      )}

      {metrics.cycles.length > 0 && (
        <>
          <div className="cm-arch-sub">Döngüsel bağımlılıklar</div>
          <ul className="cm-hotspots">
            {metrics.cycles.slice(0, 4).map((c) => (
              <li key={c.members[0]}>
                <ItemButton model={model} id={c.members[0]} onSelect={onSelect} selectedId={selectedId}
                  meta={`${c.size} dosya · ${c.packages.slice(0, 2).join(', ')}${c.packages.length > 2 ? '…' : ''}`}
                  count={c.size} countTitle={c.members.join('\n')} />
              </li>
            ))}
          </ul>
        </>
      )}

      {metrics.god_classes.length > 0 && (
        <>
          <div className="cm-arch-sub">God Class</div>
          <ul className="cm-hotspots">
            {metrics.god_classes.slice(0, 4).map((c) => (
              <li key={c.id}>
                <ItemButton model={model} id={c.id} onSelect={onSelect} selectedId={selectedId}
                  meta={`WMC ${c.wmc} · ATFD ${c.atfd} · TCC ${c.tcc}`} count={c.wmc} countTitle="WMC" />
              </li>
            ))}
          </ul>
        </>
      )}

      {complex.length > 0 && (
        <>
          <div className="cm-arch-sub">En karmaşık fonksiyonlar</div>
          <ul className="cm-hotspots">
            {complex.map((h) => (
              <li key={h.id}>
                <ItemButton model={model} id={h.id} onSelect={onSelect} selectedId={selectedId}
                  count={h.value} countTitle="Döngüsel karmaşıklık" />
              </li>
            ))}
          </ul>
        </>
      )}

      {unstable.length > 0 && (
        <>
          <div className="cm-arch-sub">Ana diziden en uzak paketler</div>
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
          <p className="cm-hint cm-hint-small">D: ana diziye uzaklık (|A + I − 1|); 0 ideal.</p>
        </>
      )}
    </Section>
  );
}

function ReportLinks({ jobId }) {
  if (!jobId) return null;
  return (
    <div className="cm-btn-row">
      <a className="cm-btn-ghost" href={reportUrl(jobId, 'html')} target="_blank" rel="noreferrer"
        title="Tek sayfa rapor; tarayıcıdan PDF olarak yazdırılabilir">
        <DownloadIcon size={14} /> Analiz raporu
      </a>
      <a className="cm-btn-ghost" href={reportUrl(jobId, 'json')}>
        <DownloadIcon size={14} /> JSON
      </a>
    </div>
  );
}

export default function Sidebar(props) {
  const { model, repoLabel, filters, actions, hiddenFiles, onSelect, selectedId, impactProps, hasImpact,
    accuracy, setAccuracy } = props;
  return (
    <aside className="cm-sidebar">
      <header className="cm-brand">
        <LogoMark />
        <div>
          <div className="cm-brand-name">CodeMap</div>
          <div className="cm-brand-sub">API ImpactGuard · statik etki analizi</div>
        </div>
      </header>
      <div className="cm-sidebar-scroll">
        <Section title="Analiz">
          <AnalyzeForm {...props} />
        </Section>
        {model && (
          <>
            <Summary model={model} repoLabel={repoLabel} />
            <ReportLinks jobId={model.jobId} />
            <ChangeImpact {...impactProps} />
            <Confidence repoUrl={impactProps.repoUrl} snapshotSha={impactProps.snapshotSha}
              result={accuracy} onResult={setAccuracy} />
            <ApiLinks model={model} onSelect={onSelect} selectedId={selectedId} />
            <DatabaseLinks model={model} onSelect={onSelect} selectedId={selectedId} />
            <Architecture model={model} onSelect={onSelect} selectedId={selectedId} />
            <ViewOptions model={model} filters={filters} actions={actions} hiddenFiles={hiddenFiles}
              hasImpact={hasImpact} />
            <Hotspots model={model} onSelect={onSelect} selectedId={selectedId} />
            <Queries repoUrl={impactProps.repoUrl} model={model} onSelect={onSelect} />
          </>
        )}
      </div>
    </aside>
  );
}
