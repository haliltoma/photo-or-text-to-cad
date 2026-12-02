import * as pty from 'node-pty'
import { ensureSpawnHelperExecutable } from './ptyHelper'
import type { LaunchSpec, PtyLike } from './sessionManager'

/** The one place that touches node-pty (a native module: it only loads in the main process). */
export function spawnPty(spec: LaunchSpec, cols: number, rows: number): PtyLike {
  ensureSpawnHelperExecutable()
  return pty.spawn(spec.file, spec.args, {
    name: 'xterm-256color',
    cols,
    rows,
    cwd: spec.cwd,
    env: spec.env
  })
}
