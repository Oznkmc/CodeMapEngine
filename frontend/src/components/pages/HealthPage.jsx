import { useMemo, useState } from 'react';
import { HEALTH, healthRules, overallStatus } from '../../graph/health.js';
import { isTopLevel } from '../../graph/model.js';
import { KINDS } from '../../theme.js';
import { InfoTip } from '../Help.jsx';
import { Queries } from '../AnalysisPanels.jsx';
import { Card, DataTable, FileCell, FilterInput, PageHeader, Pill, Segmented, StatStrip } from '../ui.jsx';
import { fmt, pct } from '../../format.js';

const W = 560;
const H = 300;
const PAD = { l: 44, r: 16, t: 14, b: 34 };

/**
 * Risk haritası: x = bu dosyaya bağlı dosya sayısı, y = toplam karmaşıklık.
 * Sağ üst bölge hem çok kullanılan hem karmaşık dosyalardır: değiştirmesi en
 * riskli yerler. Ölçek karekök; küçük değerler sıkışmaz.
 */
function RiskMap({ rows, onSelect }) {
  const [hover, setHover] = useState(null);
  const maxX = Math.max(1, ...rows.map((r) => r.dependents));
  const maxY = Math.max(1, ...rows.map((r) => r.complexity));
  const sx = (v) => PAD.l + (Math.sqrt(v) / Math.sqrt(maxX)) * (W - PAD.l - PAD.r);
  const sy = (v) => H - PAD.b - (Math.sqrt(v) / Math.sqrt(maxY)) * (H - PAD.t - PAD.b);
  const midX = sx(maxX / 4);
  const midY = sy(maxY / 4);
  const ticks = (max) => [0, max / 4, max].map((v) => Math.round(v));
  const order = { good: 0, warn: 1, bad: 2 };
  const points = [...rows].sort((a, b) => order[a.status] - order[b.status]);
  return (
    <div className="cm-riskmap">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Risk haritası: bağımlılık ve karmaşıklık">
        <rect x={midX} y={PAD.t} width={W - PAD.r - midX} height={midY - PAD.t} className="cm-riskmap-zone" />
        <text x={W - PAD.r - 6} y={PAD.t + 14} textAnchor="end" className="cm-riskmap-zone-label">Değiştirmesi riskli</text>
        <text x={PAD.l + 6} y={H - PAD.b - 8} className="cm-riskmap-zone-label is-calm">Sakin bölge</text>
        <line x1={PAD.l} y1={H - PAD.b} x2={W - PAD.r} y2={H - PAD.b} className="cm-axis" />
        <line x1={PAD.l} y1={PAD.t} x2={PAD.l} y2={H - PAD.b} className="cm-axis" />
        <line x1={midX} y1={PAD.t} x2={midX} y2={H - PAD.b} className="cm-gridline" />
        <line x1={PAD.l} y1={midY} x2={W - PAD.r} y2={midY} className="cm-gridline" />
        {ticks(maxX).map((v) => (
          <text key={`x${v}`} x={sx(v)} y={H - PAD.b + 14} textAnchor="middle" className="cm-tick">{v}</text>
        ))}
        {ticks(maxY).map((v) => (
          <text key={`y${v}`} x={PAD.l - 6} y={sy(v) + 3} textAnchor="end" className="cm-tick">{v}</text>
        ))}
        <text x={(PAD.l + W - PAD.r) / 2} y={H - 4} textAnchor="middle" className="cm-axis-label">
          Bu dosyaya bağlı dosya sayısı →
        </text>
        <text transform={`translate(12 ${(PAD.t + H - PAD.b) / 2}) rotate(-90)`} textAnchor="middle" className="cm-axis-label">
          Toplam karmaşıklık →
        </text>
        {points.map((r) => (
          <circle key={r.id} cx={sx(r.dependents)} cy={sy(r.complexity)}
            r={Math.max(3.5, Math.min(11, Math.sqrt(r.lines) / 3))}
            fill={HEALTH[r.status].color} className={`cm-riskmap-dot${hover?.id === r.id ? ' is-hover' : ''}`}
            onMouseEnter={() => setHover(r)} onMouseLeave={() => setHover(null)}
            onClick={() => onSelect(r.id)}>
            <title>{`${r.name}\n${r.dependents} bağlı dosya · karmaşıklık ${r.complexity} · ${fmt(r.lines)} satır`}</title>
          </circle>
        ))}
      </svg>
      <div className="cm-riskmap-caption">
        {hover ? (
          <><span className="cm-mono">{hover.name}</span> · {hover.dependents} bağlı dosya · karmaşıklık {hover.complexity}</>
        ) : 'Nokta = dosya, büyüklüğü satır sayısı. Tıklayınca haritada açılır.'}
      </div>
    </div>
  );
}

