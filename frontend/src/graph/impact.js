import { membersOf } from './model.js';

/**
 * Etki analizi: seçilen yapı (ve içindekiler) değişirse ona bağımlı olan
 * her şey. Bağımlılık kenarları üzerinden geriye doğru genişlik öncelikli
 * arama yapılır; "içerir" ilişkisi yayılım sayılmaz (bir fonksiyon değişince
 * dosyası "etkilenmiş" sayılmaz, o dosyayı kullananlar sayılır).
 * İstisna tablolardır: kolon değişirse tablonun şeması değişir; tabloyu
 * okuyan, yazan ve ona eşlenen her şey etkilenir.
 *
 * Dönüş:
 *   seeds     değişen kabul edilen düğümler (seçilen + içindekiler)
 *   distance  etkilenen düğüm -> mesafe (1 = doğrudan)
 *   hotEdges  etki yolu üzerindeki kenarlar ("kaynak|hedef|ilişki")
 */
export function computeImpact(model, selectedId) {
  if (!model || !selectedId || !model.nodes.has(selectedId)) return null;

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
        if (e.relation === 'contains' && model.nodes.get(e.source).kind !== 'table') return;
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

  const files = new Set(Array.from(distance.keys()).map((id) => model.nodes.get(id).file));
  return { seeds, distance, hotEdges, fileCount: files.size };
}
