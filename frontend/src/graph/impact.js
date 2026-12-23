import { membersOf } from './model.js';

/**
 * Etki analizi: seçilen yapı (ve içindekiler) değişirse ona bağımlı olan
 * her şey. Bağımlılık kenarları üzerinden geriye doğru genişlik öncelikli
 * arama yapılır; "içerir" ilişkisi yayılım sayılmaz (bir fonksiyon değişince
 * dosyası "etkilenmiş" sayılmaz, o dosyayı kullananlar sayılır).
 * İstisna tablolardır: kolon değişirse tablonun şeması değişir; tabloyu
 * okuyan, yazan ve ona eşlenen her şey etkilenir.
 *
 * Her etkilenen yapının bir de skoru vardır (Change Impact Graph): yol
 * boyunca kenar türünün ağırlığı ve her adımda λ sönümlenmesi çarpılır,
 * düğüm en güçlü yolun skorunu alır; birden çok değişen yapının skorları
 * 1 - Π(1 - skor) ile birleşir. Model (ağırlıklar, λ, eşikler) sunucunun
 * yanıtındaki impact_model'dir; sunucudaki /api/impact ile aynı hesaptır.
 *
 * Dönüş:
 *   seeds     değişen kabul edilen düğümler (seçilen + içindekiler)
 *   distance  etkilenen düğüm -> mesafe (1 = doğrudan)
 *   score     etkilenen düğüm -> skor (0..1)
 *   risk      etkilenen düğüm -> 'high' | 'medium' | 'low'
 *   riskCounts { high, medium, low }
 *   hotEdges  etki yolu üzerindeki kenarlar ("kaynak|hedef|ilişki")
 */

// Sunucu yanıtında model yoksa (eski sunucu) kullanılan varsayılanlar
export const DEFAULT_IMPACT_MODEL = {
  weights: {
    calls_api: 1.0, handled_by: 1.0, contains: 1.0, writes_table: 0.9, reads_table: 0.9, inherits: 0.9,
    calls: 0.8, renders_component: 0.8, maps_to: 0.8, foreign_key: 0.6, uses: 0.5, imports_file: 0.3
  },
  default_weight: 0.5,
  decay: 0.85,
  thresholds: { high: 0.5, medium: 0.25 }
};

const passes = (model, e) => e.relation !== 'contains' || model.nodes.get(e.source).kind === 'table';

export function riskOf(score, impactModel = DEFAULT_IMPACT_MODEL) {
  if (score >= impactModel.thresholds.high) return 'high';
  if (score >= impactModel.thresholds.medium) return 'medium';
  return 'low';
}

/** Tek bir değişen düğümden en güçlü yol skorları (en-iyi-önce arama). */
function propagate(model, seed, impactModel) {
  const { weights, default_weight: fallback, decay } = impactModel;
  const best = new Map([[seed, 1]]);
  // Küçük ikili yığın: [skor, düğüm], en büyük skor önce
  const heap = [[1, seed]];
  const push = (item) => {
    heap.push(item);
    let i = heap.length - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (heap[p][0] >= heap[i][0]) break;
      [heap[p], heap[i]] = [heap[i], heap[p]];
      i = p;
    }
  };
  const pop = () => {
    const top = heap[0];
    const last = heap.pop();
    if (heap.length) {
      heap[0] = last;
      let i = 0;
      for (;;) {
        const l = 2 * i + 1;
        const r = l + 1;
        let m = i;
        if (l < heap.length && heap[l][0] > heap[m][0]) m = l;
        if (r < heap.length && heap[r][0] > heap[m][0]) m = r;
        if (m === i) break;
        [heap[m], heap[i]] = [heap[i], heap[m]];
        i = m;
      }
    }
    return top;
  };

  while (heap.length) {
    const [score, id] = pop();
    if (score < best.get(id)) continue;
    model.incoming.get(id).forEach((e) => {
      if (!passes(model, e)) return;
      const next = score * (weights[e.relation] ?? fallback) * decay;
      if (next > (best.get(e.source) ?? 0)) {
        best.set(e.source, next);
        push([next, e.source]);
      }
    });
  }
  return best;
}

