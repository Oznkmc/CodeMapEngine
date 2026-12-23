import { useMemo, useState } from 'react';
import { computeImpact } from '../../graph/impact.js';
import { isTopLevel } from '../../graph/model.js';
import { KINDS } from '../../theme.js';
import { ChangeImpact, Confidence } from '../AnalysisPanels.jsx';
import ImpactReport from '../ImpactReport.jsx';
import { ArrowRight, SearchIcon, ZapIcon } from '../icons.jsx';
import { Card, DataTable, FileCell, PageHeader, StatStrip } from '../ui.jsx';
import { fmt } from '../../format.js';

const RISK = {
  high: { label: 'Yüksek', color: '#D92D20', soft: '#FEE4E2' },
  medium: { label: 'Orta', color: '#F79009', soft: '#FEF0C7' },
  low: { label: 'Düşük', color: '#FDB022', soft: '#FFFAEB' }
};
const RANK = { high: 3, medium: 2, low: 1 };
const LEADER_CANDIDATES = 40;
const isTest = (path) => /(^|\/)(tests?|__tests__|spec)(\/|$)|(test|spec)s?\.[a-z]+$|Tests?\.[a-z]+$/i.test(path);

/** Etkiyi dosya düzeyine indirger: her dosyanın en yüksek riski, en yakın uzaklığı. */
function byFile(model, impact) {
  const files = new Map();
  impact.distance.forEach((d, id) => {
    const n = model.nodes.get(id);
    const f = files.get(n.file) || { id: n.file, name: model.nodes.get(n.file)?.fileName || n.fileName,
      dir: n.dir, distance: d, risk: 'low', score: 0, symbols: 0 };
    f.distance = Math.min(f.distance, d);
    f.symbols += 1;
    const r = impact.risk.get(id);
    if (RANK[r] > RANK[f.risk]) f.risk = r;
    f.score = Math.max(f.score, impact.score.get(id) || 0);
    files.set(n.file, f);
  });
  return Array.from(files.values());
}

/** Patlama yarıçapı: merkezde değişen yapı, halkalarda 1., 2., 3., 4+ derece etkilenen dosyalar. */
function BlastRadius({ files, center }) {
  const size = 300;
  const c = size / 2;
  const rings = [1, 2, 3, 4];
  const radius = (d) => 34 + (Math.min(d, 4) - 0.5) * 28;
  const perRing = rings.map((d) => files.filter((f) => Math.min(f.distance, 4) === d)
    .sort((a, b) => RANK[b.risk] - RANK[a.risk] || b.score - a.score));
  return (
    <svg viewBox={`0 0 ${size} ${size}`} className="cm-blast" role="img"
      aria-label={`Patlama yarıçapı: ${perRing.map((r, i) => `${i + 1}. derece ${r.length} dosya`).join(', ')}`}>
      {rings.slice().reverse().map((d) => (
        <circle key={d} cx={c} cy={c} r={radius(d) + 14} className={`cm-blast-ring ring-${d}`} />
      ))}
      {perRing.map((ring, i) => ring.slice(0, 60).map((f, j) => {
        const n = Math.min(ring.length, 60);
        const angle = (j / n) * Math.PI * 2 - Math.PI / 2 + i * 0.35;
        const r = radius(i + 1);
        return (
          <circle key={f.id} cx={c + Math.cos(angle) * r} cy={c + Math.sin(angle) * r} r={f.risk === 'high' ? 5.5 : 4.5}
            fill={RISK[f.risk].color} className="cm-blast-dot">
            <title>{`${f.name} · ${i + 1 < 4 ? `${i + 1}. derece` : '4+ derece'} · ${RISK[f.risk].label} risk`}</title>
          </circle>
        );
      }))}
      <circle cx={c} cy={c} r={20} className="cm-blast-core" />
      <text x={c} y={c + 4} textAnchor="middle" className="cm-blast-core-text">{center}</text>
      {rings.map((d) => (
        <text key={d} x={c} y={c - radius(d) - 16} textAnchor="middle" className="cm-blast-label">
          {d < 4 ? `${d}.` : '4+'}
        </text>
      ))}
    </svg>
  );
}

