// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { DockHalt } from '../../src/renderer/components/DockHalt'
import { QuestionForm } from '../../src/renderer/components/QuestionForm'
import { initialRunState, runReducer } from '../../src/renderer/state/runState'
import { blocking } from '../../src/renderer/state/selectors'
import { at, check, ev, haltedRun, resetSeq } from '../helpers'

HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
  this.setAttribute('open', '')
}
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
  this.removeAttribute('open')
}

const failing = (over: Partial<Parameters<typeof check>[0]> = {}) =>
  check({
    id: 'hole.2.position',
    label: 'Delik 2 konumu (X)',
    status: 'failed',
    expected: 45,
    actual: 42.4,
    tolerance: 0.1,
    unit: 'mm',
    message: 'Delik 2 merkezi 2,60 mm sola kaymış.',
    fix_hint: 'hole_pitch parametresini 30,00 mm yapıp yeniden çalıştır.',
    fix_station: 'build',
    waivable: true,
    ...over
  })

function halted(checks = [failing()]) {
  resetSeq()
  let s = initialRunState('r1')
  const events = [
    ev('station_started', { station: 'numeric_verify', attempt: 1, payload: { revision: 9 }, at: at(1) }),
    ev('station_finished', {
      station: 'numeric_verify',
      attempt: 1,
      payload: { status: 'failed', revision: 10 },
      at: at(2)
    }),
    ev('run_status', { payload: { status: 'halted', revision: 10 } })
  ]
  for (const event of events) s = runReducer(s, { type: 'event', event })
  s = runReducer(s, { type: 'detail', run: haltedRun('numeric_verify', checks, 10) })
  return blocking(s)!
}

function renderHalt(
  over: {
    checks?: ReturnType<typeof check>[]
    onRerun?: () => Promise<boolean>
    onWaive?: () => Promise<boolean>
    onRetry?: () => Promise<boolean>
  } = {}
) {
  const props = {
    onRetry: over.onRetry ?? vi.fn(async () => true),
    onRerun: over.onRerun ?? vi.fn(async () => true),
    onWaive: over.onWaive ?? vi.fn(async () => true)
  }
  render(<DockHalt blocking={halted(over.checks)} station="numeric_verify" enabled {...props} />)
  return props
}

describe('DockHalt (dur şeridi)', () => {
  it('shows expected, measured and tolerance with Turkish formatting, the message and the hint', () => {
    renderHalt()
    const m = screen.getByTestId('measure')
    expect(m).toHaveTextContent('Beklenen45,00 mm')
    expect(m).toHaveTextContent('Ölçülen42,40 mm')
    expect(m).toHaveTextContent('Tolerans±0,10 mm')
    expect(screen.getByRole('alert')).toHaveTextContent('Hat durdu: Delik 2 konumu (X) tutmadı')
    expect(screen.getByTestId('halt-message')).toHaveTextContent('2,60 mm sola')
    expect(screen.getByTestId('halt-fix')).toHaveTextContent('hole_pitch')
    expect(screen.getByTestId('gauge')).toHaveAccessibleName(/Sapma −2,60 mm/)
  })

  it("retries the same station; rerun targets the check's fix_station and names it", async () => {
    const { onRetry, onRerun } = renderHalt()
    const user = userEvent.setup()
    const rerun = screen.getByTestId('rerun')
    expect(rerun).toHaveTextContent('4. istasyondan yeniden çalıştır (Üretim)')
    await user.click(rerun)
    expect(onRerun).toHaveBeenCalledWith('build')
    expect(onRetry).not.toHaveBeenCalled()
  })

  it('without fix_station the rerun restarts the stopped station', async () => {
    const onRerun = vi.fn(async () => true)
    renderHalt({ checks: [failing({ fix_station: null })], onRerun })
    expect(screen.getByTestId('rerun')).toHaveTextContent(
      '5. istasyondan yeniden çalıştır (Sayısal doğrulama)'
    )
    await userEvent.click(screen.getByTestId('rerun'))
    expect(onRerun).toHaveBeenCalledWith('numeric_verify')
  })

  it('disables the buttons after a click so the command is not sent twice', async () => {
    let resolve!: (v: boolean) => void
    const onRetry = vi.fn(() => new Promise<boolean>((r) => (resolve = r)))
    renderHalt({ onRetry })
    await userEvent.click(screen.getByTestId('retry'))
    expect(screen.getByTestId('retry')).toBeDisabled()
    resolve(false) // rejected by the daemon: the user may try again
    await vi.waitFor(() => expect(screen.getByTestId('retry')).toBeEnabled())
  })

  it('"Uyarıyı kabul et" is enabled only when every blocking check is waivable, with the reason in the hint otherwise', () => {
    renderHalt({ checks: [failing(), failing({ id: 'b', label: 'B', waivable: false })] })
    expect(screen.getByTestId('accept')).toBeDisabled()
    expect(screen.getByTestId('accept-why')).toHaveTextContent('kabul edilemez')
  })

  it('is disabled for a station that stopped on an error', () => {
    renderHalt({ checks: [] })
    expect(screen.getByTestId('accept')).toBeDisabled()
  })

  it('waive flow: dialog needs a reason of at least 3 characters, then sends the blocking check ids', async () => {
    const onWaive = vi.fn(async () => true)
    renderHalt({
      onWaive,
      checks: [
        failing(),
        check({
          id: 'opt',
          label: 'Opt',
          status: 'not_checked',
          required: false,
          message: 'm',
          waivable: true
        })
      ]
    })
    const user = userEvent.setup()
    expect(screen.getByTestId('accept')).toBeEnabled()
    await user.click(screen.getByTestId('accept'))
    const confirm = screen.getByTestId('waive-confirm')
    expect(confirm).toBeDisabled()
    await user.type(screen.getByTestId('waive-reason'), 'ab')
    expect(confirm).toBeDisabled()
    await user.type(screen.getByTestId('waive-reason'), 'c ')
    expect(confirm).toBeEnabled()
    await user.click(confirm)
    expect(onWaive).toHaveBeenCalledWith(['hole.2.position'], 'abc')
  })
})

