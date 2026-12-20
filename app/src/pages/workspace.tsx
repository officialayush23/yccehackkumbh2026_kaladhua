import { Link } from "react-router-dom"
import { BriefText } from "@/components/brief-dashboard"
import * as React from "react"
import type maplibregl from "maplibre-gl"
import { ArrowUpIcon, BotIcon, HistoryIcon, PlusIcon, CheckIcon, CircleDashedIcon, CloudIcon, FileTextIcon, LayersIcon, MicroscopeIcon, SparklesIcon, XIcon } from "lucide-react"

import { BriefView } from "@/components/brief-view"
import { MapView } from "@/components/map-view"
import { SpectrumChart, type Trace } from "@/components/spectrum-chart"
import { GroundVerdict } from "@/pages/explore"
import { TemporalPanel } from "@/components/temporal-panel"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { api, followInvestigation, reportUrl, type Brief, type ChatAction, type ChatCard, type ChatResponse, type ChatSummary, type PixelResponse, type SeriesResponse } from "@/lib/api"
import { useScenes } from "@/lib/scenes"

type Msg = { role: "user" | "agent"; text: string; cards?: ChatCard[]; intent?: string; router?: string; ms?: number; runId?: string }
type Step = { node: string; status: string; ms: number }

const OVERLAYS = [
  { id: "", label: "True colour", why: "What a camera sees." },
  { id: "quality", label: "Clouds & quality", why: "Cyan = cloud, light blue = cirrus, purple = cloud shadow, navy = water. These pixels are never scored." },
  { id: "severity", label: "Crop severity", why: "Red severe · orange moderate · yellow watch · green healthy. Red-edge chlorophyll vs other fields on the same date." },
  { id: "ndre", label: "NDRE red-edge", why: "Canopy chlorophyll. Green high, red low. Falls before leaves visibly yellow." },
  { id: "ndvi", label: "NDVI", why: "How much green canopy. Below 0.2 bare, roofs or water." },
  { id: "ndmi", label: "NDMI moisture", why: "Leaf water from SWIR. Falling while NDVI holds = water stress." },
  { id: "ndci", label: "NDCI algae", why: "Chlorophyll-a. Only meaningful over water: on land it lights up trees." },
  { id: "swir", label: "SWIR composite", why: "Shortwave infrared: separates wet/dry soil, water and burn scars." },
] as const

const SUGGEST = [
  "How are the crops doing?",
  "Show me the clouds",
  "Where should field officers go first?",
  "Are the lakes at bloom risk?",
  "What is NDRE and why is it earlier than RGB?",
  "How accurate is SPECTRA?",
  "Methane status?",
  "Run a full investigation of crop stress around Nagpur, Oct–Dec 2026",
]

const GRAPH = ["parse_task", "validate_plan", "approval_gate", "discover", "quality_gate", "run_agriculture", "run_water", "run_methane", "confounders", "temporal", "evidence", "write_report"]
const GRAPH_LABEL: Record<string, string> = {
  parse_task: "Understand the task (LLM)", validate_plan: "Validate plan", approval_gate: "Your approval", discover: "Find scenes (downloads if none on disk)", download: "Download satellite passes",
  quality_gate: "Scene quality gate", run_agriculture: "Crop engine", run_water: "Water engine", run_methane: "Methane engine",
  confounders: "Confounder checks", temporal: "Multi-date comparison", evidence: "Evidence pack", write_report: "Write brief (LLM)",
}

const CLASS_TEXT: Record<string, string> = {
  vegetation: "Green vegetation: the red edge and NIR plateau are present.",
  water: "Open water: SWIR absorbed, water mask passes.",
  cloud: "Cloud: bright in every band. Rejected, never scored.",
  cirrus: "Thin cirrus cloud. Rejected.",
  shadow: "Cloud shadow: everything dark. Rejected, otherwise it would look like a stressed or wet field.",
  bright_builtup: "Bright roof or built-up surface: low red-edge like a stressed crop, but it is not a crop. Rejected.",
  bare_soil: "Bare soil or fallow: no canopy, so crop stress is not assessed.",
  nodata: "No data at this pixel.",
}

function cssPct(n?: number) { return `${Math.min(100, Math.max(0, n ?? 0))}%` }

