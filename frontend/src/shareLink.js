/**
 * Paylaşılabilir bağlantı: analiz edilen repo ve ekrandaki görünüm adresin
 * sorgu kısmında durur; bağlantıyı açan aynı ekranı görür.
 *
 *   ?repo=sahip/ad&ref=<dal|commit>&sayfa=map&sec=<düğüm kimliği>
 *
 * Varsayılan değerler yazılmaz; adres kısa kalır.
 */
import { PAGE_KEYS } from './format.js';

const REPO_RE = /^[\w.-]+\/[\w.-]+$/;
const GROUPINGS = ['folder', 'module'];

const shortRepo = (url) => url.trim()
  .replace(/^https?:\/\/(www\.)?github\.com\//i, '')
  .replace(/(\.git)?\/?$/, '');

/** Sorgu metninden paylaşılan durumu okur; geçerli bir repo yoksa null. */
export function readShare(search) {
  const params = new URLSearchParams(search);
  const repo = params.get('repo') || '';
  if (!REPO_RE.test(repo)) return null;
  const page = params.get('sayfa');
  const grouping = params.get('grup');
  return {
    repoUrl: `https://github.com/${repo}`,
    ref: params.get('ref') || '',
    focus: params.get('odak') || '',
    page: PAGE_KEYS.includes(page) ? page : 'overview',
    selectedId: params.get('sec') || null,
    arrangement: params.get('duzen') === 'free' ? 'free' : 'lanes',
    grouping: GROUPINGS.includes(grouping) ? grouping : 'none',
    keyOnly: params.get('tum') !== '1',
    showTests: params.get('test') === '1'
  };
}

/** Durumdan sorgu metni üretir ("?repo=..."). */
export function writeShare({ repoUrl, ref, focus, page, selectedId, arrangement, grouping, keyOnly, showTests }) {
  const params = new URLSearchParams({ repo: shortRepo(repoUrl) });
  if (ref) params.set('ref', ref);
  if (focus) params.set('odak', focus);
  if (page && page !== 'overview') params.set('sayfa', page);
  if (selectedId) params.set('sec', selectedId);
  if (arrangement === 'free') params.set('duzen', 'free');
  if (grouping && grouping !== 'none') params.set('grup', grouping);
  if (keyOnly === false) params.set('tum', '1');
  if (showTests) params.set('test', '1');
  // "/" ve ":" sorgu kısmında serbesttir; kodlanmadan okunaklı kalır
  return `?${params.toString().replace(/%2F/g, '/').replace(/%3A/g, ':')}`;
}
