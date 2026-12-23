import { useMemo, useState } from 'react';
import { reportUrl } from '../api.js';
import { CloseIcon, DownloadIcon, ZapIcon } from './icons.jsx';

const RISK_LABEL = { high: 'Yüksek', medium: 'Orta', low: 'Düşük' };
const CHANGE_LABEL = { added: 'eklendi', modified: 'değişti', deleted: 'silindi' };
const STATUS_LABEL = { added: 'eklendi', modified: 'değişti', deleted: 'silindi', renamed: 'yeniden adlandırıldı' };
const LIST_LIMIT = 60;

const short = (sha) => (sha || '').slice(0, 8);
const nameOf = (id) => {
  const i = id.indexOf('::');
  return i < 0 ? id.slice(id.lastIndexOf('/') + 1) : id.slice(i + 2);
};
const fileOf = (id) => {
  const i = id.indexOf('::');
  return i < 0 ? id : id.slice(0, i);
};

/**
 * Birleşik diff'i yan yana satırlara çevirir. Bir bloktaki silinen ve
 * eklenen satırlar sırayla eşlenir; fazlası karşı tarafta boş kalır.
 */
function sideBySide(patch) {
  const rows = [];
  let oldNo = 0;
  let newNo = 0;
  let dels = [];
  let adds = [];
  const flush = () => {
    for (let i = 0; i < Math.max(dels.length, adds.length); i += 1) {
      rows.push({ type: 'change', old: dels[i] ?? null, new: adds[i] ?? null });
    }
    dels = [];
    adds = [];
  };
  (patch || '').split('\n').forEach((line) => {
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$/.exec(line);
    if (hunk) {
      flush();
      oldNo = Number(hunk[1]);
      newNo = Number(hunk[2]);
      rows.push({ type: 'hunk', text: line });
      return;
    }
    if (!rows.length) return; // başlık satırları (diff --git, ---, +++)
    if (line.startsWith('-')) dels.push({ no: oldNo++, text: line.slice(1) });
    else if (line.startsWith('+')) adds.push({ no: newNo++, text: line.slice(1) });
    else if (line.startsWith(' ')) {
      flush();
      rows.push({ type: 'same', old: { no: oldNo++, text: line.slice(1) }, new: { no: newNo++, text: line.slice(1) } });
    } else if (line.startsWith('\\')) {
      flush();
      rows.push({ type: 'hunk', text: line.slice(1).trim() });
    }
  });
  flush();
  return rows;
}

function DiffView({ patch }) {
  const rows = useMemo(() => sideBySide(patch), [patch]);
  if (!patch) return <p className="cm-muted cm-empty-line">Bu dosyanın farkı gösterilemiyor (ikili ya da çok büyük).</p>;
  const cell = (side, cls) => (
    <>
      <td className="ln">{side?.no ?? ''}</td>
      <td className={side ? cls : ''} title={side?.text}>{side?.text ?? ''}</td>
    </>
  );
  return (
    <div className="cm-diff">
      <table>
        <colgroup><col style={{ width: 34 }} /><col /><col style={{ width: 34 }} /><col /></colgroup>
        <tbody>
          {rows.map((r, i) => (r.type === 'hunk' ? (
            <tr key={i} className="hunk"><td colSpan={4}>{r.text}</td></tr>
          ) : (
            <tr key={i}>
              {cell(r.old, r.type === 'change' ? 'del' : '')}
              {cell(r.new, r.type === 'change' ? 'add' : '')}
            </tr>
          )))}
        </tbody>
      </table>
    </div>
  );
}

function Item({ id, model, onSelect, children, title }) {
  const inMap = model?.nodes.has(id);
  return (
    <button
      type="button"
      className="cm-link"
      onClick={() => inMap && onSelect(id)}
      title={inMap ? title || id : `${id} (haritada yok: başka commit'e ait)`}
      style={inMap ? undefined : { cursor: 'default' }}
    >
      <span className="cm-link-text">
        <span className="cm-mono">{nameOf(id)}</span>
        <span className="cm-link-meta">{fileOf(id)}</span>
        {children}
      </span>
    </button>
  );
}

function Limited({ items, render }) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, LIST_LIMIT);
  return (
    <>
      <ul className="cm-links">{shown.map(render)}</ul>
      {items.length > shown.length && (
        <button type="button" className="cm-more" onClick={() => setAll(true)}>
          {items.length - shown.length} tane daha göster
        </button>
      )}
    </>
  );
}