export function CardView({ c, onScene, onFly, onOpenBrief }: { c: ChatCard; onScene: (id: string) => void; onFly: (lon: number, lat: number) => void; onOpenBrief: (b: Brief) => void }) {
  if (c.type === "context") {
    return (
      <div className="flex flex-col gap-2 rounded-2xl bg-(--soft) p-3">
        <span className="text-[11.5px] font-medium text-ink-3 uppercase">Context</span>
        <div className="flex flex-wrap gap-1.5 text-[12px]">
          <Badge variant="outline">Area: {c.area ?? "–"}</Badge>
          <Badge variant="outline">Date: {c.date ?? "–"}</Badge>
          <Badge variant="outline">Mission: {c.mission ?? "all"}</Badge>
          {c.goal ? <Badge variant="phys">Goal: {c.goal}</Badge> : null}
        </div>
        <span className="text-[12px] text-ink-2">{c.dates_available.length} Sentinel-2 dates{c.emit_scenes.length ? ` · ${c.emit_scenes.length} NASA EMIT scene(s)` : ""}</span>
      </div>
    )
  }
  if (c.type === "advice") {
    return (
      <div className="flex flex-col gap-3 rounded-2xl bg-(--soft) p-3">
        <span className="text-[11.5px] font-medium text-ink-3 uppercase">What it means and what to do</span>
        {c.situation.length ? <ul className="list-disc pl-4 text-[12.5px] text-ink-2">{c.situation.map((x) => <li key={x}>{x}</li>)}</ul> : null}
        {c.guidance.map((g) => (
          <div key={g.key} className="flex flex-col gap-1.5 text-[12.5px] leading-snug">
            <span className="font-medium">{g.means}</span>
            {g.causes ? <span className="text-ink-2"><b className="font-medium text-ink">Likely causes:</b> {g.causes}</span> : null}
            <span className="text-ink-2"><b className="font-medium text-ink">Crops:</b> {g.crops}</span>
            <span className="text-ink-2"><b className="font-medium text-ink">Animals:</b> {g.animals}</span>
            <span className="text-ink-2"><b className="font-medium text-ink">People:</b> {g.people}</span>
            <span className="font-medium">What to do</span>
            <ol className="list-decimal pl-4 text-ink-2">{g.do.map((d) => <li key={d}>{d}</li>)}</ol>
            {g.contact ? <span className="text-ink-2"><b className="font-medium text-ink">Contact:</b> {g.contact}</span> : null}
          </div>
        ))}
        <span className="text-[11.5px] text-ink-3">{c.cannot}</span>
      </div>
    )
  }
  if (c.type === "explain") {
    return (
      <div className="flex flex-col gap-1.5 rounded-2xl bg-(--soft) p-3 text-[12.5px]">
        <span className="text-[13px] font-semibold">{c.name}</span>
        <code className="rounded-lg bg-card px-2 py-1 font-mono text-[11.5px]">{c.formula}</code>
        <span className="text-ink-2"><b>Measures:</b> {c.measures}</span>
        <span className="text-ink-2"><b>In the field:</b> {c.practical}</span>
        <span className="text-ink-3"><b>Watch out:</b> {c.pitfalls}</span>
      </div>
    )
  }
  if (c.type === "quality") {
    if (!c.available) return <div className="rounded-2xl bg-(--soft) p-3 text-[12.5px]">No quality mask for this scene.</div>
    return (
      <div className="flex flex-col gap-2 rounded-2xl bg-(--soft) p-3 text-[12.5px]">
        <span className="text-[13px] font-semibold">Sky on {c.date}</span>
        <div className="grid grid-cols-3 gap-2">
          <div><span className="text-[20px] font-light">{c.cloud_pct}%</span><br /><span className="text-ink-3">cloud</span></div>
          <div><span className="text-[20px] font-light">{c.shadow_pct}%</span><br /><span className="text-ink-3">shadow</span></div>
          <div><span className="text-[20px] font-light">{c.usable_pct}%</span><br /><span className="text-ink-3">usable</span></div>
        </div>
        <span className="text-[11.5px] text-ink-3 uppercase">Cloud by date (click to open)</span>
        <div className="flex flex-col gap-1">
          {c.per_date?.map((d) => (
            <button key={d.date} onClick={() => onScene(d.scene_id)} className="flex items-center gap-2 text-left">
              <span className="w-24 shrink-0 whitespace-nowrap tabular-nums text-ink-2">{d.date}</span>
              <span className="h-2 flex-1 overflow-hidden rounded-full bg-card"><span className="block h-full" style={{ width: cssPct(d.cloud_pct * 3), background: "#00C8FF" }} /></span>
              <span className="w-12 text-right tabular-nums">{d.cloud_pct}%</span>
            </button>
          ))}
        </div>
      </div>
    )
  }
  if (c.type === "brief") {
    const s = c.severity_counts
    return (
      <div className="flex flex-col gap-2 rounded-2xl bg-(--soft) p-3 text-[12.5px]">
        <span className="text-[13px] font-semibold">Brief · {c.date}</span>
        <div className="flex h-2.5 overflow-hidden rounded-full bg-card">
          {(["severe", "moderate", "watch", "healthy"] as const).map((k) => (
            <div key={k} style={{ width: `${(s[k] / Math.max(c.assessed, 1)) * 100}%`, background: { severe: "#C62828", moderate: "#F57C00", watch: "#FDD835", healthy: "#2E7D32" }[k] }} />
          ))}
        </div>
        <span className="text-ink-2">{s.severe.toLocaleString()} severe · {s.moderate.toLocaleString()} moderate · {c.hotspots.length} hotspots · {c.water_pixels.toLocaleString()} water px</span>
        <div className="flex gap-2">
          <Button size="sm" variant="outline" onClick={() => onOpenBrief(c)}><FileTextIcon />Open brief</Button>
          {c.hotspots[0] ? <Button size="sm" variant="outline" onClick={() => onFly(c.hotspots[0].lon, c.hotspots[0].lat)}>Go to worst patch</Button> : null}
        </div>
      </div>
    )
  }
  if (c.type === "evaluation") {
    if (!c.water) return <div className="rounded-2xl bg-(--soft) p-3 text-[12.5px]">Evaluation not run on this machine yet.</div>
    const row = (label: string, v: any) => v ? (
      <div className="flex items-center justify-between"><span className="text-ink-2">{label}</span>
        <span className="tabular-nums">{v.naive_false_positives?.toLocaleString()} → <b>{v.spectra_false_positives?.toLocaleString()}</b> <Badge variant="pass">−{(Math.floor((v.fp_reduction ?? 0) * 1000) / 10).toFixed(1)}%</Badge></span></div>) : null
    return (
      <div className="flex flex-col gap-1.5 rounded-2xl bg-(--soft) p-3 text-[12.5px]">
        <span className="text-[13px] font-semibold">False alarms vs a naive single-index threshold</span>
        {row("Water (raw NDCI)", c.water)}
        {row("Crops (raw NDRE)", c.agriculture)}
        {c.lead_time?.ndre_detected_fraction != null ? <span className="text-ink-2">Cropland change caught: red-edge {(c.lead_time.ndre_detected_fraction * 100).toFixed(1)}% vs RGB {(c.lead_time.vari_detected_fraction * 100).toFixed(1)}% · median lead {c.lead_time.lead_days_median} days</span> : null}
        {c.methane ? <span className="text-ink-2">Methane: {c.methane.spectra_hit}/{c.methane.nasa_plumes} NASA plumes hit (our detector){c.methane.mapl_hit_eval != null ? ` · MAPL ${c.methane.mapl_hit_eval}/${c.methane.nasa_plumes}` : ""}</span> : null}
      </div>
    )
  }
  if (c.type === "methane") {
    if (!c.available) return <div className="rounded-2xl bg-(--soft) p-3 text-[12.5px]">Methane validation not run on this machine yet.</div>
    const s = c.summary ?? {}
    return (
      <div className="flex flex-col gap-1.5 rounded-2xl p-3 text-[12.5px]" style={{ background: "var(--m-ch4-bg)" }}>
        <span className="text-[13px] font-semibold" style={{ color: "var(--m-ch4)" }}>Methane vs NASA reviewed plumes</span>
        <span>SPECTRA matched filter: <b>{s.spectra_hit}/{s.nasa_plumes}</b> plumes, {s.spectra_false_patches} false patches, r = {s.pearson_r?.toFixed?.(2)}</span>
        {s.mapl_hit_eval != null ? <span>MAPL-EMIT: <b>{s.mapl_hit_eval}/{s.nasa_plumes}</b> held-out{s.mapl_hit_calibration != null ? ` · ${s.mapl_hit_calibration}/${s.nasa_plumes} calibration` : ""}</span> : null}
        {s.consensus_hit_eval != null ? <span>Consensus (MAPL proposes, our physics confirms): <b>{s.consensus_hit_eval}/{s.nasa_plumes}</b> held-out, {s.consensus_false_patches} false patches</span> : null}
        <span className="text-ink-2">Treat methane output as candidates to verify, not detections.</span>
      </div>
    )
  }
  if (c.type === "error") return <div className="rounded-2xl bg-fail-muted p-3 text-[12.5px] text-fail">{c.message}</div>
  return null
}

