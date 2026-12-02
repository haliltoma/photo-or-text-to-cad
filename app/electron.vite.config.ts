import react from '@vitejs/plugin-react'
import { defineConfig } from 'electron-vite'
import { buildCsp } from './src/main/csp'

export default defineConfig({
  main: { build: { rollupOptions: { input: 'src/main/index.ts' } } },
  preload: { build: { rollupOptions: { input: 'src/preload/index.ts' } } },
  renderer: {
    root: 'src/renderer',
    plugins: [
      react(),
      {
        // The packaged page carries the CSP twice: as a response header (main/index.ts, covers
        // frame-ancestors) and as a <meta> tag, which Blink enforces regardless of how the scheme is served.
        name: 'cadai-csp-meta',
        apply: 'build',
        transformIndexHtml: () => [
          {
            tag: 'meta',
            attrs: {
              'http-equiv': 'Content-Security-Policy',
              content: buildCsp({ dev: false, meta: true })
            },
            injectTo: 'head-prepend'
          }
        ]
      }
    ],
    build: { rollupOptions: { input: 'src/renderer/index.html' } }
  }
})
