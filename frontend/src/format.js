/** Sayı biçimleri (Türkçe). */
export const fmt = (n) => (n ?? 0).toLocaleString('tr-TR');
export const pct = (x) => `%${Math.round((x || 0) * 100)}`;

// Sayfaların sırası: sol gezinme ve klavye kısayolları (1–6)
export const PAGE_KEYS = ['overview', 'map', 'impact', 'links', 'quality', 'report'];
