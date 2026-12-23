import { HEALTH, healthRules, overallStatus } from '../graph/health.js';
import { isTopLevel } from '../graph/model.js';
import { KINDS } from '../theme.js';
import { InfoTip } from './Help.jsx';
import { ArrowRight, DownloadIcon } from './icons.jsx';
import { reportUrl } from '../api.js';
import Treemap from './Treemap.jsx';
import { Kpi, Pill } from './ui.jsx';
import { fmt, pct } from '../format.js';

const LANG_COLORS = ['#4F46E5', '#0E7490', '#B45309', '#A21CAF', '#64748B'];

function when(iso) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString('tr-TR', { dateStyle: 'medium', timeStyle: 'short' });
}

export default function Overview({ model, health, repoLabel, onSelect, onPage }) {
  const { kindCounts, languageCounts } = model.stats;
  const languages = Object.entries(languageCounts).sort((a, b) => b[1] - a[1]);
  const totalFiles = languages.reduce((s, [, c]) => s + c, 0) || 1;
  const api = model.api?.stats;
  const db = model.database?.stats;
  const metrics = model.metrics;
  const status = overallStatus(health.share);
  const rules = healthRules(health.limit);

  const priority = Array.from(health.files, ([id, h]) => ({ id, ...h }))
    .filter((h) => h.status !== 'good')
    .sort((a, b) => (a.status === b.status ? 0 : a.status === 'bad' ? -1 : 1)
      || b.risk - a.risk || b.maxComplexity - a.maxComplexity)
    .slice(0, 8);

  const cycles = metrics?.summary?.cycles ?? 0;
  const matched = api?.matched_calls ?? 0;
  const calls = api?.client_calls ?? 0;

  return (
    <div className="cm-page">
      <header className="cm-page-head cm-project-head">
        <div>
          <div className="cm-eyebrow">Proje</div>
          <h1>{repoLabel}</h1>
          <div className="cm-meta-row">
            {model.snapshot?.commit_sha && (
              <span>Commit <span className="cm-mono">{model.snapshot.commit_sha.slice(0, 7)}</span></span>)}
            {model.snapshot?.created_at && <span>Analiz: {when(model.snapshot.created_at)}</span>}
            <span>{fmt(health.lines)} satır kod</span>
            <span>{fmt(kindCounts.file)} dosya</span>
            <span>{languages.slice(0, 3).map(([l]) => l).join(', ')}</span>
          </div>
        </div>
        <div className="cm-head-actions">
          {model.jobId && (
            <a className="cm-btn cm-btn-secondary" href={reportUrl(model.jobId, 'html')} target="_blank" rel="noreferrer">
              <DownloadIcon size={15} /> Rapor
            </a>
          )}
          <button type="button" className="cm-btn cm-btn-primary" onClick={() => onPage('map')}>
            Haritada keşfet <ArrowRight size={15} />
          </button>
        </div>
      </header>

      <div className="cm-kpi-grid">
        <Kpi title="Kod sağlığı" value={pct(health.share.good)} unit="sağlıklı" pill={<Pill status={status} />}>
          <div className="cm-health-bar" aria-hidden="true">
            {['good', 'warn', 'bad'].map((k) => (
              <span key={k} style={{ flexGrow: health.totals[k].lines, background: HEALTH[k].color }} />
            ))}
          </div>
          <span>Kod satırlarının dağılımı: {pct(health.share.warn)} dikkat, {pct(health.share.bad)} sorunlu</span>
        </Kpi>
        <Kpi title="Öncelikli dosyalar" value={fmt(health.totals.bad.files + health.totals.warn.files)}
          pill={health.totals.bad.files ? <Pill status="bad">{health.totals.bad.files} sorunlu</Pill>
            : <Pill status="good">Sorunlu yok</Pill>}>
          <span>{fmt(health.totals.warn.files)} dosya dikkat istiyor; toplam {fmt(kindCounts.file)} dosya</span>
        </Kpi>
        <Kpi title="Diller arası bağlar" help="client_call"
          value={calls ? `${matched}/${calls}` : '—'}
          pill={calls ? <Pill status={matched / calls >= 0.8 ? 'good' : 'warn'}>{pct(matched / calls)} bağlandı</Pill>
            : <span className="cm-pill is-muted">Yok</span>}>
          <span>{api?.endpoints ? `${api.endpoints} uç nokta; istemci çağrıları doğru uç noktaya bağlandı` :
            'Projede HTTP uç noktası bulunmadı'}</span>
        </Kpi>
        <Kpi title="Döngüsel bağımlılık" help="cycle" value={fmt(cycles)}
          pill={<Pill status={cycles ? 'bad' : 'good'}>{cycles ? 'Çözülmeli' : 'Yok'}</Pill>}>
          <span>{cycles ? `${metrics.summary.files_in_cycles} dosya birbirine karşılıklı bağlı`
            : 'Dosyalar arasında karşılıklı bağımlılık yok'}{db?.tables ? ` · ${db.tables} veritabanı tablosu` : ''}</span>
        </Kpi>
      </div>

      <div className="cm-grid-main">
        <section className="cm-card">
          <div className="cm-card-head">
            <div>
              <h2>Sistem haritası</h2>
              <p className="cm-card-sub">Her kutu bir dosya; alanı satır sayısı, rengi sağlığı. Tıklayınca ayrıntısı açılır.</p>
            </div>
            <ul className="cm-legend">
              {['good', 'warn', 'bad'].map((k) => (
                <li key={k}><i style={{ background: HEALTH[k].color }} />{HEALTH[k].label}
                  <InfoTip text={rules[k]} label={HEALTH[k].label} /></li>
              ))}
            </ul>
          </div>
          <Treemap model={model} health={health} onSelect={onSelect} />
        </section>

        <section className="cm-card cm-priority">
          <div className="cm-card-head">
            <div>
              <h2>Önce bunlara bakın</h2>
              <p className="cm-card-sub">Sorunlu ve dikkat isteyen dosyalar, risk sırasıyla.</p>
            </div>
          </div>
          {priority.length ? (
            <ul className="cm-rank-list">
              {priority.map((p) => {
                const node = model.nodes.get(p.id);
                return (
                  <li key={p.id}>
                    <button type="button" onClick={() => onSelect(p.id)} title={p.id}>
                      <i className="cm-dot" style={{ background: HEALTH[p.status].color }} />
                      <span className="cm-rank-text">
                        <span className="cm-mono">{node?.fileName}</span>
                        <span className="cm-rank-meta">{p.reasons.join(' · ')}</span>
                      </span>
                      <span className="cm-rank-num" title="Bu dosyayı kullanan dosya sayısı">{p.dependents}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="cm-empty-note">Dikkat isteyen dosya yok. Kod sağlıklı görünüyor.</p>
          )}
          <button type="button" className="cm-link-btn cm-card-link" onClick={() => onPage('quality')}>
            Tüm kalite bulguları <ArrowRight size={13} />
          </button>
        </section>
      </div>

      <div className="cm-grid-3">
        <section className="cm-card">
          <div className="cm-card-head">
            <div>
              <h2>Nereden başlamalı?<InfoTip term="dependents" /></h2>
              <p className="cm-card-sub">En çok kullanılan yapılar; projeyi anlamaya buradan başlayın.</p>
            </div>
          </div>
          <ul className="cm-rank-list">
            {model.hotspots.slice(0, 5).map(({ id, dependents }) => {
              const n = model.nodes.get(id);
              const kind = KINDS[n.kind] || KINDS.unknown;
              return (
                <li key={id}>
                  <button type="button" onClick={() => onSelect(id)} title={id}>
                    <span className="cm-kind-badge" style={{ color: kind.color, background: kind.bg }}>{kind.short}</span>
                    <span className="cm-rank-text">
                      <span className="cm-mono">{isTopLevel(n) ? n.fileName : n.qualname}</span>
                      <span className="cm-rank-meta">{n.fileName}</span>
                    </span>
                    <span className="cm-rank-num" title="Bunu kullanan yapı sayısı">{dependents}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>

        <section className="cm-card">
          <div className="cm-card-head"><div><h2>Diller ve yapılar</h2>
            <p className="cm-card-sub">Analiz edilen kaynak dosyaların dağılımı.</p></div></div>
          <div className="cm-langbar" aria-hidden="true">
            {languages.map(([lang, count], i) => (
              <span key={lang} style={{ width: `${(count / totalFiles) * 100}%`, background: LANG_COLORS[i % LANG_COLORS.length] }} />
            ))}
          </div>
          <ul className="cm-langs">
            {languages.map(([lang, count], i) => (
              <li key={lang}><span className="cm-dot" style={{ background: LANG_COLORS[i % LANG_COLORS.length] }} />
                {lang}<span className="cm-muted">{count} dosya</span></li>
            ))}
          </ul>
          <dl className="cm-facts">
            <div><dt>Sınıf<InfoTip term="class" /></dt><dd>{fmt(kindCounts.class)}</dd></div>
            <div><dt>Fonksiyon<InfoTip term="function" /></dt><dd>{fmt(kindCounts.function)}</dd></div>
            <div><dt>Bağlantı<InfoTip term="edge" /></dt><dd>{fmt(model.stats.edgeCount)}</dd></div>
            {kindCounts.endpoint > 0 && <div><dt>Uç nokta<InfoTip term="endpoint" /></dt><dd>{fmt(kindCounts.endpoint)}</dd></div>}
            {kindCounts.table > 0 && <div><dt>Tablo<InfoTip term="table" /></dt><dd>{fmt(kindCounts.table)}</dd></div>}
          </dl>
        </section>

        <section className="cm-card cm-next">
          <div className="cm-card-head"><div><h2>Sonraki adımlar</h2>
            <p className="cm-card-sub">CodeMap ile yapabilecekleriniz.</p></div></div>
          <ol className="cm-next-list">
            <li><button type="button" onClick={() => onPage('map')}>
              <strong>Haritayı keşfedin</strong><span>Bir dosyaya tıklayın, değişirse nelerin etkileneceği kırmızıyla görünür.</span>
            </button></li>
            <li><button type="button" onClick={() => onPage('impact')}>
              <strong>Bir değişikliği sınayın</strong><span>İki commit ya da bir PR seçin; etkilenenler risk sırasıyla listelenir.</span>
            </button></li>
            {(calls > 0 || db?.tables > 0) && (
              <li><button type="button" onClick={() => onPage('links')}>
                <strong>Servisler arası bağları inceleyin</strong><span>Hangi ön yüz hangi API'yi çağırıyor, hangi kod hangi tabloya yazıyor.</span>
              </button></li>
            )}
          </ol>
        </section>
      </div>
    </div>
  );
}
