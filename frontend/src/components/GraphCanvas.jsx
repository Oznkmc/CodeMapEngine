import { useEffect, useMemo, useRef, useState } from 'react';
import ReactFlow, { Background, Controls, MiniMap, useReactFlow, useStore } from 'reactflow';
import { IMPACT_COLOR, KINDS } from '../theme.js';
import { ClusterGroupNode, ClusterNode, FileNode, GroupNode, LaneNode, SymbolNode } from './nodes.jsx';

const NODE_TYPES = {
  file: FileNode, fileGroup: GroupNode, symbol: SymbolNode, cluster: ClusterNode, clusterGroup: ClusterGroupNode,
  lane: LaneNode
};
const MIN_ZOOM = 0.05;

/**
 * Düğümlerin kapsadığı alan, yerleşimden bilinen konum ve boyutlarla.
 * React Flow'un fitView'ı yalnızca ölçülmüş (yani çizilmiş) düğümleri hesaba
 * katar; onlyRenderVisibleElements açıkken ekran dışındaki düğümler hiç
 * çizilmediği için yeni bir repo eski görünümün dışında kalınca sığdırma
 * çalışmıyordu.
 */
function boundsOf(list, byId) {
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  list.forEach((n) => {
    // Konumlar ebeveyne göreli; iç içe gruplarda tüm zincir toplanır
    let x = n.position.x;
    let y = n.position.y;
    for (let p = n.parentNode && byId.get(n.parentNode); p; p = p.parentNode && byId.get(p.parentNode)) {
      x += p.position.x;
      y += p.position.y;
    }
    x0 = Math.min(x0, x);
    y0 = Math.min(y0, y);
    x1 = Math.max(x1, x + (n.style?.width || 0));
    y1 = Math.max(y1, y + (n.style?.height || 0));
  });
  return { x0, y0, x1, y1 };
}

function miniMapColor(node) {
  if (node.type === 'lane') return 'rgba(228, 231, 236, 0.5)';
  const state = node.data?.state;
  if (state === 'affected') return IMPACT_COLOR;
  if (state === 'selected' || state === 'seed') return '#4F46E5';
  if (node.type === 'fileGroup' || node.type === 'clusterGroup') return '#E4E7EC';
  if (node.type === 'cluster') return '#98A2B3';
  return (KINDS[node.data?.info?.kind] || KINDS.unknown).color;
}

/**
 * Şerit başlıkları: haritanın üstünde sabit bir çubuk. Konum ve genişlik
 * yakınlaştırmayla birlikte değişir, yazı boyutu değişmez; uzaktan bakınca da
 * hangi sütunun hangi katman olduğu okunur.
 */
function LaneHeaders({ lanes }) {
  const [tx, , zoom] = useStore((s) => s.transform);
  if (!lanes.length) return null;
  return (
    <div className="cm-lane-headers" aria-hidden="true">
      {lanes.map((l) => {
        const width = l.style.width * zoom;
        return (
          <div key={l.id} className={`cm-lane-header lane-${l.data.index % 2 ? 'odd' : 'even'}`}
            style={{ left: l.position.x * zoom + tx, width }} title={`${l.data.label}: ${l.data.hint}`}>
            <span className="cm-lane-index">{l.data.index + 1}</span>
            {width > 70 && <span className="cm-lane-label">{l.data.label}</span>}
            {width > 170 && <span className="cm-lane-count">{l.data.shown} dosya</span>}
          </div>
        );
      })}
    </div>
  );
}

/**
 * fitRequest: { key, ids, withImpact } — key değiştiğinde (yeni yerleşim geldikten
 * sonra) ids düğümlerine, ids boşsa tüm haritaya yakınlaşır. withImpact ise
 * etkilenen düğümler de çerçeveye alınır.
 */
