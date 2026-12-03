// Wire types. Models that live in core/contracts.py are generated (src/shared/contracts.gen.ts);
// the shapes below are defined only in core/API.md (daemon-side views).
import type {
  Check,
  PrintSetup,
  Question,
  Run,
  SlicerStatus,
  StationId,
  WorkRequest
} from '../../shared/contracts.gen'

export type {
  Artifact,
  ArtifactKind,
  AttemptRecord,
  Check,
  CheckStatus,
  Event,
  EventType,
  GateResult,
  Project,
  Question,
  Route,
  Run,
  RunStatus,
  StationId,
  StationState,
  StationStatus,
  WorkKind,
  WorkRequest
} from '../../shared/contracts.gen'

export interface Health {
  status: 'ok'
  version: string
  schema_version: number
  /** False while heavy libraries are still loading ("hazırlanıyor"). */
  ready: boolean
}

/** `GET /v1/clients`: a kind of client the daemon has seen (today only the MCP server). */
export interface ClientInfo {
  kind: string
  connected: boolean
  last_seen_at: string
  /** The client's own name (e.g. "Codex"); the daemon does not send it yet, so it is optional. */
  name?: string
}

export interface Accepted {
  run_id: string
  revision: number
  status: Run['status']
}

/** `RunSummary.blocking.checks[]`: only the blocking checks of the current attempt. */
export type BlockingCheck = Pick<
  Check,
  'id' | 'status' | 'expected' | 'actual' | 'message' | 'fix_hint' | 'fix_station' | 'waivable'
>

export interface RunSummary {
  run_id: string
  project_id: string
  status: Run['status']
  revision: number
  route: Run['route']
  halted_at: StationId | null
  stations: {
    id: StationId
    status: Run['stations'][number]['status']
    /** Attempts started, waiting rounds included. */
    attempts: number
    waived?: number
    /** Attempts whose gate was evaluated / that failed it. Newer daemons only; older ones omit them. */
    gate_attempts?: number
    failed_gates?: number
  }[]
  blocking: {
    station: StationId
    attempt: number
    summary: string
    checks: BlockingCheck[]
    questions: Question[]
    /** What the AI must hand in (status `waiting_agent`); empty otherwise. */
    work: WorkRequest[]
    error: string | null
  } | null
}

export type InputBody = { kind: 'text'; text: string } | { kind: 'image' | 'file'; path: string }

export type { Event as RunEvent } from '../../shared/contracts.gen'

// ---------------------------------------------------------------------------------------------
// Print endpoints (API.md "phase 3"). Their bodies are plain dicts in core/daemon/print_api.py, so
// they are described here; the documents the print stations write (PrintabilityReport, SliceDoc,
// FeedbackReport, PrintSetup) are generated from pydantic.
// ---------------------------------------------------------------------------------------------
export type {
  Calibration,
  FeedbackReport,
  Finding,
  FindingKind,
  Orientation,
  PrintSetup,
  PrintabilityReport,
  PrinterLimits,
  ProfileRef,
  Region,
  Severity,
  SliceDoc,
  SliceReport,
  SlicerStatus,
  Suggestion,
  SuggestionKind
} from '../../shared/contracts.gen'

export interface SlicerUpdateJob {
  state: 'idle' | 'running' | 'done' | 'failed'
  message: string
  /** Download share 0..1; null when unknown (nothing downloaded yet, or the download is over). */
  progress: number | null
  /** Unix seconds. */
  started_at: number | null
  finished_at: number | null
  result: { ok?: boolean; active?: string | null; error?: string | null; changed?: boolean } | null
}

export interface SlicerUpdateInfo {
  checked: boolean
  update_available: boolean | null
  latest: string | null
  error: string | null
  at: number | null
  size?: number
}

/** `GET /v1/print/status`. */
export interface PrintStatus {
  ready: boolean
  slicer: SlicerStatus
  update: SlicerUpdateInfo
  update_job: SlicerUpdateJob
}

export type Compat = 'yes' | 'unknown' | null

export interface ProfileItem {
  vendor: string
  name: string
  compat: Compat | 'no'
}

/** `GET /v1/print/profiles`. */
export interface ProfileList {
  kind: 'machine' | 'filament' | 'process'
  items: ProfileItem[]
  count: number
  limit: number
}

export interface PlateOption {
  plate: string
  temp_c: number | null
  initial_layer_c: number | null
  source: string
  level: string | null
}

export interface TemperatureWarning {
  id: string
  message: string
  hint?: string | null
}

export interface Temperatures {
  nozzle_c: number | null
  nozzle_initial_c: number | null
  plate: string | null
  bed_c: number | null
  bed_initial_c: number | null
  plate_source?: string | null
  plate_level?: string | null
  filament_type: string | null
  material: string | null
  warnings: TemperatureWarning[]
}

export interface BedInfo {
  chosen?: boolean
  bed_type: string | null
  reason: string
  options: PlateOption[]
}

/** `GET /v1/print/profiles/resolve`: values per profile plus limits, temperatures and plate choice. */
export interface ProfileResolve {
  machine?: { vendor: string; name: string; values: Record<string, unknown> }
  filament?: { vendor: string; name: string; values: Record<string, unknown> }
  process?: { vendor: string; name: string; values: Record<string, unknown> }
  limits?: {
    build_volume_mm: number[]
    nozzle_diameter_mm: number
    line_width_mm: number
    layer_height_mm: number
    bed_type: string | null
  }
  temperatures?: Temperatures
  bed?: BedInfo
  compat?: 'yes' | 'unknown' | 'no'
}

/** `GET|PUT /v1/print/setup`. */
export interface SetupResponse {
  setup: PrintSetup | null
  bed?: BedInfo
  temperatures?: Temperatures
}

export interface SetupBody {
  machine: { vendor: string; name: string }
  filament: { vendor: string; name: string }
  process: { vendor: string; name: string }
  bed_type?: string
  confirmed?: boolean
  note?: string
}

/** `GET|PUT /v1/settings`. */
export interface DaemonSettings {
  human_decisions: 'app_only' | 'relay'
  /** Read-only: whether the daemon needs the app's decision key for decisions (`GET` only). */
  decision_key?: 'optional' | 'required'
}

/** `GET|PUT /v1/settings/allowed-folders`: folders the AI may name as input files, besides the defaults. */
export interface AllowedFolders {
  /** Added by the user. */
  folders: string[]
  /** Built in (Desktop, Documents, Downloads, Pictures); not editable. */
  defaults: string[]
}
