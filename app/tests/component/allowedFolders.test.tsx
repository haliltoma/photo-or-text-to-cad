// @vitest-environment jsdom
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { AllowedFolders } from '../../src/renderer/components/AllowedFolders'

const DEFAULTS = ['/Users/a/Desktop', '/Users/a/Documents', '/Users/a/Downloads', '/Users/a/Pictures']

function setup(
  initial: string[] = [],
  opts: { blocked?: string | null; picked?: string | null; failWith?: string } = {}
) {
  let folders = initial
  const api = {
    load: vi.fn(async () => ({ folders, defaults: DEFAULTS })),
    save: vi.fn(async (next: string[]) => {
      if (opts.failWith) return { ok: false as const, message: opts.failWith }
      folders = next
      return { ok: true as const, data: { folders, defaults: DEFAULTS } }
    })
  }
  const pickFolder = vi.fn(async () => (opts.picked === undefined ? '/Users/a/parts' : opts.picked))
  render(<AllowedFolders api={api} pickFolder={pickFolder} blocked={opts.blocked ?? null} />)
  return { api, pickFolder }
}

describe('AllowedFolders (Ayarlar)', () => {
  it('lists the built-in folders, in plain words, and says nothing is added yet', async () => {
    setup()
    expect(await screen.findByText('Yapay zekânın dosya alabileceği klasörler')).toBeInTheDocument()
    const defaults = await screen.findByTestId('folders-default')
    for (const d of DEFAULTS) expect(within(defaults).getByText(d)).toBeInTheDocument()
    expect(screen.getByTestId('folders-empty')).toBeInTheDocument()
    // built-in folders cannot be removed
    expect(within(defaults).queryByRole('button')).toBeNull()
  })

  it('adds a folder picked in the native dialog and saves the whole list', async () => {
    const { api, pickFolder } = setup(['/Users/a/old'])
    await screen.findByText('/Users/a/old')
    await userEvent.setup().click(screen.getByTestId('folder-add'))
    expect(pickFolder).toHaveBeenCalledTimes(1)
    expect(api.save).toHaveBeenCalledWith(['/Users/a/old', '/Users/a/parts'])
    expect(await screen.findByText('/Users/a/parts')).toBeInTheDocument()
  })

  it('does nothing when the dialog is cancelled', async () => {
    const { api } = setup([], { picked: null })
    await screen.findByTestId('folders-empty')
    await userEvent.setup().click(screen.getByTestId('folder-add'))
    expect(api.save).not.toHaveBeenCalled()
  })

  it('removes a folder it added', async () => {
    const { api } = setup(['/Users/a/old', '/Users/a/parts'])
    const row = (await screen.findByText('/Users/a/old')).closest('li')!
    await userEvent.setup().click(within(row).getByRole('button', { name: /Kaldır/ }))
    expect(api.save).toHaveBeenCalledWith(['/Users/a/parts'])
    await vi.waitFor(() => expect(screen.queryByText('/Users/a/old')).toBeNull())
  })

  it("shows the daemon's reason when it refuses a folder, and keeps the list as it was", async () => {
    setup([], { failWith: 'Bu klasör izin verilemez: giriş bilgileri içerebilir.' })
    await screen.findByTestId('folders-empty')
    await userEvent.setup().click(screen.getByTestId('folder-add'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Bu klasör izin verilemez')
    expect(screen.getByTestId('folders-empty')).toBeInTheDocument()
  })

  it('is passive, with the reason, while the app has no decision key', async () => {
    setup(['/Users/a/old'], { blocked: 'Önce hizmeti yeniden başlat.' })
    const add = await screen.findByTestId('folder-add')
    expect(add).toBeDisabled()
    expect(
      within((await screen.findByText('/Users/a/old')).closest('li')!).getByRole('button')
    ).toBeDisabled()
    expect(screen.getByText('Önce hizmeti yeniden başlat.')).toBeInTheDocument()
  })
})

describe('AllowedFolders loading', () => {
  it('waits for the daemon and loads the list once it is ready', async () => {
    const load = vi.fn(async () => ({ folders: [], defaults: DEFAULTS }))
    const api = { load, save: vi.fn() }
    const { rerender } = render(
      <AllowedFolders api={api as never} pickFolder={async () => null} blocked={null} ready={false} />
    )
    expect(load).not.toHaveBeenCalled()
    rerender(<AllowedFolders api={api as never} pickFolder={async () => null} blocked={null} ready />)
    expect(await screen.findByTestId('folders-empty')).toBeInTheDocument()
    expect(load).toHaveBeenCalledTimes(1)
  })
})
