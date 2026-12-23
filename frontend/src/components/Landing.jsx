import { EXAMPLE_REPOS } from '../theme.js';
import { AnalyzeForm } from './Sidebar.jsx';
import { LogoMark } from './icons.jsx';

/** Açılış: repo adresi, örnekler ve üç adımda ne yapıldığı. "Yeni analiz" de bunu açar. */
export default function Landing({ formProps, onExample, onClose, busy }) {
  return (
    <div className="cm-landing">
      <div className="cm-landing-card">
        {onClose && (
          <button type="button" className="cm-icon-btn cm-landing-close" onClick={onClose} aria-label="Kapat">✕</button>
        )}
        <div className="cm-landing-brand"><LogoMark size={36} /></div>
        <h1>Kodunuzu anlayın, değişikliğin etkisini önceden görün</h1>
        <p className="cm-landing-lead">
          Herkese açık bir GitHub reposu girin. CodeMap Python, JavaScript/TypeScript, Java ve C# kodunu
          ayrıştırır; dosyalar, servisler arası API çağrıları ve veritabanı tabloları arasındaki bağımlılıkları
          tek bir haritada toplar.
        </p>
        <div className="cm-landing-form">
          <AnalyzeForm {...formProps} />
        </div>
        <div className="cm-examples">
          <span className="cm-muted">Örnekle deneyin:</span>
          {EXAMPLE_REPOS.map((r) => (
            <button key={r.url} type="button" className="cm-example" onClick={() => onExample(r.url)} disabled={busy}>
              {r.label}<span>{r.lang}</span>
            </button>
          ))}
        </div>
        <ol className="cm-how">
          <li><strong>Genel bakış</strong> Kod sağlığı, öncelikli dosyalar ve sistem haritası tek ekranda.</li>
          <li><strong>Kod haritası</strong> Bir yapıya tıklayın; değişirse etkilenenler kırmızıyla görünür.</li>
          <li><strong>Değişiklik etkisi</strong> İki commit ya da bir PR'ın neleri etkilediği, risk sırasıyla.</li>
        </ol>
      </div>
    </div>
  );
}
