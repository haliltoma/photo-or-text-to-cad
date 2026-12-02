import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'e2e',
  workers: 1, // each test launches a real Electron app
  timeout: 90_000,
  expect: { timeout: 20_000 },
  reporter: [['list']]
})