const TABS = [
  ['affected', 'Etkilenenler'],
  ['changed', 'Değişenler'],
  ['tests', 'Testler'],
  ['diff', 'Fark']
];

export default function ImpactReport({ report, model, accuracy, onSelect, onClose }) {
  const [tab, setTab] = useState('affected');
  const [file, setFile] = useState(() => report.files[0]?.new_path || report.files[0]?.old_path || null);
  const s = report.summary;
  const missing = report.affected.filter((a) => !model?.nodes.has(a.id)).length;
  const source = report.pr !== null && report.pr !== undefined ? `PR #${report.pr}` : 'Commit karşılaştırması';
  const patchOf = (path) => report.files.find((f) => (f.new_path || f.old_path) === path)?.patch;

  return (
    <aside className="cm-details cm-report" aria-label="Değişiklik etkisi raporu">
      <header className="cm-details-head">
        <span className="cm-kind-badge cm-kind-lg" style={{ color: '#912018', background: '#fee4e2' }}><ZapIcon size={16} /></span>
        <div className="cm-details-title">
          <div className="cm-details-name">Değişiklik etkisi</div>
          <div className="cm-details-path">
            {source} · <span className="cm-mono">{short(report.base)}</span> → <span className="cm-mono">{short(report.head)}</span>
          </div>
        </div>
        {onClose && (
          <button type="button" className="cm-icon-btn" onClick={onClose} aria-label="Kapat" title="Raporu kapat">
            <CloseIcon size={16} />
          </button>
        )}
      </header>

      <div className="cm-details-scroll">
        <div className="cm-detail-block">
          <dl className="cm-report-summary cm-metrics">
            {[
              ['Değişen sembol', s.changed_symbols, false],
              ['Etkilenen', s.affected, false],
              ['Çalıştırılacak test', s.tests, false],
              ['Yüksek risk', s.risk.high, s.risk.high > 0],
              ['Orta risk', s.risk.medium, false],
              ['Düşük risk', s.risk.low, false],
              ['Uç nokta', s.endpoints, false],
              ['Kırılan sözleşme', s.breaking_contracts, s.breaking_contracts > 0],
              ['Değişen dosya', s.changed_files, false]
            ].map(([label, value, warn]) => (
              <div key={label} className={`cm-metric${warn ? ' is-warn' : ''}`}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {accuracy?.calibration?.high?.precision != null && (
            <p className="cm-hint cm-report-confidence">
              Bu repoda geçmişle ölçüldü: yüksek riskli tahminlerin
              {' '}%{(accuracy.calibration.high.precision * 100).toFixed(1).replace('.', ',')}'i,
              düşük risklilerin %{(accuracy.calibration.low.precision * 100).toFixed(1).replace('.', ',')}'i
              aynı commit'te gerçekten değişti.
            </p>
          )}
          <div className="cm-btn-row">
            <a className="cm-btn-ghost" href={reportUrl(report.jobId, 'html')} target="_blank" rel="noreferrer">
              <DownloadIcon size={14} /> HTML rapor
            </a>
            <a className="cm-btn-ghost" href={reportUrl(report.jobId, 'json')}>
              <DownloadIcon size={14} /> JSON
            </a>
          </div>
          {missing > 0 && (
            <p className="cm-hint cm-hint-small">
              {missing} etkilenen yapı haritada yok: harita reponun son analizini gösteriyor, rapor ise
              {' '}{short(report.head)} commit'ine ait.
            </p>
          )}
        </div>

        {report.contracts.length > 0 && (
          <div className="cm-detail-block">
            <h3>Kırılan API sözleşmeleri</h3>
            {report.contracts.map((c) => (
              <div key={`${c.method} ${c.path}`} className="cm-contract">
                <div><span className="cm-mono">{c.method} {c.path}</span> · {c.change === 'removed' ? 'kaldırıldı' : 'imza değişti'}</div>
                <div className="cm-muted">{c.detail}</div>
                <ul className="cm-links">
                  {c.clients.map((id) => (
                    <li key={id}><Item id={id} model={model} onSelect={onSelect} /></li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}

        <div className="cm-detail-block">
          <div className="cm-tabs" role="tablist">
            {TABS.map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={tab === key}
                className={`cm-tab${tab === key ? ' is-active' : ''}`} onClick={() => setTab(key)}>
                {label}
              </button>
            ))}
          </div>

          {tab === 'affected' && (report.affected.length ? (
            <Limited items={report.affected} render={(a) => (
              <li key={a.id}>
                <Item id={a.id} model={model} onSelect={onSelect}
                  title={`Skor ${a.score} · uzaklık ${a.distance} · ${a.relation}`}>
                  <span className="cm-chain">{(a.chain || []).slice(1).map(nameOf).join(' → ')}</span>
                </Item>
                <div className="cm-risk-row" style={{ margin: '0 0 6px 6px' }}>
                  <span className={`cm-risk risk-${a.risk}`}>{RISK_LABEL[a.risk]} · {a.score.toFixed(2)}</span>
                  {a.breaking && <span className="cm-tag is-breaking">kırılır</span>}
                  <span className="cm-tag">{a.distance}. derece</span>
                </div>
              </li>
            )} />
          ) : <p className="cm-muted cm-empty-line">Başka hiçbir yapı etkilenmiyor.</p>)}

          {tab === 'changed' && (report.changed.length ? (
            <Limited items={report.changed} render={(c) => (
              <li key={c.id}>
                <Item id={c.id} model={model} onSelect={onSelect}>
                  <span className="cm-chain">{c.node_type} · {CHANGE_LABEL[c.change]}</span>
                </Item>
              </li>
            )} />
          ) : <p className="cm-muted cm-empty-line">Kod sembolü değişmedi.</p>)}

          {tab === 'tests' && (report.tests.length ? (
            <>
              <p className="cm-hint">Değişiklikten etkilenen ve yeniden çalıştırılması gereken testler.</p>
              <Limited items={report.tests} render={(id) => (
                <li key={id}><Item id={id} model={model} onSelect={onSelect} /></li>
              )} />
            </>
          ) : <p className="cm-muted cm-empty-line">Etkilenen test bulunamadı.</p>)}

          {tab === 'diff' && (
            <>
              <div className="cm-diff-files">
                {report.files.map((f) => {
                  const path = f.new_path || f.old_path;
                  return (
                    <button key={path} type="button" className={`cm-diff-file${file === path ? ' is-active' : ''}`}
                      onClick={() => setFile(path)} title={path}>
                      <span className="cm-link-text">
                        <span className="cm-mono">{path.slice(path.lastIndexOf('/') + 1)}</span>
                        <span className="cm-link-meta">{path.slice(0, path.lastIndexOf('/'))}</span>
                      </span>
                      <span className="cm-tag">{STATUS_LABEL[f.status] || f.status}</span>
                    </button>
                  );
                })}
              </div>
              {file && <DiffView patch={patchOf(file)} />}
            </>
          )}
        </div>

        {(report.endpoints.length > 0 || report.touched_tables.length > 0) && (
          <div className="cm-detail-block">
            {report.endpoints.length > 0 && (
              <>
                <h3>Etkilenen uç noktalar <span className="cm-muted">{report.endpoints.length}</span></h3>
                <ul className="cm-links">
                  {report.endpoints.slice(0, 20).map((e) => (
                    <li key={e.id}>
                      <Item id={e.id} model={model} onSelect={onSelect}>
                        <span className="cm-chain">{RISK_LABEL[e.risk]} risk · {e.score.toFixed(2)}</span>
                      </Item>
                    </li>
                  ))}
                </ul>
              </>
            )}
            {report.touched_tables.length > 0 && (
              <>
                <h3 style={{ marginTop: 12 }}>Dokunulan tablolar</h3>
                <ul className="cm-links">
                  {report.touched_tables.map((t) => (
                    <li key={`${t.table}|${t.by}`}>
                      <Item id={t.table} model={model} onSelect={onSelect}>
                        <span className="cm-chain">{t.mode === 'write' ? 'yazan' : 'okuyan'}: {nameOf(t.by)}</span>
                      </Item>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}

        {report.architecture_drift?.summary && (
          <div className="cm-detail-block">
            <h3>Mimari sapma</h3>
            <p className="cm-hint">
              Kural ihlali {report.architecture_drift.summary.before} → {report.architecture_drift.summary.after}
              {' '}({report.architecture_drift.summary.introduced} yeni, {report.architecture_drift.summary.resolved} giderilen).
            </p>
            <ul className="cm-links">
              {report.architecture_drift.introduced.map((v) => (
                <li key={`${v.source}|${v.target}`}>
                  <Item id={v.source} model={model} onSelect={onSelect}>
                    <span className="cm-chain">→ {v.target} · {v.rule}</span>
                  </Item>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </aside>
  );
}
