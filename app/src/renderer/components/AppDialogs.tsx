import type { Project } from '../api'
import type { AppController } from '../state/controller'
import { ProjectsDialog, ShortcutsDialog } from './Dialogs'

interface Props {
  helpOpen: boolean
  onHelpClose: () => void
  onOpenGuide: () => void
  projectsOpen: boolean
  onProjectsClose: () => void
  projects: readonly Project[]
  currentId: string | null
  enabled: boolean
  controller: AppController
}

export function Dialogs(p: Props) {
  return (
    <>
      <ShortcutsDialog open={p.helpOpen} onClose={p.onHelpClose} onOpenGuide={p.onOpenGuide} />
      <ProjectsDialog
        open={p.projectsOpen}
        projects={p.projects}
        currentId={p.currentId}
        enabled={p.enabled}
        onClose={p.onProjectsClose}
        onSelect={(id) => void p.controller.selectProject(id)}
        onCreate={(name) => void p.controller.createProject(name)}
        onNewRun={() => void p.controller.newRun()}
      />
    </>
  )
}
