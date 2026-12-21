import { useState } from 'react';
import { isTopLevel } from '../graph/model.js';
import { KINDS, relationInfo } from '../theme.js';
import CodeView from './CodeView.jsx';
import { CloseIcon, ZapIcon } from './icons.jsx';

const LIST_LIMIT = 40;

const RISK_LABEL = { high: 'Yüksek', medium: 'Orta', low: 'Düşük' };

function RiskBadge({ risk, score }) {
  if (!risk) return null;
  return (
    <span className={`cm-risk risk-${risk}`} title={`Etki skoru ${score.toFixed(2)} · ${RISK_LABEL[risk]} risk`}>
      {score.toFixed(2)}
    </span>
  );
}

function NodeLink({ model, id, onSelect, extra }) {
  const n = model.nodes.get(id);
  const kind = KINDS[n.kind] || KINDS.unknown;
  return (
    <button type="button" className="cm-link" onClick={() => onSelect(id)} title={id}>
      <span className="cm-kind-badge" style={{ color: kind.color, background: kind.bg }}>{kind.short}</span>
      <span className="cm-link-text">
        <span className="cm-mono">{isTopLevel(n) ? n.fileName : n.qualname}</span>
        <span className="cm-link-meta">{isTopLevel(n) ? n.dir || (n.kind === 'table' ? 'veritabanı' : 'kök dizin') : n.fileName}</span>
      </span>
      {extra}
    </button>
  );
}

function LinkList({ model, ids, onSelect, empty, extraOf }) {
  const [showAll, setShowAll] = useState(false);
  if (!ids.length) return <p className="cm-muted cm-empty-line">{empty}</p>;
  const shown = showAll ? ids : ids.slice(0, LIST_LIMIT);
  return (
    <>
      <ul className="cm-links">
        {shown.map((id) => (
          <li key={id}><NodeLink model={model} id={id} onSelect={onSelect} extra={extraOf?.(id)} /></li>
        ))}
      </ul>
      {ids.length > shown.length && (
        <button type="button" className="cm-more" onClick={() => setShowAll(true)}>
          {ids.length - shown.length} tane daha göster
        </button>
      )}
    </>
  );
}

/** İlişkileri türe göre gruplar: { calls: [id...], uses: [...] } */
function groupByRelation(edges, pick) {
  const groups = new Map();
  edges.forEach((e) => {
    if (e.relation === 'contains') return;
    if (!groups.has(e.relation)) groups.set(e.relation, new Set());
    groups.get(e.relation).add(pick(e));
  });
  return Array.from(groups.entries()).map(([relation, ids]) => [relation, Array.from(ids).sort()]);
}

function Relations({ model, title, groups, inverse, onSelect }) {
  if (!groups.length) return null;
  return (
    <div className="cm-detail-block">
      <h3>{title}</h3>
      {groups.map(([relation, ids]) => {
        const info = relationInfo(relation);
        return (
          <div key={relation} className="cm-rel-group">
            <div className="cm-rel-title">
              <span className="cm-line" style={{ background: info.color }} />
              {inverse ? info.inverse : info.label}
              <span className="cm-muted">{ids.length}</span>
            </div>
            <LinkList model={model} ids={ids} onSelect={onSelect} />
          </div>
        );
      })}
    </div>
  );
}

