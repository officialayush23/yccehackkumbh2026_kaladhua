export const API = (import.meta.env.VITE_SPECTRA_API as string) || "http://127.0.0.1:8765"

export type SceneSummary = {
  scene_id: string; product: string; instrument: string; granule_id: string
  acquired: string; bbox: number[]; layers: string[]; shape: number[]; units: string
}

export type Classification = { class: string; reasons: string[]; features: Record<string, number | null>; also_flagged?: string[]; not_scored?: boolean; underneath?: { class: string; reasons: string[]; note: string } }

export type PixelResponse = {
  scene_id: string; granule_id: string; acquired: string; row: number; col: number
  pixel_center: [number, number]; units: string; wavelengths: number[]; values: (number | null)[]
  masked_bands: number; quality_flag: number | null
  uncertainty?: (number | null)[] | null; uncertainty_source?: string | null
  methane?: Record<string, number | string | null>
  classification?: Classification
  agriculture?: Record<string, number | null>
  water?: Record<string, number | string | null>
  reference_match?: { reference: string; sam_rad: number }[]
  compare?: { scene_id: string; acquired: string; values: (number | null)[] }
  latency_ms: { read: number; total_server: number }
}

export type SeriesRow = {
  scene_id: string; date: string; quality: string | null
  ndvi: number | null; ndre: number | null; ndmi: number | null; ndci: number | null; mndwi: number | null; vari: number | null
  z_ndre: number | null; z_vari: number | null; severity: string; rgb_severity: string
  delta?: Record<string, number | null>; delta_vs?: string
}
export type SeriesResponse = {
  lon: number; lat: number; series: SeriesRow[]; latency_ms: number
  temporal_differencing: { dates_used: number; max_ndvi: number; amplitude: number; active_vegetation: boolean; verdict: string } | null
  lead_time: { spectral_onset: string | null; rgb_onset: string | null; days_earlier_than_rgb: number | null; note: string | null } | null
}

export type Brief = {
  scene_id: string; granule: string; date: string; bbox: number[]; generated: string; dates_in_stack: string[]
  temporal_differencing: boolean; pixels_total: number; assessed: number
  severity_counts: { healthy: number; watch: number; moderate: number; severe: number }
  confounders_rejected: Record<string, number>
  trend: { previous: string; severe_or_moderate_now: number; severe_or_moderate_before: number; mean_ndre_change_same_pixels: number | null; pixels_compared: number } | null
  water_ndci_counts: Record<string, number>; water_pixels: number
  hotspots: { lon: number; lat: number; area_ha: number; min_z: number }[]
  sources: string[]; method: string; explain?: Record<string, string>
}
export type Term = { key: string; name: string; group: string; short: string; formula: string; measures: string; practical: string; pitfalls: string }
export type ChatCard =
  | { type: "advice"; sector: string | null; situation: string[]; cannot: string
      guidance: { key: string; means: string; causes: string; crops: string; animals: string; people: string; do: string[]; contact: string }[] }
  | ({ type: "brief" } & Brief)
  | ({ type: "explain" } & Term)
  | { type: "context"; area: string | null; bbox: number[] | null; date: string | null; scene_id: string | null; mission: string | null; goal: string | null; dates_available: string[]; emit_scenes: string[] }
  | { type: "quality"; available: boolean; scene_id: string; date?: string; cloud_pct?: number; shadow_pct?: number; water_pct?: number; usable_pct?: number; per_date?: { date: string; scene_id: string; cloud_pct: number }[] }
  | { type: "evaluation"; water?: any; agriculture?: any; lead_time?: any; cloudy_date?: any; methane?: any }
  | { type: "methane"; available: boolean; summary?: Record<string, any> }
  | { type: "error"; message: string }
  | { type: "lakes"; date: string; lakes: { name: string; lon: number; lat: number; algae: string; priority: number; weed_pct: number; ndci: number | null; open_water_ha: number }[] }
  | { type: "landcover"; scene_id: string; date: string; green_now_pct: number; source: string; classes: { class: string; ha: number; pct: number }[] }
  | { type: "capabilities"; can: string }
  | { type: "ch4_records"; method: string; rule: string
      area: { name: string; passes: number; confirmed: number; candidates: number; status?: string; records: Ch4RecordBrief[] } | null
      regions: { region: string; bbox: number[]; passes: number; confirmed: number; candidates: number; top: Ch4RecordBrief[] }[] }
  | { type: "intake"; sector: "crops" | "water" | "methane"; monitor: string[]; method: "search" | "location" | "draw" | null; place: string | null; question: string }
