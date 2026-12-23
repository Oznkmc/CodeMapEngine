import { useMemo, useState } from 'react';
import { buildGroups } from '../../graph/view.js';
import { KINDS, methodColor } from '../../theme.js';
import { Card, DataTable, FileCell, FilterInput, PageHeader, Pill, Segmented, StatStrip } from '../ui.jsx';
import { fmt, pct } from '../../format.js';

const MATRIX_LIMIT = 12;
const short = (label) => label.slice(label.lastIndexOf('/') + 1) || label;

/** Dosya -> servis (ortak önekten sonraki ilk klasör; Train Ticket'ta her mikroservis). */
function serviceIndex(model) {
  const { groups, groupOf } = buildGroups(model, 'folder');
  return (fileId) => {
    const g = groupOf.get(fileId);
    return g ? short(groups.get(g).label) : 'kök';
  };
}

/**
 * Isı matrisi: satır kaynak, sütun hedef, hücre bağlantı sayısı. Çok satır
 * varsa en yoğun olanlar gösterilir. Hücreye gelince ayrıntı görünür.
 */
function Matrix({ pairs, rowLabel, colLabel, color = '#4F46E5', colMono = false }) {
  const [hover, setHover] = useState(null);
  const total = (key, side) => pairs.filter((p) => p[side] === key).reduce((s, p) => s + p.count, 0);
  const rowsAll = [...new Set(pairs.map((p) => p.from))].sort((a, b) => total(b, 'from') - total(a, 'from'));
  const colsAll = [...new Set(pairs.map((p) => p.to))].sort((a, b) => total(b, 'to') - total(a, 'to'));
  const rows = rowsAll.slice(0, MATRIX_LIMIT);
  const cols = colsAll.slice(0, MATRIX_LIMIT);
  const cell = new Map(pairs.map((p) => [`${p.from}|${p.to}`, p]));
  const max = Math.max(1, ...pairs.map((p) => p.count));
  return (
    <div className="cm-matrix-wrap">
      <div className="cm-matrix" style={{ gridTemplateColumns: `minmax(110px, 160px) repeat(${cols.length}, minmax(34px, 64px))` }}>
        <div className="cm-matrix-corner"><span>{rowLabel} ↓</span><span>{colLabel} →</span></div>
        {cols.map((c) => <div key={c} className={`cm-matrix-col${colMono ? ' cm-mono' : ''}`} title={c}><span>{c}</span></div>)}
        {rows.map((r) => (
          <MatrixRow key={r} r={r} cols={cols} cell={cell} max={max} color={color} hover={hover} setHover={setHover} />
        ))}
      </div>
      <div className="cm-matrix-caption">
        {hover ? <><strong>{hover.from}</strong> → <strong>{hover.to}</strong>: {hover.count} bağlantı
          {hover.detail ? ` (${hover.detail})` : ''}</> : 'Koyu hücre = yoğun bağ. Hücrenin üzerine gelin.'}
        {(rowsAll.length > rows.length || colsAll.length > cols.length) && (
          <span className="cm-muted"> · En yoğun {rows.length}×{cols.length} gösteriliyor</span>
        )}
      </div>
    </div>
  );
}

function MatrixRow({ r, cols, cell, max, color, hover, setHover }) {
  return (
    <>
      <div className="cm-matrix-row" title={r}>{r}</div>
      {cols.map((c) => {
        const p = cell.get(`${r}|${c}`);
        const a = p ? 0.15 + 0.85 * (p.count / max) : 0;
        return (
          <div key={c} className={`cm-matrix-cell${p ? ' has-value' : ''}${hover === p && p ? ' is-hover' : ''}`}
            style={p ? { background: `color-mix(in srgb, ${color} ${Math.round(a * 100)}%, white)`,
              color: a > 0.55 ? '#fff' : 'var(--text)' } : undefined}
            onMouseEnter={() => p && setHover(p)} onMouseLeave={() => setHover(null)}>
            {p ? p.count : ''}
          </div>
        );
      })}
    </>
  );
}

const Method = ({ m }) => <span className="cm-method" style={{ color: methodColor(m), borderColor: methodColor(m) }}>{m}</span>;

