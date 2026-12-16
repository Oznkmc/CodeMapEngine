const API_URL = '/api/analyze';
const TIMEOUT_MS = 180000; // büyük repolar için 3 dakika

/** Repoyu analiz ettirir; hata durumunda kullanıcıya gösterilecek mesajla Error fırlatır. */
export async function analyzeRepo(repoUrl, targetNode) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const response = await fetch(API_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ repo_url: repoUrl, target_node: targetNode }),
      signal: controller.signal
    });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new Error(body?.detail || `Sunucu hatası (${response.status}).`);
    }
    return await response.json();
  } catch (err) {
    if (err.name === 'AbortError') throw new Error(`İstek ${TIMEOUT_MS / 1000} saniye içinde tamamlanmadı.`, { cause: err });
    if (err instanceof TypeError) throw new Error('Sunucuya ulaşılamadı. Backend çalışıyor mu?', { cause: err });
    throw err;
  } finally {
    clearTimeout(timeout);
  }
}

/** "https://github.com/pallets/itsdangerous" -> "pallets/itsdangerous" */
export function repoLabelOf(url) {
  const match = /github\.com\/([^/]+\/[^/]+?)(?:\.git)?\/?$/.exec(url.trim());
  return match ? match[1] : url.trim();
}
