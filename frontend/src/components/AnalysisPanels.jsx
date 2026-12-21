import { useEffect, useState } from 'react';
import { listQueries, listSnapshots, measureAccuracy, runQuery } from '../api.js';
import { InfoTip, Section } from './Help.jsx';

const shortSha = (sha) => (sha || '').slice(0, 8);
const when = (iso) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'short' });
};

/**
 * İki commit'i ya da bir PR'ı karşılaştırma formu ve reponun kayıtlı
 * analizleri (geçmiş). Geçmişteki bir commit "temel" olarak seçilebilir.
 */
export function ChangeImpact({ repoUrl, snapshotSha, onCompare, busy, error, hasReport, onShowReport }) {
  const [mode, setMode] = useState('commit');
  const [base, setBase] = useState('HEAD~1');
  const [head, setHead] = useState('');
  const [pr, setPr] = useState('');
  const [snapshots, setSnapshots] = useState([]);

  useEffect(() => {
    if (!repoUrl) return undefined;
    let cancelled = false;
    listSnapshots(repoUrl)
      .then((data) => { if (!cancelled) setSnapshots(data.snapshots || []); })
      .catch(() => { if (!cancelled) setSnapshots([]); });
    return () => { cancelled = true; };
  }, [repoUrl, snapshotSha, busy]);

  const submit = (e) => {
    e.preventDefault();
    if (mode === 'pr') onCompare({ pr: pr.trim() });
    else onCompare({ base: base.trim(), head: head.trim() });
  };
  const valid = mode === 'pr' ? /^\d+$/.test(pr.trim()) : base.trim().length > 0;

  return (
    <Section
      title="Değişiklik etkisi"
      help="impact"
      intro="İki sürümü karşılaştırın: CodeMap değişen satırları bulur, bunlardan etkilenen yapıları risk sırasıyla listeler."
      aside={hasReport && (
        <button type="button" className="cm-link-btn" onClick={onShowReport}>Raporu göster</button>
      )}
    >
      <form className="cm-form" onSubmit={submit}>
        <div className="cm-segment" role="tablist">
          <button type="button" className={mode === 'commit' ? 'is-active' : ''} onClick={() => setMode('commit')}>
            İki commit
          </button>
          <button type="button" className={mode === 'pr' ? 'is-active' : ''} onClick={() => setMode('pr')}>
            Pull request
          </button>
        </div>
        {mode === 'commit' ? (
          <div className="cm-field-row">
            <div>
              <label className="cm-label" htmlFor="impact-base">Eski sürüm<InfoTip term="commit" /></label>
              <input id="impact-base" className="cm-input cm-mono" value={base} onChange={(e) => setBase(e.target.value)}
                placeholder="HEAD~1, v1.2, dal, SHA" spellCheck={false} />
            </div>
            <div>
              <label className="cm-label" htmlFor="impact-head">Yeni sürüm</label>
              <input id="impact-head" className="cm-input cm-mono" value={head} onChange={(e) => setHead(e.target.value)}
                placeholder="boş: son commit" spellCheck={false} />
            </div>
          </div>
        ) : (
          <>
            <label className="cm-label" htmlFor="impact-pr">PR numarası</label>
            <input id="impact-pr" className="cm-input" inputMode="numeric" value={pr}
              onChange={(e) => setPr(e.target.value)} placeholder="ör. 243" />
          </>
        )}
        <p className="cm-hint cm-hint-small">
          {mode === 'pr'
            ? 'PR numarasını yazın; PR\'ın değiştirdiği her şeyin etkisi hesaplanır.'
            : 'Örnek: Eski = HEAD~1, Yeni boş → son commit\'in etkisi.'}
        </p>
        <button className="cm-btn cm-btn-primary" type="submit" disabled={busy || !valid}>
          {busy ? 'Karşılaştırılıyor…' : 'Etkiyi hesapla'}
        </button>
        {error && <div className="cm-error" role="alert">{error}</div>}
      </form>

      {snapshots.length > 0 && (
        <>
          <div className="cm-subhead">Daha önce analiz edilen sürümler</div>
          <ul className="cm-hotspots">
            {snapshots.slice(0, 6).map((s) => (
              <li key={s.commit_sha} className="cm-snapshot" title={s.commit_sha}>
                <span className="cm-mono">{shortSha(s.commit_sha)}</span>
                <span className="cm-muted">{when(s.created_at)} · {s.nodes.toLocaleString('tr-TR')} düğüm</span>
                <button type="button" className="cm-link-btn" onClick={() => { setMode('commit'); setBase(s.commit_sha); }}
                  title="Bu commit'i eski olarak seç">
                  eski yap
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </Section>
  );
}

// Sorgu sonucundaki hangi alan haritada seçilebilir bir kimlik
const pct = (value) => (value === null || value === undefined ? '—' : `%${(value * 100).toFixed(1).replace('.', ',')}`);

const RELATIONS = [
  ['dependent', 'Etki yönünde', 'Tohuma bağımlı dosyalar: etki analizinin hedefi', '#d92d20'],
  ['dependency', 'Ters yönde', 'Tohumun bağımlı olduğu dosyalar', '#f79009'],
  ['sibling', 'Kardeş', 'Ortak bir dosyaya bağlı: aynı değişikliğin başka yere uygulanması', '#7a5af8'],
  ['unrelated', 'Bağsız', 'Grafta bağı olmayan dosyalar', '#98a2b3']
];

/**
 * Güven paneli: CodeMap'in etki tahmini bu reponun geçmişinde ne kadar
 * isabetli? Geçmiş commit'lerde bir dosya değiştiğinde aynı commit'te
 * değişen diğer dosyalar doğru cevap sayılır (bkz. backend impact/accuracy).
 */
export function Confidence({ repoUrl, snapshotSha, result, onResult }) {
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState(null);
  const [error, setError] = useState('');

  const run = async () => {
    setBusy(true);
    setError('');
    try {
      onResult(await measureAccuracy({ repoUrl, commitSha: snapshotSha }, { onProgress: setJob }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
      setJob(null);
    }
  };

  const fresh = result && result.commit_sha === snapshotSha;
  const methods = fresh ? ['cig', 'reach', 'imports', 'folder'].map((m) => [m, result.methods[m]]).filter(([, v]) => v) : [];
  const cal = fresh ? result.calibration : null;
  const relations = fresh ? result.relations : null;
  const relationTotal = relations ? Object.values(relations).reduce((a, b) => a + b, 0) : 0;

  return (
    <Section title="Tahminlere ne kadar güvenebilirim?" help="accuracy">
      {!fresh && (
        <p className="cm-intro">
          CodeMap bu reponun geçmiş commit'lerini kullanarak kendini sınar: bir dosya değiştiğinde aynı commit'te
          değişen diğer dosyaları ne kadar doğru tahmin ediyor? Birkaç dakika sürebilir.
        </p>
      )}
      {error && <div className="cm-error" role="alert">{error}</div>}
      {busy ? (
        <div className="cm-confidence-progress">
          <span className="cm-spinner" aria-hidden="true" />
          {job?.stage_label || 'Başlatılıyor'}
          {job?.total ? ` · ${job.done} / ${job.total}` : ''}
        </div>
      ) : !fresh && (
        <button type="button" className="cm-btn cm-btn-primary" onClick={run} disabled={!repoUrl}>
          Geçmişle sına
        </button>
      )}
      {fresh && result.queries === 0 && (
        <p className="cm-hint">Ölçüme uygun commit bulunamadı ({result.commits.total} commit okundu).</p>
      )}
      {fresh && result.queries > 0 && (
        <div className="cm-confidence">
          {cal && (
            <p className="cm-confidence-headline">
              Yüksek riskli tahminlerin <strong>{pct(cal.high.precision)}</strong>'i aynı commit'te gerçekten
              değişti; düşük riskte bu oran {pct(cal.low.precision)}.
            </p>
          )}
          <table className="cm-confidence-table">
            <thead>
              <tr><th>Yöntem</th><th title="İlk tahminin doğru olma oranı (P@1)">İlk tahmin</th>
                <th title="İlk 5 tahminin isabeti (P@5)">İlk 5</th><th title="Doğru cevabın listede ne kadar üstte olduğu (MRR); 100 en iyi">Sıralama</th></tr>
            </thead>
            <tbody>
              {methods.map(([key, m]) => (
                <tr key={key} className={key === 'cig' ? 'is-ours' : ''}>
                  <td>{m.label}</td><td>{pct(m['p@1'])}</td><td>{pct(m['p@5'])}</td><td>{pct(m.mrr)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {relationTotal > 0 && (
            <>
              <div className="cm-confidence-sub">Birlikte değişen dosyalar grafta nerede?</div>
              <div className="cm-stackbar" role="img"
                aria-label={RELATIONS.map(([k, label]) => `${label} ${pct(relations[k] / relationTotal)}`).join(', ')}>
                {RELATIONS.map(([key, label, , color]) => (
                  <span key={key} style={{ flexGrow: relations[key], background: color }} title={label} />
                ))}
              </div>
              <ul className="cm-legend-list">
                {RELATIONS.map(([key, label, help, color]) => (
                  <li key={key} title={help}>
                    <span className="cm-dot" style={{ background: color }} />{label}
                    <span className="cm-legend-value">{pct(relations[key] / relationTotal)}</span>
                  </li>
                ))}
              </ul>
              <p className="cm-hint">
                Statik etki yalnızca "etki yönünde" olanları bulabilir; kardeş ve bağsız değişiklikler için
                commit geçmişi analizi gerekir.
              </p>
            </>
          )}
          <p className="cm-hint cm-confidence-foot">
            {result.commits.used} commit, {result.queries} sorgu · birlikte değişim gerçek etkinin alt sınırıdır.
            {' '}<button type="button" className="cm-link-btn" onClick={run}>Yeniden ölç</button>
          </p>
        </div>
      )}
    </Section>
  );
}

const ID_FIELDS = ['endpoint', 'source', 'table'];

/** Hazır graf sorguları (Neo4j'de Cypher, bellekte NetworkX ile çalışır). */
export function Queries({ repoUrl, model, onSelect }) {
  const [queries, setQueries] = useState([]);
  const [name, setName] = useState('');
  const [params, setParams] = useState({});
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [showCypher, setShowCypher] = useState(false);

  useEffect(() => {
    let cancelled = false;
    listQueries()
      .then((data) => {
        if (cancelled) return;
        setQueries(data.queries || []);
        setName((data.queries || [])[0]?.name || '');
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, []);

  const query = queries.find((q) => q.name === name);
  if (!query) return null;

  const run = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      setResult(await runQuery(repoUrl, name, params));
    } catch (err) {
      setError(err.message);
      setResult(null);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Section title="Hazır sorgular" intro="Grafa sık sorulan soruları tek tıkla sorun (ör. hangi tabloya kim yazıyor?).">
      <form className="cm-form" onSubmit={run}>
        <select className="cm-input" value={name} onChange={(e) => { setName(e.target.value); setResult(null); setParams({}); }}>
          {queries.map((q) => <option key={q.name} value={q.name}>{q.title}</option>)}
        </select>
        <p className="cm-hint">{query.description}</p>
        {Object.entries(query.params).map(([key, label]) => (
          <input key={key} className="cm-input" placeholder={label} value={params[key] || ''}
            onChange={(e) => setParams((p) => ({ ...p, [key]: e.target.value }))} spellCheck={false} />
        ))}
        <div className="cm-btn-row">
          <button className="cm-btn cm-btn-primary cm-btn-sm" type="submit" disabled={busy}>
            {busy ? 'Çalışıyor…' : 'Çalıştır'}
          </button>
          <button type="button" className="cm-btn-ghost" onClick={() => setShowCypher((v) => !v)}>
            {showCypher ? 'Cypher\'ı gizle' : 'Cypher'}
          </button>
        </div>
        {showCypher && <pre className="cm-diff" style={{ padding: 8, whiteSpace: 'pre-wrap' }}>{query.cypher}</pre>}
        {error && <div className="cm-error" role="alert">{error}</div>}
      </form>
      {result && (
        <>
          <div className="cm-subhead">{result.rows.length} sonuç · {result.store === 'neo4j' ? 'Neo4j' : 'bellek'}</div>
          <ul className="cm-query-rows">
            {result.rows.slice(0, 50).map((row, i) => {
              const idField = ID_FIELDS.find((f) => row[f] && model?.nodes.has(row[f]));
              const text = Object.entries(row).filter(([k]) => k !== idField).map(([, v]) => v).join(' · ');
              return (
                <li key={i}>
                  {idField ? (
                    <button type="button" className="cm-link-btn cm-mono" onClick={() => onSelect(row[idField])}>
                      {row[idField].split('::').pop()}
                    </button>
                  ) : null}
                  {' '}<span className="cm-muted">{text}</span>
                </li>
              );
            })}
          </ul>
          {result.rows.length > 50 && <p className="cm-hint cm-hint-small">İlk 50 sonuç gösteriliyor.</p>}
        </>
      )}
    </Section>
  );
}
