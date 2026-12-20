import { useEffect, useState } from 'react';
import { EXAMPLE_REPOS } from '../theme.js';

// İşin aşamaları (sunucudaki jobs.STAGES) -> ekrandaki adımlar
const ANALYZE_STEPS = [
  { title: 'Repo indiriliyor', sub: 'GitHub’dan yalnızca son commit klonlanır', stages: ['queued', 'remote', 'clone', 'checkout', 'cache'] },
  { title: 'Kod ayrıştırılıyor', sub: 'Her dosya Tree-sitter ile LAAST’a çevrilir', stages: ['scan', 'parse'] },
  { title: 'Graf kuruluyor', sub: 'Çağrılar, uç noktalar ve tablolar bağlanır', stages: ['link', 'components', 'graph', 'save'] },
  { title: 'Metrikler hesaplanıyor', sub: 'Karmaşıklık, kuplaj, döngüler, modül kümeleri', stages: ['metrics', 'branches', 'done'] }
];
const IMPACT_STEPS = [
  { title: 'Geçmiş indiriliyor', sub: 'Dosya içerikleri olmadan, yalnızca commit geçmişi', key: 'clone' },
  { title: 'Eski commit analiz ediliyor', sub: 'Daha önce analiz edildiyse depodan okunur', key: 'base' },
  { title: 'Yeni commit analiz ediliyor', sub: 'Daha önce analiz edildiyse depodan okunur', key: 'head' },
  { title: 'Etki hesaplanıyor', sub: 'Değişen satırlar sembollere eşlenir, etki yayılır', key: 'impact' }
];

function currentStep(kind, job) {
  if (!job) return 0;
  if (kind === 'impact') {
    if (job.step === 'base') return 1;
    if (job.step === 'head') return 2;
    if (['diff', 'impact', 'done'].includes(job.stage)) return 3;
    return 0;
  }
  const index = ANALYZE_STEPS.findIndex((s) => s.stages.includes(job.stage));
  return index < 0 ? 0 : index;
}

export function EmptyState({ onExample, disabled }) {
  return (
    <div className="cm-overlay cm-empty-state">
      <div className="cm-empty-card">
        <h1>Bir değişikliğin neleri etkileyeceğini görün</h1>
        <p>
          Herkese açık bir GitHub reposu girin. CodeMap kodu Python, JavaScript/TypeScript, C# ve Java
          için ayrıştırır, yapıların birbirine bağımlılıklarını haritalar. Bir yapı seçtiğinizde onu
          değiştirmenin hangi dosya, sınıf ve fonksiyonları etkileyeceği öne çıkar.
        </p>
        <div className="cm-examples">
          <span className="cm-muted">Örnekle deneyin:</span>
          {EXAMPLE_REPOS.map((r) => (
            <button key={r.url} type="button" className="cm-example" onClick={() => onExample(r.url)} disabled={disabled}>
              {r.label}
              <span>{r.lang}</span>
            </button>
          ))}
        </div>
        <ol className="cm-how">
          <li><strong>Analiz et</strong> Dosyalar ve aralarındaki bağımlılıklar çizilir.</li>
          <li><strong>Dosyayı aç</strong> İçindeki sınıf ve fonksiyonlar görünür.</li>
          <li><strong>Seç</strong> Etkilenen yapılar kırmızıyla işaretlenir.</li>
        </ol>
      </div>
    </div>
  );
}

// Grafta hiç düğüm yok: desteklenen dilde dosya bulunamadı. Kod başka dallardaysa önerilir.
export function NoSourcesState({ notice, branch, onPickBranch, disabled }) {
  const exts = (notice.extensions || []).join(' ');
  return (
    <div className="cm-overlay cm-empty-state">
      <div className="cm-empty-card">
        <h1>Bu dalda analiz edilecek kod yok</h1>
        <p>
          {branch ? <><span className="cm-mono">{branch}</span> dalında</> : 'Reponun varsayılan dalında'} desteklenen
          dillerde ({exts}) hiç dosya bulunamadı. Repo yeni kurulmuş olabilir ya da kod henüz bu dala
          birleştirilmemiş olabilir.
        </p>
        {notice.branches?.length > 0 ? (
          <div className="cm-examples">
            <span className="cm-muted">Kod içeren dallar:</span>
            {notice.branches.map((b) => (
              <button key={b.name} type="button" className="cm-example" disabled={disabled}
                onClick={() => onPickBranch(b.name)} title={`${b.name} dalını analiz et`}>
                {b.name}
                <span>{b.sources.toLocaleString('tr-TR')} dosya</span>
              </button>
            ))}
          </div>
        ) : (
          <p className="cm-hint">Repoda kod içeren başka bir dal da bulunamadı.</p>
        )}
      </div>
    </div>
  );
}

export function LoadingOverlay({ startedAt, kind = 'analyze', job, onCancel }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - startedAt) / 1000));
  const steps = kind === 'impact' ? IMPACT_STEPS : ANALYZE_STEPS;
  const current = currentStep(kind, job);
  const counted = job?.total ? Math.min(1, (job.done || 0) / job.total) : null;
  const title = kind === 'impact' ? 'İki commit karşılaştırılıyor' : 'Analiz ediliyor';

  return (
    <div className="cm-overlay cm-loading" role="status" aria-live="polite">
      <div className="cm-loading-card">
        <div className="cm-loading-head">
          <span className="cm-spinner" />
          <div>
            <div className="cm-loading-title">{title}</div>
            <div className="cm-muted">
              {seconds} sn · {job?.stage_label || 'Başlatılıyor'}
              {job?.total ? ` · ${(job.done || 0).toLocaleString('tr-TR')} / ${job.total.toLocaleString('tr-TR')} dosya` : ''}
            </div>
          </div>
        </div>
        <ol className="cm-steps">
          {steps.map((s, i) => (
            <li key={s.title} className={i < current ? 'is-done' : i === current ? 'is-current' : 'is-pending'}>
              <strong>{s.title}</strong>
              <span>{s.sub}</span>
            </li>
          ))}
        </ol>
        <div className={`cm-progress${counted === null ? ' is-indeterminate' : ''}`}>
          <span style={counted === null ? undefined : { width: `${Math.round(counted * 100)}%` }} />
        </div>
        {onCancel && (
          <div className="cm-loading-actions">
            <button type="button" className="cm-btn-ghost" onClick={onCancel}>İptal et</button>
          </div>
        )}
      </div>
    </div>
  );
}
