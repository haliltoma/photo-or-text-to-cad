import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'
import type { StationId } from './api'
import { Announcer } from './components/Announcer'
import { AiPanel } from './components/AiPanel'
import { AgentRunBanner } from './components/AgentRunBanner'
import { ConnectionBanner } from './components/ConnectionBanner'
import { DecisionKeyBanner } from './components/DecisionKeyBanner'
import { decisionBlock } from './state/decisionText'
import { Dialogs } from './components/AppDialogs'
import { Guide } from './components/Guide'
import { GuideStartCard } from './components/GuideStartCard'
import { Dock } from './components/Dock'
import { IconSprite } from './components/Icon'
import { InputPanel } from './components/InputPanel'
import { LinePanel } from './components/LinePanel'
import { NewProject } from './components/NewProject'
import { type SideTab, SidePanel } from './components/SidePanel'
import { Statusbar } from './components/Statusbar'
import { Toast } from './components/Toast'
import { Topbar } from './components/Topbar'
import { Viewport } from './components/Viewport'
import type { CadaiBridge } from '../shared/bridge'
import { connectionStatus } from './state/connection'
import type { AppController } from './state/controller'
import { ControllerContext } from './state/context'
import {
  briefArtifact,
  deliveryArtifact,
  feedbackArtifact,
  geometryArtifact,
  heatmapArtifact,
  latestVerdictSubmission,
  printabilityArtifact,
  sliceArtifact
} from './state/artifacts'
import {
  parseBriefDoc,
  parseDeliveryDoc,
  parseFeedbackDoc,
  parseGeometryDoc,
  parseHeatmapDoc,
  parsePrintabilityDoc,
  parseSliceJsonDoc,
  parseVerdictDoc
} from './state/docParsers'
import { slicerChip } from './components/SlicerSetup'
import { printerBadge } from './state/setupSummary'
import { usePrint } from './state/usePrint'
import { pendingDecision, rerunNeeded } from './state/selectors'
import type { PrintDocs } from './components/ReportPanel'
import { blocking as selectBlocking, currentGlb, haltedStation } from './state/selectors'
import { useArtifactDoc } from './state/useArtifactDoc'
import { buildAnnotations } from './viewer/annotations'
import { useTheme } from './state/theme'
import { type AiBridge, useAiSession } from './state/useAiSession'
import { useAutoResume } from './state/useAutoResume'
import type { AiResume } from '../shared/aiNudge'
import { EMBEDDED_IDS } from '../shared/aiClients'
import { type AiFocusTarget } from './components/AiPanel'
import { guideForcedOff, nextStep, progress } from './state/guide'
import { useGuide } from './state/useGuide'

const REGIONS = ['line', 'viewport', 'dock', 'ai', 'side', 'guide']
const AI_HEIGHT_KEY = 'cadai.aiHeight'
const AI_DEFAULT_HEIGHT = 300

function loadAiHeight(): number {
  try {
    const n = Number(localStorage.getItem(AI_HEIGHT_KEY))
    return Number.isFinite(n) && n >= 200 ? n : AI_DEFAULT_HEIGHT
  } catch {
    return AI_DEFAULT_HEIGHT
  }
}

function isTyping(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && target.matches('input, textarea, select, [contenteditable="true"]')
}

/** Moves focus to the next/previous landmark region (F6). */
function cycleRegion(back: boolean): void {
  const els = REGIONS.map((r) =>
    document.querySelector<HTMLElement>(`[data-region="${r}"]:not([hidden])`)
  ).filter((e): e is HTMLElement => e !== null)
  if (els.length === 0) return
  const current = els.findIndex((el) => el.contains(document.activeElement))
  const next = (current + (back ? -1 : 1) + els.length) % els.length
  els[next]!.focus()
}