export default function LinksPage({ model, onSelect }) {
  const [method, setMethod] = useState('all');
  const [query, setQuery] = useState('');
  const api = model.api?.stats || {};
  const db = model.database?.stats || {};

  const data = useMemo(() => {
    const serviceOf = serviceIndex(model);
    const endpoints = [];
    const calls = [];
    const tables = [];
    model.nodes.forEach((n) => {
      if (n.kind === 'endpoint') {
        const handlers = model.outgoing.get(n.id).filter((e) => e.relation === 'handled_by').map((e) => e.target);
        const callers = new Set(model.incoming.get(n.id).filter((e) => e.relation === 'calls_api').map((e) => e.source));
        endpoints.push({ id: n.id, method: n.method, path: n.path, file: n.fileName, dir: n.dir,
          service: serviceOf(n.file), handler: handlers[0] ? model.nodes.get(handlers[0])?.qualname : '', callers: callers.size });
      } else if (n.kind === 'table') {
        const inc = model.incoming.get(n.id);
        const who = (rel) => inc.filter((e) => e.relation === rel).map((e) => e.source);
        tables.push({ id: n.id, name: n.name, store: n.store, inferred: n.inferred,
          columns: model.files.get(n.id).length - 1, writers: who('writes_table'), readers: who('reads_table'),
          entities: who('maps_to').map((id) => model.nodes.get(id)?.name).filter(Boolean) });
      }
    });
    model.edges.forEach((e) => {
      if (e.relation !== 'calls_api') return;
      const src = model.nodes.get(e.source);
      const dst = model.nodes.get(e.target);
      calls.push({ id: `${e.source}|${e.target}`, source: e.source, target: e.target,
        caller: src.qualname, callerFile: src.fileName, from: serviceOf(src.file), to: serviceOf(dst.file),
        method: dst.method, path: dst.path });
    });
    const group = (list, key) => {
      const m = new Map();
      list.forEach((x) => {
        const k = key(x);
        if (!m.has(k.id)) m.set(k.id, { ...k, count: 0 });
        m.get(k.id).count += 1;
      });
      return Array.from(m.values());
    };
    const servicePairs = group(calls, (c) => ({ id: `${c.from}|${c.to}`, from: c.from, to: c.to }));
    const tableAccess = [];
    tables.forEach((t) => {
      const touch = (ids, mode) => ids.forEach((id) => tableAccess.push({ service: serviceOf(model.nodes.get(id).file), table: t.name, mode }));
      touch(t.writers, 'yazma');
      touch(t.readers, 'okuma');
    });
    const tablePairs = group(tableAccess, (a) => ({ id: `${a.service}|${a.table}`, from: a.service, to: a.table }));
    tablePairs.forEach((p) => {
      const w = tableAccess.filter((a) => a.service === p.from && a.table === p.to && a.mode === 'yazma').length;
      p.detail = `${w} yazma, ${p.count - w} okuma`;
    });
    return { endpoints, calls, tables, servicePairs, tablePairs };
  }, [model]);

  if (!data.endpoints.length && !data.tables.length) {
    return (
      <div className="cm-page">
        <PageHeader eyebrow="API ve veri" title="Servisler arası bağlar" />
        <Card><p className="cm-empty-note">Bu projede HTTP uç noktası ya da veritabanı tablosu bulunamadı.</p></Card>
      </div>
    );
  }

  const methods = [...new Set(data.endpoints.map((e) => e.method))].sort();
  const q = query.trim().toLowerCase();
  const endpoints = data.endpoints.filter((e) => (method === 'all' || e.method === method)
    && (!q || `${e.path} ${e.file} ${e.service}`.toLowerCase().includes(q)));
  const matched = api.client_calls ? api.matched_calls / api.client_calls : 0;
  const services = new Set([...data.servicePairs.flatMap((p) => [p.from, p.to])]);

  return (
    <div className="cm-page">
      <PageHeader eyebrow="API ve veri" title="Servisler nasıl konuşuyor?">
        CodeMap ön yüzdeki ve servislerdeki HTTP isteklerini, karşılarındaki uç noktaya bağlar; kodun hangi
        veritabanı tablosuna yazıp hangisinden okuduğunu çıkarır. Diller arası bu bağlar, sıradan bağımlılık
        araçlarının göremediği etkiyi görünür kılar.
      </PageHeader>

      <StatStrip items={[
        { label: 'Uç nokta', value: fmt(api.endpoints), help: 'endpoint' },
        { label: 'İstemci çağrısı', value: fmt(api.client_calls), help: 'client_call' },
        { label: 'Uç noktaya bağlanan', value: api.client_calls ? pct(matched) : '—', tone: api.client_calls ? (matched >= 0.8 ? 'good' : 'warn') : undefined },
        { label: 'Konuşan servis', value: fmt(services.size) },
        { label: 'Tablo', value: fmt(db.tables), help: 'table' },
        { label: 'Varlık sınıfı', value: fmt(db.mapped_entities), help: 'entity' },
        { label: 'Yazma / okuma', value: db.tables ? `${fmt(db.writes)} / ${fmt(db.reads)}` : '—' }
      ]} />

      <div className="cm-grid-2">
        {data.servicePairs.length > 0 && (
          <Card title="Servis bağımlılık matrisi" sub="Hangi servis hangisinin API'sini kaç yerden çağırıyor?">
            <Matrix pairs={data.servicePairs} rowLabel="Çağıran" colLabel="Sağlayan" color="#059669" />
          </Card>
        )}
        {data.tablePairs.length > 0 && (
          <Card title="Veri erişim matrisi" sub="Hangi servis hangi tabloya dokunuyor? (yazma + okuma)">
            <Matrix pairs={data.tablePairs} rowLabel="Servis" colLabel="Tablo" color="#BE185D" colMono />
          </Card>
        )}
      </div>

      {data.endpoints.length > 0 && (
        <Card title="Uç noktalar" help="endpoint" className="cm-card-table"
          sub="Satıra tıklayınca uç nokta haritada açılır; kimin çağırdığı ve neyin etkilendiği görünür."
          aside={<FilterInput value={query} onChange={setQuery} placeholder="Yol, dosya ya da servis ara…" />}>
          <Segmented value={method} onChange={setMethod} options={[
            { key: 'all', label: 'Tümü', count: data.endpoints.length },
            ...methods.map((m) => ({ key: m, label: m, count: data.endpoints.filter((e) => e.method === m).length, color: methodColor(m) }))
          ]} />
          <DataTable key={method} rows={endpoints} rowKey={(r) => r.id} onRow={(r) => onSelect(r.id)}
            initialSort={{ key: 'callers', dir: 'desc' }} empty="Filtreye uyan uç nokta yok."
            columns={[
              { key: 'method', label: 'Yöntem', width: 90, sort: (r) => r.method, defaultDir: 'asc', render: (r) => <Method m={r.method} /> },
              { key: 'path', label: 'Yol', sort: (r) => r.path, defaultDir: 'asc', render: (r) => <span className="cm-mono">{r.path}</span> },
              { key: 'handler', label: 'İşleyici', render: (r) => <FileCell name={r.handler || r.file} dir={r.file} /> },
              { key: 'service', label: 'Servis', width: 150, sort: (r) => r.service, defaultDir: 'asc',
                render: (r) => <Pill tone="muted">{r.service}</Pill> },
              { key: 'callers', label: 'Çağıran', help: 'client_call', width: 96, align: 'right', sort: (r) => r.callers,
                render: (r) => (r.callers ? <strong>{r.callers}</strong> : <span className="cm-muted">dışarıdan</span>) }
            ]} />
        </Card>
      )}

      {data.calls.length > 0 && (
        <Card title="Diller arası çağrılar" help="client_call" className="cm-card-table"
          sub="İstemci kodundaki her HTTP isteği ve bağlandığı uç nokta.">
          <DataTable rows={data.calls} rowKey={(r) => r.id} onRow={(r) => onSelect(r.source)} pageSize={15}
            initialSort={{ key: 'from', dir: 'asc' }}
            columns={[
              { key: 'caller', label: 'Çağıran', sort: (r) => r.caller, defaultDir: 'asc', render: (r) => <FileCell name={r.caller} dir={r.callerFile} /> },
              { key: 'from', label: 'Servis', width: 140, sort: (r) => r.from, defaultDir: 'asc', render: (r) => <Pill tone="muted">{r.from}</Pill> },
              { key: 'arrow', label: '', width: 28, render: () => <span className="cm-muted">→</span> },
              { key: 'path', label: 'Uç nokta', sort: (r) => r.path, defaultDir: 'asc',
                render: (r) => <span className="cm-endpoint-cell"><Method m={r.method} /><span className="cm-mono">{r.path}</span></span> },
              { key: 'to', label: 'Hedef servis', width: 140, sort: (r) => r.to, defaultDir: 'asc', render: (r) => <Pill tone="muted">{r.to}</Pill> }
            ]} />
        </Card>
      )}

      {data.tables.length > 0 && (
        <Card title="Veritabanı tabloları" help="table" className="cm-card-table"
          sub="Şemadan ya da varlık sınıflarından çıkarılan tablolar; kim yazıyor, kim okuyor.">
          <DataTable rows={data.tables} rowKey={(r) => r.id} onRow={(r) => onSelect(r.id)} pageSize={15}
            initialSort={{ key: 'access', dir: 'desc' }}
            columns={[
              { key: 'name', label: 'Tablo', sort: (r) => r.name, defaultDir: 'asc',
                render: (r) => (
                  <span className="cm-endpoint-cell">
                    <span className="cm-kind-badge" style={{ color: KINDS.table.color, background: KINDS.table.bg }}>{KINDS.table.short}</span>
                    <span className="cm-mono">{r.name}</span>
                    {r.inferred && <Pill tone="muted">çıkarım</Pill>}
                  </span>
                ) },
              { key: 'entities', label: 'Eşlenen sınıf', help: 'entity', render: (r) => <span className="cm-mono cm-cell-sub">{r.entities.join(', ') || '—'}</span> },
              { key: 'columns', label: 'Kolon', width: 80, align: 'right', sort: (r) => r.columns },
              { key: 'writers', label: 'Yazan', width: 80, align: 'right', sort: (r) => r.writers.length, render: (r) => r.writers.length || '—' },
              { key: 'readers', label: 'Okuyan', width: 80, align: 'right', sort: (r) => r.readers.length, render: (r) => r.readers.length || '—' },
              { key: 'access', label: 'Toplam erişim', width: 120, align: 'right', sort: (r) => r.writers.length + r.readers.length,
                render: (r) => <strong>{r.writers.length + r.readers.length}</strong> }
            ]} />
        </Card>
      )}
    </div>
  );
}