export type Ch4RecordBrief = {
  id: string; status: "confirmed" | "candidate"; date: string; centroid: [number, number]; max_ppm_m: number | null; area_km2: number | null
  checks_passed: string[]; checks_failed: string[]; overlaps_nasa_plume: boolean | null; granule: string
  nasa_estimate: { plume_id: string; emission_kg_h: number | null; uncertainty_kg_h: number | null; wind_m_s: number | null }[] | null
}
export type ChatAction =
  | { type: "select_scene"; scene_id: string }
  | { type: "set_layer"; layer: string }
  | { type: "fly_to"; lon: number; lat: number; zoom?: number }
  | { type: "pick"; lon: number; lat: number }
  | { type: "start_investigation"; task: string }
export type Investigation = { id: string; task: string; status: string; mission: string | null; created_at: string; narrative: string | null; session_id?: string | null }
export type SevCounts = { date: string; assessed_ha: number; healthy: number; watch: number; moderate: number; severe: number }
export type CropsField = {
  inside: boolean; message?: string; lon: number; lat: number; date: string; quality: string | null; status: string
  ndvi: number | null; ndre: number | null; ndmi: number | null; z_ndre: number | null
  temporal?: { dates_used: number; max_ndvi: number; amplitude: number; active_vegetation: boolean; verdict: string } | null
  lead_time?: { spectral_onset: string | null; rgb_onset: string | null; days_earlier_than_rgb: number | null; note: string | null } | null
  phenology: { green_up?: string | null; peak?: string; peak_ndvi?: number; harvest_or_drop?: string | null }
  field?: { size_ha: number; assessed_ha: number; behind_ha: number; watch_ha: number; share_behind_pct: number | null }
  likely_cause?: { hint: "water" | "chlorophyll" | "water-early" | "normal"; ndmi_vs_own_median: number; ndre_vs_own_median: number; note: string }
  series: { date: string; ndvi: number | null; ndre: number | null; ndmi: number | null; quality: string | null; severity: string }[]
}
export type CropsAnswer = {
  date: string; counts: SevCounts; stressed_ha: number; stressed_prev_ha: number | null; prev_date: string | null
  direction: "rising" | "falling" | "steady" | null; trend: SevCounts[]; grid: string; method: string
  visit_first: { sector: string; lon: number; lat: number; crop_ha: number; stressed_ha: number; stressed_pct: number }[]
  field?: CropsField
}
export type LakeDate = { date: string; usable: boolean; open_water_ha?: number; weed_pct?: number; ndci_median?: number | null; ndti_median?: number | null }
export type Lake = {
  name: string; named: boolean; lon: number; lat: number; max_extent_ha: number; algae: string; first_date: string; priority: number
  now: LakeDate & { weed_ha: number; algae_classes_pct: Record<string, number> }
  open_water_change_pct: number | null; weed_change_pts: number; ndci_change: number | null; ndti_change: number | null; history: LakeDate[]
}
export type WaterAnswer = { date: string; lakes: Lake[]; method: string; limits: string }
export type MethaneAnswer = {
  evaluation: any; mapl: any; consensus?: any; nagpur_emit_scenes: { scene_id: string; date: string; product: string }[]
  sites: { name: string; kind: string; lon: number; lat: number; note: string }[]; what_it_can_say: string; what_it_cannot_say: string
}
export type ChatSummary = { id: string; title: string | null; context: Record<string, any>; updated_at: string; turns: number }
export type SavedChat = { id: string; title: string | null; context: Record<string, any>; messages: { role: "user" | "agent"; text: string; intent?: string; router?: string; cards?: ChatCard[]; actions?: ChatAction[]; ms?: number }[] }
export type ChatResponse = { session_id: string; intent: string; router: "llm" | "rules"; reply: string; cards: ChatCard[]; actions: ChatAction[]; context: Extract<ChatCard, { type: "context" }>; ms: number }

