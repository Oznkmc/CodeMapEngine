import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ReactFlowProvider } from 'reactflow';
import 'reactflow/dist/style.css';

import { analyzeRepo, compareCommits, repoLabelOf } from './api.js';
import DetailsPanel from './components/DetailsPanel.jsx';
import GraphCanvas from './components/GraphCanvas.jsx';
import { GlossaryDialog, GuideCard } from './components/Help.jsx';
import ImpactReport from './components/ImpactReport.jsx';
import { FitIcon } from './components/icons.jsx';
import { EmptyState, LoadingOverlay, NoSourcesState } from './components/Overlays.jsx';
import SearchBox from './components/SearchBox.jsx';
import Sidebar from './components/Sidebar.jsx';
import { toFlow } from './graph/flow.js';
import { computeImpact, impactFromReport } from './graph/impact.js';
import { layoutView } from './graph/layout.js';
import { buildModel } from './graph/model.js';
import { buildGroups, buildView, isGroupId } from './graph/view.js';

// Bu sayıdan az düğümü olan repolarda tüm dosyalar açık başlar
const AUTO_EXPAND_LIMIT = 80;
// Büyük repolarda en fazla bu kadar API bağı açık başlar
const API_EXPAND_LIMIT = 8;
// "Tümünü aç" bundan büyük repolarda tarayıcıyı kilitleyebilir
const EXPAND_ALL_LIMIT = 1500;
// Bundan çok dosyası olan repolar klasörlere gruplanmış başlar (bilişsel yük)
const AUTO_GROUP_FILES = 150;

const toggled = (set, value) => {
  const next = new Set(set);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  return next;
};

