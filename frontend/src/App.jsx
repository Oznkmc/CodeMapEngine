import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ReactFlowProvider } from 'reactflow';
import 'reactflow/dist/style.css';

import { analyzeRepo, compareCommits, repoLabelOf } from './api.js';
import DetailsPanel from './components/DetailsPanel.jsx';
import GraphCanvas from './components/GraphCanvas.jsx';
import { GlossaryDialog, GuideCard } from './components/Help.jsx';
import ImpactReport from './components/ImpactReport.jsx';
import { FitIcon } from './components/icons.jsx';
import Landing from './components/Landing.jsx';
import { LoadingOverlay, NoSourcesState } from './components/Overlays.jsx';
import Overview from './components/Overview.jsx';
import HealthPage from './components/pages/HealthPage.jsx';
import ImpactPage from './components/pages/ImpactPage.jsx';
import LinksPage from './components/pages/LinksPage.jsx';
import { NavRail, TopBar } from './components/Shell.jsx';
import { PAGE_KEYS } from './format.js';
import PagePanel from './components/Sidebar.jsx';
import { toFlow } from './graph/flow.js';
import { isTestFile, KEY_FILE_LIMIT, rankFiles, visibleFilesOf } from './graph/focus.js';
import { fileHealth } from './graph/health.js';
import { assignLayers } from './graph/layers.js';
import ReportPage from './components/pages/ReportPage.jsx';
import { computeImpact, impactFromReport } from './graph/impact.js';
import { layoutView } from './graph/layout.js';
import { buildModel } from './graph/model.js';
import { buildGroups, buildView, isGroupId } from './graph/view.js';
import { readShare, writeShare } from './shareLink.js';