export type References = { wavelengths: number[]; references: Record<string, { values: (number | null)[]; p25?: (number | null)[]; p75?: (number | null)[]; n_pixels?: number; source: string }> }

/** Methane records: read as written by the engine, never recomputed here. */
export type Bounds = [number, number, number, number] // west, south, east, north
export type MonitorStatus = { enabled: boolean; interval_h: number; running: boolean; last_run: number | null; next_run: number | null; last_error: string | null
  email: { configured: boolean; to: string | null }; areas: { area: string; latest: string | null; status: string; message?: string }[]; alerts: number }
export type MonitorAlert = { id: string; kind: string; title: string; detail: string; area: string; date: string; prev_date: string | null; email?: string; created: number; lon?: number; lat?: number }
export type Ch4Region = { region: string; scenes: number; records: number; confirmed: number; bounds: Bounds | null }
export type Ch4Scene = {
  granule: string; date_utc: string; bounds: Bounds; shape: number[]; valid_share: number
  status: "ok" | "insufficient_data"; records: number; confirmed: number; nasa_plume_px: number
}
export type Ch4Scenes = { region: string; model: Record<string, any> & { threshold: number; min_px: number }; scenes: Ch4Scene[] }
export type Ch4Check = { name: string; passed: boolean; value?: number | null; rule: string }
export type NasaPlume = {
  plume_id: string; max_ppm_m: number | string; emission_kg_h: number | string
  emission_uncertainty_kg_h: number | string; wind_m_s: number | string; lat: number; lon: number
}
export type Ch4Record = {
  id: string; mission: string; status: "confirmed" | "candidate"; date_utc: string
  geometry: { type: string; coordinates: any }; centroid: [number, number]; peak: [number, number]
  score: number; severity: "high" | "moderate" | "low"
  measurements: { area_px: number; area_km2: number; max_ppm_m: number; mean_ppm_m: number; max_snr: number; max_prob: number }
  checks: Ch4Check[]; reasons: string[]
  reference: { source: string; overlaps_nasa_plume: boolean; nasa?: { plumes: NasaPlume[] } } | null
  provenance: {
    granule: string; mask_granule: string; feature_version: string; record_version: string
    model: { weights: Record<string, string>; threshold: number; min_px: number }; code_commit: string | null
  }
}
export type Ch4Pixel = {
  row: number; col: number; valid: boolean; prob: number | null; mf_ppm_m: number | null; snr: number | null
  albedo: number | null; cloud: boolean; water: boolean; inside_nasa_plume: boolean
}

export type IngestJob = { id: string; status: string; message: string; scenes: string[]; request: Record<string, unknown> }

