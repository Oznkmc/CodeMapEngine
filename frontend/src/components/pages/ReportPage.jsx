import { useEffect, useMemo, useRef, useState } from 'react';
import { buildReport, SECTIONS } from '../../report/build.js';
import { renderCsv, renderHtml, renderMarkdown } from '../../report/render.js';
import { DownloadIcon, PrinterIcon } from '../icons.jsx';
import { Card, PageHeader } from '../ui.jsx';

const SHEET_PX = 860; // önizleme iframe'inin doğal genişliği (A4 + kenar)
const DEFAULT_OFF = new Set(['files']);

function download(name, content, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const a = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Ayarlar yazılırken önizleme her tuşta yeniden çizilmesin. */
function useDebounced(value, ms) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

const FORMATS = [
  { key: 'pdf', label: 'PDF', ext: 'pdf', desc: 'Teslim ve sunum için; sayfa numaralı A4' },
  { key: 'html', label: 'HTML', ext: 'html', desc: 'Tek dosya; tarayıcıda açılır, e-postayla gider' },
  { key: 'md', label: 'Markdown', ext: 'md', desc: 'README, wiki ya da GitHub için' },
  { key: 'csv', label: 'CSV', ext: 'csv', desc: 'Dosya tablosu; Excel ile açılır' },
  { key: 'json', label: 'JSON', ext: 'json', desc: 'Ham veri; başka araçlara aktarım için' }
];

export default function ReportPage({ model, health, layers, repoLabel, report, accuracy }) {
  const [title, setTitle] = useState('Kod analizi raporu');
  const [author, setAuthor] = useState('');
  const [note, setNote] = useState('');
  const [chosen, setChosen] = useState(() => new Set(SECTIONS.map((s) => s.key).filter((k) => !DEFAULT_OFF.has(k))));
  const [pageBreaks, setPageBreaks] = useState(false);
  const [scale, setScale] = useState(0.8);
  const [height, setHeight] = useState(1200);
  const frameRef = useRef(null);
  const stageRef = useRef(null);

  const data = useMemo(() => buildReport({ model, health, layers, repoLabel, report, accuracy }),
    [model, health, layers, repoLabel, report, accuracy]);
  const slug = `${repoLabel.split('/').pop() || 'proje'}-${(data.meta.sha || '').slice(0, 7)}`.replace(/[^\w.-]+/g, '-');
  const fileTitle = `CodeMap-raporu-${slug}`;
  const opts = useDebounced({ title, author, note, sections: chosen, pageBreaks, fileTitle }, 300);
  const html = useMemo(() => renderHtml(data, SECTIONS, opts), [data, opts]);

  // Önizleme genişliği sahneye sığsın
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return undefined;
    const ro = new ResizeObserver(([entry]) => setScale(Math.min(1, (entry.contentRect.width - 8) / SHEET_PX)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const measure = () => {
    const doc = frameRef.current?.contentDocument;
    if (doc) setHeight(doc.documentElement.scrollHeight);
  };

  const exportAs = (key) => {
    if (key === 'pdf') {
      // Tarayıcının yazdırma motoru: vektör, seçilebilir metin, sayfa numarası.
      // Dosya adı belge başlığından gelir.
      const win = frameRef.current?.contentWindow;
      if (!win) return;
      const previous = document.title;
      document.title = fileTitle;
      win.focus();
      win.print();
      setTimeout(() => { document.title = previous; }, 1000);
    } else if (key === 'html') download(`${fileTitle}.html`, html, 'text/html;charset=utf-8');
    else if (key === 'md') download(`${fileTitle}.md`, renderMarkdown(data, SECTIONS, opts), 'text/markdown;charset=utf-8');
    else if (key === 'csv') download(`${fileTitle}-dosyalar.csv`, renderCsv(data), 'text/csv;charset=utf-8');
    else download(`${fileTitle}.json`, JSON.stringify(data, null, 2), 'application/json');
  };

  const toggle = (key) => setChosen((prev) => {
    const next = new Set(prev);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });

  return (
    <div className="cm-page cm-report-page">
      <PageHeader eyebrow="Rapor" title="Analiz raporu"
        actions={(
          <>
            <button type="button" className="cm-btn cm-btn-secondary" onClick={() => exportAs('html')}>
              <DownloadIcon size={15} /> HTML
            </button>
            <button type="button" className="cm-btn cm-btn-primary" onClick={() => exportAs('pdf')} disabled={!chosen.size}>
              <PrinterIcon size={15} /> PDF olarak indir
            </button>
          </>
        )}>
        Analizin tamamı, A4 sayfalara dizilmiş tek bir belge. Sağdan içeriği seçin; önizleme anında güncellenir.
        İndirilen PDF tam olarak burada gördüğünüzdür.
      </PageHeader>

      <div className="cm-report-layout">
        <div className="cm-report-stage" ref={stageRef}>
          <div className="cm-report-frame" style={{ width: SHEET_PX * scale, height: height * scale }}>
            <iframe ref={frameRef} title="Rapor önizlemesi" srcDoc={html} onLoad={measure} scrolling="no"
              style={{ width: SHEET_PX, height, transform: `scale(${scale})` }} />
          </div>
        </div>

        <aside className="cm-report-tools">
          <Card title="İndir" sub="Aynı rapor, farklı biçimler.">
            <ul className="cm-export-list">
              {FORMATS.map((f) => (
                <li key={f.key}>
                  <button type="button" className={`cm-export${f.key === 'pdf' ? ' is-primary' : ''}`}
                    onClick={() => exportAs(f.key)} disabled={f.key !== 'csv' && f.key !== 'json' && !chosen.size}>
                    <span className={`cm-export-badge ext-${f.key}`}>{f.ext}</span>
                    <span className="cm-export-text"><b>{f.label}</b><span>{f.desc}</span></span>
                    <DownloadIcon size={15} />
                  </button>
                </li>
              ))}
            </ul>
            <p className="cm-hint cm-hint-small">
              PDF için yazdırma penceresi açılır: <b>Hedef</b> olarak <b>PDF olarak kaydet</b>i seçin.
              Arka plan grafikleri açık gelir; kenar boşluklarını <b>Varsayılan</b> bırakın.
            </p>
          </Card>

          <Card title="Kapak">
            <label className="cm-field">
              <span>Başlık</span>
              <input className="cm-input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={80} />
            </label>
            <label className="cm-field">
              <span>Hazırlayan</span>
              <input className="cm-input" value={author} onChange={(e) => setAuthor(e.target.value)} placeholder="ör. ad soyad, ders, kurum" maxLength={80} />
            </label>
            <label className="cm-field">
              <span>Değerlendirme notu <em>isteğe bağlı</em></span>
              <textarea className="cm-input" value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={1200}
                placeholder="Özet bölümünde alıntı olarak görünür" />
            </label>
          </Card>

          <Card title="Bölümler" sub={`${chosen.size} / ${SECTIONS.length} bölüm seçili`}
            aside={(
              <button type="button" className="cm-link-btn"
                onClick={() => setChosen(chosen.size === SECTIONS.length ? new Set() : new Set(SECTIONS.map((s) => s.key)))}>
                {chosen.size === SECTIONS.length ? 'Hiçbiri' : 'Tümü'}
              </button>
            )}>
            <ul className="cm-section-list">
              {SECTIONS.map((s) => (
                <li key={s.key}>
                  <label className="cm-check">
                    <input type="checkbox" checked={chosen.has(s.key)} onChange={() => toggle(s.key)} />
                    <span><b>{s.title}</b><span className="cm-muted">{s.hint}</span></span>
                  </label>
                </li>
              ))}
            </ul>
            <label className="cm-check cm-check-line">
              <input type="checkbox" checked={pageBreaks} onChange={(e) => setPageBreaks(e.target.checked)} />
              Her bölüm yeni sayfada başlasın
            </label>
          </Card>
        </aside>
      </div>
    </div>
  );
}
