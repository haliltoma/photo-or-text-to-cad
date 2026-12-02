import { useSyncExternalStore } from 'react'
import type { AppController } from './controller'
import type { PrintState } from './printService'

export function usePrint(controller: AppController): PrintState {
  return useSyncExternalStore(controller.print.subscribe, controller.print.getState)
}
