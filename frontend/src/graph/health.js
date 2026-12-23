/**
 * Dosya sağlığı: genel bakış panosu ve sistem haritası için üç sınıf.
 * Ölçütler sabit ve açık; arayüzde aynen anlatılır (HEALTH_RULES).
 *
 *   sorunlu  döngüsel bağımlılıkta, aşırı büyük sınıf içeriyor ya da
 *            karmaşıklığı eşiğin iki katını aşan bir fonksiyonu var
 *   dikkat   karmaşıklığı eşiği aşan bir fonksiyonu var ya da değiştirmesi
 *            en riskli dosyalar arasında
 *   sağlıklı diğerleri
 */

export const HEALTH = {
  good: { label: 'Sağlıklı', color: '#12B76A', soft: '#ECFDF3', text: '#067647' },
  warn: { label: 'Dikkat', color: '#F79009', soft: '#FFFAEB', text: '#B54708' },
  bad: { label: 'Sorunlu', color: '#F04438', soft: '#FEF3F2', text: '#B42318' }
};

export function healthRules(limit) {
  return {
    bad: `Döngüsel bağımlılıkta, aşırı büyük sınıf içeriyor ya da karmaşıklığı ${limit * 2}'yi aşan fonksiyonu var`,
    warn: `Karmaşıklığı ${limit}'u aşan fonksiyonu var ya da değiştirmesi en riskli dosyalardan`,
    good: 'Yukarıdakilerin hiçbiri yok'
  };
}

/** Map(dosya -> { status, reasons, lines, maxComplexity, risk }) ve özet. */
export function fileHealth(model) {
  const metrics = model.metrics || {};
  const limit = metrics.thresholds?.complex_function ?? 10;
  const inCycle = new Set((metrics.cycles || []).flatMap((c) => c.members));
  const godFiles = new Set((metrics.god_classes || []).map((c) => model.nodes.get(c.id)?.file).filter(Boolean));
  const risky = new Map((metrics.risky_files || []).slice(0, 10).map((r) => [r.id, r.score]));

  const result = new Map();
  const totals = { good: { files: 0, lines: 0 }, warn: { files: 0, lines: 0 }, bad: { files: 0, lines: 0 } };
  model.files.forEach((members, fileId) => {
    const node = model.nodes.get(fileId);
    if (!node || node.kind !== 'file') return;
    let maxComplexity = 0;
    let complexity = 0;
    members.forEach((id) => {
      const c = model.nodes.get(id)?.metrics?.complexity;
      if (typeof c === 'number') {
        complexity += c;
        if (c > maxComplexity) maxComplexity = c;
      }
    });
    const reasons = [];
    if (inCycle.has(fileId)) reasons.push('döngüsel bağımlılık');
    if (godFiles.has(fileId)) reasons.push('aşırı büyük sınıf');
    if (maxComplexity > limit * 2) reasons.push(`karmaşıklık ${maxComplexity}`);
    let status = reasons.length ? 'bad' : 'good';
    if (status === 'good') {
      if (maxComplexity > limit) reasons.push(`karmaşıklık ${maxComplexity}`);
      if (risky.has(fileId)) reasons.push('değiştirmesi riskli');
      if (reasons.length) status = 'warn';
    }
    const lines = node.metrics?.lines || Math.max(1, members.length * 10);
    result.set(fileId, {
      status, reasons, lines, maxComplexity, complexity,
      dependents: node.metrics?.ca ?? 0, risk: risky.get(fileId) || 0
    });
    totals[status].files += 1;
    totals[status].lines += lines;
  });
  const allLines = totals.good.lines + totals.warn.lines + totals.bad.lines || 1;
  return {
    files: result,
    totals,
    share: {
      good: totals.good.lines / allLines, warn: totals.warn.lines / allLines, bad: totals.bad.lines / allLines
    },
    lines: allLines,
    limit
  };
}

/** Genel durum: sorunlu satır oranına göre tek rozet. */
export function overallStatus(share) {
  if (share.bad > 0.15) return 'bad';
  if (share.bad + share.warn > 0.25) return 'warn';
  return 'good';
}
