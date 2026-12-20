import * as React from "react"
import maplibregl from "maplibre-gl"
import { Link, useParams } from "react-router-dom"
import { ArrowRightIcon, CrosshairIcon, ListChecksIcon, LoaderIcon, MapPinIcon, PencilIcon, ShieldCheckIcon } from "lucide-react"
import { toast } from "sonner"

import { FloatingAnalyst } from "@/components/analyst"
import { AreaPicker, MONITOR, type Method } from "@/components/area-picker"
import { LayerPanel } from "@/components/layer-panel"
import { MethanePlumes, plumeImages, type PlumeScene } from "@/components/methane-plumes"
import { Ch4Product } from "@/components/ch4-product"
import { FalseAlarmProof } from "@/components/false-alarms"
import { MapView } from "@/components/map-view"
import { Button } from "@/components/ui/button"
import { api, type Area, type Brief, type ChatAction, type ChatResponse, type CropsAnswer, type CropsField, type Investigation, type Lake, type MethaneAnswer, type PixelResponse, type SeriesResponse, type WaterAnswer } from "@/lib/api"
import { useScenes } from "@/lib/scenes"
import { SECTORS, persona as findPersona, type Persona, type SectorId } from "@/lib/sectors"
import { getSession, renameSession, saveState, type SessionRow } from "@/lib/sessions"
import { bboxKm, listWatch, squareAround, type WatchItem } from "@/lib/watch"
import { Inspector } from "@/pages/workspace"

const SEV_COLOR = { healthy: "#2E7D32", watch: "#FDD835", moderate: "#F57C00", severe: "#C62828" } as const
const ALGAE_COLOR: Record<string, string> = { low: "#2E7D32", moderate: "#FDD835", high: "#F57C00", "bloom-risk": "#C62828", unknown: "#9E9E9E" }
const fmtDate = (d?: string | null) => (d ? new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "–")
const ha = (v?: number | null) => (v == null ? "–" : v >= 100 ? `${Math.round(v).toLocaleString()} ha` : `${v.toFixed(1)} ha`)

// ------------------------------------------------------------------ small pieces

function Card({ title, kicker, children, tone }: { title?: React.ReactNode; kicker?: string; children?: React.ReactNode; tone?: string }) {
  return (
    <section className="flex flex-col gap-3 rounded-2xl bg-card p-5" style={tone ? { background: tone } : undefined}>
      {kicker ? <span className="text-[11.5px] font-medium text-ink-3 uppercase">{kicker}</span> : null}
      {title ? <h3 className="text-[17px] leading-snug font-semibold">{title}</h3> : null}
      {children}
    </section>
  )
}

function Spark({ values, color = "var(--foreground)", height = 36, labels }: { values: (number | null | undefined)[]; color?: string; height?: number; labels?: string[] }) {
  const v = values.map((x) => (x == null || !Number.isFinite(x) ? null : x))
  const nums = v.filter((x): x is number => x != null)
  if (nums.length < 2) return <span className="text-[12px] text-ink-3">Not enough clear dates yet.</span>
  const lo = Math.min(...nums), hi = Math.max(...nums), w = 280
  const X = (i: number) => (i / (v.length - 1)) * (w - 8) + 4
  const Y = (x: number) => height - 4 - ((x - lo) / (hi - lo || 1)) * (height - 8)
  let d = ""
  v.forEach((x, i) => { if (x != null) d += `${d && v[i - 1] != null ? "L" : "M"}${X(i).toFixed(1)} ${Y(x).toFixed(1)}` })
  return (
    <svg viewBox={`0 0 ${w} ${height}`} className="w-full" style={{ height }} role="img" aria-label="trend over the season">
      <path d={d} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" />
      {v.map((x, i) => (x == null ? null : <circle key={i} cx={X(i)} cy={Y(x)} r="2.6" fill={color}><title>{`${labels?.[i] ?? ""} ${x.toFixed(3)}`}</title></circle>))}
    </svg>
  )
}

function Bars({ rows, current }: { rows: { date: string; value: number }[]; current?: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value))
  return (
    <div className="flex h-[110px] items-end gap-1">
      {rows.map((r) => (
        <div key={r.date} className="flex flex-1 flex-col items-center gap-1" title={`${fmtDate(r.date)}: ${ha(r.value)} stressed`}>
          <span className="text-[9.5px] tabular-nums text-ink-3">{r.value >= 1 ? Math.round(r.value) : ""}</span>
          <div className="w-full rounded-t-md" style={{ height: `${Math.max(2, (r.value / max) * 80)}px`, background: r.date === current ? "#C62828" : "#F57C00", opacity: r.date === current ? 1 : 0.55 }} />
          <span className="text-[9.5px] text-ink-3">{fmtDate(r.date).replace(" ", "\u00a0")}</span>
        </div>
      ))}
    </div>
  )
}

