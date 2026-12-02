/// <reference types="vite/client" />
import type { CadaiBridge } from '../shared'

declare global {
  interface Window {
    cadai: CadaiBridge
  }
}