export function computeImpact(model, selectedId) {
  if (!model || !selectedId || !model.nodes.has(selectedId)) return null;
  const impactModel = model.impactModel || DEFAULT_IMPACT_MODEL;

  const seeds = new Set(membersOf(model, selectedId));
  const distance = new Map();
  const hotEdges = new Set();

  let frontier = Array.from(seeds);
  let depth = 0;
  while (frontier.length) {
    depth += 1;
    const next = [];
    frontier.forEach((id) => {
      model.incoming.get(id).forEach((e) => {
        if (!passes(model, e)) return;
        if (seeds.has(e.source)) return;
        hotEdges.add(`${e.source}|${e.target}|${e.relation}`);
        if (!distance.has(e.source)) {
          distance.set(e.source, depth);
          next.push(e.source);
        }
      });
    });
    frontier = next;
  }

  // Ağırlıklı skor: yalnızca bağımlısı olan değişen düğümlerden yayılır
  const miss = new Map();
  seeds.forEach((seed) => {
    if (!model.incoming.get(seed).length) return;
    propagate(model, seed, impactModel).forEach((s, id) => {
      if (!distance.has(id)) return;
      miss.set(id, (miss.get(id) ?? 1) * (1 - s));
    });
  });
  const score = new Map();
  const risk = new Map();
  const riskCounts = { high: 0, medium: 0, low: 0 };
  distance.forEach((_, id) => {
    const s = 1 - (miss.get(id) ?? 1);
    const r = riskOf(s, impactModel);
    score.set(id, s);
    risk.set(id, r);
    riskCounts[r] += 1;
  });

  const files = new Set(Array.from(distance.keys()).map((id) => model.nodes.get(id).file));
  return { seeds, distance, score, risk, riskCounts, hotEdges, fileCount: files.size };
}

/**
 * Sunucunun değişiklik etkisi raporunu (POST /api/jobs/impact) haritadaki
 * vurgu biçimine çevirir: değişen semboller "seed", etkilenenler skor ve
 * riskleriyle. Rapor başka bir commit'e ait olabilir; haritada bulunmayan
 * kimlikler yalnızca raporda listelenir.
 */
export function impactFromReport(model, report) {
  if (!model || !report) return null;
  const seeds = new Set(report.changed.map((c) => c.id).filter((id) => model.nodes.has(id)));
  const distance = new Map();
  const score = new Map();
  const risk = new Map();
  const riskCounts = { high: 0, medium: 0, low: 0 };
  const hotEdges = new Set();

  report.affected.forEach((a) => {
    if (!model.nodes.has(a.id) || seeds.has(a.id)) return;
    distance.set(a.id, a.distance);
    score.set(a.id, a.score);
    risk.set(a.id, a.risk);
    riskCounts[a.risk] += 1;
    // Açıklama zinciri: etkilenen -> ... -> değişen; her adım bir bağımlılık kenarı
    const chain = a.chain || [];
    for (let i = 0; i + 1 < chain.length; i += 1) {
      (model.outgoing.get(chain[i]) || []).forEach((e) => {
        if (e.target === chain[i + 1]) hotEdges.add(`${e.source}|${e.target}|${e.relation}`);
      });
      // Kolon -> tablo gibi "içerir" adımları ters yöndedir
      (model.incoming.get(chain[i]) || []).forEach((e) => {
        if (e.source === chain[i + 1]) hotEdges.add(`${e.source}|${e.target}|${e.relation}`);
      });
    }
  });

  const files = new Set(Array.from(distance.keys()).map((id) => model.nodes.get(id).file));
  return { seeds, distance, score, risk, riskCounts, hotEdges, fileCount: files.size, fromReport: true };
}

/**
 * Etki alanı en geniş dosyalar: en çok bağımlısı olan adaylar (candidates)
 * arasında her biri için etki hesaplanır, etkilenen dosya sayısına göre sıralanır.
 */
export function widestImpact(model, n = 8, candidates = 40) {
  return Array.from(model.files.keys()).filter((id) => model.nodes.get(id).kind === 'file')
    .sort((a, b) => (model.nodes.get(b).metrics?.ca ?? 0) - (model.nodes.get(a).metrics?.ca ?? 0))
    .slice(0, candidates)
    .map((id) => {
      const imp = computeImpact(model, id);
      return { id, name: model.nodes.get(id).fileName, files: imp?.fileCount || 0,
        high: imp?.riskCounts.high || 0, symbols: imp?.distance.size || 0 };
    })
    .filter((x) => x.files > 0)
    .sort((a, b) => b.files - a.files || b.high - a.high)
    .slice(0, n);
}
