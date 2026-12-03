import { useSyncExternalStore } from 'react'
import type { AppController } from './controller'
import { decisionBlock } from './decisionText'

const never = (): (() => void) => () => {}

/** Why the user's decision buttons are passive (no decision key for this daemon yet); `null` when they work. */
export function useDecisionBlock(controller: AppController | null): string | null {
  return useSyncExternalStore(controller ? controller.subscribe : never, () =>
    controller ? decisionBlock(controller.getState().connection) : null
  )
}