function SevBar({ c }: { c: { healthy: number; watch: number; moderate: number; severe: number; assessed_ha: number } }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex h-3 overflow-hidden rounded-full bg-(--soft)">
        {(["severe", "moderate", "watch", "healthy"] as const).map((k) => <div key={k} style={{ width: `${(c[k] / Math.max(c.assessed_ha, 1)) * 100}%`, background: SEV_COLOR[k] }} />)}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-ink-2">
        {(["severe", "moderate", "watch", "healthy"] as const).map((k) => <span key={k} className="flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: SEV_COLOR[k] }} />{k} {ha(c[k])}</span>)}
      </div>
    </div>
  )
}

function Trust({ sector }: { sector: SectorId }) {
  const [ev, setEv] = React.useState<any>()
  React.useEffect(() => { api.evaluation().then(setEv).catch(() => setEv(null)) }, [])
  if (!ev) return null
  const a = ev.confounders_agriculture, w = ev.confounders_water, cd = ev.cloudy_date
  const pct = (x?: number) => (x == null ? "–" : `${(Math.floor(x * 1000) / 10).toFixed(1)}%`)
  return (
    <Card kicker="How sure are we" title={<span className="flex items-center gap-2"><ShieldCheckIcon className="size-4" />Measured, not assumed</span>}>
      {sector === "crops" && a ? (
        <p className="text-[13.5px] leading-relaxed text-ink-2">
          A simple rule ("flag the lowest 10% of red-edge values") marks <b>{a.naive_false_positives?.toLocaleString()}</b> pixels that are not crops at all: roofs, water, trees.
          SPECTRA's checks cut that to <b>{a.spectra_false_positives?.toLocaleString()}</b>, <b>{pct(a.fp_reduction)} fewer false alarms</b>
          {cd?.agriculture ? <>; on a cloudy date it was {pct(cd.agriculture.fp_reduction)}</> : null}. ESA's land-cover map is used only to grade this, never to decide.
        </p>
      ) : null}
      {sector === "water" && w ? (
        <p className="text-[13.5px] leading-relaxed text-ink-2">
          Running the algae index over the whole photo calls <b>{w.naive_false_positives?.toLocaleString()}</b> pixels "algae" that are fields, trees or roofs. Limiting it to confirmed open water
          cuts that to <b>{w.spectra_false_positives}</b> ({pct(w.fp_reduction)} fewer). The index is relative: toxins and species still need a water sample.
        </p>
      ) : null}
      {sector === "crops" || sector === "water" ? (
        <details className="group rounded-2xl border border-(--line) p-3" open>
          <summary className="cursor-pointer text-[13px] font-medium">How the false alarms are removed, step by step</summary>
          <div className="pt-3"><FalseAlarmProof mission={sector === "crops" ? "agriculture" : "water"} /></div>
        </details>
      ) : null}
      <Link to="/evaluation" className="flex items-center gap-1 text-[13px] text-blue-2">See the full evaluation and baselines <ArrowRightIcon className="size-3.5" /></Link>
    </Card>
  )
}

// ------------------------------------------------------------------ crops

const CAUSE: Record<string, { title: string; text: string }> = {
  water: { title: "Looks like water shortage", text: "Both leaf moisture and chlorophyll are below this field's own usual level. Check soil moisture and irrigation first." },
  chlorophyll: { title: "Looks like a chlorophyll problem, not water", text: "Moisture is normal but chlorophyll is below this field's usual level. That often means nutrients, pests or disease: walk the weak patch and look at the leaves." },
  "water-early": { title: "Moisture is dropping", text: "Chlorophyll is still normal, but leaf moisture is below usual. Water early, before the crop shows it." },
  normal: { title: "Nothing unusual", text: "Moisture and chlorophyll are close to this field's own usual level." },
}

function FieldAnswer({ f }: { f: CropsField }) {
  if (!f.inside) return <Card title="That point is outside our photos">{f.message}</Card>
  const status = f.status === "not assessed" ? null : f.status
  const head = f.quality && f.quality !== "clear" ? `Your field was under ${f.quality} on ${fmtDate(f.date)}, so it was not scored that day.`
    : !status ? "This spot is not a growing crop on this date (bare, harvested, roof or water), so it was not scored."
    : status === "healthy" ? "Your crop is doing normally for this field."
    : status === "watch" ? "Your crop is slightly below its usual level: keep an eye on it."
    : `Part of your field is falling behind (${status}).`
  const MILD: Record<string, { title: string; text: string }> = {
    water: { title: "Moisture and chlorophyll a little below usual", text: "Both are slightly below this field's own usual level, not enough to call it stress. Check soil moisture on your next visit." },
    "water-early": { title: "Moisture a little below usual", text: "Leaf moisture is slightly below usual and chlorophyll is normal. Not stress yet: water early if the soil is dry." },
    chlorophyll: { title: "Chlorophyll a little below usual", text: "Chlorophyll is slightly below usual and moisture is normal. Not stress yet: look at the leaves on your next visit." },
  }
  const hint = f.likely_cause?.hint
  // the stress level and the cause hint use different cut-offs: on a healthy or watch field, call the dip small
  const cause = hint ? ((status === "healthy" || status === "watch") && MILD[hint] ? MILD[hint] : CAUSE[hint]) : undefined
  const labels = f.series.map((s) => s.date)
  return (
    <>
      <Card kicker={`Your field · ${fmtDate(f.date)}`} title={head}>
        {f.field ? (
          <div className="grid grid-cols-3 gap-3 text-[13px]">
            <div><span className="text-[22px] font-light">{ha(f.field.assessed_ha)}</span><br /><span className="text-ink-3">crop seen (of {ha(f.field.size_ha)} around your pin)</span></div>
            <div><span className="text-[22px] font-light" style={{ color: SEV_COLOR.moderate }}>{ha(f.field.behind_ha)}</span><br /><span className="text-ink-3">falling behind{f.field.share_behind_pct != null ? ` (${f.field.share_behind_pct}%)` : ""}</span></div>
            <div><span className="text-[22px] font-light" style={{ color: "#B8A000" }}>{ha(f.field.watch_ha)}</span><br /><span className="text-ink-3">to watch</span></div>
          </div>
        ) : null}
        {f.lead_time?.note ? <p className="text-[12.5px] text-ink-2">The red-edge band flagged this on {fmtDate(f.lead_time.spectral_onset)}; a normal colour photo did not show it yet.</p> : null}
      </Card>
      {cause ? (
        <Card kicker="Water or nutrients?" title={cause.title}>
          <p className="text-[13.5px] leading-relaxed text-ink-2">{cause.text}</p>
          <p className="text-[12px] text-ink-3">{f.likely_cause?.note}</p>
        </Card>
      ) : null}
      <Card kicker="Your season so far" title={f.phenology?.peak ? `Peaked on ${fmtDate(f.phenology.peak)}${f.phenology.harvest_or_drop ? `, dropped from ${fmtDate(f.phenology.harvest_or_drop)}` : ""}` : "Season"}>
        <div className="flex flex-col gap-2 text-[12px] text-ink-3">
          <span>Greenness (NDVI)</span><Spark values={f.series.map((s) => (s.quality === "clear" ? s.ndvi : null))} color="#2E7D32" labels={labels} />
          <span>Chlorophyll (NDRE)</span><Spark values={f.series.map((s) => (s.quality === "clear" ? s.ndre : null))} color="#F57C00" labels={labels} />
          <span>Moisture (NDMI)</span><Spark values={f.series.map((s) => (s.quality === "clear" ? s.ndmi : null))} color="#0277BD" labels={labels} />
          <span>{fmtDate(labels[0])} to {fmtDate(labels.at(-1))} · gaps are cloudy dates</span>
        </div>
      </Card>
    </>
  )
}

function CropsAnswers({ a, p, onFly }: { a: CropsAnswer; p: Persona; onFly: (lon: number, lat: number) => void }) {
  const dir = a.direction === "rising" ? "up" : a.direction === "falling" ? "down" : "about the same"
  const head = (
    <Card kicker={`Cropland · ${fmtDate(a.date)}`} title={`${ha(a.stressed_ha)} of crops show moderate or severe stress${a.prev_date ? `, ${dir} from ${ha(a.stressed_prev_ha)} on ${fmtDate(a.prev_date)}` : ""}.`}>
      <SevBar c={a.counts} />
      <p className="text-[12.5px] text-ink-3">{ha(a.counts.assessed_ha)} of growing crops were scored. Each field is compared with the other crop fields on the same date, and only pixels that green up and get harvested like a crop are scored.</p>
    </Card>
  )
  const visit = (
    <Card kicker="Where to go first" title="Sectors ranked by stressed area">
      <div className="flex flex-col gap-1.5">
        {a.visit_first.map((v, i) => (
          <button key={v.sector} onClick={() => onFly(v.lon, v.lat)} className="flex items-center gap-3 rounded-xl bg-(--soft) px-3 py-2 text-left text-[13px] hover:bg-(--line)">
            <span className="w-5 text-ink-3">{i + 1}</span><b className="w-8">{v.sector}</b>
            <span className="flex-1 text-ink-2">{ha(v.stressed_ha)} stressed of {ha(v.crop_ha)} ({v.stressed_pct}%)</span>
            <MapPinIcon className="size-3.5 text-ink-3" />
          </button>
        ))}
      </div>
      <span className="text-[11.5px] text-ink-3">{a.grid}. Click a row to fly there.</span>
    </Card>
  )
  const trend = (
    <Card kicker="This season" title="Stressed crop area on each satellite pass">
      <Bars rows={a.trend.map((t) => ({ date: t.date, value: t.moderate + t.severe }))} current={a.date} />
      <span className="text-[11.5px] text-ink-3">Moderate + severe, hectares. October is late kharif: maturing crops lose chlorophyll naturally before harvest.</span>
    </Card>
  )
  if (p.id === "farmer") return null
  if (p.id === "state") return <>{head}{trend}{visit}</>
  return <>{head}{visit}{trend}</>
}

// ------------------------------------------------------------------ water

function lakeSentence(l: Lake) {
  const bits = [`algae ${l.algae}`]
  if ((l.now.weed_pct ?? 0) >= 5) bits.push(`${l.now.weed_pct}% covered by weed`)
  if (l.ndti_change != null && l.ndti_change > 0.05) bits.push("muddier than in October")
  if (l.open_water_change_pct != null && Math.abs(l.open_water_change_pct) >= 10) bits.push(`open water ${l.open_water_change_pct > 0 ? "up" : "down"} ${Math.abs(l.open_water_change_pct)}%`)
  return bits.join(" · ")
}

function WaterAnswers({ a, p, lake, setLake, onFly }: { a: WaterAnswer; p: Persona; lake?: string; setLake: (n: string) => void; onFly: (lon: number, lat: number) => void }) {
  const order: Record<string, (x: Lake) => number> = {
    lakes_cell: (x) => -x.priority,
    pollution_board: (x) => -((x.ndci_change ?? 0) * 10 + (x.ndti_change ?? 0) * 10 + x.priority / 10),
    irrigation: (x) => (x.open_water_change_pct ?? 0),
  }
  const lakes = [...a.lakes].sort((x, y) => (order[p.id] ?? order.lakes_cell)(x) - (order[p.id] ?? order.lakes_cell)(y))
  const sel = lakes.find((l) => l.name === lake) ?? (p.pointScale ? undefined : lakes[0])
  const title = p.id === "pollution_board" ? "Lakes ranked by rising algae and muddiness" : p.id === "irrigation" ? "Lakes ranked by shrinking open water" : "Lakes ranked by algae and weed"
  return (
    <>
      {p.pointScale && !sel ? <Card title="Which lake is yours?">Click your lake on the map, or pick it below.</Card> : null}
      {sel ? (
        <Card kicker={`${sel.name} · ${fmtDate(a.date)}`} title={`${sel.name}: ${lakeSentence(sel)}.`}>
          <div className="grid grid-cols-3 gap-3 text-[13px]">
            <div><span className="text-[22px] font-light">{ha(sel.now.open_water_ha)}</span><br /><span className="text-ink-3">open water</span></div>
            <div><span className="text-[22px] font-light">{sel.now.weed_pct}%</span><br /><span className="text-ink-3">weed cover ({sel.weed_change_pts > 0 ? "+" : ""}{sel.weed_change_pts} pts since {fmtDate(sel.first_date)})</span></div>
            <div><span className="text-[22px] font-light" style={{ color: ALGAE_COLOR[sel.algae] }}>{sel.algae}</span><br /><span className="text-ink-3">algae (NDCI {sel.now.ndci_median ?? "–"})</span></div>
          </div>
          <div className="flex flex-col gap-1 text-[12px] text-ink-3">
            <span>Algae over the season</span><Spark values={sel.history.map((h) => (h.usable ? h.ndci_median : null))} color="#2E7D32" labels={sel.history.map((h) => h.date)} />
            <span>Weed cover %</span><Spark values={sel.history.map((h) => (h.usable ? h.weed_pct : null))} color="#7CB342" labels={sel.history.map((h) => h.date)} />
            <span>Open water, ha</span><Spark values={sel.history.map((h) => (h.usable ? h.open_water_ha : null))} color="#0277BD" labels={sel.history.map((h) => h.date)} />
          </div>
        </Card>
      ) : null}
      <Card kicker="All water bodies in view" title={title}>
        <div className="flex flex-col gap-1.5">
          {lakes.map((l, i) => (
            <button key={l.name} onClick={() => { setLake(l.name); onFly(l.lon, l.lat) }}
              className={`flex items-center gap-3 rounded-xl px-3 py-2 text-left text-[13px] ${sel?.name === l.name ? "bg-foreground text-background" : "bg-(--soft) hover:bg-(--line)"}`}>
              <span className="w-4 opacity-60">{i + 1}</span>
              <span className="size-2.5 shrink-0 rounded-full" style={{ background: ALGAE_COLOR[l.algae] }} />
              <span className="flex min-w-0 flex-1 flex-col"><b className="truncate font-semibold">{l.name}</b><span className="truncate text-[12px] opacity-75">{lakeSentence(l)}</span></span>
              <span className="text-[12px] tabular-nums opacity-70">{ha(l.max_extent_ha)}</span>
            </button>
          ))}
        </div>
        <span className="text-[11.5px] text-ink-3">{a.method}</span>
      </Card>
    </>
  )
}

// ------------------------------------------------------------------ methane

function MethaneAnswers({ a }: { a: MethaneAnswer }) {
  const e = a.evaluation
  const held = e?.mapl_emit, cal = e?.mapl_emit_calibration_granule
  return (
    <>
      <Card kicker="What the methane check is" title="A snapshot on the days NASA's EMIT passes over, not a continuous meter.">
        <p className="text-[13.5px] leading-relaxed text-ink-2">{a.what_it_can_say}</p>
        <p className="text-[13px] text-ink-3">It cannot say: {a.what_it_cannot_say}</p>
      </Card>
      {e ? (
        <Card kicker="Earlier physics detector · Gujarat test scene" title={`Matched filter alone: ${e.nasa_plumes_detected} of ${e.nasa_plumes} NASA plumes on the unseen test scene, ${e.spectra_components_outside_nasa_plumes} false patches.`} tone="var(--m-ch4-bg)">
          <p className="text-[13px] leading-relaxed text-ink-2">
            The test scene is an EMIT pass over western India (Gujarat) where NASA scientists confirmed {e.nasa_plumes} plumes. Settings were chosen on a different calibration scene, then frozen.
            {held ? ` MAPL, Google and JPL's model run on our cloud GPU, found ${held.plumes_detected} of ${e.nasa_plumes} on the test scene${cal ? ` and ${cal.plumes_detected} of ${e.nasa_plumes} on the calibration scene` : ""}.` : ""}
          </p>
        </Card>
      ) : <Card title="Methane validation has not been run on this machine yet." />}
      {a.consensus ? (() => {
        const c = a.consensus, runs = c.runs as any[], hits = c.summary.evaluation_plumes_detected as number[], fp = c.summary.evaluation_false_components as number[]
        return (
          <Card kicker="Our method: MAPL proposes, physics decides" title={`Together: ${Math.min(...hits)} of ${c.summary.nasa_plumes} NASA plumes on the unseen scene, ${Math.min(...fp)} to ${Math.max(...fp)} false patches, where each detector alone found none.`} tone="var(--m-ch4-bg)">
            <p className="text-[13px] leading-relaxed text-ink-2">
              MAPL suggests {c.candidates.evaluation} candidate shapes. For each one, our matched filter checks whether the methane signal inside the shape beats the ground around it by more than the same shape does at 200 random places in the scene. The cut-off (p ≤ {runs[0].chosen_on_calibration.alpha}) was chosen on the calibration scene and frozen before scoring this one.
            </p>
            <div className="grid grid-cols-3 gap-2 text-[12.5px]">
              <div className="rounded-xl bg-card p-3"><b className="text-[18px] font-light">0 / {c.summary.nasa_plumes}</b><br /><span className="text-ink-3">our matched filter alone</span></div>
              <div className="rounded-xl bg-card p-3"><b className="text-[18px] font-light">0 / {c.summary.nasa_plumes}</b><br /><span className="text-ink-3">MAPL alone</span></div>
              <div className="rounded-xl bg-card p-3"><b className="text-[18px] font-light">{Math.min(...hits)} / {c.summary.nasa_plumes}</b><br /><span className="text-ink-3">consensus</span></div>
            </div>
            <p className="text-[12px] text-ink-3">Two test scenes are too few to claim a detection rate. Treat every plume as a candidate for a site check, not a confirmed leak.</p>
          </Card>
        )
      })() : null}
      <Card kicker="Known sites near Nagpur" title="Where to look when EMIT passes">
        {a.sites.map((s) => <div key={s.name} className="text-[13px]"><b>{s.name}</b> · <span className="text-ink-2">{s.note}</span></div>)}
        <span className="text-[12px] text-ink-3">EMIT scenes over Nagpur on this machine: {a.nagpur_emit_scenes.length ? a.nagpur_emit_scenes.map((s) => s.date || s.scene_id).join(", ") : "none"}.</span>
      </Card>
    </>
  )
}

// ------------------------------------------------------------------ task tray

function TaskTray({ sessionId, bump }: { sessionId: string; bump: number }) {
  const [open, setOpen] = React.useState(false)
  const [tasks, setTasks] = React.useState<Investigation[]>([])
  const load = React.useCallback(() => api.investigations(sessionId).then(setTasks).catch(() => {}), [sessionId])
  React.useEffect(() => { load() }, [load, bump])
  const running = tasks.filter((t) => !["completed", "failed", "rejected"].includes(t.status)).length
  React.useEffect(() => { if (!running && !open) return; const t = setInterval(load, 4000); return () => clearInterval(t) }, [running, open, load])
  return (
    <div className="relative">
      <Button variant="outline" onClick={() => setOpen((o) => !o)}>
        {running ? <LoaderIcon className="animate-spin" /> : <ListChecksIcon />}Tasks{tasks.length ? ` · ${running ? `${running} running` : tasks.length}` : ""}
      </Button>
      {open ? (
        <div className="absolute top-11 right-0 z-30 flex w-[360px] flex-col gap-2 rounded-2xl border border-line bg-card p-3 shadow-xl">
          <span className="text-[12px] font-medium text-ink-3 uppercase">Background tasks in this session</span>
          {tasks.length === 0 ? <span className="text-[13px] text-ink-2">None yet. Ask the analyst to "run a full investigation" and keep working while it runs.</span> : tasks.map((t) => (
            <Link key={t.id} to={`/investigate?id=${t.id}`} className="flex flex-col rounded-xl bg-(--soft) px-3 py-2 text-[12.5px] hover:bg-(--line)">
              <span className="truncate">{t.task}</span>
              <span className="text-ink-3">{t.status} · {new Date(t.created_at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}</span>
            </Link>
          ))}
        </div>
      ) : null}
    </div>
  )
}

// ------------------------------------------------------------------ the page

export function SessionPage() {
  const { id = "" } = useParams()
  const { scenes, refresh: refreshScenes } = useScenes()
  const [row, setRow] = React.useState<SessionRow>()
  const [err, setErr] = React.useState<string>()
  const [sceneId, setSceneId] = React.useState<string>()
  const [layer, setLayer] = React.useState<string>("")
  const [point, setPoint] = React.useState<[number, number]>()
  const [lake, setLake] = React.useState<string>()
  const [crops, setCrops] = React.useState<CropsAnswer>()
  const [water, setWater] = React.useState<WaterAnswer>()
  const [methane, setMethane] = React.useState<MethaneAnswer>()
  const [loading, setLoading] = React.useState(false)
  const [px, setPx] = React.useState<PixelResponse>()
  const [series, setSeries] = React.useState<SeriesResponse>()
  const [brief, setBrief] = React.useState<Brief>()
  const [inspector, setInspector] = React.useState(false)
  const [tab, setTab] = React.useState<"pixel" | "brief">("pixel")
  const [taskBump, setTaskBump] = React.useState(0)
  const [editTitle, setEditTitle] = React.useState(false)
  const mapRef = React.useRef<maplibregl.Map | undefined>(undefined)
  const [areas, setAreas] = React.useState<Area[]>([])
  const [areaId, setAreaId] = React.useState<string>()
  const [picker, setPicker] = React.useState<{ method?: Method; monitor?: string[]; place?: string; n?: number }>()
  const pickerRef = React.useRef<HTMLDivElement>(null)
  const confirmPlace = React.useRef<(() => boolean) | null>(null)
  React.useEffect(() => { if (picker) setTimeout(() => pickerRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50) }, [picker])
  const [proposal, setProposal] = React.useState<number[]>()
  const [drawing, setDrawing] = React.useState(false)
  const [watch, setWatch] = React.useState<WatchItem[]>([])
  const [plume, setPlume] = React.useState<PlumeScene>()

  // analysis areas on disk; poll while one is downloading
  const loadAreas = React.useCallback(() => api.areas().then(setAreas).catch(() => {}), [])
  React.useEffect(() => { loadAreas() }, [loadAreas, scenes.length])
  React.useEffect(() => {
    const known = new Set(scenes.map((s) => s.scene_id))
    if (areas.some((a) => a.scene_ids.some((id) => !known.has(id)))) refreshScenes()
  }, [areas, scenes.length])
  const downloading = areas.some((a) => a.pending && ["queued", "running"].includes(a.status ?? ""))
  React.useEffect(() => { if (!downloading) return; const t = setInterval(loadAreas, 5000); return () => clearInterval(t) }, [downloading, loadAreas])

  React.useEffect(() => {
    setRow(undefined); setErr(undefined)
    getSession(id).then((r) => {
      setRow(r)
      const st = r.state ?? {}
      if (st.scene_id) setSceneId(st.scene_id)
      setLayer(st.layer ?? SECTORS[r.sector].layers[0].id)
      setPoint(st.point); setLake(st.lake); setAreaId((st as any).area_id)
    }).catch((e) => setErr(e.message))
  }, [id])

  const sector = row?.sector
  const S = sector ? SECTORS[sector] : undefined
  const p = sector ? findPersona(sector, row?.persona ?? undefined) ?? S!.personas[0] : undefined
  React.useEffect(() => { if (sector) listWatch(sector).then(setWatch).catch(() => {}) }, [sector, areas.length])
  // the areas this sector can use: Sentinel-2 grids for crops and water, EMIT scenes for methane
  const myAreas = React.useMemo(() => areas.filter((a) => (sector === "methane" ? a.instrument !== "Sentinel-2" : a.instrument === "Sentinel-2" || a.pending)), [areas, sector])
  const area = myAreas.find((a) => a.id === areaId && !a.pending) ?? myAreas.find((a) => !a.pending)
  const pool = React.useMemo(() => scenes.filter((s) => (area ? area.scene_ids.includes(s.scene_id) : sector === "methane" ? s.instrument !== "Sentinel-2" : s.instrument === "Sentinel-2"))
    .sort((a, b) => a.acquired.localeCompare(b.acquired)), [scenes, sector, area?.id, area?.scene_ids.length])
  const scene = pool.find((s) => s.scene_id === sceneId) ?? pool.at(-1)

  // remember where the person is in this session
  React.useEffect(() => {
    if (!row) return
    const t = setTimeout(() => saveState(row.id, { ...row.state, scene_id: scene?.scene_id, layer, point, lake, area_id: area?.id } as any), 600)
    return () => clearTimeout(t)
  }, [row?.id, scene?.scene_id, layer, point?.[0], point?.[1], lake, area?.id])

  // the answers for this role
  React.useEffect(() => {
    if (!sector || !scene) return
    setLoading(true)
    const done = () => setLoading(false)
    if (sector === "crops") api.cropsAnswer(scene.scene_id, point).then(setCrops).catch((e) => toast.error(`Crops answer failed: ${e.message}`)).finally(done)
    else if (sector === "water") api.waterAnswer(scene.scene_id).then(setWater).catch((e) => toast.error(`Water answer failed: ${e.message}`)).finally(done)
    else api.methaneAnswer().then(setMethane).catch((e) => toast.error(`Methane answer failed: ${e.message}`)).finally(done)
  }, [sector, scene?.scene_id, point?.[0], point?.[1]])

  const fly = (lon: number, lat: number, zoom = 15) => mapRef.current?.flyTo({ center: [lon, lat], zoom, duration: 900 })

  // open on the whole district, then glide to this session's field, lake or area
  const framed = React.useRef<string | undefined>(undefined)
  React.useEffect(() => {
    if (!row || !area || framed.current === row.id || row.sector === "methane") return  // methane frames the plume scene instead
    framed.current = row.id
    const st = row.state ?? {}
    const lk = st.lake && water?.lakes.find((l) => l.name === st.lake)
    const t = setTimeout(() => {
      const m = mapRef.current
      if (!m) return
      if (st.point) m.flyTo({ center: st.point, zoom: 15, duration: 2200 })
      else if (lk) m.flyTo({ center: [lk.lon, lk.lat], zoom: 14.5, duration: 2200 })
      else m.fitBounds(area.bbox as [number, number, number, number], { padding: 40, duration: 2200 })
    }, 900)
    return () => clearTimeout(t)
  }, [row?.id, area?.id])

  const inspect = async (lon: number, lat: number, sid?: string) => {
    const s = sid ?? scene?.scene_id
    if (!s) return
    setInspector(true); setTab("pixel"); setSeries(undefined)
    try {
      setPx(await api.pixel(s, lon, lat))
      api.series(lon, lat).then((x) => setSeries(x.series.length > 1 ? x : undefined)).catch(() => setSeries(undefined))
    } catch { /* outside the photo */ }
  }

  // "Follow me": the phone or laptop position, live; inside an analysed area the pixel under the person is read
  const [live, setLive] = React.useState(false)
  const lastLive = React.useRef<[number, number]>(undefined)
  React.useEffect(() => {
    if (!live) return
    if (!navigator.geolocation) { toast.error("This browser cannot share its location."); setLive(false); return }
    let marker: maplibregl.Marker | undefined
    const id = navigator.geolocation.watchPosition((pos) => {
      const lon = pos.coords.longitude, lat = pos.coords.latitude, m = mapRef.current
      if (!m) return
      if (!marker) {
        const el = document.createElement("div")
        el.style.cssText = "width:16px;height:16px;border-radius:50%;background:#1E88E5;border:3px solid #fff;box-shadow:0 0 0 6px rgba(30,136,229,.25)"
        marker = new maplibregl.Marker({ element: el }).setLngLat([lon, lat]).addTo(m)
        m.flyTo({ center: [lon, lat], zoom: 15, duration: 900 })
      } else marker.setLngLat([lon, lat])
      const prev = lastLive.current
      if (prev && Math.hypot((prev[0] - lon) * 104000, (prev[1] - lat) * 111000) < 30) return  // moved less than 30 m
      lastLive.current = [lon, lat]
      const inside = myAreas.find((x) => !x.pending && lon >= x.bbox[0] && lon <= x.bbox[2] && lat >= x.bbox[1] && lat <= x.bbox[3])
      if (!inside) { toast(`You are at ${lat.toFixed(4)}, ${lon.toFixed(4)}, outside the analysed areas.`, { action: { label: "Watch this place", onClick: () => { setPicker({ method: "location" }) } } }); return }
      if (inside.id !== area?.id) { setAreaId(inside.id); setSceneId(undefined) }
      if (sector === "crops") setPoint([lon, lat])
      inspect(lon, lat)
    }, (e) => { toast.error(`Location: ${e.message}`); setLive(false) }, { enableHighAccuracy: true, maximumAge: 10000, timeout: 20000 })
    return () => { navigator.geolocation.clearWatch(id); marker?.remove(); lastLive.current = undefined }
  }, [live, myAreas.length, area?.id, sector])

  const onMapClick = (lon: number, lat: number) => {
    const bb = scene?.bbox
    if (picker) { setProposal(squareAround(lon, lat, 6)); return }
    if (bb && (lon < bb[0] || lon > bb[2] || lat < bb[1] || lat > bb[3])) {
      const other = myAreas.find((a) => !a.pending && lon >= a.bbox[0] && lon <= a.bbox[2] && lat >= a.bbox[1] && lat <= a.bbox[3])
      if (other) { setAreaId(other.id); setSceneId(undefined); return }
      toast("SPECTRA has no analysis for this spot yet.", { action: { label: "Watch this place", onClick: () => { setPicker({ method: "click" }); setProposal(squareAround(lon, lat, 6)) } } })
      return
    }
    if (p?.pointScale && sector === "crops") { setPoint([lon, lat]); inspect(lon, lat); return }
    if (p?.pointScale && sector === "water" && water) {
      const near = [...water.lakes].sort((a, b) => Math.hypot(a.lon - lon, a.lat - lat) - Math.hypot(b.lon - lon, b.lat - lat))[0]
      if (near && Math.hypot(near.lon - lon, near.lat - lat) < 0.02) { setLake(near.name); return }
    }
    inspect(lon, lat)
  }

  const onActions = (r: ChatResponse) => {
    for (const a of r.actions as ChatAction[]) {
      if (a.type === "select_scene" && pool.some((s) => s.scene_id === a.scene_id)) setSceneId(a.scene_id)
      if (a.type === "set_layer") setLayer(a.layer === "rgb" ? "" : a.layer)
      if (a.type === "fly_to") setTimeout(() => fly(a.lon, a.lat, a.zoom), 300)
      if (a.type === "pick") { setTimeout(() => fly(a.lon, a.lat, 15), 300); inspect(a.lon, a.lat) }
    }
    const b = r.cards.find((c) => c.type === "brief") as Brief | undefined
    if (b) { setBrief(b); setInspector(true); setTab("brief") }
  }

  if (err) return <div className="rounded-2xl bg-card p-8 text-[14px]">This session could not be opened: {err}. <Link className="underline" to="/">Back home</Link></div>
  if (!row || !S || !p) return <div className="p-8 text-[14px] text-ink-3">Opening the session…</div>

  const lyr = S.layers.find((l) => l.id === layer)
  const baseLayer = sector === "methane" ? (layer || "rgb") : "rgb"
  const overlay = sector === "methane" ? undefined : layer && layer !== "rgb" ? layer : undefined

  return (
    <div className="flex flex-col gap-3">
      {/* header: who, what, when */}
      <div className="flex flex-wrap items-center gap-3 rounded-(--radius-card) bg-card px-5 py-3">
        <span className="flex size-10 items-center justify-center rounded-full" style={{ background: S.bg, color: S.color }}><S.icon className="size-5" /></span>
        <div className="flex min-w-0 flex-col">
          {editTitle ? (
            <input autoFocus defaultValue={row.title ?? ""} onBlur={async (e) => { setEditTitle(false); const t = e.target.value.trim(); if (t) { await renameSession(row.id, t); setRow({ ...row, title: t }) } }}
              onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur() }} className="rounded-lg bg-(--soft) px-2 text-[16px] font-semibold outline-none" />
          ) : (
            <button onClick={() => setEditTitle(true)} className="flex items-center gap-1.5 text-left text-[16px] font-semibold">{row.title || row.goal || `${S.label} session`}<PencilIcon className="size-3.5 text-ink-3" /></button>
          )}
          <span className="text-[12.5px] text-ink-2">{S.label} · <b className="font-medium">{p.label}</b>{row.goal ? ` · Goal: ${row.goal}` : ""}</span>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <Link to={`/sector/${sector}?role=1`} className="text-[12.5px] text-ink-2 hover:text-foreground">Change role</Link>
          <TaskTray sessionId={row.id} bump={taskBump} />
        </div>
      </div>

      <div className={`grid min-h-[640px] gap-(--space-grid) ${inspector ? "grid-cols-[minmax(380px,0.85fr)_minmax(0,1.2fr)_420px]" : "grid-cols-[minmax(400px,0.85fr)_minmax(0,1.3fr)]"}`} style={{ height: "calc(100vh - 190px)" }}>
        {/* answers for this role */}
        <div className="flex min-h-0 flex-col gap-3 overflow-y-auto pr-1">
          <div className="flex flex-wrap items-center gap-2 rounded-2xl bg-card px-4 py-3">
            <MapPinIcon className="size-4 text-ink-3" />
            <select value={area?.id ?? ""} onChange={(e) => { setAreaId(e.target.value); setSceneId(undefined); const a = myAreas.find((x) => x.id === e.target.value); if (a) mapRef.current?.fitBounds(a.bbox as [number, number, number, number], { padding: 40, duration: 800 }) }}
              className="h-8 min-w-0 flex-1 rounded-full bg-(--soft) px-3 text-[13px] outline-none">
              {myAreas.filter((a) => !a.pending).map((a) => <option key={a.id} value={a.id}>{a.name} · {a.dates.length} pass{a.dates.length === 1 ? "" : "es"}</option>)}
            </select>
            <Button size="sm" variant="outline" onClick={() => setPicker(picker ? undefined : {})}>{picker ? "Close" : "Add a place"}</Button>
            <Button size="sm" variant={live ? "default" : "outline"} onClick={() => setLive((v) => !v)} title="Show where you are, live, and read the satellite pixel under you">{live ? "Following you" : "Follow me"}</Button>
            {myAreas.filter((a) => a.pending).map((a) => (
              <span key={a.id} className="flex w-full items-center gap-2 text-[12px] text-ink-2">
                {["queued", "running"].includes(a.status ?? "") ? <LoaderIcon className="size-3.5 animate-spin" /> : null}
                <b className="font-medium">{a.name}</b> {a.status === "failed" ? `could not be downloaded: ${a.message}` : `downloading: ${a.message ?? a.status}`}
              </span>
            ))}
            {watch.length ? (
              <div className="flex w-full flex-wrap gap-1.5 pt-1">
                {watch.slice(0, 8).map((w) => (
                  <button key={w.id} title={`Watching: ${w.monitor.map((m) => MONITOR[w.sector].find((x) => x.id === m)?.label ?? m).join(", ")}`}
                    onClick={() => { mapRef.current?.fitBounds(w.bbox as [number, number, number, number], { padding: 40, duration: 800 }); if (w.area_id && myAreas.some((a) => a.id === w.area_id && !a.pending)) { setAreaId(w.area_id); setSceneId(undefined) } }}
                    className="h-7 rounded-full bg-(--soft) px-3 text-[12px] text-ink-2 hover:text-foreground">{w.name}</button>
                ))}
              </div>
            ) : null}
          </div>
          {picker && row ? (
            <div ref={pickerRef} className="scroll-mt-2"><AreaPicker key={JSON.stringify(picker)} sector={row.sector} sessionId={row.id} initial={picker} small={!!p.pointScale} confirmRef={confirmPlace} proposal={proposal} setProposal={setProposal} drawing={drawing} setDrawing={setDrawing} existing={myAreas.filter((x) => !x.pending)}
              onAdded={(id) => { setPicker(undefined); setAreaId(id); loadAreas() }} onClose={() => setPicker(undefined)} /></div>
          ) : null}
          {loading && !crops && !water && !methane ? <Card title="Reading the satellite data…"><span className="text-[13px] text-ink-3">First answers on a new date take a few seconds.</span></Card> : null}
          {sector === "crops" && p.pointScale && !point ? (
            <Card kicker="Step 1" title={<span className="flex items-center gap-2"><CrosshairIcon className="size-4" />Click your field on the map</span>}>
              <span className="text-[13.5px] text-ink-2">Zoom in and click the middle of your field. SPECTRA reads the 140 m around your pin on every date and remembers it for this session.</span>
            </Card>
          ) : null}
          {sector !== "methane" ? <LayerPanel sceneId={scene?.scene_id} layer={layer} onFly={(lo, la) => fly(lo, la, 14)} onScene={(sid) => setSceneId(sid)} /> : null}
          {sector === "crops" && crops?.field ? <FieldAnswer f={crops.field} /> : null}
          {sector === "crops" && crops ? <CropsAnswers a={crops} p={p} onFly={fly} /> : null}
          {sector === "water" && water ? <WaterAnswers a={water} p={p} lake={lake} setLake={setLake} onFly={fly} /> : null}
          {sector === "methane" ? <Ch4Product /> : null}
          {sector === "methane" ? <MethanePlumes sel={plume} onSelect={(s) => { setPlume(s); setTimeout(() => mapRef.current?.flyTo({ center: s.center as [number, number], zoom: s.nasa_plumes || s.false_alarms ? 13 : 11, duration: 1400 }), 200) }} /> : null}
          {sector === "methane" && methane ? <MethaneAnswers a={methane} /> : null}
          {sector && sector !== "methane" ? <Trust sector={sector} /> : null}
          {p.depth === "full" ? (
            <Card kicker="Go deeper" title="The science behind these answers">
              <div className="flex flex-wrap gap-2 text-[13px]">
                <Link className="rounded-full bg-(--soft) px-3 py-1.5" to="/explore">Spectral Microscope</Link>
                <Link className="rounded-full bg-(--soft) px-3 py-1.5" to="/spectrum">Spectrum and bands</Link>
                <Link className="rounded-full bg-(--soft) px-3 py-1.5" to="/methods">Every formula and model</Link>
                <Link className="rounded-full bg-(--soft) px-3 py-1.5" to="/sources">Where the data comes from</Link>
                <Link className="rounded-full bg-(--soft) px-3 py-1.5" to="/evaluation">Evaluation and baselines</Link>
              </div>
            </Card>
          ) : <Link to="/sources" className="px-1 text-[12.5px] text-ink-3 hover:text-foreground">Where does this data come from? →</Link>}
        </div>

        {/* evidence: the map */}
        <section className="flex min-h-0 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {S.layers.map((l) => (
              <button key={l.id} onClick={() => setLayer(l.id)} className={`h-8 rounded-full px-3.5 text-[12.5px] ${layer === l.id ? "bg-foreground text-background" : "bg-card text-ink-2 hover:text-foreground"}`}>{l.label}</button>
            ))}
            {sector !== "methane" ? <button onClick={() => setLayer("rgb")} className={`h-8 rounded-full px-3.5 text-[12.5px] ${layer === "rgb" ? "bg-foreground text-background" : "bg-card text-ink-2"}`}>Photo only</button> : null}
          </div>
          <div className="relative min-h-0 flex-1">
            <MapView scene={scene} layer={baseLayer} overlay={overlay} overlayOpacity={0.8} onPick={onMapClick} marker={point ?? px?.pixel_center} mapRef={mapRef}
              areas={myAreas} activeArea={area?.id} onAreaClick={(a) => { if (!a.pending && a.id !== area?.id) { setAreaId(a.id); setSceneId(undefined) } }}
              images={sector === "methane" ? plumeImages(plume) : undefined} drawing={drawing} onDrawn={(b) => { setProposal(b.map((v) => +v.toFixed(4))); setDrawing(false) }} proposal={proposal} clickZoom={picker ? 0 : 14} />
            <div className="pointer-events-none absolute bottom-3 left-3 max-w-[440px] rounded-2xl bg-card/95 px-4 py-2.5 text-[12.5px] shadow">
              <b>{lyr?.label ?? "True colour"}</b>{scene ? ` · ${fmtDate(scene.acquired)}` : ""}<br /><span className="text-ink-2">{lyr?.meaning ?? "What a camera sees."}</span>
              <br /><span className="text-ink-3">{p.pointScale ? `Click your ${sector === "crops" ? "field" : "lake"} to set it; ` : ""}inside the blue dashed box is the satellite photo.</span>
            </div>
          </div>
          {pool.length >= 1 ? (
            <div className="flex items-center gap-1 overflow-x-auto rounded-full bg-card p-1">
              <span className="shrink-0 px-2.5 text-[11px] text-ink-3">Satellite passes</span>
              {pool.map((s) => (
                <button key={s.scene_id} onClick={() => setSceneId(s.scene_id)} title={`Photo taken ${new Date(s.acquired).toDateString()}`}
                  className={`h-7 shrink-0 rounded-full px-2.5 text-[11.5px] tabular-nums ${scene?.scene_id === s.scene_id ? "bg-foreground text-background" : "text-ink-2 hover:bg-(--soft)"}`}>{fmtDate(s.acquired)}</button>
              ))}
            </div>
          ) : null}
        </section>

        {inspector ? <Inspector px={px} series={series} brief={brief} tab={tab} setTab={setTab} onFly={fly} onClose={() => setInspector(false)} /> : null}
      </div>

      <FloatingAnalyst
        sessionId={row.id}
        pendingPlace={picker && proposal ? bboxKm(proposal) : null}
        onConfirmPlace={() => confirmPlace.current?.() ?? false}
        context={{ scene_id: scene?.scene_id, sector: row.sector, persona: p.label, goal: row.goal, point }}
        asks={p.asks}
        onActions={onActions}
        onScene={(sid) => setSceneId(sid)}
        onFly={fly}
        onOpenBrief={(b) => { setBrief(b); setInspector(true); setTab("brief") }}
        onTask={() => setTaskBump((n) => n + 1)}
        onIntake={(x) => {
          setProposal(undefined); setDrawing(false); setPicker({ method: x.method, monitor: x.monitor, place: x.place, n: Date.now() })
          if (x.method === "draw") toast("Drag a box on the map to mark your area.")
          if (x.method === "click") toast("Click the map where you want SPECTRA to look.")
        }}
      />
    </div>
  )
}
