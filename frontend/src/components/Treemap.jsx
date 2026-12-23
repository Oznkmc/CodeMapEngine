import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { HEALTH } from '../graph/health.js';

/**
 * Sistem haritası: klasörler kutu, dosyalar içlerinde karo. Karo alanı satır
 * sayısıyla, rengi dosya sağlığıyla orantılı (graph/health.js). Squarified
 * treemap (Bruls, Huizing, van Wijk 2000); bağımlılıksız.
 */

const GROUP_HEADER = 20;
const GAP = 2;

function worst(row, side) {
  let sum = 0;
  let max = 0;
  let min = Infinity;
  row.forEach((r) => {
    sum += r.area;
    if (r.area > max) max = r.area;
    if (r.area < min) min = r.area;
  });
  const s2 = sum * sum;
  const side2 = side * side;
  return Math.max((side2 * max) / s2, s2 / (side2 * min));
}

function placeRow(row, rect, out) {
  const sum = row.reduce((s, r) => s + r.area, 0);
  if (rect.w >= rect.h) {
    const width = sum / rect.h;
    let y = rect.y;
    row.forEach((r) => {
      const h = r.area / width;
      out.push({ ...r, x: rect.x, y, w: width, h });
      y += h;
    });
    rect.x += width;
    rect.w -= width;
  } else {
    const height = sum / rect.w;
    let x = rect.x;
    row.forEach((r) => {
      const w = r.area / height;
      out.push({ ...r, x, y: rect.y, w, h: height });
      x += w;
    });
    rect.y += height;
    rect.h -= height;
  }
}

/** items: [{ value, ... }] -> [{ ...item, x, y, w, h }] */
function squarify(items, x, y, w, h) {
  const total = items.reduce((s, i) => s + i.value, 0);
  if (!total || w <= 0 || h <= 0) return [];
  const scale = (w * h) / total;
  const rest = items.filter((i) => i.value > 0).sort((a, b) => b.value - a.value)
    .map((i) => ({ ...i, area: i.value * scale }));
  const rect = { x, y, w, h };
  const out = [];
  let row = [];
  while (rest.length) {
    const side = Math.min(rect.w, rect.h);
    const next = rest[0];
    if (!row.length || worst([...row, next], side) <= worst(row, side)) {
      row.push(next);
      rest.shift();
    } else {
      placeRow(row, rect, out);
      row = [];
    }
  }
  if (row.length) placeRow(row, rect, out);
  return out;
}

/* Klasör ağacı: tek alt klasörlü boş zincirler birleşir (src/main/java/... -> tek kutu). */
function buildTree(model, ids) {
  const root = { name: '', dirs: new Map(), files: [] };
  ids.forEach((id) => {
    const dir = model.nodes.get(id)?.dir || '';
    let node = root;
    (dir ? dir.split('/') : []).forEach((seg) => {
      if (!node.dirs.has(seg)) node.dirs.set(seg, { name: seg, dirs: new Map(), files: [] });
      node = node.dirs.get(seg);
    });
    node.files.push(id);
  });
  return root;
}
function collapse(node) {
  let n = node;
  while (n.files.length === 0 && n.dirs.size === 1) {
    const [child] = n.dirs.values();
    n = { name: n.name ? `${n.name}/${child.name}` : child.name, dirs: child.dirs, files: child.files };
  }
  return n;
}
const allFiles = (n) => [...n.files, ...Array.from(n.dirs.values()).flatMap(allFiles)];
const shortName = (name) => {
  const parts = name.split('/');
  return parts.length > 2 ? `${parts[0]}/…/${parts[parts.length - 1]}` : name;
};

const SUB_HEADER = 15;

