import { useState } from 'react';
import { isTopLevel } from '../graph/model.js';
import { KINDS, relationInfo } from '../theme.js';
import { CloseIcon, ZapIcon } from './icons.jsx';

const LIST_LIMIT = 40;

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

function LinkList({ model, ids, onSelect, empty }) {
  const [showAll, setShowAll] = useState(false);
  if (!ids.length) return <p className="cm-muted cm-empty-line">{empty}</p>;
  const shown = showAll ? ids : ids.slice(0, LIST_LIMIT);
  return (
    <>
      <ul className="cm-links">
        {shown.map((id) => (
          <li key={id}><NodeLink model={model} id={id} onSelect={onSelect} /></li>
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
  const byDistance = new Map();
  impact.distance.forEach((d, id) => {
    if (!byDistance.has(d)) byDistance.set(d, []);
    byDistance.get(d).push(id);
  });
  const levels = Array.from(byDistance.keys()).sort((a, b) => a - b);
  const direct = byDistance.get(1)?.length || 0;
  const total = impact.distance.size;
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
      {levels.map((d) => (
        <div key={d} className="cm-rel-group">
          <div className="cm-rel-title">
            <span className="cm-level">{d}</span>
            {d === 1 ? 'Doğrudan etkilenenler' : `${d}. derece`}
            <span className="cm-muted">{byDistance.get(d).length}</span>
          </div>
          <LinkList model={model} ids={byDistance.get(d).sort()} onSelect={onSelect} />
        </div>
      ))}
    </div>
  );
}

export default function DetailsPanel({ model, selectedId, impact, onSelect, onClose }) {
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
        {impact && <ImpactSummary model={model} impact={impact} node={node} onSelect={onSelect} />}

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