/** Dosya / sınıf / uç nokta seçici. */
function Picker({ model, value, onPick }) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    const out = [];
    model.nodes.forEach((n) => {
      if (!['file', 'class', 'endpoint', 'table'].includes(n.kind)) return;
      const text = `${n.qualname} ${n.file}`.toLowerCase();
      if (text.includes(q)) out.push([n.name.toLowerCase().startsWith(q) ? 0 : 1, n]);
    });
    return out.sort((a, b) => a[0] - b[0] || a[1].qualname.length - b[1].qualname.length).slice(0, 8).map((x) => x[1]);
  }, [model, query]);
  const current = value && model.nodes.get(value);
  return (
    <div className="cm-picker">
      <label className="cm-filter cm-filter-lg">
        <SearchIcon size={15} />
        <input value={query} placeholder={current ? `Seçili: ${isTopLevel(current) ? current.fileName : current.qualname} · başka bir yapı ara…`
          : 'Dosya, sınıf, uç nokta ya da tablo ara…'}
        onChange={(e) => { setQuery(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)} spellCheck={false} />
      </label>
      {open && results.length > 0 && (
        <ul className="cm-picker-list">
          {results.map((n) => {
            const kind = KINDS[n.kind] || KINDS.unknown;
            return (
              <li key={n.id}>
                <button type="button" onMouseDown={(e) => e.preventDefault()}
                  onClick={() => { onPick(n.id); setQuery(''); setOpen(false); }}>
                  <span className="cm-kind-badge" style={{ color: kind.color, background: kind.bg }}>{kind.short}</span>
                  <span className="cm-rank-text">
                    <span className="cm-mono">{isTopLevel(n) ? n.fileName : n.qualname}</span>
                    <span className="cm-rank-meta">{n.dir || n.fileName}</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

export default function ImpactPage({ model, onSelect, onShowOnMap, impactProps, accuracy, setAccuracy, report, onShowReportOnMap }) {
  // Etki alanı en geniş dosyalar: en çok bağımlısı olan adaylar arasında hesaplanır
  const leaders = useMemo(() => {
    const files = Array.from(model.files.keys()).filter((id) => model.nodes.get(id).kind === 'file')
      .sort((a, b) => (model.nodes.get(b).metrics?.ca ?? 0) - (model.nodes.get(a).metrics?.ca ?? 0))
      .slice(0, LEADER_CANDIDATES);
    return files.map((id) => {
      const imp = computeImpact(model, id);
      return { id, name: model.nodes.get(id).fileName, files: imp?.fileCount || 0,
        high: imp?.riskCounts.high || 0, symbols: imp?.distance.size || 0 };
    }).filter((x) => x.files > 0).sort((a, b) => b.files - a.files || b.high - a.high).slice(0, 8);
  }, [model]);

  const [target, setTarget] = useState(() => leaders[0]?.id || null);
  const impact = useMemo(() => computeImpact(model, target), [model, target]);
  const files = useMemo(() => (impact ? byFile(model, impact) : []), [model, impact]);
  const node = target && model.nodes.get(target);
  const endpoints = impact ? Array.from(impact.distance.keys()).filter((id) => model.nodes.get(id).kind === 'endpoint').length : 0;
  const tests = files.filter((f) => isTest(`${f.dir}/${f.name}`)).length;
  const totalFiles = Array.from(model.files.keys()).filter((id) => model.nodes.get(id).kind === 'file').length;
  const maxLeader = Math.max(1, ...leaders.map((l) => l.files));
  const riskTotal = impact ? impact.riskCounts.high + impact.riskCounts.medium + impact.riskCounts.low : 0;

  return (
    <div className="cm-page">
      <PageHeader eyebrow="Değişiklik etkisi" title="Bir şeyi değiştirirsem ne bozulur?">
        Kodu değiştirmeden önce sınayın: bir yapı seçin, etkisi anında hesaplansın. Gerçek bir değişiklik için iki
        commit'i ya da bir PR'ı karşılaştırın; CodeMap değişen satırları bulur ve etkilenenleri risk sırasıyla listeler.
      </PageHeader>

      <div className="cm-grid-main">
        <Card title="Ne olur? simülatörü" help="impact" className="cm-sim"
          sub="Bir dosya ya da yapı seçin; onu değiştirmenin etkisi hesaplanır."
          aside={node && (
            <button type="button" className="cm-btn cm-btn-secondary cm-btn-sm" onClick={() => onShowOnMap(target)}>
              Haritada göster <ArrowRight size={14} />
            </button>
          )}>
          <Picker model={model} value={target} onPick={setTarget} />
          {impact && node ? (
            <div className="cm-sim-body">
              <BlastRadius files={files} center={fmt(impact.fileCount)} />
              <div className="cm-sim-side">
                <div className="cm-sim-target">
                  <span className="cm-muted">Değişen</span>
                  <span className="cm-mono">{isTopLevel(node) ? node.fileName : node.qualname}</span>
                </div>
                <div className="cm-sim-big">
                  <strong>{fmt(impact.fileCount)}</strong> dosya etkilenir
                  <span className="cm-muted"> · projenin %{Math.round((impact.fileCount / Math.max(1, totalFiles)) * 100)}'i</span>
                </div>
                <div className="cm-riskbar" aria-hidden="true">
                  {['high', 'medium', 'low'].map((k) => (
                    <span key={k} style={{ flexGrow: impact.riskCounts[k], background: RISK[k].color }} />
                  ))}
                </div>
                <ul className="cm-sim-legend">
                  {['high', 'medium', 'low'].map((k) => (
                    <li key={k}><i style={{ background: RISK[k].color }} />{RISK[k].label} risk
                      <strong>{impact.riskCounts[k]}</strong>
                      <span className="cm-muted">{riskTotal ? `%${Math.round((impact.riskCounts[k] / riskTotal) * 100)}` : ''}</span></li>
                  ))}
                </ul>
                <StatStrip items={[
                  { label: 'Etkilenen yapı', value: fmt(impact.distance.size) },
                  { label: 'Uç nokta', value: fmt(endpoints), help: 'endpoint' },
                  { label: 'Test dosyası', value: fmt(tests) }
                ]} />
                <p className="cm-hint">Halkalar etkinin kaç adımda ulaştığını gösterir; merkezdeki sayı etkilenen dosya sayısıdır.</p>
              </div>
            </div>
          ) : (
            <div className="cm-sim-empty">
              <ZapIcon size={22} />
              <p>{node ? 'Bu yapıya hiçbir şey bağlı değil; değiştirmek başka yeri etkilemez.' : 'Başlamak için yukarıdan bir yapı seçin.'}</p>
            </div>
          )}
        </Card>

        <Card title="En geniş etki alanı" sub="Değişince en çok dosyayı etkileyen dosyalar. Tıklayın, simülatörde açılsın.">
          {leaders.length ? (
            <ol className="cm-leaders">
              {leaders.map((l, i) => (
                <li key={l.id}>
                  <button type="button" className={target === l.id ? 'is-active' : ''} onClick={() => setTarget(l.id)}>
                    <span className="cm-leader-rank">{i + 1}</span>
                    <span className="cm-rank-text">
                      <span className="cm-mono">{l.name}</span>
                      <span className="cm-leader-bar"><span style={{ width: `${(l.files / maxLeader) * 100}%` }} /></span>
                    </span>
                    <span className="cm-rank-num" title={`${l.files} dosya · ${l.high} yüksek riskli yapı`}>{l.files}</span>
                  </button>
                </li>
              ))}
            </ol>
          ) : <p className="cm-empty-note">Bağımlılığı olan dosya yok.</p>}
        </Card>
      </div>

      {impact && files.length > 0 && (
        <Card title="Etkilenen dosyalar" className="cm-card-table"
          sub={`${node && (isTopLevel(node) ? node.fileName : node.qualname)} değişirse. Satıra tıklayınca dosya haritada açılır.`}>
          <DataTable key={target} rows={files} rowKey={(r) => r.id} onRow={(r) => onSelect(r.id)} pageSize={12}
            initialSort={{ key: 'risk', dir: 'desc' }}
            columns={[
              { key: 'risk', label: 'Risk', width: 100, sort: (r) => RANK[r.risk] * 10 + r.score,
                render: (r) => <span className="cm-risk-chip" style={{ color: RISK[r.risk].color, background: RISK[r.risk].soft }}>{RISK[r.risk].label}</span> },
              { key: 'name', label: 'Dosya', sort: (r) => r.name, defaultDir: 'asc', render: (r) => <FileCell name={r.name} dir={r.dir} /> },
              { key: 'score', label: 'Skor', help: 'impact', width: 90, align: 'right', sort: (r) => r.score, render: (r) => r.score.toFixed(2) },
              { key: 'distance', label: 'Uzaklık', width: 90, align: 'right', sort: (r) => r.distance, defaultDir: 'asc',
                render: (r) => `${r.distance}. derece` },
              { key: 'symbols', label: 'Etkilenen yapı', width: 120, align: 'right', sort: (r) => r.symbols }
            ]} />
        </Card>
      )}

      <div className="cm-grid-2">
        <Card className="cm-card-flush">
          <ChangeImpact {...impactProps} hasReport={false} />
        </Card>
        <Card className="cm-card-flush">
          <Confidence repoUrl={impactProps.repoUrl} snapshotSha={impactProps.snapshotSha} result={accuracy} onResult={setAccuracy} />
        </Card>
      </div>

      {report && (
        <Card title="Son karşılaştırma raporu" className="cm-card-report"
          aside={(
            <button type="button" className="cm-btn cm-btn-secondary cm-btn-sm" onClick={onShowReportOnMap}>
              Haritada göster <ArrowRight size={14} />
            </button>
          )}>
          <ImpactReport key={report.jobId} report={report} model={model}
            accuracy={accuracy?.repo === report.repo ? accuracy : null} onSelect={onSelect} />
        </Card>
      )}
    </div>
  );
}
