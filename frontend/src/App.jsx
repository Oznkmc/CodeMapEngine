import { useCallback, useEffect, useMemo, useState } from 'react';
import { ReactFlowProvider } from 'reactflow';
import 'reactflow/dist/style.css';

import { analyzeRepo, repoLabelOf } from './api.js';
import DetailsPanel from './components/DetailsPanel.jsx';
import GraphCanvas from './components/GraphCanvas.jsx';
import { FitIcon } from './components/icons.jsx';
import { EmptyState, LoadingOverlay } from './components/Overlays.jsx';
import SearchBox from './components/SearchBox.jsx';
import Sidebar from './components/Sidebar.jsx';
import { toFlow } from './graph/flow.js';
import { computeImpact } from './graph/impact.js';
import { layoutView } from './graph/layout.js';
import { buildModel } from './graph/model.js';
import { buildView } from './graph/view.js';

// Bu sayıdan az düğümü olan repolarda tüm dosyalar açık başlar
const AUTO_EXPAND_LIMIT = 80;
// Büyük repolarda en fazla bu kadar API bağı açık başlar
const API_EXPAND_LIMIT = 8;
// "Tümünü aç" bundan büyük repolarda tarayıcıyı kilitleyebilir
const EXPAND_ALL_LIMIT = 1500;

const toggled = (set, value) => {
  const next = new Set(set);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  return next;
};

