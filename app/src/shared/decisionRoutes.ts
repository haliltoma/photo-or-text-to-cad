const ID = '[A-Za-z0-9_-]+'

/**
 * The daemon routes that record a USER decision (core/src/cadai_core/daemon/user_decisions.py, `USER_ONLY`), plus
 * the user's own input files (`inputs`: with the key, a dragged file skips the AI's folder allow-list).
 * The renderer sends these through the main process, which adds the decision key; the main process refuses
 * everything else. A new decision route in the core must be added here.
 */
const ROUTES: readonly { method: string; path: RegExp }[] = [
  { method: 'POST', path: new RegExp(`^/v1/runs/${ID}/answers$`) },
  { method: 'POST', path: new RegExp(`^/v1/runs/${ID}/waive$`) },
  { method: 'PUT', path: /^\/v1\/settings$/ },
  { method: 'PUT', path: /^\/v1\/settings\/allowed-folders$/ },
  { method: 'PUT', path: /^\/v1\/print\/setup$/ },
  { method: 'PUT', path: /^\/v1\/print\/calibration$/ },
  { method: 'PUT', path: new RegExp(`^/v1/runs/${ID}/options$`) },
  { method: 'POST', path: /^\/v1\/print\/slicer\/update$/ },
  { method: 'POST', path: new RegExp(`^/v1/runs/${ID}/inputs$`) }
]

export function isDecisionRoute(method: string, path: string): boolean {
  return ROUTES.some((r) => r.method === method && r.path.test(path))
}