function Workspace() {
  // Analiz
  const [repoUrl, setRepoUrl] = useState('');
  const [branch, setBranch] = useState(''); // dal / etiket / commit; boşsa varsayılan dal
  const [targetNode, setTargetNode] = useState('');
  const [loading, setLoading] = useState(null); // null | 'analyze' | 'impact'
  const [startedAt, setStartedAt] = useState(0);
  const [job, setJob] = useState(null); // çalışan işin son durumu (aşama, ilerleme)
  const abortRef = useRef(null);
  const [error, setError] = useState('');
  const [compareError, setCompareError] = useState('');
  const [report, setReport] = useState(null); // değişiklik etkisi raporu
  const [showReport, setShowReport] = useState(false);
  const [accuracy, setAccuracy] = useState(null); // güven paneli: geçmişle ölçülen isabet
  const [model, setModel] = useState(null);
  const [repoLabel, setRepoLabel] = useState('');

  // Görünüm
  const [expanded, setExpanded] = useState(() => new Set());
  const [hiddenKinds, setHiddenKinds] = useState(() => new Set());
  const [hiddenRelations, setHiddenRelations] = useState(() => new Set(['contains']));
  const [showIsolated, setShowIsolated] = useState(false);
  const [pinned, setPinned] = useState(() => new Set()); // bağlantısız olsa da gösterilecek dosyalar
  const [selectedId, setSelectedId] = useState(null);
  const [grouping, setGrouping] = useState('none');
  const [openGroups, setOpenGroups] = useState(() => new Set());
  const [impactOnly, setImpactOnly] = useState(false);
  const [layout, setLayout] = useState(null); // { model, view, positions }
  const [fitRequest, setFitRequest] = useState(null);
  // Öğretici: "Harita nasıl okunur?" kartı ilk analizde bir kez açılır
  const [guideOpen, setGuideOpen] = useState(false);
  const [glossaryOpen, setGlossaryOpen] = useState(false);

  const requestFit = useCallback((ids = [], withImpact = false) => {
    setFitRequest((prev) => ({ key: (prev?.key ?? 0) + 1, ids, withImpact }));
  }, []);

  const groups = useMemo(() => buildGroups(model, grouping), [model, grouping]);

  // Seçim varsa seçimin etkisi; yoksa açık rapor haritada gösterilir
  const reportImpact = useMemo(
    () => (showReport ? impactFromReport(model, report) : null),
    [model, report, showReport]
  );
  const selectionImpact = useMemo(() => computeImpact(model, selectedId), [model, selectedId]);
  const impact = selectionImpact || reportImpact;

  // "Yalnızca etki yolu": seçilen/değişen ve etkilenen yapıların dosyaları
  const onlyFiles = useMemo(() => {
    if (!impactOnly || !impact) return null;
    const ids = [...impact.seeds, ...impact.distance.keys()];
    return new Set(ids.map((id) => model.nodes.get(id).file));
  }, [impactOnly, impact, model]);

  const view = useMemo(
    () =>
      model
        ? buildView(model, {
          expanded, hiddenKinds, hiddenRelations, showIsolated, keepIds: pinned,
          grouping: groups, openGroups, onlyFiles
        })
        : null,
    [model, expanded, hiddenKinds, hiddenRelations, showIsolated, pinned, groups, openGroups, onlyFiles]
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

  const toggleGroup = useCallback(
    (groupId) => {
      setOpenGroups((prev) => toggled(prev, groupId));
      requestFit([groupId]);
    },
    [requestFit]
  );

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
      onToggle: toggleFile,
      onToggleGroup: toggleGroup
    });
  }, [layout, model, impact, selectedId, toggleFile, toggleGroup]);

  /** Bir yapıyı seçer; görünmüyorsa dosyasını açar ve ona yakınlaşır. */
  const selectAndReveal = useCallback(
    (id) => {
      const node = model?.nodes.get(id);
      if (!node) return;
      setSelectedId(id);
      const group = groups.groupOf.get(node.file);
      if (group) setOpenGroups((prev) => (prev.has(group) ? prev : new Set(prev).add(group)));
      if (node.id !== node.file) {
        setExpanded((prev) => (prev.has(node.file) ? prev : new Set(prev).add(node.file)));
        setHiddenKinds((prev) => (prev.has(node.kind) ? toggled(prev, node.kind) : prev));
      }
      const fileVisible = view?.items.some((item) => item.id === node.file
        || (item.children || []).some((c) => c.id === node.file));
      if (!fileVisible) setPinned((prev) => new Set(prev).add(node.file));
      requestFit([id], true);
    },
    [model, view, groups, requestFit]
  );

  const startJob = (kind) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(kind);
    setJob(null);
    setStartedAt(Date.now());
    return { signal: controller.signal, onProgress: setJob };
  };
  const endJob = (controller) => {
    if (abortRef.current === controller) abortRef.current = null;
    setLoading(null);
    setJob(null);
  };
  const cancelJob = () => abortRef.current?.abort();

  const analyze = async (url = repoUrl, ref = branch) => {
    const repo = url.trim();
    const gitRef = ref.trim();
    if (!repo) {
      setError('Lütfen bir GitHub repo adresi girin.');
      return;
    }
    setRepoUrl(repo);
    setBranch(gitRef);
    setError('');
    const options = startJob('analyze');
    const controller = abortRef.current;
    try {
      const next = buildModel(await analyzeRepo(repo, targetNode.trim(), options, gitRef));
      next.repoUrl = repo; // kod görüntüleyici: form sonradan değişse de analiz edilen repo
      const focusFiles = Array.from(next.focusIds).map((id) => next.nodes.get(id).file);
      // Diller arası API bağı olan dosyalar açık başlar: çağıran ve uç noktayı tanımlayan
      const apiFiles = next.edges
        .filter((e) => e.relation === 'calls_api')
        .flatMap((e) => [next.nodes.get(e.source).file, next.nodes.get(e.target).file]);
      const initial = new Set([...focusFiles, ...apiFiles.slice(0, API_EXPAND_LIMIT * 2)]);
      setExpanded(new Set(next.nodes.size <= AUTO_EXPAND_LIMIT ? next.files.keys() : initial));
      setPinned(new Set());
      const startGrouping = next.files.size > AUTO_GROUP_FILES ? 'folder' : 'none';
      const startGroups = buildGroups(next, startGrouping);
      setGrouping(startGrouping);
      // Gruplar kapalı başlar (servisler / klasörler arası genel görünüm); yalnızca odak açılır
      setOpenGroups(new Set(focusFiles.map((f) => startGroups.groupOf.get(f)).filter(Boolean)));
      setImpactOnly(false);
      setReport(null);
      setShowReport(false);
      setCompareError('');
      setSelectedId(next.focusIds.size === 1 ? Array.from(next.focusIds)[0] : null);
      setModel(next);
      if (!localStorage.getItem('cm-guide-seen')) setGuideOpen(true);
      setRepoLabel(gitRef ? `${repoLabelOf(repo)} @ ${gitRef}` : repoLabelOf(repo));
      requestFit([]);
    } catch (err) {
      if (err.name !== 'AbortError') setError(err.message || 'Bir hata oluştu.');
    } finally {
      endJob(controller);
    }
  };

  const compare = async (params) => {
    setCompareError('');
    const options = startJob('impact');
    const controller = abortRef.current;
    try {
      const result = await compareCommits({ repoUrl, ...params }, options);
      setReport(result);
      setShowReport(true);
      setSelectedId(null);
      requestFit([], false);
    } catch (err) {
      if (err.name !== 'AbortError') setCompareError(err.message || 'Bir hata oluştu.');
    } finally {
      endJob(controller);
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
    toggleImpactOnly: () => {
      setImpactOnly((v) => !v);
      requestFit([], true);
    },
    setGrouping: (g) => {
      setGrouping(g);
      setOpenGroups(new Set());
      requestFit([]);
    },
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
      setOpenGroups(new Set());
      requestFit([]);
    }
  };

  const impactProps = {
    repoUrl,
    snapshotSha: model?.snapshot?.commit_sha,
    onCompare: compare,
    busy: loading === 'impact',
    error: compareError,
    hasReport: !!report && !showReport,
    onShowReport: () => {
      setShowReport(true);
      setSelectedId(null);
    }
  };

  const layoutPending = !!view && layout?.view !== view;
  const hasDetails = !!(model && selectedId && model.nodes.has(selectedId));
  const reportOpen = !hasDetails && showReport && !!report;

  return (
    <div className={`cm-app${hasDetails || reportOpen ? ' has-details' : ''}${reportOpen ? ' has-report' : ''}`}>
      <Sidebar
        repoUrl={repoUrl}
        setRepoUrl={setRepoUrl}
        branch={branch}
        setBranch={setBranch}
        targetNode={targetNode}
        setTargetNode={setTargetNode}
        onAnalyze={() => analyze()}
        loading={loading === 'analyze'}
        error={error}
        model={model}
        repoLabel={repoLabel}
        filters={{ hiddenKinds, hiddenRelations, showIsolated, grouping, impactOnly }}
        actions={actions}
        impactProps={impactProps}
        accuracy={accuracy}
        setAccuracy={setAccuracy}
        hasImpact={!!impact}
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
            {model && (
              <button type="button" className="cm-text-btn" onClick={() => setGuideOpen((v) => !v)}>
                Nasıl okunur?
              </button>
            )}
            <button type="button" className="cm-text-btn" onClick={() => setGlossaryOpen(true)}>
              Sözlük
            </button>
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
            onNodeClick={(id) => {
              if (isGroupId(id)) toggleGroup(id);
              else setSelectedId((cur) => (cur === id ? null : id));
            }}
            onPaneClick={() => setSelectedId(null)}
            fitRequest={fitRequest}
            layoutKey={layout}
            pending={layoutPending}
          />
          {!model && !loading && <EmptyState onExample={(url) => analyze(url, '')} disabled={!!loading} />}
          {model?.notice && !loading && (
            <NoSourcesState notice={model.notice} branch={model.snapshot?.ref || ''}
              onPickBranch={(name) => analyze(repoUrl, name)} disabled={!!loading} />
          )}
          {loading && <LoadingOverlay startedAt={startedAt} kind={loading} job={job} onCancel={cancelJob} />}
          {model && !impact && !guideOpen && flow.nodes.length > 0 && (
            <div className="cm-canvas-hint">
              Bir kutuya tıklayın: onu değiştirirseniz nelerin etkileneceği kırmızıyla görünür.
            </div>
          )}
          {model && impact && !guideOpen && (
            <div className="cm-canvas-legend" aria-label="Renklerin anlamı">
              <span><i className="cm-swatch is-selected" /> seçilen / değişen</span>
              <span><i className="cm-swatch is-affected" /> etkilenen</span>
              <span><i className="cm-swatch is-dim" /> ilgisiz</span>
            </div>
          )}
          {model && guideOpen && !loading && (
            <GuideCard
              kinds={model.stats.kindCounts}
              onClose={() => {
                localStorage.setItem('cm-guide-seen', '1');
                setGuideOpen(false);
              }}
              onGlossary={() => setGlossaryOpen(true)}
            />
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
          onBack={report && showReport ? () => setSelectedId(null) : null}
        />
      )}
      {glossaryOpen && <GlossaryDialog onClose={() => setGlossaryOpen(false)} />}
      {reportOpen && (
        <ImpactReport
          key={report.jobId}
          report={report}
          model={model}
          accuracy={accuracy?.repo === report.repo ? accuracy : null}
          onSelect={selectAndReveal}
          onClose={() => setShowReport(false)}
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
