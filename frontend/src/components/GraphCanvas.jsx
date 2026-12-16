import { useEffect, useRef } from 'react';
import ReactFlow, { Background, Controls, MiniMap, useReactFlow } from 'reactflow';
import { IMPACT_COLOR, KINDS } from '../theme.js';
import { FileNode, GroupNode, SymbolNode } from './nodes.jsx';

const NODE_TYPES = { file: FileNode, fileGroup: GroupNode, symbol: SymbolNode };

function miniMapColor(node) {
  const state = node.data?.state;
  if (state === 'affected') return IMPACT_COLOR;
  if (state === 'selected' || state === 'seed') return '#4F46E5';
  if (node.type === 'fileGroup') return '#E4E7EC';
  return (KINDS[node.data?.info?.kind] || KINDS.unknown).color;
}

/**
 * fitRequest: { key, ids, withImpact } — key değiştiğinde (yeni yerleşim geldikten
 * sonra) ids düğümlerine, ids boşsa tüm haritaya yakınlaşır. withImpact ise
 * etkilenen düğümler de çerçeveye alınır.
 */
export default function GraphCanvas({ nodes, edges, onNodeClick, onPaneClick, fitRequest, layoutKey }) {
  const { fitView } = useReactFlow();
  const handled = useRef(null);

  useEffect(() => {
    if (!fitRequest || handled.current === fitRequest.key || !nodes.length) return undefined;
    const present = new Set(nodes.map((n) => n.id));
    let ids = (fitRequest.ids || []).filter((id) => present.has(id));
    if (fitRequest.ids?.length && !ids.length) return undefined; // yerleşim henüz gelmedi
    if (fitRequest.withImpact) {
      const lit = nodes.filter((n) => ['selected', 'seed', 'affected'].includes(n.data.state) && !n.parentNode);
      ids = Array.from(new Set([...ids, ...lit.map((n) => n.id)]));
    }
    handled.current = fitRequest.key;
    const timer = setTimeout(() => {
      fitView({
        nodes: ids.length ? ids.map((id) => ({ id })) : undefined,
        padding: ids.length === 1 ? 0.6 : 0.15,
        maxZoom: ids.length ? 1.1 : 1,
        duration: 450
      });
    }, 40);
    return () => clearTimeout(timer);
  }, [fitRequest, nodes, layoutKey, fitView]);

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={NODE_TYPES}
      onNodeClick={(_, node) => onNodeClick(node.id)}
      onPaneClick={onPaneClick}
      nodesConnectable={false}
      onlyRenderVisibleElements
      minZoom={0.05}
      maxZoom={2}
      proOptions={{ hideAttribution: true }}
    >
      <Background variant="dots" gap={20} size={1.2} color="#D0D5DD" />
      <Controls showInteractive={false} position="bottom-left" />
      <MiniMap pannable zoomable nodeColor={miniMapColor} nodeStrokeWidth={0} maskColor="rgba(246,247,249,0.75)" />
    </ReactFlow>
  );
}