export default function GraphCanvas({ nodes, edges, onNodeClick, onPaneClick, fitRequest, layoutKey, pending }) {
  const { setViewport } = useReactFlow();
  const handled = useRef(null);
  const wrapper = useRef(null);
  const [hovered, setHovered] = useState(null);

  // Üzerine gelinen kutunun (ya da içindekilerin) çizgileri öne çıkar, diğerleri soluklaşır
  const shownEdges = useMemo(() => {
    if (!hovered) return edges;
    const parent = new Map(nodes.map((n) => [n.id, n.parentNode]));
    const touches = (id) => {
      for (let cur = id; cur; cur = parent.get(cur)) if (cur === hovered) return true;
      return false;
    };
    return edges.map((e) => {
      const on = touches(e.source) || touches(e.target);
      return {
        ...e,
        zIndex: on ? 30 : e.zIndex,
        style: { ...e.style, opacity: on ? 1 : 0.06, strokeWidth: on ? (e.style.strokeWidth || 1) + 0.8 : e.style.strokeWidth }
      };
    });
  }, [edges, nodes, hovered]);

  useEffect(() => {
    // Yeni yerleşim gelmeden sığdırılmaz: açılan grup eski kutuyla aynı kimliği taşır
    if (!fitRequest || handled.current === fitRequest.key || !nodes.length || pending) return undefined;
    const present = new Set(nodes.map((n) => n.id));
    const primary = (fitRequest.ids || []).filter((id) => present.has(id));
    if (fitRequest.ids?.length && !primary.length) return undefined; // yerleşim henüz gelmedi
    let ids = primary;
    if (fitRequest.withImpact) {
      const lit = nodes.filter((n) => ['selected', 'seed', 'affected'].includes(n.data.state) && !n.parentNode);
      ids = Array.from(new Set([...ids, ...lit.map((n) => n.id)]));
    }
    handled.current = fitRequest.key;
    const timer = setTimeout(() => {
      const box = wrapper.current?.getBoundingClientRect();
      if (!box?.width) return;
      const byId = new Map(nodes.map((n) => [n.id, n]));
      const frame = (list) => {
        const { x0, y0, x1, y1 } = boundsOf(list.length ? list.map((id) => byId.get(id)) : nodes, byId);
        const padding = list.length === 1 ? 0.6 : 0.15;
        const width = Math.max(1, x1 - x0) * (1 + 2 * padding);
        const height = Math.max(1, y1 - y0) * (1 + 2 * padding);
        return { x0, y0, x1, y1, zoom: Math.min(box.width / width, box.height / height, list.length ? 1.1 : 1) };
      };
      let f = frame(ids);
      // Etkilenenler en uzak yakınlaştırmada bile sığmıyorsa seçilen yapıyı ortala;
      // aksi halde seçilen ekran dışında kalabiliyor.
      if (f.zoom < MIN_ZOOM && primary.length && ids.length > primary.length) f = frame(primary);
      const { x0, y0, x1, y1 } = f;
      const zoom = Math.max(MIN_ZOOM, f.zoom);
      setViewport(
        { x: box.width / 2 - ((x0 + x1) / 2) * zoom, y: box.height / 2 - ((y0 + y1) / 2) * zoom, zoom },
        { duration: 450 }
      );
    }, 40);
    return () => clearTimeout(timer);
  }, [fitRequest, nodes, layoutKey, pending, setViewport]);

  return (
    <div ref={wrapper} className="cm-flow">
      <ReactFlow
        nodes={nodes}
        edges={shownEdges}
        nodeTypes={NODE_TYPES}
        onNodeMouseEnter={(_, node) => { if (node.type !== 'lane') setHovered(node.id); }}
        onNodeMouseLeave={() => setHovered(null)}
        onNodeClick={(_, node) => { if (node.type !== 'lane') onNodeClick(node.id); }}
        onPaneClick={onPaneClick}
        nodesConnectable={false}
        onlyRenderVisibleElements
        minZoom={MIN_ZOOM}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
      >
        <Background variant="dots" gap={20} size={1.2} color="#D0D5DD" />
        <Controls showInteractive={false} position="bottom-left" />
        <MiniMap pannable zoomable nodeColor={miniMapColor} nodeStrokeWidth={0} maskColor="rgba(246,247,249,0.75)" />
        <LaneHeaders lanes={nodes.filter((n) => n.type === 'lane')} />
      </ReactFlow>
    </div>
  );
}
