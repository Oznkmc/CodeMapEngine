import { KINDS, RELATIONS, relationInfo } from '../theme.js';
import { CollapseIcon, ExpandIcon, LogoMark } from './icons.jsx';

const RELATION_ORDER = ['calls', 'uses', 'inherits', 'imports_file', 'renders_component', 'contains'];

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

function AnalyzeForm({ repoUrl, setRepoUrl, targetNode, setTargetNode, onAnalyze, loading, error }) {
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
          ['Bağlantı', edgeCount]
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

function ViewOptions({ model, filters, actions, hiddenFiles }) {
  const { hiddenKinds, hiddenRelations, showIsolated } = filters;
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
      <div className="cm-subhead">Açık dosyalarda göster</div>
      <div className="cm-chips">
        {['class', 'function'].map((k) => (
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
                  <span className="cm-mono">{n.kind === 'file' ? n.fileName : n.qualname}</span>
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

export default function Sidebar(props) {
  const { model, repoLabel, filters, actions, hiddenFiles, onSelect, selectedId } = props;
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
            <ViewOptions model={model} filters={filters} actions={actions} hiddenFiles={hiddenFiles} />
            <Hotspots model={model} onSelect={onSelect} selectedId={selectedId} />
          </>
        )}
      </div>
    </aside>
  );
}
