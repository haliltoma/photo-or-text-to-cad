import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { AppController } from './state/controller'
import './styles/tokens.css'
import './styles/tokens-extra.css'
import './styles/app.css'
import './styles/extra.css'
import './styles/print.css'

const bridge = window.cadai
const controller = new AppController({
  bridge,
  slicerAuto: new URLSearchParams(window.location.search).get('slicer') !== 'off'
})
controller.start()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App controller={controller} bridge={bridge} />
  </StrictMode>
)