function ImpactSummary({ model, impact, node, onSelect }) {
  const [mode, setMode] = useState('risk');
  const byDistance = new Map();
  impact.distance.forEach((d, id) => {
    if (!byDistance.has(d)) byDistance.set(d, []);
    byDistance.get(d).push(id);
  });
  const levels = Array.from(byDistance.keys()).sort((a, b) => a - b);
  const direct = byDistance.get(1)?.length || 0;
  const total = impact.distance.size;
  const badge = (id) => <RiskBadge risk={impact.risk.get(id)} score={impact.score.get(id)} />;
  const byScore = (a, b) => impact.score.get(b) - impact.score.get(a) || a.localeCompare(b);
  const byRisk = ['high', 'medium', 'low'].map((r) => [
    r, Array.from(impact.risk.keys()).filter((id) => impact.risk.get(id) === r).sort(byScore)
  ]).filter(([, ids]) => ids.length);
  const what = {
    file: 'Bu dosyayı', class: 'Bu sınıfı', endpoint: 'Bu uç noktayı', table: 'Bu tabloyu', column: 'Bu kolonu'
  }[node.kind] || 'Bu fonksiyonu';

  return (
    <div className="cm-detail-block">
      <div className={`cm-impact-card${total ? '' : ' is-safe'}`}>
        <ZapIcon size={18} />
        <div>
          <div className="cm-impact-title">
            {total ? `${total} yapı etkilenir` : 'Başka hiçbir yapı etkilenmez'}
          </div>
          <div className="cm-impact-sub">
            {total
              ? `${what} değiştirirseniz ${direct} doğrudan, ${total - direct} dolaylı yapı; ${impact.fileCount} dosya.`
              : `${what} kullanan başka bir yapı bulunamadı.`}
          </div>
        </div>
      </div>
      {total > 0 && (
        <>
          <div className="cm-risk-row">
            {byRisk.map(([r, ids]) => (
              <span key={r} className={`cm-risk risk-${r}`}>{RISK_LABEL[r]} risk: {ids.length}</span>
            ))}
          </div>
          <div className="cm-tabs" role="tablist">
            <button type="button" role="tab" aria-selected={mode === 'risk'}
              className={`cm-tab${mode === 'risk' ? ' is-active' : ''}`} onClick={() => setMode('risk')}>
              Riske göre
            </button>
            <button type="button" role="tab" aria-selected={mode === 'distance'}
              className={`cm-tab${mode === 'distance' ? ' is-active' : ''}`} onClick={() => setMode('distance')}>
              Uzaklığa göre
            </button>
          </div>
        </>
      )}
      {mode === 'risk' && byRisk.map(([r, ids]) => (
        <div key={r} className="cm-rel-group">
          <div className="cm-rel-title">
            <span className={`cm-risk risk-${r}`}>{RISK_LABEL[r]}</span>
            <span className="cm-muted">{ids.length}</span>
          </div>
          <LinkList model={model} ids={ids} onSelect={onSelect} extraOf={badge} />
        </div>
      ))}
      {mode === 'distance' && levels.map((d) => (
        <div key={d} className="cm-rel-group">
          <div className="cm-rel-title">
            <span className="cm-level">{d}</span>
            {d === 1 ? 'Doğrudan etkilenenler' : `${d}. derece`}
            <span className="cm-muted">{byDistance.get(d).length}</span>
          </div>
          <LinkList model={model} ids={byDistance.get(d).sort(byScore)} onSelect={onSelect} extraOf={badge} />
        </div>
      ))}
      {total > 0 && (
        <p className="cm-hint cm-hint-small">
          Skor: yol boyunca kenar ağırlıkları × λ={(model.impactModel?.decay ?? 0.85)} sönümlenmesi; en güçlü yol.
        </p>
      )}
    </div>
  );
}

const fmt = (v) => (typeof v === 'number' && !Number.isInteger(v) ? v.toFixed(2) : String(v));