describe('QuestionForm (soru formu)', () => {
  const q = {
    id: 'wall_mm',
    text: 'Duvar kalınlığı kaç mm?',
    unit: 'mm',
    options: ['2,0 · ince', '3,5 · standart']
  }

  function setup(questions: { id: string; text: string; unit: string | null; options: string[] }[] = [q]) {
    const onSubmit = vi.fn(async () => true)
    const onInvalid = vi.fn()
    render(
      <QuestionForm
        station="analysis"
        questions={questions}
        enabled
        onSubmit={onSubmit}
        onInvalid={onInvalid}
      />
    )
    return { onSubmit, onInvalid, user: userEvent.setup() }
  }

  it.each([
    ['4,5', '4.5'],
    ['4.5', '4.5'],
    ['12', '12']
  ])('accepts %s and sends %s', async (typed, sent) => {
    const { onSubmit, user } = setup()
    await user.type(screen.getByTestId('question-input'), `${typed}{Enter}`)
    expect(onSubmit).toHaveBeenCalledWith({ wall_mm: sent })
  })

  it('rejects text for a numeric question: aria-invalid, message, nothing sent', async () => {
    const { onSubmit, onInvalid, user } = setup()
    await user.type(screen.getByTestId('question-input'), 'kalın{Enter}')
    expect(onSubmit).not.toHaveBeenCalled()
    expect(screen.getByTestId('question-input')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('alert')).toHaveTextContent('Geçerli bir sayı')
    expect(onInvalid).toHaveBeenCalled()
  })

  it('fills the field from an option chip and moves focus to the submit button', async () => {
    const { onSubmit, user } = setup()
    await user.click(screen.getByRole('button', { name: '3,5 · standart' }))
    expect(screen.getByTestId('question-input')).toHaveValue('3,5')
    expect(screen.getByTestId('question-submit')).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(onSubmit).toHaveBeenCalledWith({ wall_mm: '3.5' })
  })

  it('asks several questions in order and posts all answers together at the end', async () => {
    const { onSubmit, user } = setup([q, { id: 'name', text: 'Parça adı?', unit: null, options: [] }])
    expect(screen.getByTestId('question-where')).toHaveTextContent('Soru 1 / 2')
    await user.type(screen.getByTestId('question-input'), '3{Enter}')
    expect(onSubmit).not.toHaveBeenCalled()
    expect(screen.getByTestId('question-where')).toHaveTextContent('Soru 2 / 2')
    expect(screen.getByTestId('question-text')).toHaveTextContent('Parça adı?')
    await user.type(screen.getByTestId('question-input'), 'braket{Enter}')
    expect(onSubmit).toHaveBeenCalledWith({ wall_mm: '3', name: 'braket' })
  })

  it('submits with Ctrl+Enter too and takes focus on mount', async () => {
    const { onSubmit, user } = setup()
    expect(screen.getByTestId('question-input')).toHaveFocus()
    await user.type(screen.getByTestId('question-input'), '2{Control>}{Enter}{/Control}')
    expect(onSubmit).toHaveBeenCalledTimes(1)
  })
})

describe('DockHalt without a decision key', () => {
  it('"Uyarıyı kabul et" is passive and says why; retry and rerun (not decisions) keep working', () => {
    const reason =
      'Karar vermek için önce arka plan hizmetinin yeniden başlatılması gerekiyor (üstteki uyarı).'
    render(
      <DockHalt
        blocking={halted()}
        station="numeric_verify"
        enabled
        decisionBlock={reason}
        onRetry={vi.fn(async () => true)}
        onRerun={vi.fn(async () => true)}
        onWaive={vi.fn(async () => true)}
      />
    )
    const waive = screen.getByTestId('accept')
    expect(waive).toBeDisabled()
    expect(screen.getByTestId('accept-why')).toHaveTextContent(reason)
    expect(screen.getByTestId('rerun')).toBeEnabled()
  })
})
