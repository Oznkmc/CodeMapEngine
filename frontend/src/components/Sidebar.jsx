import { KINDS, RELATIONS, relationInfo } from '../theme.js';
import { isTopLevel } from '../graph/model.js';
import { InfoTip, Section } from './Help.jsx';
import { CollapseIcon, ExpandIcon } from './icons.jsx';

const RELATION_ORDER = [
  'calls_api', 'handled_by', 'writes_table', 'reads_table', 'maps_to', 'foreign_key', 'calls', 'uses', 'inherits', 'imports_file', 'renders_component', 'contains'];

const fmt = (n) => (n ?? 0).toLocaleString('tr-TR');

export function AnalyzeForm({ repoUrl, setRepoUrl, branch, setBranch, targetNode, setTargetNode, onAnalyze, loading, error }) {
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

const GROUPINGS = [['none', 'Yok'], ['folder', 'Klasör'], ['module', 'Modül']];

/** Düzen: katman şeritleri ya da serbest akış; şeritlerin listesi ve ters yönlü bağımlılık sayısı. */
export function Arrangement({ layers, arrangement, onChange, backwardCount }) {
  if (!layers) return null;
  const lanes = arrangement === 'lanes';
  return (
    <Section title="Düzen" help="layers"
      intro={lanes
        ? 'Dosyalar mimari katmanlarına göre sütunlara dizildi; bağımlılıklar soldan sağa akar.'
        : 'Dosyalar bağımlılıklarına göre serbestçe yerleşir.'}>
      <div className="cm-segment">
        <button type="button" className={lanes ? 'is-active' : ''} onClick={() => onChange('lanes')}
          title="Katmanlar soldan sağa: Testler, Arayüz, API, İş mantığı, Veri erişimi, Model, Altyapı, Veritabanı">
          Katman şeritleri
        </button>
        <button type="button" className={!lanes ? 'is-active' : ''} onClick={() => onChange('free')}
          title="Katman gözetmeden, bağımlılıklara göre otomatik yerleşim">
          Serbest akış
        </button>
      </div>
      {lanes && (
        <>
          <ol className="cm-lane-list">
            {layers.lanes.map((l, i) => (
              <li key={l.key} title={l.hint}>
                <span className="cm-lane-index">{i + 1}</span>
                <span className="cm-lane-list-label">{l.label}</span>
                <span className="cm-muted">{l.files}</span>
              </li>
            ))}
          </ol>
          <div className={`cm-backward${backwardCount ? ' is-on' : ''}`}>
            <span className="cm-backward-line" aria-hidden="true" />
            {backwardCount
              ? <span><strong>{backwardCount}</strong> ters yönde bağımlılık: sağdaki katman soldakini kullanıyor</span>
              : <span>Ters yönde bağımlılık yok; katmanlar düzgün akıyor</span>}
          </div>
          <p className="cm-hint cm-hint-small">
            {layers.source === 'architecture'
              ? 'Katmanlar reponun architecture.yml dosyasından okundu; kırmızı kesikli çizgiler kural ihlalidir.'
              : 'Katmanlar dosya adı, klasör, uç nokta, tablo erişimi ve bağımlılık yönünden otomatik çıkarıldı. Reponun kökündeki architecture.yml varsa o kullanılır.'}
          </p>
        </>
      )}
    </Section>
  );
}

export function ViewOptions({ model, filters, actions, hiddenFiles, hasImpact, fileTotals }) {
  const { hiddenKinds, hiddenRelations, showIsolated, grouping, impactOnly, arrangement, keyOnly, showTests } = filters;
  const sourceTotal = fileTotals.all - (showTests ? 0 : fileTotals.tests);
  const canLimit = sourceTotal > fileTotals.key;
  const lanes = arrangement === 'lanes';
  const hasModules = (model.metrics?.modules || []).length > 0;
  const relations = RELATION_ORDER.filter((r) => model.stats.relationCounts[r])
    .concat(Object.keys(model.stats.relationCounts).filter((r) => !RELATIONS[r]));
  return (
    <Section
      title="Haritada ne görünsün?"
      intro="Harita sade başlar: en çok bağı olan dosyalar gösterilir. Arama ya da sol listeden seçtiğiniz her dosya haritaya eklenir."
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
      <div className="cm-subhead">Hangi dosyalar?</div>
      <div className="cm-segment">
        <button type="button" className={keyOnly && canLimit ? 'is-active' : ''} disabled={!canLimit}
          onClick={() => actions.setKeyOnly(true)} title="En çok kullanılan ve en çok bağı olan dosyalar">
          Önemli {fmt(fileTotals.key)}
        </button>
        <button type="button" className={!keyOnly || !canLimit ? 'is-active' : ''}
          onClick={() => actions.setKeyOnly(false)} title="Bütün dosyalar (büyük repolarda kalabalık olabilir)">
          Tümü {fmt(sourceTotal)}
        </button>
      </div>
      {fileTotals.tests > 0 && (
        <label className="cm-check" style={{ marginTop: 8 }}>
          <input type="checkbox" checked={showTests} onChange={actions.toggleTests} />
          Test dosyalarını da göster
          <span className="cm-muted">{fmt(fileTotals.tests)}</span>
        </label>
      )}

      <div className="cm-subhead">Dosyaları grupla<InfoTip term="grouping" /></div>
      <div className="cm-segment">
        {GROUPINGS.map(([key, label]) => (
          <button key={key} type="button" className={!lanes && grouping === key ? 'is-active' : ''}
            disabled={lanes || (key === 'module' && !hasModules)}
            title={key === 'module' ? 'Birbirine yoğun bağlı dosyalar bir arada' : key === 'folder' ? 'Aynı klasördeki dosyalar bir arada' : 'Her dosya ayrı kutu'}
            onClick={() => actions.setGrouping(key)}>
            {label}
          </button>
        ))}
      </div>
      {lanes && <p className="cm-hint cm-hint-small" style={{ margin: '6px 0 0' }}>Gruplama serbest akış düzeninde kullanılabilir.</p>}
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

export function Hotspots({ model, onSelect, selectedId }) {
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

/** Kod haritası sayfasının sol paneli: nereden başlanacağı ve görünüm seçenekleri. */
export default function PagePanel({
  model, filters, actions, hiddenFiles, onSelect, selectedId, hasImpact, layers, backwardCount, fileTotals
}) {
  return (
    <aside className="cm-panel" aria-label="Kod haritası">
      <header className="cm-panel-head">
        <h1>Kod haritası</h1>
        <p>Bir kutuya tıklayın: değişirse nelerin etkileneceği kırmızıyla görünür.</p>
      </header>
      <div className="cm-panel-scroll">
        <Arrangement layers={layers} arrangement={filters.arrangement} onChange={actions.setArrangement}
          backwardCount={backwardCount} />
        <ViewOptions model={model} filters={filters} actions={actions} hiddenFiles={hiddenFiles} hasImpact={hasImpact}
          fileTotals={fileTotals} />
        <Hotspots model={model} onSelect={onSelect} selectedId={selectedId} />
      </div>
    </aside>
  );
}
