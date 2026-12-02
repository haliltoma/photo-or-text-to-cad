import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'e2e',
  workers: 1, // every test launches a real Electron app
  timeout: 90_000,
  expect: { timeout: 15_000 },
  retries: 0,
  reporter: [['list']],
  projects: [
    // Electron + scripted mock daemon (+ the opt-in real-daemon file).
    { name: 'mock', testIgnore: 'triangle.spec.ts' },
    // Electron + REAL daemon + REAL MCP server (needs core/.venv).
    { name: 'triangle', testMatch: 'triangle.spec.ts' }
  ]
})