function Metrics({ node, thresholds }) {
  const m = node.metrics || {};
  const complexLimit = thresholds?.complex_function ?? 10;
  const god = thresholds?.god_class;
  const items = [];
  const add = (label, key, warn = false, title = '') => {
    if (m[key] !== undefined) items.push({ label, value: fmt(m[key]), warn, title });
  };
  add('Karmaşıklık', 'complexity', m.complexity > complexLimit, `Karar noktası sayısı (if, for, case…); ${complexLimit} üstü zor test edilir`);
  add('Kod satırı', 'loc');
  add('Satır', 'lines');
  add('Çağıran', 'fan_in', false, 'Bu fonksiyonu çağıran fonksiyon sayısı (fan-in)');
  add('Çağırdığı', 'fan_out', false, 'Bu fonksiyonun çağırdığı fonksiyon sayısı (fan-out)');
  add('Buna bağlı dosya', 'ca', false, 'Bu dosyayı kullanan dosya sayısı (Ca)');
  add('Kullandığı dosya', 'ce', false, 'Bu dosyanın kullandığı dosya sayısı (Ce)');
  add('Kararsızlık', 'instability', false, '0: çok kullanılıyor, değiştirmek zor; 1: kimse kullanmıyor, değiştirmek kolay. I = Ce / (Ca + Ce)');
  add('Köprü olma', 'betweenness', false, 'Dosyalar arası yolların ne kadarının bu dosyadan geçtiği (betweenness)');
  add('Toplam karmaşıklık', 'wmc', god && m.wmc >= god.wmc, 'Metotların karmaşıklık toplamı (WMC)');
  add('Yabancı veri erişimi', 'atfd', god && m.atfd > god.atfd, 'Başka sınıfların verisine kaç kez erişiyor (ATFD)');
  add('İç uyum', 'tcc', god && m.tcc !== undefined && m.tcc < god.tcc, 'Metotların ortak alan kullanma oranı; düşükse sınıf dağınık (TCC)');
  add('Metot', 'methods');
  add('Alan', 'fields');
  if (!items.length && !m.signature) return null;
  return (
    <div className="cm-detail-block">
      <h3>Ölçümler <span className="cm-muted">(ayrıntı için üzerine gelin)</span></h3>
      {items.length > 0 && (
        <dl className="cm-metrics">
          {items.map((it) => (
            <div key={it.label} className={`cm-metric${it.warn ? ' is-warn' : ''}`} title={it.title}>
              <dt>{it.label}</dt>
              <dd>{it.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {m.god_class && <div className="cm-flag">Aşırı büyük sınıf (God Class): çok iş yapıyor, başka sınıfların verisine sık erişiyor ve iç uyumu düşük. Bölünmesi önerilir.</div>}
      {m.signature && <div className="cm-signature cm-mono">{m.signature}</div>}
    </div>
  );
}

export default function DetailsPanel({ model, selectedId, impact, onSelect, onClose, onBack }) {
  const node = model.nodes.get(selectedId);
  if (!node) return null;
  const kind = KINDS[node.kind] || KINDS.unknown;

  // Dosya seçiliyse içindeki tüm sembollerin dış ilişkileri de dosyanınki sayılır
  const ownIds = new Set(impact ? impact.seeds : [selectedId]);
  const outgoing = [];
  const incoming = [];
  ownIds.forEach((id) => {
    model.outgoing.get(id).forEach((e) => !ownIds.has(e.target) && outgoing.push(e));
    model.incoming.get(id).forEach((e) => !ownIds.has(e.source) && incoming.push(e));
  });

  const top = isTopLevel(node);
  const members = top ? model.files.get(node.id) : [];
  const [incomingTitle, outgoingTitle] = {
    file: ['Bu dosyaya bağımlı olanlar', 'Bu dosyanın bağımlılıkları'],
    table: ['Bu tabloyu kullananlar', 'Bu tablonun bağımlılıkları']
  }[node.kind] || ['Bunu kullananlar', 'Bunun kullandıkları'];
  let subtitle = `${node.role === 'entity' ? 'Veri varlığı' : kind.label}${node.framework ? ` (${node.framework})` : ''}`;
  if (node.kind === 'column') {
    subtitle += `${node.columnType ? ` · ${node.columnType}` : ''}${node.primaryKey ? ' · birincil anahtar' : ''}`;
  }
  const where = top ? node.dir || (node.kind === 'table' ? 'veritabanı' : 'kök dizin') : node.file;

  return (
    <aside className="cm-details" aria-label="Seçili yapı">
      {onBack && (
        <button type="button" className="cm-back" onClick={onBack}>← Değişiklik etkisi raporuna dön</button>
      )}
      <header className="cm-details-head">
        <span className="cm-kind-badge cm-kind-lg" style={{ color: kind.color, background: kind.bg }}>{kind.short}</span>
        <div className="cm-details-title">
          <div className="cm-details-name cm-mono">{top ? node.fileName : node.qualname}</div>
          <div className="cm-details-path">
            {subtitle} · {node.kind === 'column' ? node.fileName : where} · {node.lang}
            {node.inferred ? ' · şeması bulunamadı, koddaki SQL\'den çıkarıldı' : ''}
          </div>
        </div>
        <button type="button" className="cm-icon-btn" onClick={onClose} aria-label="Kapat" title="Kapat (Esc)">
          <CloseIcon size={16} />
        </button>
      </header>

      <div className="cm-details-scroll">
        {impact && <ImpactSummary key={selectedId} model={model} impact={impact} node={node} onSelect={onSelect} />}
        <CodeView repoUrl={model.repoUrl} sha={model.snapshot?.commit_sha} node={node} />
        <Metrics node={node} thresholds={model.metrics?.thresholds} />

        <Relations
          model={model}
          title={incomingTitle}
          groups={groupByRelation(incoming, (e) => e.source)}
          inverse
          onSelect={onSelect}
        />
        <Relations
          model={model}
          title={outgoingTitle}
          groups={groupByRelation(outgoing, (e) => e.target)}
          onSelect={onSelect}
        />

        {members.length > 0 && (
          <div className="cm-detail-block">
            <h3>{node.kind === 'table' ? 'Kolonlar' : 'İçindekiler'} <span className="cm-muted">{members.length}</span></h3>
            <LinkList model={model} ids={members} onSelect={onSelect} />
          </div>
        )}
      </div>
    </aside>
  );
}