/** Klasör kutularını (iki düzey) ve dosya karolarını yerleştirir. */
function layout(model, health, width, height) {
  const lines = (id) => health.files.get(id).lines;
  const sum = (ids) => ids.reduce((s, id) => s + lines(id), 0);
  const root = collapse(buildTree(model, Array.from(health.files.keys())));
  const level1 = Array.from(root.dirs.values()).map(collapse)
    .map((d) => ({ key: d.name, node: d, value: sum(allFiles(d)) }));
  if (root.files.length) {
    level1.push({ key: '(kök)', node: { name: 'kök dosyalar', dirs: new Map(), files: root.files }, value: sum(root.files) });
  }
  const boxes = [];
  const tiles = [];
  const fill = (ids, r) => {
    if (r.w > 3 && r.h > 3) {
      squarify(ids.map((id) => ({ id, value: lines(id) })), r.x, r.y, r.w, r.h).forEach((t) => tiles.push(t));
    }
  };
  squarify(level1, 0, 0, width, height).forEach((g) => {
    boxes.push({ key: g.key, label: shortName(g.node.name), title: g.node.name, x: g.x, y: g.y, w: g.w, h: g.h, sub: false });
    const inner = { x: g.x + GAP, y: g.y + GROUP_HEADER, w: g.w - 2 * GAP, h: g.h - GROUP_HEADER - GAP };
    if (inner.w <= 3 || inner.h <= 3) return;
    const items = [
      ...Array.from(g.node.dirs.values()).map(collapse)
        .map((d) => ({ key: `${g.key}/${d.name}`, dir: d, value: sum(allFiles(d)) })),
      ...g.node.files.map((id) => ({ key: id, id, value: lines(id) }))
    ];
    squarify(items, inner.x, inner.y, inner.w, inner.h).forEach((it) => {
      if (it.id) {
        tiles.push(it);
        return;
      }
      const files = allFiles(it.dir);
      const labelled = it.w > 44 && it.h > 34;
      if (labelled) {
        boxes.push({ key: it.key, label: shortName(it.dir.name), title: it.dir.name,
          x: it.x, y: it.y, w: it.w, h: it.h, sub: true });
        fill(files, { x: it.x + 1, y: it.y + SUB_HEADER, w: it.w - 2, h: it.h - SUB_HEADER - 1 });
      } else {
        fill(files, it);
      }
    });
  });
  return { boxes, tiles, prefix: root.name };
}

export default function Treemap({ model, health, onSelect, height = 440 }) {
  const ref = useRef(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const { tiles, boxes, prefix } = useMemo(
    () => (width ? layout(model, health, width, height) : { tiles: [], boxes: [], prefix: '' }),
    [width, height, health, model]
  );

  return (
    <div className="cm-treemap-wrap">
      {prefix && <div className="cm-treemap-prefix cm-mono" title={prefix}>{prefix}/</div>}
      <div ref={ref} className="cm-treemap" style={{ height }} role="img"
        aria-label="Sistem haritası: klasörler ve dosyalar, sağlık durumuna göre renkli">
        {boxes.map((g) => (
          <div key={g.key} className={`cm-treemap-group${g.sub ? ' is-sub' : ''}`}
            style={{ left: g.x, top: g.y, width: g.w - 1, height: g.h - 1 }}>
            <span className="cm-treemap-group-label" title={g.title}>{g.label}</span>
          </div>
        ))}
        {tiles.map((t) => {
          const h = health.files.get(t.id);
          const node = model.nodes.get(t.id);
          const look = HEALTH[h.status];
          const big = t.w > 70 && t.h > 22;
          return (
            <button
              key={t.id}
              type="button"
              className={`cm-treemap-tile is-${h.status}`}
              style={{ left: t.x + 1, top: t.y + 1, width: Math.max(0, t.w - 2), height: Math.max(0, t.h - 2),
                '--tile': look.color }}
              title={`${t.id}\n${h.lines.toLocaleString('tr-TR')} satır · ${look.label}`
                + `${h.reasons.length ? ` (${h.reasons.join(', ')})` : ''}`}
              onClick={() => onSelect(t.id)}
            >
              {big && <span>{node?.fileName}</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}
