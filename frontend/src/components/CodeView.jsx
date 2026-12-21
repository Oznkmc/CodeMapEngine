import { useEffect, useMemo, useState } from 'react';
import { fetchSource } from '../api.js';
import { InfoTip } from './Help.jsx';

/**
 * Seçilen yapının kaynak kodu, analiz edilen commit'ten.
 * Fonksiyon / sınıf: kendi satırları (çevresiyle birlikte) vurgulanır.
 * Dosya: baştan gösterilir. Uzun kod kısaltılır, "tamamını göster" ile açılır.
 */

const CONTEXT = 3;        // vurgulanan aralığın önünde / arkasında gösterilen satır
const MAX_LINES = 80;     // kısaltılmış görünümdeki en fazla satır

// Desteklenen dillerin anahtar sözcükleri (Python, JS/TS, Java, C#) tek kümede:
// basit vurgulama için yeterli, yanlış renklendirme zararsız.
const KEYWORDS = new Set(`
abstract and as async await break case catch class const continue def default del delete do elif else enum
export extends false final finally for from function global if implements import in instanceof interface is
lambda let namespace new nonlocal not null None or override package pass private protected public raise
readonly return sealed static super switch this throw throws True False true try type typeof using var
virtual void while with yield record struct internal get set val fun when object`.split(/\s+/).filter(Boolean));

const HASH_COMMENT = /\.(py|rb|sh|ya?ml|toml)$/i;

const TOKEN = /(\/\/.*$|#.*$|\/\*.*?(?:\*\/|$)|"(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?|`(?:[^`\\]|\\.)*`?|@[A-Za-z_]\w*|\b\d[\d_.]*[a-zA-Z]?\b|\b[A-Za-z_$][\w$]*\b)/g;

/** Bir satırı [metin, sınıf] parçalarına böler. ``state.block``: açık /* yorumu. */
function tokenize(line, hashComments, state) {
  const parts = [];
  let rest = line;
  if (state.block) {
    const end = rest.indexOf('*/');
    if (end < 0) return [[rest, 'c']];
    parts.push([rest.slice(0, end + 2), 'c']);
    rest = rest.slice(end + 2);
    state.block = false;
  }
  let last = 0;
  rest.replace(TOKEN, (match, _g, offset) => {
    if (offset < last) return match;
    let cls = null;
    if (match.startsWith('//')) cls = 'c';
    else if (match.startsWith('#')) cls = hashComments ? 'c' : null;
    else if (match.startsWith('/*')) {
      cls = 'c';
      if (!match.endsWith('*/') || match.length < 4) state.block = true;
    } else if (/^["'`]/.test(match)) cls = 's';
    else if (match.startsWith('@')) cls = 'a';
    else if (/^\d/.test(match)) cls = 'n';
    else if (KEYWORDS.has(match)) cls = 'k';
    else if (/^[A-Z]/.test(match)) cls = 't';
    if (!cls) return match;
    if (offset > last) parts.push([rest.slice(last, offset), null]);
    if (cls === 'c' && !match.startsWith('/*')) {
      parts.push([rest.slice(offset), 'c']);
      last = rest.length;
      return match;
    }
    parts.push([match, cls]);
    last = offset + match.length;
    return match;
  });
  if (last < rest.length) parts.push([rest.slice(last), null]);
  return parts;
}

const cache = new Map(); // repo|sha|yol -> Promise

function loadSource(repoUrl, sha, path) {
  const key = `${repoUrl}|${sha}|${path}`;
  if (!cache.has(key)) {
    const promise = fetchSource(repoUrl, sha, path);
    promise.catch(() => cache.delete(key)); // hata kalıcı olmasın: yeniden denenebilir
    cache.set(key, promise);
  }
  return cache.get(key);
}

export default function CodeView({ repoUrl, sha, node }) {
  const isFile = node.kind === 'file';
  const start = node.metrics?.line || 0;
  const end = node.metrics?.end_line || start;
  const hasRange = !isFile && start > 0;
  const canShow = repoUrl && sha && (isFile || hasRange);

  const [open, setOpen] = useState(!isFile);
  const [full, setFull] = useState(false);
  const [state, setState] = useState({ key: '', data: null, error: '' });
  const key = `${repoUrl}|${sha}|${node.file}`;

  useEffect(() => {
    if (!canShow || !open) return undefined;
    let cancelled = false;
    loadSource(repoUrl, sha, node.file)
      .then((data) => { if (!cancelled) setState({ key, data, error: '' }); })
      .catch((err) => { if (!cancelled) setState({ key, data: null, error: err.message }); });
    return () => { cancelled = true; };
  }, [canShow, open, repoUrl, sha, node.file, key]);

  const current = state.key === key ? state : { data: null, error: '' };
  const lines = useMemo(() => (current.data ? current.data.text.replace(/\r\n?/g, '\n').split('\n') : null),
    [current.data]);

  if (!canShow) return null;

  const hash = HASH_COMMENT.test(node.file);
  let from = 1;
  let to = lines ? lines.length : 0;
  if (lines && hasRange) {
    from = Math.max(1, start - CONTEXT);
    to = Math.min(lines.length, end + CONTEXT);
  }
  const total = to - from + 1;
  const cut = !full && total > MAX_LINES;
  const shownTo = cut ? from + MAX_LINES - 1 : to;

  let rows = null;
  if (lines) {
    // Blok yorum durumu, gösterilen ilk satırdan önceki satırlar da taranarak bulunur
    const tokState = { block: false };
    for (let i = 0; i < from - 1; i += 1) tokenize(lines[i], hash, tokState);
    rows = [];
    for (let n = from; n <= shownTo; n += 1) {
      const inRange = hasRange && n >= start && n <= end;
      rows.push(
        <div key={n} className={`cm-code-line${inRange ? ' is-hl' : ''}`}>
          <span className="cm-code-no">{n}</span>
          <span className="cm-code-text">
            {tokenize(lines[n - 1], hash, tokState).map(([text, cls], i) => (
              cls ? <span key={i} className={`tk-${cls}`}>{text}</span> : text
            ))}
            {'\n'}
          </span>
        </div>
      );
    }
  }

  const githubUrl = current.data?.html_url
    && `${current.data.html_url}${hasRange ? `#L${start}-L${end}` : ''}`;

  return (
    <div className="cm-detail-block">
      <div className="cm-code-head">
        <h3>
          Kod
          <InfoTip text={'Bu yapının kaynak kodu, analiz edilen commit\'ten. Vurgulu satırlar seçilen yapıya ait; üstteki ve alttaki birkaç satır bağlam için gösterilir.'} />
          {hasRange && <span className="cm-muted"> satır {start}–{end}</span>}
        </h3>
        {isFile && (
          <button type="button" className="cm-link-btn" onClick={() => setOpen((v) => !v)}>
            {open ? 'Gizle' : 'Dosyanın kodunu göster'}
          </button>
        )}
        {open && githubUrl && (
          <a className="cm-link-btn" href={githubUrl} target="_blank" rel="noreferrer">GitHub'da aç ↗</a>
        )}
      </div>
      {open && current.error && <div className="cm-error" role="alert">{current.error}</div>}
      {open && !current.error && !lines && <div className="cm-code-loading">Kod yükleniyor…</div>}
      {open && rows && (
        <>
          <pre className="cm-code" tabIndex={0} aria-label={`${node.file} kaynak kodu`}>{rows}</pre>
          {cut && (
            <button type="button" className="cm-link-btn cm-code-more" onClick={() => setFull(true)}>
              Tamamını göster ({total - MAX_LINES} satır daha)
            </button>
          )}
        </>
      )}
    </div>
  );
}
