import { useState } from 'react';
import { BookIcon, HomeIcon, LinkIcon, LogoMark, MapIcon, PlusIcon, PulseIcon, ReportIcon, ZapIcon } from './icons.jsx';
import SearchBox from './SearchBox.jsx';

const PAGES = [
  // Sıra klavye kısayollarıyla aynıdır (1–6)
  { key: 'overview', label: 'Genel bakış', icon: HomeIcon, hint: 'Projenin durumu tek ekranda' },
  { key: 'map', label: 'Kod haritası', icon: MapIcon, hint: 'Dosyalar, sınıflar ve bağımlılıklar' },
  { key: 'impact', label: 'Değişiklik etkisi', icon: ZapIcon, hint: 'İki sürümü karşılaştır' },
  { key: 'links', label: 'API ve veri', icon: LinkIcon, hint: 'Servisler arası çağrılar ve tablolar' },
  { key: 'quality', label: 'Kod sağlığı', icon: PulseIcon, hint: 'Bakımı zorlaştıran yerler' },
  { key: 'report', label: 'Rapor', icon: ReportIcon, hint: 'PDF, HTML, Markdown, CSV olarak indir' }
];

/** Ekranın bağlantısını panoya kopyalar; pano kapalıysa elle kopyalanacak kutu açar. */
function ShareButton({ shareLink }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    const url = shareLink();
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt('Bağlantıyı kopyalayın:', url);
    }
  };
  return (
    <button type="button" className="cm-topbar-btn" onClick={copy} title="Bu ekranı açan bağlantı">
      <LinkIcon size={15} /> <span aria-live="polite">{copied ? 'Kopyalandı' : 'Paylaş'}</span>
    </button>
  );
}

/** Üst çubuk: marka, analiz edilen repo / commit, arama ve yardım. */
export function TopBar({ model, repoLabel, onSearchPick, onNew, onGlossary, onGuide, shareLink }) {
  const sha = model?.snapshot?.commit_sha;
  return (
    <header className="cm-topbar">
      <div className="cm-topbar-brand">
        <LogoMark size={26} />
        <span className="cm-topbar-name">CodeMap</span>
      </div>
      {model && (
        <div className="cm-topbar-repo" title={repoLabel}>
          <span className="cm-topbar-repo-name">{repoLabel}</span>
          {sha && <span className="cm-topbar-sha cm-mono" title={sha}>{sha.slice(0, 7)}</span>}
        </div>
      )}
      <div className="cm-topbar-search">
        {model && <SearchBox model={model} onPick={onSearchPick} />}
      </div>
      <div className="cm-topbar-actions">
        {model && onGuide && (
          <button type="button" className="cm-topbar-btn" onClick={onGuide}>Nasıl okunur?</button>
        )}
        {model && <ShareButton shareLink={shareLink} />}
        <button type="button" className="cm-topbar-btn" onClick={onGlossary}>
          <BookIcon size={15} /> Sözlük
        </button>
        {model && (
          <button type="button" className="cm-topbar-btn is-primary" onClick={onNew}>
            <PlusIcon size={15} /> Yeni analiz
          </button>
        )}
      </div>
    </header>
  );
}

/** Sol gezinme: sayfalar. Sayfanın yanında küçük bir sayı (ör. sorunlu dosya) gösterilebilir. */
export function NavRail({ page, onPage, badges = {}, available = {} }) {
  return (
    <nav className="cm-nav" aria-label="Sayfalar">
      {PAGES.filter((p) => available[p.key] !== false).map(({ key, label, icon: Icon, hint }) => (
        <button key={key} type="button" className={`cm-nav-item${page === key ? ' is-active' : ''}`}
          aria-current={page === key ? 'page' : undefined} onClick={() => onPage(key)} title={hint}>
          <Icon size={18} />
          <span className="cm-nav-label">{label}</span>
          {badges[key] ? <span className="cm-nav-badge">{badges[key]}</span> : null}
        </button>
      ))}
      <div className="cm-nav-foot">
        <div className="cm-nav-foot-title">Kısayollar</div>
        <div><kbd>1</kbd>–<kbd>6</kbd> sayfalar</div>
        <div><kbd>/</kbd> arama · <kbd>Esc</kbd> seçimi kaldır</div>
      </div>
    </nav>
  );
}
