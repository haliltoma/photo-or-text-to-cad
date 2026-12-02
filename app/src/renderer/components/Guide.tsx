import { useEffect, useRef, useState } from 'react'
import { type GuideAction, type GuideModel, nextStep, progress, stepStatus } from '../state/guide'
import { GUIDE_TEXT, STEP_IDS, type StepId } from '../state/guideText'
import { GuideAskStep } from './GuideAskStep'
import { GuideConnectStep } from './GuideConnectStep'
import { Icon } from './Icon'
import { type SpotTarget, clearSpots, findSpot, spot } from './guideSpot'

const T = GUIDE_TEXT
const FEEDBACK_MS = 6000
type Selected = StepId | 'next'

const STATUS_ICON = { done: 'passed', next: 'running', todo: 'pending' } as const

/** Where "Ekranda göster" points, per step. The first target on screen wins. */
const SPOTS: Partial<Record<StepId, { targets: SpotTarget[]; labelFor: (t: SpotTarget) => string }>> = {
  answer: {
    targets: ['dock', 'side'],
    labelFor: (t) => (t === 'dock' ? T.answer.spotDock : T.answer.spotSide)
  },
  files: { targets: ['dock'], labelFor: () => T.files.spotDock }
}

interface Props {
  model: GuideModel
  dispatch: (a: GuideAction) => void
  connected: boolean
  /** The AI session inside the app is running. */
  aiRunning: boolean
  /** Opens the app's AI panel (focused on its prompt box). */
  onStartAi: () => void
  /** Puts the example request into the AI panel's prompt box and opens the panel. */
  onUseExample: (text: string) => void
  /** Moves focus into the guide on mount (when the user opened it, not when it opened by itself). */
  focusOnMount: boolean
  onClose: () => void
  onOpenSettings: () => void
  /** Print set-up facts for the "Yazıcını seç" step. */
  print: { slicer: 'ready' | 'working' | 'missing'; printerSaved: boolean }
}

/**
 * The start guide: a drawer docked under the main area (not a modal), so the line, the 3D view, the
 * decision area and the side panel stay usable while it is open. Esc folds it away. No focus trap.
 */
