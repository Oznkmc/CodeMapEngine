import { useEffect, useState } from 'react';
import { EXAMPLE_REPOS } from '../theme.js';

const STEPS = [
  ['Repo indiriliyor', 'GitHub’dan yalnızca son commit klonlanır'],
  ['Kod ayrıştırılıyor', 'Her dosya Tree-sitter ile LAAST’a çevrilir'],
  ['Graf kuruluyor', 'Çağrı, kalıtım, import ve tür ilişkileri bağlanır']
];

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

export function LoadingOverlay({ startedAt }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - startedAt) / 1000));

  return (
    <div className="cm-overlay cm-loading" role="status" aria-live="polite">
      <div className="cm-loading-card">
        <div className="cm-loading-head">
          <span className="cm-spinner" />
          <div>
            <div className="cm-loading-title">Analiz ediliyor</div>
            <div className="cm-muted">{seconds} sn · büyük repolarda 1–2 dakika sürebilir</div>
          </div>
        </div>
        <ol className="cm-steps">
          {STEPS.map(([title, sub]) => (
            <li key={title}>
              <strong>{title}</strong>
              <span>{sub}</span>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
