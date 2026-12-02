// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { InputPanel } from '../../src/renderer/components/InputPanel'
import type { StartResult } from '../../src/renderer/state/controller'
import { FILE_EXTENSIONS, IMAGE_EXTENSIONS } from '../../src/renderer/state/inputPolicy'

const user = () => userEvent.setup({ applyAccept: false }) // drag-and-drop does not honour the picker filter

function setup(onStart: (inputs: never[]) => Promise<StartResult>) {
  const paths = new Map<string, string>()
  render(
    <InputPanel
      enabled
      pathForFile={(f) => paths.get(f.name) ?? `/home/me/${f.name}`}
      onStart={onStart as never}
      onReject={vi.fn()}
    />
  )
  return paths
}

describe('InputPanel: accepted types and daemon refusals', () => {
  it('lists every accepted extension and the size limit (API.md policy)', () => {
    setup(async () => ({ started: true, posted: [], rejected: [] }))
    const text = screen.getByTestId('dz-types').textContent!
    for (const ext of [...IMAGE_EXTENSIONS, ...FILE_EXTENSIONS]) expect(text).toContain(ext.toUpperCase())
    expect(text).toContain('200 MiB')
    expect(IMAGE_EXTENSIONS).toHaveLength(9)
    expect(FILE_EXTENSIONS).toHaveLength(14)
    expect(screen.getByTestId('file-picker')).toHaveAttribute('accept', expect.stringContaining('.step'))
  })

  it('sends a file with an unlisted extension to the daemon (the daemon decides) and shows its words', async () => {
    const onStart = vi.fn(async (): Promise<StartResult> => ({
      started: false,
      posted: [],
      rejected: [
        {
          input: { kind: 'file', path: '/home/me/virus.exe' },
          message: 'File type ".exe" is not accepted as a file input. Accepted files: stl, step.'
        }
      ]
    }))
    setup(onStart)
    const u = user()
    await u.upload(screen.getByTestId('file-picker'), new File(['x'], 'virus.exe'))
    await u.click(screen.getByTestId('start-run'))
    expect(onStart).toHaveBeenCalledWith([{ kind: 'file', path: '/home/me/virus.exe' }])
    const box = await screen.findByTestId('dz-rejected')
    expect(box).toHaveAttribute('role', 'alert')
    expect(box).toHaveTextContent('virus.exe')
    expect(box).toHaveTextContent('File type ".exe" is not accepted')
    expect(box).toHaveTextContent('Accepted files: stl, step.')
    // Cannot start again with the refused file in the list; removing it frees the button.
    expect(screen.getByTestId('start-run')).toBeDisabled()
    await u.click(screen.getByRole('button', { name: 'virus.exe dosyasını kaldır' }))
    expect(screen.queryByTestId('dz-rejected')).toBeNull()
  })

  it('never re-sends what the daemon already took, and starts once the refused file is gone', async () => {
    const calls: unknown[][] = []
    const onStart = vi.fn(async (inputs: unknown[]): Promise<StartResult> => {
      calls.push(inputs)
      if (calls.length === 1)
        return {
          started: false,
          posted: [
            { kind: 'file', path: '/home/me/ok.step' },
            { kind: 'text', text: 'L braket' }
          ],
          rejected: [{ input: { kind: 'file', path: '/home/me/bad.exe' }, message: 'nope' }]
        }
      return { started: true, posted: [], rejected: [] }
    })
    setup(onStart as never)
    const u = user()
    await u.type(screen.getByTestId('brief-text'), 'L braket')
    await u.upload(screen.getByTestId('file-picker'), [
      new File(['x'], 'ok.step'),
      new File(['x'], 'bad.exe')
    ])
    await u.click(screen.getByTestId('start-run'))
    await screen.findByTestId('dz-rejected')
    expect(screen.getByTestId('brief-text')).toHaveAttribute('readonly') // already sent
    await u.click(screen.getByRole('button', { name: 'bad.exe dosyasını kaldır' }))
    await u.click(screen.getByTestId('start-run'))
    expect(calls[1]).toEqual([]) // nothing left to send: only the start
    expect(onStart).toHaveBeenCalledTimes(2)
  })

  it('a daemon that is unreachable leaves the form usable (no refusal shown)', async () => {
    const onStart = vi.fn(async (): Promise<StartResult> => ({ started: false, posted: [], rejected: [] }))
    setup(onStart)
    const u = user()
    await u.type(screen.getByTestId('brief-text'), 'x')
    await u.click(screen.getByTestId('start-run'))
    expect(screen.queryByTestId('dz-rejected')).toBeNull()
    expect(screen.getByTestId('start-run')).toBeEnabled()
    expect(within(screen.getByTestId('dropzone')).getByTestId('brief-text')).not.toHaveAttribute('readonly')
  })

  it('image extensions go as kind "image", everything else as "file"', async () => {
    const onStart = vi.fn(async (): Promise<StartResult> => ({ started: true, posted: [], rejected: [] }))
    setup(onStart)
    const u = user()
    await u.upload(screen.getByTestId('file-picker'), [
      new File(['x'], 'a.TIFF'),
      new File(['x'], 'b.glb'),
      new File(['x'], 'c.heif')
    ])
    await u.click(screen.getByTestId('start-run'))
    expect(onStart).toHaveBeenCalledWith([
      { kind: 'image', path: '/home/me/a.TIFF' },
      { kind: 'file', path: '/home/me/b.glb' },
      { kind: 'file', path: '/home/me/c.heif' } // heif is not on the list: the daemon will say so
    ])
  })
})