export function App({
  controller,
  bridge
}: {
  controller: AppController
  bridge: Pick<CadaiBridge, 'pathForFile' | 'getMcpLaunch' | 'openSource' | 'copyText'> & AiBridge
}) {
  const state = useSyncExternalStore(controller.subscribe, controller.getState)
  const { run, connection, notice } = state
  const printSetup = usePrint(controller)
  const printState = printSetup
  const slicerView = controller.print.view()
  const status = connectionStatus(connection)
  const enabled = status === 'connected'
  const project = state.projects.find((p) => p.id === state.projectId) ?? null
  const [theme, setTheme] = useTheme()
  const [tab, setTab] = useState<SideTab>('input')
  const [picked, setPicked] = useState<StationId | null>(null)
  const [flash, setFlash] = useState<StationId | null>(null)
  const [helpOpen, setHelpOpen] = useState(false)
  const [projectsOpen, setProjectsOpen] = useState(false)
  const [restarting, setRestarting] = useState(false)
  const slicerPhase = controller.print.view().phase
  const printerReady = slicerPhase === 'ready' && printSetup.setup !== null
  const { model: guide, dispatch: guideDispatch } = useGuide(
    state,
    guideForcedOff(window.location.search),
    printerReady
  )
  // Move focus into the guide only when the user opened it (not when it opened by itself at first launch).
  const [guideFocus, setGuideFocus] = useState(false)
  const openGuide = useCallback(() => {
    setGuideFocus(true)
    guideDispatch({ type: 'open' })
  }, [guideDispatch])
  const closeGuide = useCallback(() => {
    // The drawer disappears with the focus in it: hand the focus back to its button, right now. The button is
    // always on screen, so no wait is needed; a deferred focus (animation frame) could fire AFTER the user
    // reopened the guide and pull the focus away from the heading it had just moved to.
    if (document.getElementById('guide')?.contains(document.activeElement)) {
      document.getElementById('guide-toggle')?.focus()
    }
    guideDispatch({ type: 'close' })
    setGuideFocus(false)
  }, [guideDispatch])
  // The last step folds the drawer away: say it once with a calm toast (single steps use the drawer's own line).
  const { feedback: guideFeedback, feedbackSeq: guideSeq } = guide
  useEffect(() => {
    if (guideSeq > 0 && guideFeedback?.kind === 'all') controller.inform(guideFeedback.message)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one toast per message
  }, [guideSeq])
  // ---- the AI terminal: one session, owned by the main process; this is only its view
  const ai = useAiSession(bridge)
  const aiRunning = ai.session?.state === 'running'
  // The AI's turn: while the line waits for it, the app watches the terminal and (if it is idle) tells the AI.
  const resumeView = useAutoResume(bridge, run, aiRunning)
  // An open, unfinished run: the first message of a new AI session says "continue this run", never "start a new one".
  const aiResume: AiResume | null =
    run && state.projectId && run.status !== 'completed' && run.status !== 'cancelled'
      ? {
          runId: run.runId,
          projectId: state.projectId,
          inputs: run.artifacts.filter((a) => a.kind.startsWith('input_')).length
        }
      : null
  const [aiOpen, setAiOpen] = useState(false)
  const [aiHeight, setAiHeight] = useState(loadAiHeight)
  const [aiDraft, setAiDraft] = useState('')
  const [aiFocus, setAiFocus] = useState<{ target: AiFocusTarget; seq: number }>({ target: null, seq: 0 })
  const [viewportH, setViewportH] = useState(window.innerHeight)
  useEffect(() => {
    const onResize = (): void => setViewportH(window.innerHeight)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])
  const aiMaxHeight = Math.max(240, Math.round(viewportH * 0.7))
  const aiShownHeight = Math.min(aiHeight, aiMaxHeight)
  const changeAiHeight = useCallback((h: number) => {
    setAiHeight(h)
    try {
      localStorage.setItem(AI_HEIGHT_KEY, String(h))
    } catch {
      /* not remembered */
    }
  }, [])
  const openAi = useCallback((target: AiFocusTarget = 'title') => {
    setAiOpen(true)
    setAiFocus((f) => ({ target, seq: f.seq + 1 }))
  }, [])
  const closeAi = useCallback(() => {
    // Focus goes to the button first, while it exists and the drawer is still there: no timer, no race.
    if (document.getElementById('ai-panel')?.contains(document.activeElement)) {
      document.getElementById('ai-toggle')?.focus()
    }
    setAiOpen(false)
  }, [])
  // "Yapay zekâyı başlat / yeniden başlat" on the waiting screen: a new session that continues THIS run.
  const startResumed = useCallback(async () => {
    if (!aiResume) {
      openAi('prompt')
      return
    }
    const clients = ai.status?.clients ?? []
    const client = clients.find((c) => c.available && c.id !== 'custom')?.id ?? EMBEDDED_IDS[0]
    if (ai.session?.state === 'running') await ai.stop()
    await ai.start(client, undefined, { ...aiResume, turn: true })
    openAi('title') // shows the terminal, or the reason it did not start
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the pieces of `ai` used are stable callbacks
  }, [
    aiResume?.runId,
    aiResume?.projectId,
    aiResume?.inputs,
    ai.status,
    ai.session?.state,
    ai.start,
    ai.stop,
    openAi
  ])
  const escapeAiTerminal = useCallback(() => {
    document.getElementById('ai-title')?.focus()
  }, [])
  const guideProgress = progress(guide.state)
  const guideNext = nextStep(guide.state)
  const [glb, setGlb] = useState<{
    id: string
    data: ArrayBuffer | null
    state: 'loading' | 'loaded' | 'error'
  } | null>(null)

  const halted = run ? haltedStation(run) : null
  const blocking = run ? selectBlocking(run) : null
  const running = run?.stations.find((s) => s.status === 'running')?.id ?? null
  const lastTouched = run
    ? ([...run.stations].reverse().find((s) => s.status !== 'pending')?.id ?? null)
    : null
  const reportStation = picked ?? halted ?? running ?? lastTouched
  const runId = run?.runId ?? null
  const runStatus = run?.status ?? null

  // Adjust state while rendering (not in effects) when the run or its status changes.
  const [prev, setPrev] = useState<{ runId: string | null; status: string | null }>({
    runId: null,
    status: null
  })
  if (prev.runId !== runId || prev.status !== runStatus) {
    setPrev({ runId, status: runStatus })
    if (prev.runId !== runId) setPicked(null)
    // SPEC §4: the panels follow the run when it stops (report) or asks (input); a manual choice is kept otherwise.
    if (prev.status !== runStatus) {
      if (runStatus === 'halted') {
        setTab('report')
        setPicked(null)
        setFlash(halted)
      } else if (runStatus === 'waiting_user') setTab('input')
    }
  }
  useEffect(() => {
    if (!flash) return
    const t = setTimeout(() => setFlash(null), 1400)
    return () => clearTimeout(t)
  }, [flash])

  // Load the current GLB artifact (events keep `artifacts` limited to current ones).
  const glbRef = run ? currentGlb(run) : null
  const glbId = glbRef?.id ?? null
  useEffect(() => {
    if (!glbId || !enabled) return
    let cancelled = false
    controller
      .artifactContent(glbId)
      .then((data) => !cancelled && setGlb({ id: glbId, data, state: 'loaded' }))
      .catch(() => !cancelled && setGlb({ id: glbId, data: null, state: 'error' }))
    return () => {
      cancelled = true
    }
  }, [glbId, enabled, controller])
  // Only a result for the current artifact counts; anything else is "loading" (or none).
  const glbView = glbId && glb?.id === glbId ? glb : null
  const glbState = !glbId ? 'none' : (glbView?.state ?? 'loading')

  // JSON documents the real stations write; each one degrades to an empty/error state on its own.
  const source = enabled ? controller : null
  const brief = useArtifactDoc(source, runId, run ? briefArtifact(run) : null, parseBriefDoc)
  const geometry = useArtifactDoc(source, runId, run ? geometryArtifact(run) : null, parseGeometryDoc)
  const delivery = useArtifactDoc(source, runId, run ? deliveryArtifact(run) : null, parseDeliveryDoc)
  const verdictRef = run ? latestVerdictSubmission(run) : null
  const verdict = useArtifactDoc(
    source,
    runId,
    verdictRef?.artifactId ? { id: verdictRef.artifactId } : null,
    parseVerdictDoc
  )
  const printabilityDoc = useArtifactDoc(
    source,
    runId,
    run ? printabilityArtifact(run) : null,
    parsePrintabilityDoc
  )
  const heatmapDoc = useArtifactDoc(source, runId, run ? heatmapArtifact(run) : null, parseHeatmapDoc)
  const sliceDoc = useArtifactDoc(source, runId, run ? sliceArtifact(run) : null, parseSliceJsonDoc)
  const feedbackDoc = useArtifactDoc(source, runId, run ? feedbackArtifact(run) : null, parseFeedbackDoc)
  const [focusFinding, setFocusFinding] = useState<string | null>(null)
  const printDocs: PrintDocs = {
    printability: printabilityDoc,
    slice: sliceDoc,
    feedback: feedbackDoc,
    focusId: focusFinding,
    onFocus: setFocusFinding
  }
  const printView = (() => {
    if (printabilityDoc.status !== 'ready') return null
    const r = printabilityDoc.value
    const regions =
      heatmapDoc.status === 'ready'
        ? heatmapDoc.value.findings
        : r.findings
            .filter((f) => f.regions.length > 0)
            .map((f) => ({ id: f.id, kind: f.kind, severity: f.severity, regions: f.regions }))
    const vol = r.limits.build_volume_mm.map(Number)
    return {
      rpyDeg: r.chosen.rpy_deg.map(Number) as [number, number, number],
      bedMm: vol.length === 3 && vol.every((n) => n > 0) ? (vol as [number, number, number]) : null,
      findings: regions.map((f) => ({ id: f.id, kind: f.kind, severity: f.severity, regions: f.regions })),
      focusId: focusFinding
    }
  })()
  const decision = run ? pendingDecision(run) : null
  const annotations = buildAnnotations(
    brief.status === 'ready' ? brief.value : null,
    geometry.status === 'ready' ? geometry.value : null,
    blocking?.station === 'numeric_verify' ? blocking.checks : []
  )
  const expectedMax = geometry.status === 'ready' ? Math.max(...geometry.value.size) : null

  const retry = useCallback(() => controller.retry(), [controller])
  const rerun = useCallback((s: StationId) => controller.rerun(s), [controller])

  useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      const mod = e.ctrlKey || e.metaKey
      const inTerminal = e.target instanceof HTMLElement && e.target.closest('.ai-term') !== null
      if (e.key === 'F6') {
        e.preventDefault()
        cycleRegion(e.shiftKey)
      } else if (e.key === 'Escape' && e.ctrlKey && e.shiftKey) {
        // The terminal takes most keys; this one always leads out of it (and into the panel when it is open).
        e.preventDefault()
        if (document.getElementById('ai-panel')?.hidden === false) escapeAiTerminal()
      } else if (inTerminal) {
        return // everything else belongs to the program in the terminal
      } else if (mod && (e.key === '1' || e.key === '2' || e.key === '3' || e.key === ',')) {
        e.preventDefault()
        setTab(e.key === '1' ? 'input' : e.key === '2' ? 'report' : 'settings')
      } else if (mod && e.key.toLowerCase() === 'r') {
        e.preventDefault() // never reload the page
        if (runStatus === 'halted' && halted && enabled) void (e.shiftKey ? rerun(halted) : retry())
      } else if (e.key === '?' && !mod && !isTyping(e.target)) {
        e.preventDefault()
        setHelpOpen(true)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [runStatus, halted, enabled, retry, rerun, escapeAiTerminal])

  const overlay =
    !run && state.projectsLoaded && state.projects.length === 0 ? (
      <NewProject
        enabled={enabled}
        onCreate={(name) => controller.createProject(name)}
        before={!guide.open && guideNext ? <GuideStartCard step={guideNext} onOpen={openGuide} /> : undefined}
      />
    ) : run?.status === 'idle' ? (
      <InputPanel
        enabled={enabled}
        pathForFile={bridge.pathForFile}
        runId={runId}
        onStart={(inputs) => controller.startRun(inputs)}
        onReject={(m) => controller.notify(m)}
      />
    ) : null

  const takeOver = async (): Promise<void> => {
    setRestarting(true)
    try {
      await controller.takeOverDaemon()
    } finally {
      setRestarting(false)
    }
  }

  const restart = async (): Promise<void> => {
    setRestarting(true)
    try {
      await controller.restartDaemon()
    } finally {
      setRestarting(false)
    }
  }

  return (
    <ControllerContext.Provider value={controller}>
      <IconSprite />
      <Topbar
        rerunNeeded={run ? rerunNeeded(run) !== null : false}
        printer={
          printerBadge(printState.setup)
            ? { text: printerBadge(printState.setup)!, onOpen: () => setTab('settings') }
            : null
        }
        projectName={project?.name ?? null}
        status={runStatus}
        theme={theme}
        onTheme={setTheme}
        onProjects={() => setProjectsOpen(true)}
        onHelp={() => setHelpOpen(true)}
        guide={{
          ...guideProgress,
          open: guide.open,
          onToggle: guide.open ? closeGuide : openGuide
        }}
        ai={{
          open: aiOpen,
          running: aiRunning,
          asking: resumeView.activity?.state === 'dialog',
          onToggle: aiOpen ? closeAi : () => openAi('title')
        }}
      />
      <div className="stage">
        <div className="app">
          <LinePanel
            run={run}
            selected={reportStation}
            onSelect={(id) => {
              setPicked(id)
              setTab('report')
            }}
            flash={flash}
          />
          <main className="center" id="region-main">
            <ConnectionBanner
              connection={connection}
              onRestart={() => void restart()}
              restarting={restarting}
            />
            <DecisionKeyBanner
              keyless={connection.keyless}
              onRestart={() => void takeOver()}
              restarting={restarting}
            />
            <AgentRunBanner
              offer={state.agentRun}
              onOpen={() => controller.openAgentRun()}
              onDismiss={() => controller.dismissAgentRun()}
            />
            <Viewport
              glb={glbView?.data ?? null}
              glbState={glbState}
              blocking={blocking}
              overlay={overlay}
              onError={(m) => controller.notify(m)}
              frameKey={runId}
              expectedMax={expectedMax}
              annotations={annotations}
              print={printView}
            />
            <Dock
              run={run}
              enabled={enabled}
              decisionBlock={decisionBlock(connection)}
              agentConnected={state.agent.connected}
              agentName={state.agent.name}
              onConnectAgent={() => setTab('settings')}
              aiRunning={aiRunning}
              onStartAi={() => openAi('title')}
              resume={resumeView}
              onStartResumed={() => void startResumed()}
              aiBusy={ai.busy}
              onRetry={retry}
              onRerun={rerun}
              onWaive={(s, ids, reason) => controller.waive(s, ids, reason)}
              onAnswer={(a) => controller.answer(a)}
              onCancel={() => void controller.cancel()}
              onNewRun={() => void controller.newRun()}
              onInvalid={(m) => controller.notify(m)}
              delivery={delivery}
              geometry={geometry}
              onReveal={(id) => void controller.revealDeliverable(id)}
              onSave={(id) => void controller.saveDeliverableAs(id)}
            />
          </main>
          <SidePanel
            run={run}
            tab={tab}
            onTab={setTab}
            station={reportStation}
            attention={{
              input: runStatus === 'waiting_user',
              report: runStatus === 'halted',
              settings: false
            }}
            brief={brief}
            verdict={verdict}
            source={source}
            presence={state.agent}
            bridge={bridge}
            print={printDocs}
          />
        </div>
        <AiPanel
          api={ai}
          open={aiOpen}
          height={aiShownHeight}
          maxHeight={aiMaxHeight}
          onHeight={changeAiHeight}
          onClose={closeAi}
          agent={state.agent}
          bridge={bridge}
          draft={aiDraft}
          onDraft={setAiDraft}
          focus={aiFocus}
          onEscape={escapeAiTerminal}
          decisionPending={decision !== null}
          resume={aiResume}
          activity={resumeView.activity}
        />
        {guide.open ? (
          <Guide
            model={guide}
            dispatch={guideDispatch}
            connected={state.agent.connected}
            focusOnMount={guideFocus}
            onClose={closeGuide}
            onOpenSettings={() => setTab('settings')}
            print={{
              slicer: slicerPhase === 'ready' ? 'ready' : slicerPhase === 'working' ? 'working' : 'missing',
              printerSaved: printSetup.setup !== null
            }}
            aiRunning={aiRunning}
            onStartAi={() => openAi('prompt')}
            onUseExample={(text) => {
              setAiDraft(text)
              openAi('prompt')
            }}
          />
        ) : null}
      </div>
      <Statusbar
        connection={connection}
        run={run}
        agent={state.agent}
        slicer={slicerChip(slicerView)}
        onSlicer={() => setTab('settings')}
      />
      <Toast notice={notice} onDismiss={() => controller.dismissNotice()} />
      <Announcer
        status={runStatus}
        blocking={blocking}
        connectionLost={status === 'lost'}
        notice={notice?.text ?? null}
      />
      <Dialogs
        helpOpen={helpOpen}
        onHelpClose={() => setHelpOpen(false)}
        onOpenGuide={openGuide}
        projectsOpen={projectsOpen}
        onProjectsClose={() => setProjectsOpen(false)}
        projects={state.projects}
        currentId={state.projectId}
        enabled={enabled}
        controller={controller}
      />
    </ControllerContext.Provider>
  )
}