function Workspace() {
  // Analiz
  const [repoUrl, setRepoUrl] = useState('');
  const [targetNode, setTargetNode] = useState('');
  const [loading, setLoading] = useState(false);
  const [startedAt, setStartedAt] = useState(0);
  const [error, setError] = useState('');
  const [model, setModel] = useState(null);
  const [repoLabel, setRepoLabel] = useState('');

  // Görünüm
  const [expanded, setExpanded] = useState(() => new Set());
  const [hiddenKinds, setHiddenKinds] = useState(() => new Set());
  const [hiddenRelations, setHiddenRelations] = useState(() => new Set(['contains']));
  const [showIsolated, setShowIsolated] = useState(false);
  const [pinned, setPinned] = useState(() => new Set()); // bağlantısız olsa da gösterilecek dosyalar
  const [selectedId, setSelectedId] = useState(null);
  const [layout, setLayout] = useState(null); // { model, view, positions }
  const [fitRequest, setFitRequest] = useState(null);

  const requestFit = useCallback((ids = [], withImpact = false) => {
    setFitRequest((prev) => ({ key: (prev?.key ?? 0) + 1, ids, withImpact }));
  }, []);

  const view = useMemo(
    () =>
      model
        ? buildView(model, { expanded, hiddenKinds, hiddenRelations, showIsolated, keepIds: pinned })
        : null,
    [model, expanded, hiddenKinds, hiddenRelations, showIsolated, pinned]
  );

  // Yerleşim asenkron (ELK); yenisi gelene kadar eskisi ekranda kalır
  useEffect(() => {
    if (!view) return undefined;
    let cancelled = false;
    layoutView(view)
      .then((positions) => {
        if (!cancelled) setLayout({ model, view, positions });
      })
      .catch((err) => {
        if (!cancelled) setError(`Yerleşim hesaplanamadı: ${err.message}`);
      });
    return () => {
      cancelled = true;
    };
  }, [model, view]);

  const impact = useMemo(() => computeImpact(model, selectedId), [model, selectedId]);

  const toggleFile = useCallback(
    (fileId) => {
      setExpanded((prev) => toggled(prev, fileId));
      requestFit([fileId]);
    },
    [requestFit]
  );

  const flow = useMemo(() => {
    if (!layout || layout.model !== model) return { nodes: [], edges: [] };
    return toFlow({
      model,
      view: layout.view,
      positions: layout.positions,
      impact,
      selectedId,
      onToggle: toggleFile
    });
  }, [layout, model, impact, selectedId, toggleFile]);

  /** Bir yapıyı seçer; görünmüyorsa dosyasını açar ve ona yakınlaşır. */
  const selectAndReveal = useCallback(
    (id) => {
      const node = model?.nodes.get(id);
      if (!node) return;
      setSelectedId(id);
      if (node.id !== node.file) {
        setExpanded((prev) => (prev.has(node.file) ? prev : new Set(prev).add(node.file)));
        setHiddenKinds((prev) => (prev.has(node.kind) ? toggled(prev, node.kind) : prev));
      }
      const fileVisible = view?.items.some((item) => item.id === node.file);
      if (!fileVisible) setPinned((prev) => new Set(prev).add(node.file));
      requestFit([id], true);
    },
    [model, view, requestFit]
  );

  const analyze = async (url = repoUrl) => {
    const repo = url.trim();
    if (!repo) {
      setError('Lütfen bir GitHub repo adresi girin.');
      return;
    }
    setRepoUrl(repo);
    setLoading(true);
    setStartedAt(Date.now());
    setError('');
    try {
      const next = buildModel(await analyzeRepo(repo, targetNode.trim()));
      const focusFiles = Array.from(next.focusIds).map((id) => next.nodes.get(id).file);
      // Diller arası API bağı olan dosyalar açık başlar: çağıran ve uç noktayı tanımlayan
      const apiFiles = next.edges
        .filter((e) => e.relation === 'calls_api')
        .flatMap((e) => [next.nodes.get(e.source).file, next.nodes.get(e.target).file]);
      const initial = new Set([...focusFiles, ...apiFiles.slice(0, API_EXPAND_LIMIT * 2)]);
      setExpanded(new Set(next.nodes.size <= AUTO_EXPAND_LIMIT ? next.files.keys() : initial));
      setPinned(new Set());
      setSelectedId(next.focusIds.size === 1 ? Array.from(next.focusIds)[0] : null);
      setModel(next);
      setRepoLabel(repoLabelOf(repo));
      requestFit([]);
    } catch (err) {
      setError(err.message || 'Bir hata oluştu.');
    } finally {
      setLoading(false);
    }
  };

  // Esc seçimi kaldırır
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape' && !e.target.closest?.('input')) setSelectedId(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const actions = {
    toggleKind: (k) => setHiddenKinds((prev) => toggled(prev, k)),
    toggleRelation: (r) => setHiddenRelations((prev) => toggled(prev, r)),
    toggleIsolated: () => setShowIsolated((v) => !v),
    expandAll: () => {
      if (model.nodes.size > EXPAND_ALL_LIMIT) {
        setError(`Bu repo çok büyük (${model.nodes.size} yapı); dosyaları tek tek açın ya da arama kullanın.`);
        return;
      }
      setExpanded(new Set(model.files.keys()));
      requestFit([]);
    },
    collapseAll: () => {
      setExpanded(new Set());
      requestFit([]);
    }
  };

  const layoutPending = !!view && layout?.view !== view;
  const hasDetails = !!(model && selectedId && model.nodes.has(selectedId));

  return (
    <div className={`cm-app${hasDetails ? ' has-details' : ''}`}>
      <Sidebar
        repoUrl={repoUrl}
        setRepoUrl={setRepoUrl}
        targetNode={targetNode}
        setTargetNode={setTargetNode}
        onAnalyze={() => analyze()}
        loading={loading}
        error={error}
        model={model}
        repoLabel={repoLabel}
        filters={{ hiddenKinds, hiddenRelations, showIsolated }}
        actions={actions}
        hiddenFiles={view?.hiddenFiles ?? 0}
        onSelect={selectAndReveal}
        selectedId={selectedId}
      />

      <main className="cm-main">
        <div className="cm-toolbar">
          <SearchBox model={model} onPick={selectAndReveal} />
          <div className="cm-toolbar-info">
            {layoutPending && <span className="cm-pending">Yerleşim hesaplanıyor…</span>}
            {view && (
              <span className="cm-muted">
                {view.nodeCount.toLocaleString('tr-TR')} / {model.nodes.size.toLocaleString('tr-TR')} yapı ·{' '}
                {view.edges.length.toLocaleString('tr-TR')} bağlantı
              </span>
            )}
            <button
              type="button"
              className="cm-icon-btn"
              onClick={() => requestFit([])}
              disabled={!model}
              title="Haritayı ekrana sığdır"
              aria-label="Haritayı ekrana sığdır"
            >
              <FitIcon size={16} />
            </button>
          </div>
        </div>

        <div className="cm-canvas">
          <GraphCanvas
            nodes={flow.nodes}
            edges={flow.edges}
            onNodeClick={(id) => setSelectedId((cur) => (cur === id ? null : id))}
            onPaneClick={() => setSelectedId(null)}
            fitRequest={fitRequest}
            layoutKey={layout}
          />
          {!model && !loading && <EmptyState onExample={(url) => analyze(url)} disabled={loading} />}
          {loading && <LoadingOverlay startedAt={startedAt} />}
          {model && !impact && flow.nodes.length > 0 && (
            <div className="cm-canvas-hint">Bir yapıya tıklayın: onu değiştirmenin neleri etkileyeceği görünür.</div>
          )}
        </div>
      </main>

      {hasDetails && (
        <DetailsPanel
          key={selectedId}
          model={model}
          selectedId={selectedId}
          impact={impact}
          onSelect={selectAndReveal}
          onClose={() => setSelectedId(null)}
        />
      )}
    </div>
  );
}

export default function App() {
  return (
    <ReactFlowProvider>
      <Workspace />
    </ReactFlowProvider>
  );
}
