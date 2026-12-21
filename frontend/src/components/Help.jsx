import { useEffect, useId, useRef, useState } from 'react';
import { GLOSSARY } from '../glossary.js';
import { IMPACT_COLOR, KINDS } from '../theme.js';

/**
 * "?" düğmesi: terimin sade açıklamasını küçük bir baloncukta gösterir.
 * Fareyle üzerine gelince ya da klavyeyle odaklanınca / tıklayınca açılır.
 * Baloncuk position: fixed çizilir; kaydırılan kenar çubuğunda kırpılmaz.
 */
export function InfoTip({ term, text, label }) {
  const entry = term ? GLOSSARY[term] : null;
  const body = text || entry?.text;
  const [pos, setPos] = useState(null);
  const ref = useRef(null);
  const id = useId();
  if (!body) return null;

  const open = () => {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    const width = 280;
    const left = Math.max(8, Math.min(window.innerWidth - width - 8, r.left - 12));
    const below = r.bottom + 8 + 140 < window.innerHeight;
    setPos({ left, top: below ? r.bottom + 8 : undefined, bottom: below ? undefined : window.innerHeight - r.top + 8, width });
  };
  const close = () => setPos(null);

  return (
    <span className="cm-tip">
      <button
        ref={ref}
        type="button"
        className="cm-tip-btn"
        aria-label={`${label || entry?.term || 'Terim'} nedir?`}
        aria-describedby={pos ? id : undefined}
        onMouseEnter={open}
        onMouseLeave={close}
        onFocus={open}
        onBlur={close}
        onClick={(e) => { e.stopPropagation(); open(); }}
      >
        ?
      </button>
      {pos && (
        <span role="tooltip" id={id} className="cm-tip-pop" style={pos}>
          {entry && <strong>{label || entry.term}</strong>}
          {body}
        </span>
      )}
    </span>
  );
}

/** Kenar çubuğu bölümü: başlık, isteğe bağlı "?" açıklaması ve tek cümlelik giriş. */
export function Section({ title, help, intro, aside, children }) {
  return (
    <section className="cm-section">
      <div className="cm-section-head">
        <h2>
          {title}
          {help && <InfoTip term={help} label={title} />}
        </h2>
        {aside}
      </div>
      {intro && <p className="cm-intro">{intro}</p>}
      {children}
    </section>
  );
}

/** Tüm terimler: araç çubuğundaki "Sözlük" düğmesi açar. */
export function GlossaryDialog({ onClose }) {
  const ref = useRef(null);
  useEffect(() => {
    ref.current?.focus();
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="cm-modal-backdrop" onClick={onClose}>
      <div className="cm-modal" role="dialog" aria-modal="true" aria-labelledby="cm-glossary-title"
        onClick={(e) => e.stopPropagation()} tabIndex={-1} ref={ref}>
        <div className="cm-modal-head">
          <h2 id="cm-glossary-title">Sözlük</h2>
          <button type="button" className="cm-icon-btn" onClick={onClose} aria-label="Kapat">✕</button>
        </div>
        <p className="cm-intro">Arayüzde geçen terimlerin kısa açıklamaları.</p>
        <dl className="cm-glossary">
          {Object.values(GLOSSARY).map(({ term, text }) => (
            <div key={term}>
              <dt>{term}</dt>
              <dd>{text}</dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}

const LEGEND_KINDS = ['file', 'class', 'function', 'endpoint', 'table'];

/**
 * "Harita nasıl okunur?" kartı: ilk analizden sonra bir kez açılır, araç
 * çubuğundaki "Nasıl okunur?" düğmesiyle yeniden açılabilir.
 */
export function GuideCard({ onClose, onGlossary, kinds }) {
  const shown = LEGEND_KINDS.filter((k) => !kinds || kinds[k]);
  return (
    <div className="cm-guide" role="dialog" aria-labelledby="cm-guide-title">
      <div className="cm-guide-head">
        <h2 id="cm-guide-title">Harita nasıl okunur?</h2>
        <button type="button" className="cm-icon-btn" onClick={onClose} aria-label="Rehberi kapat">✕</button>
      </div>
      <ol className="cm-guide-steps">
        <li>
          <strong>Her kutu bir dosya.</strong> Kutuya tıklayınca içindeki sınıf ve fonksiyonlar açılır.
          Büyük projelerde dosyalar klasör kutularında toplanır.
        </li>
        <li>
          <strong>Çizgi = bağımlılık.</strong> <span className="cm-guide-arrow">A → B</span> "A, B'yi kullanır"
          demektir: B değişirse A etkilenebilir.
        </li>
        <li>
          <strong>Bir yapı seçin.</strong> Seçtiğiniz <span className="cm-swatch is-selected">mor</span>,
          ondan etkilenenler <span className="cm-swatch is-affected" style={{ '--c': IMPACT_COLOR }}>kırmızı</span>
          {' '}olur; sağdaki panel nedenini ve risk sırasını anlatır.
        </li>
        <li>
          <strong>Sol paneldeki sekmeler</strong> özet, değişiklik etkisi, API ve veritabanı bağları ile kod
          kalitesini ayrı ayrı gösterir.
        </li>
      </ol>
      <div className="cm-guide-legend">
        {shown.map((k) => (
          <span key={k}>
            <span className="cm-kind-badge" style={{ color: KINDS[k].color, background: KINDS[k].bg }}>{KINDS[k].short}</span>
            {KINDS[k].label}
          </span>
        ))}
      </div>
      <div className="cm-btn-row">
        <button type="button" className="cm-btn cm-btn-primary cm-btn-sm" onClick={onClose}>Anladım</button>
        <button type="button" className="cm-btn-ghost" onClick={onGlossary}>Terimler sözlüğü</button>
      </div>
    </div>
  );
}