export function Guide({
  model,
  dispatch,
  connected,
  aiRunning,
  onStartAi,
  onUseExample,
  focusOnMount,
  onClose,
  onOpenSettings,
  print
}: Props) {
  const { state } = model
  const [selected, setSelected] = useState<Selected>(() => nextStep(state) ?? 'what')
  const heading = useRef<HTMLHeadingElement>(null)
  const list = useRef<HTMLOListElement>(null)
  const { done, total } = progress(state)
  const [spoken, setSpoken] = useState('')
  // The calm "step done" line fades after a few seconds (the live region has already spoken it).
  const [fadedSeq, setFadedSeq] = useState(0)
  useEffect(() => {
    const t = setTimeout(() => setFadedSeq(model.feedbackSeq), FEEDBACK_MS)
    return () => clearTimeout(t)
  }, [model.feedbackSeq])
  useEffect(() => clearSpots, [])

  useEffect(() => {
    if (focusOnMount) heading.current?.focus()
  }, [focusOnMount])

  /** Marks the region of a step; returns its label, or null when nothing of it is on screen. */
  const markRegion = (id: StepId): string | null => {
    const cfg = SPOTS[id]
    const found = cfg ? findSpot(cfg.targets) : null
    if (!cfg || !found) return null
    const label = cfg.labelFor(found.target)
    spot(found.el, `Rehber: ${label}`)
    return label
  }
  const doSpot = (id: StepId): void => {
    const label = markRegion(id)
    if (label) setSpoken(T.feedback.spot(label))
  }
  // Choosing a step that points at the screen shows where.
  const choose = (id: Selected): void => {
    setSelected(id)
    if (id !== 'next') doSpot(id)
  }
  // The step chosen when the drawer opens is marked too (no announcement: nothing was asked for).
  useEffect(() => {
    if (selected !== 'next') markRegion(selected)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on open
  }, [])

  function onKeyDown(e: React.KeyboardEvent): void {
    if (e.key === 'Escape' && !e.defaultPrevented) {
      e.preventDefault()
      e.stopPropagation()
      onClose()
    }
  }
  function onListKey(e: React.KeyboardEvent): void {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp' && e.key !== 'Home' && e.key !== 'End') return
    const items = [...(list.current?.querySelectorAll<HTMLButtonElement>('button') ?? [])]
    const i = items.findIndex((b) => b === document.activeElement)
    if (i < 0) return
    e.preventDefault()
    const next =
      e.key === 'Home'
        ? 0
        : e.key === 'End'
          ? items.length - 1
          : (i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
    items[next]?.focus()
  }

  const upcoming = nextStep(state)
  return (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- Esc folds the drawer; its controls are real buttons
    <section
      className="guide"
      id="guide"
      data-region="guide"
      data-testid="guide"
      aria-labelledby="guide-title"
      onKeyDown={onKeyDown}
    >
      <header className="guide-head">
        <h2 id="guide-title" tabIndex={-1} ref={heading}>
          {T.title}
        </h2>
        <span className="guide-count" data-testid="guide-count">
          {T.count(done, total)}
        </span>
        <span className="spacer" />
        <button
          type="button"
          className="btn btn-quiet btn-sm"
          data-testid="guide-restart"
          onClick={() => dispatch({ type: 'restart' })}
        >
          {T.restart}
        </button>
        <button type="button" className="btn btn-sm" data-testid="guide-later" onClick={onClose}>
          {T.later}
        </button>
      </header>
      <div className="guide-body">
        <nav className="guide-steps" aria-label={T.stepsLabel}>
          {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- arrow keys move between the buttons */}
          <ol ref={list} onKeyDown={onListKey}>
            {STEP_IDS.map((id, i) => {
              const st = stepStatus(state, id)
              return (
                <li key={id}>
                  <button
                    type="button"
                    className="g-step"
                    data-testid={`guide-step-${id}`}
                    data-status={st}
                    aria-current={selected === id ? 'step' : undefined}
                    onClick={() => choose(id)}
                  >
                    <Icon
                      name={STATUS_ICON[st]}
                      className={`st-${st === 'done' ? 'passed' : st === 'next' ? 'running' : 'pending'}`}
                    />
                    <span className="g-step-name">
                      <span className="sr-only">{`Adım ${i + 1}:`}</span> {T.steps[id].title}
                    </span>{' '}
                    <span className="g-step-state">{T.status[st]}</span>
                  </button>
                </li>
              )
            })}
            <li>
              <button
                type="button"
                className="g-step g-step-next"
                data-testid="guide-step-next"
                aria-current={selected === 'next' ? 'step' : undefined}
                onClick={() => choose('next')}
              >
                <Icon name="chev" />
                <span className="g-step-name">{T.next.title}</span>
              </button>
            </li>
          </ol>
        </nav>
        <div className="guide-pane" data-testid="guide-pane">
          {selected === 'next' ? (
            <NextPane />
          ) : (
            <StepPane
              id={selected}
              model={model}
              connected={connected}
              aiRunning={aiRunning}
              onStartAi={onStartAi}
              onUseExample={onUseExample}
              upcoming={upcoming}
              dispatch={dispatch}
              onGo={choose}
              onSpot={() => doSpot(selected)}
              onOpenSettings={onOpenSettings}
              print={print}
            />
          )}
        </div>
      </div>
      <p className="guide-feedback" role="status" data-testid="guide-feedback" key={model.feedbackSeq}>
        {fadedSeq === model.feedbackSeq ? '' : (model.feedback?.message ?? '')}
      </p>
      <p className="sr-only" role="status" data-testid="guide-spoken">
        {spoken}
      </p>
    </section>
  )
}

function Sentences({ items }: { items: readonly string[] }) {
  return (
    <>
      {items.map((s) => (
        <p key={s}>{s}</p>
      ))}
    </>
  )
}

function NextPane() {
  return (
    <div className="g-pane" data-testid="guide-pane-next">
      <h3>{T.next.heading}</h3>
      <Sentences items={T.next.sentences} />
    </div>
  )
}

function StepPane({
  id,
  model,
  connected,
  aiRunning,
  onStartAi,
  onUseExample,
  upcoming,
  dispatch,
  onGo,
  onSpot,
  onOpenSettings,
  print
}: {
  id: StepId
  model: GuideModel
  connected: boolean
  aiRunning: boolean
  onStartAi: () => void
  onUseExample: (text: string) => void
  upcoming: StepId | null
  dispatch: (a: GuideAction) => void
  onGo: (id: StepId) => void
  onSpot: () => void
  onOpenSettings: () => void
  print: Props['print']
}) {
  const by = model.state.done[id]
  const info = id === 'what' || id === 'halt'
  return (
    <div className="g-pane" data-testid={`guide-pane-${id}`}>
      <h3>{T.steps[id].heading}</h3>
      {id === 'what' ? <WhatBody /> : null}
      {id === 'connect' ? (
        <GuideConnectStep
          connected={connected}
          wasConnected={by === 'auto'}
          aiRunning={aiRunning}
          onStartAi={onStartAi}
          onMoreDetails={onOpenSettings}
        />
      ) : null}
      {id === 'ask' ? <GuideAskStep onUseExample={onUseExample} /> : null}
      {id === 'answer' ? (
        <>
          <Sentences items={T.answer.sentences} />
          <p className="help">{T.answer.doneWhen}</p>
        </>
      ) : null}
      {id === 'halt' ? <Sentences items={T.halt.sentences} /> : null}
      {id === 'printer' ? <PrinterBody print={print} onOpenSettings={onOpenSettings} /> : null}
      {id === 'files' ? <FilesBody /> : null}

      <div className="g-actions">
        {SPOTS[id] ? (
          <button type="button" className="btn btn-sm" data-testid="guide-spot" onClick={onSpot}>
            {T.actions.show}
          </button>
        ) : null}
        {by === undefined ? (
          <button
            type="button"
            className={info ? 'btn btn-primary btn-sm' : 'btn btn-sm'}
            data-testid="guide-mark"
            onClick={() => dispatch({ type: 'mark', step: id })}
          >
            {info ? T.actions.markRead : T.actions.markDone}
          </button>
        ) : (
          <>
            <span className="g-done" data-testid="guide-done-line">
              <Icon name="passed" className="st-passed" />
              {by === 'auto' ? T.actions.autoDoneLine : T.actions.doneLine}
            </span>
            <button
              type="button"
              className="btn btn-quiet btn-sm"
              data-testid="guide-unmark"
              onClick={() => dispatch({ type: 'unmark', step: id })}
            >
              {T.actions.undo}
            </button>
            {upcoming && upcoming !== id ? (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                data-testid="guide-goto-next"
                onClick={() => onGo(upcoming)}
              >
                {T.actions.goNext}
              </button>
            ) : null}
          </>
        )}
      </div>
    </div>
  )
}

function WhatBody() {
  const w = GUIDE_TEXT.what
  return (
    <>
      <Sentences items={w.sentences} />
      <ol className="g-flow" aria-label={w.flowLabel} data-testid="guide-flow">
        {w.flow.map((f, i) => (
          <li key={f}>
            <span>{f}</span>
            {i < w.flow.length - 1 ? (
              <span className="g-arrow" aria-hidden="true">
                →
              </span>
            ) : null}
          </li>
        ))}
      </ol>
      <p>{w.stationsNote}</p>
      <p className="help" data-testid="guide-honest">
        {w.honest}
      </p>
    </>
  )
}

function FilesBody() {
  const f = GUIDE_TEXT.files
  return (
    <>
      <Sentences items={f.sentences} />
      <ul className="cn-list">
        {f.kinds.map((k) => (
          <li key={k.name}>{k.text}</li>
        ))}
      </ul>
      <p className="help">{f.doneWhen}</p>
    </>
  )
}

function PrinterBody({ print, onOpenSettings }: { print: Props['print']; onOpenSettings: () => void }) {
  const p = GUIDE_TEXT.printer
  const slicer =
    print.slicer === 'ready' ? p.slicerReady : print.slicer === 'working' ? p.slicerWorking : p.slicerMissing
  return (
    <>
      <Sentences items={p.sentences} />
      <ul className="cn-list" data-testid="guide-printer-status">
        <li data-ok={print.slicer === 'ready'}>{slicer}</li>
        <li data-ok={print.printerSaved}>{print.printerSaved ? p.printerSaved : p.printerMissing}</li>
      </ul>
      <button type="button" className="btn btn-sm" data-testid="guide-open-settings" onClick={onOpenSettings}>
        {p.openSettings}
      </button>
      <p className="help">{p.doneWhen}</p>
    </>
  )
}
