/// <reference types="vite/client" />
import type { CadaiBridge } from '../shared/bridge'

declare global {
  interface Window {
    cadai: CadaiBridge
  }
}