async function j<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${path}`, init)
  if (!r.ok) {
    let detail = r.statusText
    try { detail = (await r.json()).detail ?? detail } catch { /* not json */ }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail))
  }
  return r.json() as Promise<T>
}

export const api = {
  health: () => j<{ ok: boolean; peak_rss_mb: number }>("/health"),
  scenes: () => j<SceneSummary[]>("/api/scenes"),
  references: (id: string) => j<References>(`/api/scenes/${id}/references`),
  pixel: (sceneId: string, lon: number, lat: number, compare?: string, signal?: AbortSignal) => {
    const q = new URLSearchParams({ scene_id: sceneId, lon: String(lon), lat: String(lat) })
    if (compare) q.set("compare", compare)
    return j<PixelResponse>(`/api/spectra/pixel?${q}`, { signal })
  },
  chat: (message: string, session_id?: string, context?: Record<string, unknown>, silent = false) =>
    j<ChatResponse>("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message, session_id, context, silent }) }),
  chats: () => j<{ enabled: boolean; chats: ChatSummary[] }>("/api/chats"),
  chatGet: (id: string) => j<SavedChat>(`/api/chats/${id}`),
  brief: (sceneId: string) => j<Brief>(`/api/brief/${sceneId}`),
  methodology: () => j<{ groups: { id: string; title: string; terms: Term[] }[] }>("/api/methodology"),
  series: (lon: number, lat: number, instrument = "Sentinel-2") =>
    j<SeriesResponse>(`/api/spectra/series?${new URLSearchParams({ lon: String(lon), lat: String(lat), instrument })}`),
  ingest: (body: Record<string, unknown>) => j<IngestJob>("/api/ingest", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  jobs: () => j<IngestJob[]>("/api/ingest"),
  disk: () => j<{ data_dir: string; used_mb: number; free_gb: number; scenes: number }>("/api/ingest/disk/usage"),
  investigations: (session_id?: string) => j<Investigation[]>(`/api/investigations${session_id ? `?session_id=${session_id}` : ""}`),
  startInvestigation: (task: string, plan?: unknown, session_id?: string) => j<{ id: string }>("/api/investigations", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ task, plan, session_id }) }),
  cropsAnswer: (scene_id: string, point?: [number, number]) => j<CropsAnswer>(`/api/answers/crops?scene_id=${scene_id}${point ? `&lon=${point[0]}&lat=${point[1]}` : ""}`),
  waterAnswer: (scene_id: string) => j<WaterAnswer>(`/api/answers/water?scene_id=${scene_id}`),
  methaneAnswer: () => j<MethaneAnswer>("/api/answers/methane"),
  approve: (id: string, ok: boolean) => j<{ ok: boolean }>(`/api/investigations/${id}/approve?approved=${ok}`, { method: "POST" }),
  evaluation: () => j<Record<string, any>>("/api/eval"),
  methaneEvaluation: () => j<Record<string, any>>("/api/eval/methane"),
  runEvaluation: () => j<Record<string, any>>("/api/eval/run", { method: "POST" }),
  areas: () => j<Area[]>("/api/areas"),
  evalHeadline: () => j<{ metric: string; value: string; kind: string; detail: string; truth: string }[]>("/api/eval/headline"),
  evalModels: () => j<Record<string, any>>("/api/eval/models"),
  layerStats: (sceneId: string, layer: string) => j<LayerStats>(`/api/layers/${sceneId}/${layer}/stats`),
  addArea: (body: { name: string; bbox: number[]; dates?: number; days?: number }) =>
    j<{ id: string; job: string; bbox: number[]; name: string; status: string }>("/api/areas", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  basemap: () => j<{ tiles: string; source: string; district_bbox: number[]; minzoom: number }>("/api/context/basemap"),
  monitor: () => j<MonitorStatus>("/api/monitor"),
  monitorAlerts: () => j<MonitorAlert[]>("/api/monitor/alerts"),
  monitorRun: () => j<{ started: boolean }>("/api/monitor/run", { method: "POST" }),
  monitorTestEmail: () => j<{ result: string }>("/api/monitor/test-email", { method: "POST" }),
  ch4Regions: () => j<Ch4Region[]>("/api/ch4/regions"),
  ch4Benchmark: () => j<Record<string, any>>("/api/ch4/benchmark"),
  ch4Scenes: (region: string) => j<Ch4Scenes>(`/api/ch4/${encodeURIComponent(region)}/scenes`),
  ch4Records: (region: string, status?: "confirmed" | "candidate") =>
    j<Ch4Record[]>(`/api/ch4/${encodeURIComponent(region)}/records${status ? `?status=${status}` : ""}`),
  ch4SceneRecords: (region: string, granule: string) =>
    j<Ch4Record[]>(`/api/ch4/${encodeURIComponent(region)}/${encodeURIComponent(granule)}/records`),
  ch4Pixel: (region: string, granule: string, lon: number, lat: number, signal?: AbortSignal) =>
    j<Ch4Pixel>(`/api/ch4/${encodeURIComponent(region)}/${encodeURIComponent(granule)}/pixel?${new URLSearchParams({ lon: String(lon), lat: String(lat) })}`, { signal }),
}

export type LayerStats = {
  layer: string; scene_id: string; date: string; title: string; assessed_ha: number; median?: number
  classes: { label: string; color: string; meaning: string; ha: number }[]
  lowest?: { sector: string; lon: number; lat: number; median: number; ha: number }[]
  highest?: { sector: string; lon: number; lat: number; median: number; ha: number }[]
  cloud_pct?: number; shadow_pct?: number
  comparison?: {
    baseline: { name: string; what: string; score: string }
    model: { name: string; what: string; score: string; unit?: string; value: { median: number; p10: number; p90: number; pixels: number } | null }
    verdict: string | null
  } | null
  per_date?: { scene_id: string; date: string; cloud_pct: number; shadow_pct: number }[]
  cloudiest?: { scene_id: string; date: string; cloud_pct: number; shadow_pct: number }[]
}

export type Area = {
  id: string; name: string; bbox: number[]; instrument: string; scene_ids: string[]; dates: string[]; latest: string | null
  pending?: boolean; job?: string; status?: string; message?: string
}

export const ch4OverlayUrl = (region: string, granule: string, kind: "prob" | "mf") =>
  `${API}/api/ch4/${encodeURIComponent(region)}/${encodeURIComponent(granule)}/overlay/${kind}.png`
/** Scene key of a record, taken from its provenance (EMIT_L1B_RAD_001_<scene>). */
export const ch4RecordScene = (r: Ch4Record) => r.provenance.granule.replace(/^EMIT_L1B_RAD_\d+_/, "")

export const tileUrl = (sceneId: string, layer: string) => `${API}/tiles/${sceneId}/${layer}/{z}/{x}/{y}.png`
export const briefUrl = (sceneId: string, fmt: "md" | "html") => `${API}/api/brief/${sceneId}.${fmt}`
export const eventsUrl = (id: string, since = 0) => `${API}/api/investigations/${id}/events?since=${since}`

/** Follow an investigation's event stream from message `since`. The engine keeps
 *  every message, so a dropped connection reopens where it left off. The stream
 *  ends at the pause for approval (`onEnd(false, seq)`) or at the finish
 *  (`onEnd(true, seq)`). Returns a function that stops following. */
export function followInvestigation(
  id: string,
  since: number,
  onMessage: (m: any) => void,
  onEnd: (final: boolean, seq: number) => void,
  onFail: (message: string) => void,
): () => void {
  let seq = since, stopped = false, retries = 0
  let es: EventSource | undefined
  let timer: ReturnType<typeof setTimeout> | undefined
  const open = () => {
    if (stopped) return
    es = new EventSource(eventsUrl(id, seq))
    es.onmessage = (e) => {
      const m = JSON.parse(e.data)
      if (typeof m.seq === "number") seq = m.seq
      retries = 0
      if (m.type === "end") { es?.close(); onEnd(!!m.final, seq); return }
      onMessage(m)
    }
    es.onerror = () => {
      es?.close()
      if (stopped) return
      if (++retries > 8) { onFail("Lost the connection to the engine. Check that it is running, then start the investigation again."); return }
      timer = setTimeout(open, 750 * retries)
    }
  }
  open()
  return () => { stopped = true; es?.close(); if (timer) clearTimeout(timer) }
}
export const reportUrl = (id: string, fmt: "md" | "html") => `${API}/api/investigations/${id}/report.${fmt}`
