import { useMemo, useState } from 'react';
import { HEALTH } from '../graph/health.js';
import { InfoTip } from './Help.jsx';
import { fmt } from '../format.js';
import { SearchIcon } from './icons.jsx';

/* Sayfalarda ortak yapı taşları: başlık, kart, özet sayı, etiket, sıralanabilir tablo. */


export function PageHeader({ eyebrow, title, children, actions }) {
  return (
    <header className="cm-page-head">
      <div>
        {eyebrow && <div className="cm-eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {children && <div className="cm-page-lead">{children}</div>}
      </div>
      {actions && <div className="cm-head-actions">{actions}</div>}
    </header>
  );
}

export function Card({ title, sub, help, aside, className = '', children }) {
  return (
    <section className={`cm-card ${className}`}>
      {(title || aside) && (
        <div className="cm-card-head">
          <div>
            {title && <h2>{title}{help && <InfoTip term={help} label={title} />}</h2>}
            {sub && <p className="cm-card-sub">{sub}</p>}
          </div>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

export function Pill({ status, tone, children }) {
  if (status) {
    const look = HEALTH[status];
    return (
      <span className="cm-pill" style={{ color: look.text, background: look.soft, borderColor: look.color }}>
        {children || look.label}
      </span>
    );
  }
  return <span className={`cm-pill is-${tone || 'muted'}`}>{children}</span>;
}

export function Kpi({ title, help, value, unit, pill, children }) {
  return (
    <section className="cm-card cm-kpi">
      <div className="cm-kpi-head">
        <h3>{title}{help && <InfoTip term={help} label={title} />}</h3>
        {pill}
      </div>
      <div className="cm-kpi-value">{value}{unit && <span className="cm-kpi-unit">{unit}</span>}</div>
      {children && <div className="cm-kpi-foot">{children}</div>}
    </section>
  );
}

/** Küçük sayı şeridi: tek satırda birkaç ölçü. */
export function StatStrip({ items }) {
  return (
    <dl className="cm-statstrip">
      {items.filter(Boolean).map(({ label, value, help, tone }) => (
        <div key={label} className={tone ? `is-${tone}` : ''}>
          <dt>{label}{help && <InfoTip term={help} label={label} />}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Segmented({ value, onChange, options }) {
  return (
    <div className="cm-seg" role="tablist">
      {options.map(({ key, label, count, color }) => (
        <button key={key} type="button" role="tab" aria-selected={value === key}
          className={value === key ? 'is-active' : ''} onClick={() => onChange(key)}>
          {color && <i className="cm-dot" style={{ background: color }} />}
          {label}
          {count !== undefined && <span className="cm-seg-count">{fmt(count)}</span>}
        </button>
      ))}
    </div>
  );
}

export function FilterInput({ value, onChange, placeholder }) {
  return (
    <label className="cm-filter">
      <SearchIcon size={14} />
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} spellCheck={false} />
    </label>
  );
}

/**
 * Sıralanabilir tablo. columns: [{ key, label, help, align, width, sort(row), render(row) }].
 * Başlığa tıklamak sıralar; ikinci tık yönü çevirir. Uzun listeler parça parça açılır.
 */
export function DataTable({ columns, rows, rowKey, onRow, initialSort, pageSize = 25, empty = 'Kayıt yok.' }) {
  const [sort, setSort] = useState(initialSort || { key: null, dir: 'desc' });
  const [limit, setLimit] = useState(pageSize);
  const sorted = useMemo(() => {
    const col = columns.find((c) => c.key === sort.key);
    if (!col?.sort) return rows;
    const dir = sort.dir === 'asc' ? 1 : -1;
    return [...rows].sort((a, b) => {
      const x = col.sort(a);
      const y = col.sort(b);
      if (typeof x === 'string') return dir * x.localeCompare(y, 'tr');
      return dir * (x - y);
    });
  }, [rows, columns, sort]);
  const shown = sorted.slice(0, limit);

  const toggle = (col) => {
    if (!col.sort) return;
    setSort((s) => (s.key === col.key ? { key: col.key, dir: s.dir === 'asc' ? 'desc' : 'asc' }
      : { key: col.key, dir: col.defaultDir || 'desc' }));
  };

  return (
    <div className="cm-table-wrap">
      <table className="cm-table">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} style={{ width: c.width, textAlign: c.align || 'left' }}
                aria-sort={sort.key === c.key ? (sort.dir === 'asc' ? 'ascending' : 'descending') : undefined}>
                {c.sort ? (
                  <button type="button" className={`cm-th-btn${sort.key === c.key ? ' is-sorted' : ''}`} onClick={() => toggle(c)}>
                    {c.label}
                    <span className="cm-sort-arrow" aria-hidden="true">
                      {sort.key === c.key ? (sort.dir === 'asc' ? '▲' : '▼') : '↕'}
                    </span>
                  </button>
                ) : c.label}
                {c.help && <InfoTip term={c.help} label={c.label} />}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shown.map((row) => (
            <tr key={rowKey(row)} className={onRow ? 'is-clickable' : ''} onClick={onRow ? () => onRow(row) : undefined}
              tabIndex={onRow ? 0 : undefined}
              onKeyDown={onRow ? (e) => { if (e.key === 'Enter') onRow(row); } : undefined}>
              {columns.map((c) => (
                <td key={c.key} style={{ textAlign: c.align || 'left' }}>{c.render ? c.render(row) : row[c.key]}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <p className="cm-empty-note cm-table-empty">{empty}</p>}
      {sorted.length > shown.length && (
        <div className="cm-table-more">
          <span className="cm-muted">{fmt(shown.length)} / {fmt(sorted.length)} gösteriliyor</span>
          <button type="button" className="cm-link-btn" onClick={() => setLimit((l) => l + pageSize * 2)}>Daha fazla göster</button>
        </div>
      )}
    </div>
  );
}

/** Dosya adı + klasörü (tabloda iki satır). */
export function FileCell({ name, dir, mono = true }) {
  return (
    <span className="cm-cell-file">
      <span className={mono ? 'cm-mono' : ''}>{name}</span>
      {dir !== undefined && <span className="cm-cell-sub">{dir || 'kök dizin'}</span>}
    </span>
  );
}