export function RunView({ id, onBrief }: { id: string; onBrief: () => void }) {
  const [steps, setSteps] = React.useState<Step[]>([])
  const [plan, setPlan] = React.useState<any>()
  const [done, setDone] = React.useState(false)
  const [report, setReport] = React.useState<string>()
  const [err, setErr] = React.useState<string>()
  const stopRef = React.useRef<() => void>(undefined)
  const seqRef = React.useRef(0)
  const listen = React.useCallback((since: number) => {
    stopRef.current?.()
    if (since === 0) { setSteps([]); setReport(undefined) }
    stopRef.current = followInvestigation(id, since, (m) => {
      if (m.type === "step") setSteps((s) => [...s, ...m.log])
      if (m.type === "interrupt") setPlan(m.data?.[0]?.plan ?? {})
      if (m.report) setReport(m.report.narrative)
      if (m.type === "error") setErr(m.error)
    }, (final, seq) => { seqRef.current = seq; if (final) setDone(true) },
    (msg) => setErr(msg))
  }, [id])
  React.useEffect(() => { listen(0); return () => stopRef.current?.() }, [listen])
  const decide = async (ok: boolean) => {
    const p = plan; setPlan(undefined); if (!p) return
    try { await api.approve(id, ok); listen(seqRef.current) } catch (e: any) { setErr(e.message) }
  }
  const seen = new Map(steps.map((s) => [s.node, s]))
  return (
    <div className="flex flex-col gap-2 rounded-2xl bg-(--soft) p-3 text-[12.5px]">
      <span className="flex items-center gap-1.5 text-[13px] font-semibold"><BotIcon className="size-4" />LangGraph investigation</span>
      <div className="flex flex-col gap-0.5">
        {GRAPH.map((n) => {
          const s = seen.get(n)
          return (
            <div key={n} className={`flex items-center gap-2 ${s ? "" : "text-ink-3"}`}>
              {s ? <CheckIcon className="size-3.5 text-pass" /> : <CircleDashedIcon className="size-3.5" />}
              <span>{GRAPH_LABEL[n]}</span>{s ? <span className="ml-auto tabular-nums text-ink-3">{s.ms} ms</span> : null}
            </div>
          )
        })}
      </div>
      {plan ? (
        <div className="flex flex-col gap-2 rounded-xl bg-card p-3">
          <span className="font-medium">The agent proposes this plan. Approve to run it on the local engine.</span>
          <code className="max-h-40 overflow-auto font-mono text-[11px] whitespace-pre-wrap">{JSON.stringify(plan, null, 1)}</code>
          <div className="flex gap-2"><Button size="sm" onClick={() => decide(true)}><CheckIcon />Approve</Button><Button size="sm" variant="outline" onClick={() => decide(false)}><XIcon />Reject</Button></div>
        </div>
      ) : null}
      {err ? <span className="text-fail">{err}</span> : null}
      {report ? <div className="max-h-72 overflow-auto rounded-xl bg-card p-3"><BriefText text={report} /></div> : null}
      <Link to={`/investigate?id=${id}`} className="text-blue-2">Open the dashboard with charts and KPIs</Link>
      {done ? <div className="flex gap-2"><a className="text-blue-2" href={reportUrl(id, "md")} download>Download brief</a><button className="text-blue-2" onClick={onBrief}>Open district brief</button></div> : null}
    </div>
  )
}