// Bu sayıdan az düğümü olan repolarda tüm dosyalar açık başlar
const AUTO_EXPAND_LIMIT = 80;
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
  const [arrangement, setArrangement] = useState('lanes'); // lanes (katman şeritleri) | free
  const [openGroups, setOpenGroups] = useState(() => new Set());
  const [impactOnly, setImpactOnly] = useState(false);
  // Sade görünüm: yalnızca en önemli dosyalar, testler gizli (graph/focus.js)
  const [keyOnly, setKeyOnly] = useState(true);
  const [showTests, setShowTests] = useState(false);
  const [layout, setLayout] = useState(null); // { model, view, positions }
  const [fitRequest, setFitRequest] = useState(null);
  // Öğretici: "Harita nasıl okunur?" kartı ilk analizde bir kez açılır
  const [guideOpen, setGuideOpen] = useState(false);
  const [glossaryOpen, setGlossaryOpen] = useState(false);
  // Sayfa: overview | map | impact | links | quality
  const [page, setPage] = useState('overview');
  const [newOpen, setNewOpen] = useState(false); // "Yeni analiz" penceresi

  const requestFit = useCallback((ids = [], withImpact = false) => {
    setFitRequest((prev) => ({ key: (prev?.key ?? 0) + 1, ids, withImpact }));
  }, []);

  const layers = useMemo(() => (model && !model.notice ? assignLayers(model) : null), [model]);
  const useLanes = arrangement === 'lanes' && !!layers;
  const groups = useMemo(() => buildGroups(model, useLanes ? 'none' : grouping), [model, grouping, useLanes]);
  const testCount = useMemo(
    () => (model ? Array.from(model.files.keys()).filter(isTestFile).length : 0), [model]);
  const health = useMemo(() => (model && !model.notice ? fileHealth(model) : null), [model]);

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

  // Sade görünümde gösterilecek dosyalar: en önemliler + açılan ve sabitlenenler (aramadan
  // seçilen gizli bir dosya sabitlenir). Tıklamak haritayı değiştirmez: kutular yerinde kalır;
  // etki yolunun tamamı için "yalnızca etkilenenler" seçeneği bu filtreyi aşar.
  const ranking = useMemo(() => (model ? rankFiles(model) : []), [model]);
  const visibleFiles = useMemo(() => {
    if (!model) return null;
    const extra = new Set([...pinned, ...expanded]);
    return visibleFilesOf(model, ranking, { keyOnly, showTests, extra });
  }, [model, ranking, keyOnly, showTests, pinned, expanded]);

  const view = useMemo(
    () =>
      model
        ? buildView(model, {
          expanded, hiddenKinds, hiddenRelations, showIsolated, keepIds: pinned,
          grouping: groups, openGroups, onlyFiles, visibleFiles, layers: useLanes ? layers : null
        })
        : null,
    [model, expanded, hiddenKinds, hiddenRelations, showIsolated, pinned, groups, openGroups, onlyFiles, visibleFiles,
      useLanes, layers]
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

  // shared: paylaşılan bağlantıdan açılıyorsa geri yüklenecek görünüm (shareLink.js)
  const analyze = async (url = repoUrl, ref = branch, shared = null) => {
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
      const focus = shared ? shared.focus : targetNode.trim();
      const next = buildModel(await analyzeRepo(repo, focus, options, gitRef));
      next.repoUrl = repo; // kod görüntüleyici: form sonradan değişse de analiz edilen repo
      next.ref = gitRef;
      next.targetNode = focus;
      const focusFiles = Array.from(next.focusIds).map((id) => next.nodes.get(id).file);
      // Küçük repolarda dosyalar açık başlar; büyüklerde yalnızca odak (harita kalabalıklaşmasın)
      setExpanded(new Set(next.nodes.size <= AUTO_EXPAND_LIMIT ? next.files.keys() : focusFiles));
      setPinned(new Set());
      // Sade başlangıç: katman şeritleri, en önemli dosyalar, testler gizli
      setArrangement('lanes');
      setGrouping('none');
      setOpenGroups(new Set());
      setKeyOnly(true);
      setShowTests(false);
      setImpactOnly(false);
      setReport(null);
      setShowReport(false);
      setCompareError('');
      setSelectedId(next.focusIds.size === 1 ? Array.from(next.focusIds)[0] : null);
      setModel(next);
      setPage('overview');
      setNewOpen(false);
      // Bağlantıdaki tam commit kimliği başlıkta kısaltılır
      const refLabel = /^[0-9a-f]{40}$/i.test(gitRef) ? gitRef.slice(0, 7) : gitRef;
      setRepoLabel(gitRef ? `${repoLabelOf(repo)} @ ${refLabel}` : repoLabelOf(repo));
      requestFit([]);
      if (shared) restoreView(next, shared);
    } catch (err) {
      if (err.name !== 'AbortError') setError(err.message || 'Bir hata oluştu.');
    } finally {
      endJob(controller);
    }
  };

  /** Paylaşılan görünümü yeni modele uygular (analiz varsayılanlarının üstüne). */
  const restoreView = (next, shared) => {
    setTargetNode(shared.focus);
    setArrangement(shared.arrangement);
    setGrouping(shared.grouping);
    setKeyOnly(shared.keyOnly);
    setShowTests(shared.showTests);
    setPage(shared.page);
    const node = next.nodes.get(shared.selectedId);
    if (!node) return; // bağlantıdaki yapı bu commit'te yoksa yalnızca sayfa açılır
    setSelectedId(node.id);
    setPinned(new Set([node.file]));
    if (node.id !== node.file) setExpanded((prev) => new Set(prev).add(node.file));
    const group = buildGroups(next, shared.grouping).groupOf.get(node.file);
    if (group) setOpenGroups(new Set([group]));
    requestFit([node.id], true);
  };

  const compare = async (params) => {
    setCompareError('');
    const options = startJob('impact');
    const controller = abortRef.current;
    try {
      const result = await compareCommits({ repoUrl, ...params }, options);
      setReport(result);
      setShowReport(true);
      setPage('impact');
      setSelectedId(null);
      requestFit([], false);
    } catch (err) {
      if (err.name !== 'AbortError') setCompareError(err.message || 'Bir hata oluştu.');
    } finally {
      endJob(controller);
    }
  };

  // Bağlantıyla gelindiyse analiz kendiliğinden başlar. ref: geliştirme kipinde efekt iki
  // kez çalışır; ikinci çağrı ilk işi iptal etmesin.
  const openedShare = useRef(false);
  useEffect(() => {
    if (openedShare.current) return;
    openedShare.current = true;
    const shared = readShare(window.location.search);
    // Bir sonraki turda: analiz durumu efektin gövdesinde eşzamanlı değiştirmesin
    if (shared) setTimeout(() => analyze(shared.repoUrl, shared.ref, shared), 0);
  });

  // Adres çubuğu ekranı izler (geçmişe kayıt eklemeden)
  const shareState = model && {
    repoUrl: model.repoUrl,
    ref: model.ref,
    focus: model.targetNode,
    page,
    selectedId,
    arrangement,
    grouping,
    keyOnly,
    showTests
  };
  const shareQuery = shareState ? writeShare(shareState) : '';
  useEffect(() => {
    if (shareQuery) window.history.replaceState(null, '', shareQuery);
  }, [shareQuery]);
  // Kopyalanan bağlantı analiz edilen commit'e sabitlenir: repo ilerlese de aynı ekran açılır
  const shareLink = () => `${window.location.origin}${window.location.pathname}${
    writeShare({ ...shareState, ref: model.snapshot?.commit_sha || model.ref })}`;

  // Klavye: Esc seçimi kaldırır, 1–6 sayfalar arasında geçer, / aramaya gider
  useEffect(() => {
    const onKey = (e) => {
      const typing = e.target.closest?.('input, textarea, select');
      if (e.key === 'Escape' && !typing) {
        setNewOpen(false);
        setSelectedId(null);
        return;
      }
      if (typing || e.ctrlKey || e.metaKey || e.altKey || !model) return;
      const index = Number(e.key) - 1;
      if (index >= 0 && index < PAGE_KEYS.length) {
        setPage(PAGE_KEYS[index]);
        e.preventDefault();
      } else if (e.key === '/') {
        document.querySelector('.cm-topbar .cm-search-input')?.focus();
        e.preventDefault();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [model]);

  const actions = {
    toggleKind: (k) => setHiddenKinds((prev) => toggled(prev, k)),
    toggleRelation: (r) => setHiddenRelations((prev) => toggled(prev, r)),
    toggleIsolated: () => setShowIsolated((v) => !v),
    setKeyOnly: (v) => {
      setKeyOnly(v);
      requestFit([]);
    },
    toggleTests: () => {
      setShowTests((v) => !v);
      requestFit([]);
    },
    toggleImpactOnly: () => {
      setImpactOnly((v) => !v);
      requestFit([], true);
    },
    setArrangement: (a) => {
      setArrangement(a);
      setOpenGroups(new Set());
      requestFit([]);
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
  // Haritadaki dosya sayısı (açık grupların içindekiler dahil; kapalı grup = içindeki dosyalar)
  const shownFileCount = view
    ? view.items.reduce((n, item) => n + (item.fileCount ?? 1), 0)
    : 0;
  const onOverview = !!model && !model.notice && page !== 'map'; // tam sayfa (haritasız) sayfalar
  const hasDetails = !onOverview && !!(model && selectedId && model.nodes.has(selectedId));
  const reportOpen = !onOverview && !hasDetails && showReport && !!report;
  const hasLinks = !!(model && (model.api?.stats.endpoints || model.api?.stats.client_calls || model.database?.stats.tables));

  const goPage = (key) => {
    setPage(key);
    if (key === 'map' && !localStorage.getItem('cm-guide-seen')) setGuideOpen(true);
    if (key !== 'overview') requestFit(selectedId ? [selectedId] : [], !!selectedId);
  };
  // Sayfalardan bir yapı seçilince haritaya geçilir
  const pickFromOverview = (id) => {
    setPage('map');
    selectAndReveal(id);
  };
  const showReportOnMap = () => {
    setShowReport(true);
    setSelectedId(null);
    setPage('map');
    requestFit([], true);
  };
  const pageKey = `${repoLabel}|${model?.snapshot?.commit_sha || ''}`;
  const formProps = {
    repoUrl, setRepoUrl, branch, setBranch, targetNode, setTargetNode,
    onAnalyze: () => analyze(), loading: loading === 'analyze', error
  };
  const topBar = (
    <TopBar model={model && !model.notice ? model : null} repoLabel={repoLabel}
      onSearchPick={(id) => { setPage('map'); selectAndReveal(id); }}
      onNew={() => setNewOpen(true)} shareLink={shareLink} onGlossary={() => setGlossaryOpen(true)}
      onGuide={() => { setPage('map'); setGuideOpen((v) => !v); }} />
  );
  const loadingLayer = loading && (
    <LoadingOverlay startedAt={startedAt} kind={loading} job={job} onCancel={cancelJob} />
  );
  const glossary = glossaryOpen && <GlossaryDialog onClose={() => setGlossaryOpen(false)} />;

  // Henüz analiz yok: yalnızca açılış ekranı
  if (!model) {
    return (
      <div className="cm-shell is-bare">
        {topBar}
        <div className="cm-content">
          <Landing formProps={formProps} onExample={(url) => analyze(url, '')} busy={!!loading} />
          {loadingLayer}
        </div>
        {glossary}
      </div>
    );
  }

  return (
    <div className="cm-shell">
      {topBar}
      <NavRail page={page} onPage={goPage}
        available={{ links: hasLinks }}
        badges={{ quality: health?.totals.bad.files || 0 }} />
      <div className="cm-content">
        <div className={`cm-workbench${hasDetails || reportOpen ? ' has-details' : ''}${reportOpen ? ' has-report' : ''}`}>
          <PagePanel
            model={model}
            filters={{ hiddenKinds, hiddenRelations, showIsolated, grouping, impactOnly, keyOnly, showTests,
              arrangement: useLanes ? 'lanes' : 'free' }}
            fileTotals={{
              all: model.files.size,
              tests: testCount,
              key: Math.min(KEY_FILE_LIMIT, model.files.size - (showTests ? 0 : testCount))
            }}
            layers={layers}
            backwardCount={useLanes ? flow.edges.filter((e) => e.data.backward).length : 0}
            actions={actions}
            hasImpact={!!impact}
            hiddenFiles={view?.hiddenFiles ?? 0}
            onSelect={selectAndReveal}
            selectedId={selectedId}
          />

          <main className="cm-main">
            <div className="cm-toolbar">
              <div className="cm-toolbar-info">
                {view && (
                  <span className="cm-muted">
                    {shownFileCount.toLocaleString('tr-TR')} / {model.files.size.toLocaleString('tr-TR')} dosya gösteriliyor ·{' '}
                    {view.edges.length.toLocaleString('tr-TR')} bağlantı
                  </span>
                )}
                {view && keyOnly && !impactOnly && shownFileCount < model.files.size && (
                  <span className="cm-muted">
                    · en önemliler{!showTests && testCount ? ', testler gizli' : ''}{' '}
                    <button type="button" className="cm-link-btn" onClick={() => actions.setKeyOnly(false)}>Tümünü göster</button>
                  </span>
                )}
                {layoutPending && <span className="cm-pending">Yerleşim hesaplanıyor…</span>}
              </div>
              <button type="button" className="cm-icon-btn" onClick={() => requestFit([])}
                title="Haritayı ekrana sığdır" aria-label="Haritayı ekrana sığdır">
                <FitIcon size={16} />
              </button>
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
              {!impact && !guideOpen && flow.nodes.length > 0 && (
                <div className={`cm-canvas-hint${view?.layers ? ' is-low' : ''}`}>
                  Bir kutuya tıklayın: onu değiştirirseniz nelerin etkileneceği kırmızıyla görünür.
                </div>
              )}
              {impact && !guideOpen && (
                <div className={`cm-canvas-legend${view?.layers ? ' is-low' : ''}`} aria-label="Renklerin anlamı">
                  <span><i className="cm-swatch is-selected" /> seçilen / değişen</span>
                  <span><i className="cm-swatch is-affected" /> etkilenen</span>
                  <span><i className="cm-swatch is-dim" /> ilgisiz</span>
                </div>
              )}
              {guideOpen && !loading && !onOverview && (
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

        {onOverview && (
          <div className="cm-page-layer" key={page}>
            {page === 'overview' && (
              <Overview model={model} health={health} repoLabel={repoLabel} onSelect={pickFromOverview} onPage={goPage} />
            )}
            {page === 'quality' && (
              <HealthPage key={pageKey} model={model} health={health} repoUrl={repoUrl} onSelect={pickFromOverview} />
            )}
            {page === 'links' && <LinksPage key={pageKey} model={model} onSelect={pickFromOverview} />}
            {page === 'report' && (
              <ReportPage key={pageKey} model={model} health={health} layers={layers} repoLabel={repoLabel}
                report={report} accuracy={accuracy} />
            )}
            {page === 'impact' && (
              <ImpactPage key={pageKey} model={model} onSelect={pickFromOverview} onShowOnMap={pickFromOverview}
                impactProps={impactProps} accuracy={accuracy} setAccuracy={setAccuracy}
                report={report} onShowReportOnMap={showReportOnMap} />
            )}
          </div>
        )}
        {model.notice && !loading && (
          <NoSourcesState notice={model.notice} branch={model.snapshot?.ref || ''}
            onPickBranch={(name) => analyze(repoUrl, name)} disabled={!!loading} />
        )}
        {newOpen && !loading && (
          <div className="cm-modal-layer" onMouseDown={(e) => { if (e.target === e.currentTarget) setNewOpen(false); }}>
            <Landing formProps={formProps} onExample={(url) => analyze(url, '')} busy={!!loading}
              onClose={() => setNewOpen(false)} />
          </div>
        )}
        {loadingLayer}
      </div>
      {glossary}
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
