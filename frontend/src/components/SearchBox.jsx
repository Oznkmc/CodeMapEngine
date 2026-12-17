import { useId, useMemo, useRef, useState } from 'react';
import { KINDS } from '../theme.js';
import { isTopLevel } from '../graph/model.js';
import { SearchIcon } from './icons.jsx';

const MAX_RESULTS = 8;

function search(model, query) {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  const scored = [];
  model.nodes.forEach((n) => {
    const name = n.name.toLowerCase();
    const full = (isTopLevel(n) ? n.file : `${n.file} ${n.qualname}`).toLowerCase();
    let score;
    if (name === q) score = 0;
    else if (name.startsWith(q)) score = 1;
    else if (name.includes(q)) score = 2;
    else if (full.includes(q)) score = 3;
    else return;
    scored.push([score, n.qualname.length, n]);
  });
  scored.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2].id.localeCompare(b[2].id));
  return scored.slice(0, MAX_RESULTS).map((s) => s[2]);
}

export default function SearchBox({ model, onPick }) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const inputRef = useRef(null);
  const listId = useId();

  const results = useMemo(() => (model ? search(model, query) : []), [model, query]);

  const pick = (node) => {
    onPick(node.id);
    setQuery('');
    setOpen(false);
    inputRef.current?.blur();
  };

  const onKeyDown = (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((i) => Math.min(i + 1, results.length - 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === 'Enter' && results[active]) {
      e.preventDefault();
      pick(results[active]);
    } else if (e.key === 'Escape') {
      setOpen(false);
      inputRef.current?.blur();
    }
  };

  const showList = open && query.trim() !== '';

  return (
    <div className="cm-search">
      <SearchIcon size={16} className="cm-search-icon" />
      <input
        ref={inputRef}
        type="search"
        className="cm-search-input"
        placeholder={model ? 'Dosya, sınıf ya da fonksiyon ara…' : 'Önce bir repo analiz edin'}
        disabled={!model}
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setActive(0);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onKeyDown={onKeyDown}
        role="combobox"
        aria-expanded={showList}
        aria-controls={listId}
        aria-autocomplete="list"
        spellCheck={false}
      />
      {showList && (
        <ul className="cm-search-list" id={listId} role="listbox">
          {results.length === 0 && <li className="cm-search-empty">Sonuç yok</li>}
          {results.map((n, i) => {
            const kind = KINDS[n.kind] || KINDS.unknown;
            return (
              <li
                key={n.id}
                role="option"
                aria-selected={i === active}
                className={i === active ? 'is-active' : ''}
                onMouseDown={(e) => {
                  e.preventDefault();
                  pick(n);
                }}
                onMouseEnter={() => setActive(i)}
              >
                <span className="cm-kind-badge" style={{ color: kind.color, background: kind.bg }}>{kind.short}</span>
                <span className="cm-mono">{isTopLevel(n) ? n.fileName : n.qualname}</span>
                <span className="cm-search-meta">{isTopLevel(n) ? n.dir : n.fileName}</span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