export function Inspector({ px, series, brief, tab, setTab, onFly, onClose }: {
  px?: PixelResponse; series?: SeriesResponse; brief?: Brief; tab: "pixel" | "brief"; setTab: (t: "pixel" | "brief") => void
  onFly: (lon: number, lat: number) => void; onClose: () => void
}) {
  const traces: Trace[] = React.useMemo(() => {
    if (!px) return []
    const u = px.uncertainty
    const band = u ? { lo: px.values.map((v, i) => (v === null || u[i] === null ? null : v - (u[i] as number))), hi: px.values.map((v, i) => (v === null || u[i] === null ? null : v + (u[i] as number))) } : undefined
    return [{ name: `pixel ${px.acquired?.slice(0, 10)}`, y: px.values, color: "#0066B3", width: 2.4, band }]
  }, [px])
  const now = series?.series.find((r) => r.date === px?.acquired?.slice(0, 10))
  return (
    <aside className="flex min-h-0 flex-col gap-3 overflow-y-auto rounded-(--radius-card) bg-background p-1">
      <div className="flex items-center gap-1 rounded-full bg-card p-1">
        <button onClick={() => setTab("pixel")} className={`flex h-8 flex-1 items-center justify-center gap-1.5 rounded-full text-[12.5px] ${tab === "pixel" ? "bg-foreground text-background" : "text-ink-2"}`}><MicroscopeIcon className="size-3.5" />Pixel</button>
        <button onClick={() => setTab("brief")} className={`flex h-8 flex-1 items-center justify-center gap-1.5 rounded-full text-[12.5px] ${tab === "brief" ? "bg-foreground text-background" : "text-ink-2"}`}><FileTextIcon className="size-3.5" />Brief</button>
        <button onClick={onClose} aria-label="Close inspector" className="flex size-8 items-center justify-center rounded-full text-ink-3"><XIcon className="size-4" /></button>
      </div>
      {tab === "pixel" ? (
        !px ? <div className="rounded-2xl bg-card p-6 text-[13px] text-ink-3">Click any pixel on the map: a field, a lake, a roof or a cloud.</div> : (
          <div className="flex flex-col gap-3 rounded-2xl bg-card p-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="outline" className="font-mono tabular-nums">{px.pixel_center[1].toFixed(5)}, {px.pixel_center[0].toFixed(5)}</Badge>
              <Badge variant="pass">{px.latency_ms.total_server.toFixed(1)} ms engine</Badge>
            </div>
            {px.classification ? (
              <div className="flex flex-col gap-1 rounded-xl bg-(--soft) p-3 text-[13px]">
                <span className="font-medium">{CLASS_TEXT[px.classification.class] ?? `Class: ${px.classification.class}`}</span>
                <ul className="list-disc pl-5 text-[12px] text-ink-2">{px.classification.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                {px.classification.underneath ? (
                    <p className="text-[12.5px] text-ink-2">Underneath the {px.classification.class}{px.classification.also_flagged?.length ? ` (also flagged: ${px.classification.also_flagged.join(", ")})` : ""}, the curve reads as <b className="font-medium">{px.classification.underneath.class.replace("_", " ")}</b> ({px.classification.underneath.reasons.join("; ")}). Not scored: {px.classification.underneath.note.split("because ")[1]}.</p>
                  ) : null}
              </div>
            ) : null}
            {now ? (
              <div className="rounded-xl bg-(--soft) p-3 text-[12.5px] text-ink-2">
                <b>What it means:</b>{" "}
                {now.severity === "not assessed" ? "Not assessed for crop stress (no canopy, not a changing crop, or cloud)." :
                  `Red-edge says ${now.severity} (z ${now.z_ndre}); RGB-only says ${now.rgb_severity} (z ${now.z_vari}). ` +
                  (now.severity !== now.rgb_severity && ["moderate", "severe"].includes(now.severity) ? "The spectral bands see stress that a camera does not yet show." : "")}
                {series?.temporal_differencing ? ` Across ${series.temporal_differencing.dates_used} dates: ${series.temporal_differencing.verdict}.` : ""}
              </div>
            ) : null}
            <GroundVerdict px={px} />
          <SpectrumChart wavelengths={px.wavelengths} traces={traces} units={px.units} sparse={px.wavelengths.length < 20} />
            {px.uncertainty_source ? <span className="text-[11.5px] text-ink-3">Shaded band: {px.uncertainty_source}.</span> : null}
            {series ? <TemporalPanel data={series} current={px.acquired?.slice(0, 10)} /> : <span className="text-[12px] text-ink-3">Loading temporal change…</span>}
          </div>
        )
      ) : (
        brief ? <BriefView b={brief} onFly={onFly} /> : <div className="rounded-2xl bg-card p-6 text-[13px] text-ink-3">Ask the analyst for a brief, or open one from a Sentinel-2 date.</div>
      )}
    </aside>
  )
}

export function WorkspacePage() {
  const { scene, setSceneId, scenes } = useScenes()
  const [msgs, setMsgs] = React.useState<Msg[]>([])
  const [input, setInput] = React.useState("")
  const [busy, setBusy] = React.useState(false)
  const [session, setSessionState] = React.useState<string>()
  // the session id survives reloads; the conversation itself is stored in Supabase by the engine
  const setSession = (id?: string) => {
    setSessionState(id)
    try { id ? localStorage.setItem("spectra.chat", id) : localStorage.removeItem("spectra.chat") } catch { /* storage off */ }
  }
  const [history, setHistory] = React.useState<ChatSummary[]>()
  const [showHistory, setShowHistory] = React.useState(false)
  const [overlay, setOverlay] = React.useState<string>("")
  const [ovOpacity, setOvOpacity] = React.useState(0.75)
  const [px, setPx] = React.useState<PixelResponse>()
  const [series, setSeries] = React.useState<SeriesResponse>()
  const [brief, setBrief] = React.useState<Brief>()
  const [tab, setTab] = React.useState<"pixel" | "brief">("pixel")
  const [inspector, setInspector] = React.useState(false)
  const mapRef = React.useRef<maplibregl.Map | undefined>(undefined)
  const list = React.useRef<HTMLDivElement>(null)
  const sceneRef = React.useRef(scene); sceneRef.current = scene

  React.useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" }) }, [msgs])
  // React's dev mode runs mount effects twice; the ref makes the greeting go out once
  const greeted = React.useRef(false)
  React.useEffect(() => {
    if (greeted.current) return
    greeted.current = true
    let saved: string | null = null
    try { saved = localStorage.getItem("spectra.chat") } catch { /* storage off */ }
    if (saved) openChat(saved)
    else send("hi", true)
  }, [])

  // reopen a saved conversation: messages from Supabase, the engine rebuilds its memory on the next turn
  async function openChat(id: string) {
    setShowHistory(false)
    try {
      const c = await api.chatGet(id)
      setMsgs(c.messages.map((m) => ({ role: m.role, text: m.text, cards: m.cards ?? undefined, intent: m.intent, router: m.router, ms: m.ms })))
      setSession(id)
      const last = [...c.messages].reverse().find((m) => m.role === "agent" && m.actions?.length)
      const sc = c.context?.scene_id
      if (sc) setSceneId(sc)
      if (last?.actions) for (const a of last.actions) if (a.type === "set_layer") setOverlay(a.layer === "rgb" ? "" : a.layer)
    } catch {
      setSession(undefined); setMsgs([]); send("hi", true, undefined)
    }
  }
  function newChat() {
    setShowHistory(false); setMsgs([]); setSession(undefined); send("hi", true, null)
  }
  async function toggleHistory() {
    if (showHistory) return setShowHistory(false)
    setShowHistory(true)
    try { setHistory((await api.chats()).chats) } catch { setHistory([]) }
  }

  const fly = (lon: number, lat: number, zoom = 15) => mapRef.current?.flyTo({ center: [lon, lat], zoom, duration: 900 })

  const pick = async (lon: number, lat: number, sceneId?: string) => {
    const sid = sceneId ?? sceneRef.current?.scene_id
    if (!sid) return
    setInspector(true); setTab("pixel"); setSeries(undefined)
    try {
      const r = await api.pixel(sid, lon, lat)
      setPx(r)
      api.series(lon, lat).then((s) => setSeries(s.series.length > 1 ? s : undefined)).catch(() => setSeries(undefined))
    } catch { /* outside the scene */ }
  }

  const openBrief = (b: Brief) => { setBrief(b); setInspector(true); setTab("brief") }

  const apply = (r: ChatResponse) => {
    let sid = sceneRef.current?.scene_id
    for (const a of r.actions as ChatAction[]) {
      if (a.type === "select_scene") { sid = a.scene_id; setSceneId(a.scene_id) }
      if (a.type === "set_layer") setOverlay(a.layer === "rgb" ? "" : a.layer)
      if (a.type === "fly_to") setTimeout(() => fly(a.lon, a.lat, a.zoom), 300)
      if (a.type === "pick") { setTimeout(() => fly(a.lon, a.lat, 15), 300); pick(a.lon, a.lat, sid) }
    }
    const b = r.cards.find((c) => c.type === "brief") as Brief | undefined
    if (b) openBrief(b)
  }

  async function send(text: string, silent = false, forceSession?: string | null) {
    if (!text.trim() || busy) return
    setBusy(true)
    if (!silent) setMsgs((m) => [...m, { role: "user", text }])
    setInput("")
    try {
      const sid = forceSession === null ? undefined : (forceSession ?? session)
      const r = await api.chat(text, sid, { scene_id: sceneRef.current?.scene_id }, silent)
      setSession(r.session_id)
      const run = r.actions.find((a) => a.type === "start_investigation") as Extract<ChatAction, { type: "start_investigation" }> | undefined
      let runId: string | undefined
      if (run) runId = (await api.startInvestigation(run.task)).id
      setMsgs((m) => [...m, { role: "agent", text: r.reply, cards: r.cards, intent: r.intent, router: r.router, ms: r.ms, runId }])
      apply(r)
    } catch (e: any) {
      setMsgs((m) => [...m, { role: "agent", text: `The engine did not answer: ${e.message}` }])
    } finally { setBusy(false) }
  }

  const ov = OVERLAYS.find((o) => o.id === overlay) ?? OVERLAYS[0]
  const s2 = scenes.filter((s) => s.instrument === "Sentinel-2").sort((a, b) => a.acquired.localeCompare(b.acquired))

  return (
    <div className={`grid h-[calc(100vh-110px)] min-h-[620px] gap-(--space-grid) ${inspector ? "grid-cols-[400px_minmax(0,1fr)_440px]" : "grid-cols-[400px_minmax(0,1fr)]"}`}>
      {/* the analyst */}
      <section className="flex min-h-0 flex-col rounded-(--radius-card) bg-card">
        <div className="flex items-center gap-2 border-b border-line px-4 py-3">
          <span className="flex size-8 items-center justify-center rounded-full bg-foreground text-background"><SparklesIcon className="size-4" /></span>
          <div className="flex flex-col">
            <span className="text-[14px] font-semibold">SPECTRA analyst</span>
            <span className="text-[11.5px] text-ink-3">Plans with DeepSeek · every number from the local engine</span>
          </div>
          <div className="ml-auto flex gap-1">
            <button onClick={toggleHistory} title="Past conversations (saved in Supabase)" className={`flex size-8 items-center justify-center rounded-full ${showHistory ? "bg-foreground text-background" : "hover:bg-(--soft)"}`}><HistoryIcon className="size-4" /></button>
            <button onClick={newChat} title="New conversation" className="flex size-8 items-center justify-center rounded-full hover:bg-(--soft)"><PlusIcon className="size-4" /></button>
          </div>
        </div>
        {showHistory ? (
          <div className="flex max-h-[45%] flex-col gap-1 overflow-y-auto border-b border-line px-3 py-2">
            <span className="px-1 text-[11px] font-medium text-ink-3 uppercase">Saved conversations</span>
            {history === undefined ? <span className="px-1 py-2 text-[12.5px] text-ink-3">Loading…</span>
              : history.length === 0 ? <span className="px-1 py-2 text-[12.5px] text-ink-3">Nothing saved yet. Conversations are stored once Supabase is connected.</span>
              : history.map((h) => (
                <button key={h.id} onClick={() => openChat(h.id)}
                  className={`flex flex-col rounded-xl px-2.5 py-1.5 text-left hover:bg-(--soft) ${h.id === session ? "bg-(--soft)" : ""}`}>
                  <span className="truncate text-[13px]">{h.title || "Conversation"}</span>
                  <span className="text-[11px] text-ink-3">{new Date(h.updated_at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} · {h.turns} question{h.turns === 1 ? "" : "s"}{h.context?.mission ? ` · ${h.context.mission}` : ""}</span>
                </button>
              ))}
          </div>
        ) : null}
        <div ref={list} className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-4 py-3">
          {msgs.map((m, i) => (
            <div key={i} className={`flex flex-col gap-2 ${m.role === "user" ? "items-end" : "items-start"}`}>
              <div className={`max-w-[92%] rounded-2xl px-3.5 py-2.5 text-[13.5px] leading-relaxed ${m.role === "user" ? "bg-foreground text-background" : "bg-(--soft)"}`}>{m.text}</div>
              {m.cards?.map((c, j) => <div key={j} className="w-full"><CardView c={c} onScene={(id) => { setSceneId(id); setOverlay("quality") }} onFly={fly} onOpenBrief={openBrief} /></div>)}
              {m.runId ? <div className="w-full"><RunView id={m.runId} onBrief={() => sceneRef.current && api.brief(sceneRef.current.scene_id).then(openBrief)} /></div> : null}
              {m.role === "agent" && m.intent ? <span className="text-[10.5px] text-ink-3">{m.intent} · {m.router === "llm" ? "DeepSeek router" : "rule router"} · {m.ms} ms</span> : null}
            </div>
          ))}
          {busy ? <div className="text-[12.5px] text-ink-3">Working…</div> : null}
        </div>
        <div className="flex gap-1.5 overflow-x-auto px-4 pb-2 [scrollbar-width:thin]">
          {SUGGEST.map((s) => <button key={s} onClick={() => send(s)} className="shrink-0 whitespace-nowrap rounded-full bg-(--soft) px-3 py-1 text-[12px] text-ink-2 hover:text-foreground">{s}</button>)}
        </div>
        <form onSubmit={(e) => { e.preventDefault(); send(input) }} className="m-3 mt-1 flex items-end gap-2 rounded-2xl bg-(--soft) p-2">
          <textarea value={input} onChange={(e) => setInput(e.target.value)} rows={2} placeholder="Ask about crops, lakes, methane, a date or a place (lon, lat)…"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input) } }}
            className="min-h-[44px] flex-1 resize-none bg-transparent px-2 py-1 text-[13.5px] outline-none" />
          <Button size="icon" type="submit" disabled={busy || !input.trim()} aria-label="Send"><ArrowUpIcon /></Button>
        </form>
      </section>

      {/* the map */}
      <section className="relative flex min-h-0 flex-col gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <LayersIcon className="size-4 text-ink-3" />
          {OVERLAYS.filter((o) => !o.id || scene?.layers.includes(o.id)).map((o) => (
            <button key={o.id || "rgb"} onClick={() => setOverlay(o.id)}
              className={`flex h-8 items-center gap-1.5 rounded-full px-3 text-[12.5px] ${overlay === o.id ? "bg-foreground text-background" : "bg-card text-ink-2 hover:text-foreground"}`}>
              {o.id === "quality" ? <CloudIcon className="size-3.5" /> : null}{o.label}
            </button>
          ))}
          {!inspector ? <button onClick={() => setInspector(true)} className="ml-auto flex h-8 items-center gap-1.5 rounded-full bg-card px-3 text-[12.5px] text-ink-2"><MicroscopeIcon className="size-3.5" />Inspector</button> : null}
        </div>
        <div className="relative min-h-0 flex-1">
          <MapView scene={scene} layer={["ndre", "ndvi", "ndmi", "ndci", "swir"].includes(overlay) ? overlay : "rgb"}
            overlay={["quality", "severity"].includes(overlay) ? overlay : undefined} overlayOpacity={ovOpacity}
            onPick={(lon, lat) => pick(lon, lat)} marker={px?.pixel_center} mapRef={mapRef} />
          <div className="absolute bottom-3 left-3 flex max-w-[440px] flex-col gap-1 rounded-2xl bg-card/95 px-3.5 py-2.5 text-[12px] shadow-sm">
            <span className="font-medium">{ov.label}{scene ? ` · ${scene.acquired?.slice(0, 10)}` : ""}</span>
            <span className="text-ink-2">{ov.why}</span>
            {["quality", "severity"].includes(overlay) ? (
              <label className="flex items-center gap-2 text-ink-3">opacity
                <input type="range" min={0.2} max={1} step={0.05} value={ovOpacity} onChange={(e) => setOvOpacity(+e.target.value)} className="flex-1" /></label>
            ) : null}
          </div>
        </div>
        {/* timeline: every ingested date */}
        <div className="flex items-center gap-1 overflow-x-auto rounded-full bg-card p-1">
          <span className="shrink-0 px-2.5 text-[11px] text-ink-3">Sentinel-2 passes {s2[0]?.acquired.slice(0, 4)}</span>
          {s2.map((s) => {
            const d = new Date(s.acquired)
            return (
              <button key={s.scene_id} onClick={() => setSceneId(s.scene_id)}
                title={`Satellite photo taken ${d.toDateString()}`}
                className={`h-7 shrink-0 rounded-full px-2.5 text-[11.5px] tabular-nums ${scene?.scene_id === s.scene_id ? "bg-foreground text-background" : "text-ink-2 hover:bg-(--soft)"}`}>
                {d.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}
              </button>
            )
          })}
        </div>
      </section>

      {inspector ? <Inspector px={px} series={series} brief={brief} tab={tab} setTab={setTab} onFly={(lon, lat) => fly(lon, lat)} onClose={() => setInspector(false)} /> : null}
    </div>
  )
}