function Finding({ model, id, title, meta, value, valueTitle, onSelect }) {
  const n = model.nodes.get(id);
  const kind = n ? KINDS[n.kind] || KINDS.unknown : KINDS.unknown;
  return (
    <li>
      <button type="button" onClick={() => n && onSelect(id)} title={id}>
        <span className="cm-kind-badge" style={{ color: kind.color, background: kind.bg }}>{kind.short}</span>
        <span className="cm-rank-text">
          <span className="cm-mono">{title || (n && (isTopLevel(n) ? n.fileName : n.qualname)) || id}</span>
          <span className="cm-rank-meta">{meta}</span>
        </span>
        {value !== undefined && <span className="cm-rank-num" title={valueTitle}>{value}</span>}
      </button>
    </li>
  );
}

const fileName = (id) => id.slice(id.lastIndexOf('/') + 1);

export default function HealthPage({ model, health, onSelect, repoUrl }) {
  const [filter, setFilter] = useState('attention');
  const [query, setQuery] = useState('');
  const metrics = model.metrics;
  const s = metrics?.summary || {};
  const arch = model.architecture;
  const rules = healthRules(health.limit);

  const rows = useMemo(() => Array.from(health.files, ([id, h]) => {
    const n = model.nodes.get(id);
    return { id, name: n.fileName, dir: n.dir, ...h, dependents: n.metrics?.ca ?? 0 };
  }), [health, model]);
  const counts = {
    all: rows.length,
    attention: rows.filter((r) => r.status !== 'good').length,
    bad: health.totals.bad.files,
    warn: health.totals.warn.files,
    good: health.totals.good.files
  };
  const q = query.trim().toLowerCase();
  const visible = rows.filter((r) => (filter === 'all' || (filter === 'attention' ? r.status !== 'good' : r.status === filter))
    && (!q || `${r.dir}/${r.name}`.toLowerCase().includes(q)));
  const statusRank = { bad: 2, warn: 1, good: 0 };

  const columns = [
    { key: 'status', label: 'Durum', width: 96, sort: (r) => statusRank[r.status] * 1e6 + r.risk,
      render: (r) => <Pill status={r.status} /> },
    { key: 'name', label: 'Dosya', sort: (r) => r.name, defaultDir: 'asc',
      render: (r) => <FileCell name={r.name} dir={r.dir} /> },
    { key: 'reasons', label: 'Neden', render: (r) => <span className="cm-cell-sub">{r.reasons.join(' · ') || '—'}</span> },
    { key: 'lines', label: 'Satır', align: 'right', width: 76, sort: (r) => r.lines, render: (r) => fmt(r.lines) },
    { key: 'max', label: 'En karmaşık', help: 'complexity', align: 'right', width: 112, sort: (r) => r.maxComplexity,
      render: (r) => <span className={r.maxComplexity > health.limit ? 'cm-num-warn' : ''}>{r.maxComplexity || '—'}</span> },
    { key: 'dependents', label: 'Bağlı dosya', help: 'dependents', align: 'right', width: 112, sort: (r) => r.dependents,
      render: (r) => r.dependents },
    { key: 'risk', label: 'Risk puanı', help: 'risky_file', align: 'right', width: 104, sort: (r) => r.risk,
      render: (r) => r.risk || '—' }
  ];

  const status = overallStatus(health.share);
  const complex = (metrics?.hotspots?.complexity || []).filter((h) => h.value > health.limit).slice(0, 6);
  const packages = (metrics?.packages || []).filter((p) => p.ca + p.ce > 0 && p.distance !== null && p.distance !== undefined)
    .slice(0, 6);

  return (
    <div className="cm-page">
      <PageHeader eyebrow="Kod sağlığı" title="Bakımı zorlaştıran yerler"
        actions={<Pill status={status}>Genel durum: {HEALTH[status].label}</Pill>}>
        Her dosya üç sınıftan birine girer. Ölçütler sabittir:
        <span className="cm-rule"><i style={{ background: HEALTH.bad.color }} />Sorunlu: {rules.bad.toLowerCase()}.</span>
        <span className="cm-rule"><i style={{ background: HEALTH.warn.color }} />Dikkat: {rules.warn.toLowerCase()}.</span>
      </PageHeader>

      <StatStrip items={[
        { label: 'Sağlıklı kod', value: pct(health.share.good), tone: 'good' },
        { label: 'Sorunlu dosya', value: fmt(counts.bad), tone: counts.bad ? 'bad' : undefined },
        { label: 'Dikkat isteyen', value: fmt(counts.warn), tone: counts.warn ? 'warn' : undefined },
        { label: 'Döngüsel bağımlılık', value: fmt(s.cycles), help: 'cycle', tone: s.cycles ? 'bad' : undefined },
        { label: 'Aşırı büyük sınıf', value: fmt(s.god_classes), help: 'god_class', tone: s.god_classes ? 'bad' : undefined },
        { label: `Karmaşık fonksiyon (>${health.limit})`, value: fmt(s.complex_functions), help: 'complexity' },
        { label: 'Ort. karmaşıklık', value: s.avg_complexity ?? '—', help: 'complexity' },
        arch && { label: 'Kural ihlali', value: fmt(arch.summary.violations), help: 'violation', tone: arch.summary.violations ? 'bad' : undefined }
      ]} />

      <div className="cm-grid-main">
        <Card title="Risk haritası" help="risky_file"
          sub="Çok kullanılan ve karmaşık dosyalar sağ üstte toplanır. Refaktöre oradan başlayın.">
          <RiskMap rows={rows} onSelect={onSelect} />
        </Card>
        <Card title="En riskli 6 dosya" sub="Risk puanı = bağlı dosya × toplam karmaşıklık">
          {(metrics?.risky_files || []).length ? (
            <ul className="cm-rank-list">
              {metrics.risky_files.slice(0, 6).map((r) => (
                <Finding key={r.id} model={model} id={r.id} onSelect={onSelect}
                  meta={`${r.ca} dosya buna bağlı · karmaşıklık ${r.complexity}`} value={r.score} valueTitle="Risk puanı" />
              ))}
            </ul>
          ) : <p className="cm-empty-note">Risk puanı sıfırdan büyük dosya yok.</p>}
        </Card>
      </div>

      <Card title="Dosya sağlığı" className="cm-card-table"
        sub="Başlıklara tıklayarak sıralayın; satıra tıklayınca dosya haritada açılır."
        aside={<FilterInput value={query} onChange={setQuery} placeholder="Dosya ara…" />}>
        <Segmented value={filter} onChange={setFilter} options={[
          { key: 'attention', label: 'İlgilenilmesi gereken', count: counts.attention },
          { key: 'bad', label: 'Sorunlu', count: counts.bad, color: HEALTH.bad.color },
          { key: 'warn', label: 'Dikkat', count: counts.warn, color: HEALTH.warn.color },
          { key: 'good', label: 'Sağlıklı', count: counts.good, color: HEALTH.good.color },
          { key: 'all', label: 'Tümü', count: counts.all }
        ]} />
        <DataTable key={filter} columns={columns} rows={visible} rowKey={(r) => r.id} onRow={(r) => onSelect(r.id)}
          initialSort={{ key: 'status', dir: 'desc' }}
          empty={q ? 'Aramaya uyan dosya yok.' : 'Bu sınıfta dosya yok.'} />
      </Card>

      <div className="cm-grid-3">
        <Card title="Döngüsel bağımlılıklar" help="cycle" sub="Birbirine karşılıklı bağlı dosya grupları">
          {metrics?.cycles?.length ? (
            <ul className="cm-rank-list">
              {metrics.cycles.slice(0, 6).map((c) => (
                <Finding key={c.members[0]} model={model} id={c.members[0]} onSelect={onSelect}
                  meta={`${c.members.slice(1, 3).map(fileName).join(', ')}${c.size > 3 ? '…' : ''}`}
                  value={c.size} valueTitle={c.members.join('\n')} />
              ))}
            </ul>
          ) : <p className="cm-empty-note">Döngü yok. Bağımlılıklar tek yönlü akıyor.</p>}
        </Card>
        <Card title="Aşırı büyük sınıflar" help="god_class" sub="Çok iş yapan, başka sınıfların verisine uzanan sınıflar">
          {metrics?.god_classes?.length ? (
            <ul className="cm-rank-list">
              {metrics.god_classes.slice(0, 6).map((c) => (
                <Finding key={c.id} model={model} id={c.id} onSelect={onSelect}
                  meta={`başka sınıflardan ${c.atfd} veri · iç uyum ${c.tcc}`} value={c.wmc} valueTitle="Toplam karmaşıklık (WMC)" />
              ))}
            </ul>
          ) : <p className="cm-empty-note">Aşırı büyük sınıf bulunmadı.</p>}
        </Card>
        <Card title="En karmaşık fonksiyonlar" help="complexity" sub={`Karar noktası sayısı ${health.limit}'u aşanlar`}>
          {complex.length ? (
            <ul className="cm-rank-list">
              {complex.map((h) => {
                const n = model.nodes.get(h.id);
                return (
                  <Finding key={h.id} model={model} id={h.id} onSelect={onSelect} meta={n?.fileName}
                    value={h.value} valueTitle="Döngüsel karmaşıklık" />
                );
              })}
            </ul>
          ) : <p className="cm-empty-note">Eşiği aşan fonksiyon yok.</p>}
        </Card>
      </div>

      <div className="cm-grid-2">
        {arch && (
          <Card title="Mimari kural ihlalleri" help="violation" sub="Katman kurallarına aykırı bağımlılıklar">
            {arch.violations.length ? (
              <ul className="cm-rank-list">
                {arch.violations.slice(0, 6).map((v) => (
                  <Finding key={`${v.source}|${v.target}`} model={model} id={v.source} onSelect={onSelect}
                    meta={`${v.from_layer} → ${v.to_layer}: ${fileName(v.target)}`} value={v.links}
                    valueTitle={`${v.links} bağlantı · ${v.rule}`} />
                ))}
              </ul>
            ) : <p className="cm-empty-note">Katman kurallarına aykırı bağımlılık yok.</p>}
          </Card>
        )}
        <Card title="Paket dengesi" help="distance" sub="Ana diziden uzaklık: 0 ideal, 1 en kötü">
          {packages.length ? (
            <ul className="cm-bars">
              {packages.map((p) => (
                <li key={p.name} title={`Kararsızlık ${p.instability} · soyutluk ${p.abstractness ?? '–'} · ${p.files} dosya`}>
                  <span className="cm-mono">{p.name || 'kök dizin'}</span>
                  <span className="cm-bars-track"><span style={{ width: `${p.distance * 100}%`,
                    background: p.distance > 0.7 ? HEALTH.bad.color : p.distance > 0.4 ? HEALTH.warn.color : HEALTH.good.color }} /></span>
                  <span className="cm-rank-num">{p.distance}</span>
                </li>
              ))}
            </ul>
          ) : <p className="cm-empty-note">Paket ölçüsü yok.</p>}
        </Card>
      </div>

      <details className="cm-card cm-card-details">
        <summary>İleri düzey: hazır graf sorguları<InfoTip text="Grafa sık sorulan soruları tek tıkla sorun; sorgular Neo4j'de Cypher, bellekte NetworkX ile çalışır." /></summary>
        <Queries repoUrl={repoUrl} model={model} onSelect={onSelect} />
      </details>
    </div>
  );
}
