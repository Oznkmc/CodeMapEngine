/**
 * Backend ile konuşan tek yer.
 *
 * Uzun işlemler (analiz, iki commit karşılaştırması) arka plan işi olarak
 * başlatılır: POST /api/jobs/... iş kimliği döndürür, durum
 * GET /api/jobs/{id} ile sorgulanır. İlerleme (aşama, ayrıştırılan dosya
 * sayısı) onProgress'e iletilir; AbortSignal işi sunucuda da iptal eder.
 */

const POLL_MS = 400;

async function request(url, { method = 'GET', body, signal } = {}) {
  let response;
  try {
    response = await fetch(url, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal
    });
  } catch (err) {
    if (err.name === 'AbortError') throw err;
    throw new Error('Sunucuya ulaşılamadı. Backend çalışıyor mu?', { cause: err });
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const error = new Error(data?.detail || `Sunucu hatası (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

const sleep = (ms, signal) => new Promise((resolve, reject) => {
  const timer = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => {
    clearTimeout(timer);
    reject(new DOMException('İptal edildi', 'AbortError'));
  }, { once: true });
});

/** İşi başlatır, bitene kadar izler; sonucu döndürür. */
export async function runJob(kind, body, { onProgress, onStart, signal } = {}) {
  let job = await request(`/api/jobs/${kind}`, { method: 'POST', body, signal });
  onStart?.(job.id);
  const cancel = () => {
    fetch(`/api/jobs/${job.id}`, { method: 'DELETE' }).catch(() => {});
  };
  signal?.addEventListener('abort', cancel, { once: true });
  try {
    while (job.status === 'queued' || job.status === 'running') {
      onProgress?.(job);
      await sleep(POLL_MS, signal);
      job = await request(`/api/jobs/${job.id}`, { signal });
    }
  } finally {
    signal?.removeEventListener('abort', cancel);
  }
  onProgress?.(job);
  if (job.status !== 'done') {
    const error = new Error(job.error?.detail || 'İş tamamlanamadı.');
    error.status = job.error?.status_code;
    throw error;
  }
  return { ...job.result, jobId: job.id };
}

export const analyzeRepo = (repoUrl, targetNode, options, ref = '') =>
  runJob('analyze', { repo_url: repoUrl, target_node: targetNode, ref }, options);

export const compareCommits = ({ repoUrl, base, head, pr }, options) =>
  runJob('impact', {
    repo_url: repoUrl,
    base: base || '',
    head: head || '',
    pr: pr === '' || pr === undefined || pr === null ? null : Number(pr),
    limit: 500
  }, options);

/** Etki tahminini reponun commit geçmişiyle sınar (güven paneli). */
export const measureAccuracy = ({ repoUrl, commitSha, commits = 1000 }, options) =>
  runJob('accuracy', { repo_url: repoUrl, commit_sha: commitSha || '', commits }, options);

export const reportUrl = (jobId, format = 'html') => `/api/jobs/${jobId}/report?format=${format}`;

export const listSnapshots = (repoUrl) =>
  request(`/api/snapshots?repo_url=${encodeURIComponent(repoUrl)}`);

export const listQueries = () => request('/api/queries');

/** Analiz edilen commit'teki bir kaynak dosyanın metni (kod görüntüleyici). */
export const fetchSource = (repoUrl, commitSha, path) =>
  request(`/api/source?${new URLSearchParams({ repo_url: repoUrl, commit_sha: commitSha || '', path })}`);

export const runQuery = (repoUrl, name, params, commitSha = '') =>
  request('/api/query', { method: 'POST', body: { repo_url: repoUrl, name, params, commit_sha: commitSha } });

/** "https://github.com/pallets/itsdangerous" -> "pallets/itsdangerous" */
export function repoLabelOf(url) {
  const match = /github\.com\/([^/]+\/[^/]+?)(?:\.git)?\/?$/.exec(url.trim());
  return match ? match[1] : url.trim();
}
