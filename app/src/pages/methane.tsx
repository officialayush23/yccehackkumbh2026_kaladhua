import * as React from "react"
import { useSearchParams } from "react-router-dom"
import { CrosshairIcon, RefreshCwIcon } from "lucide-react"

import { MethaneMap, STATUS_COLOR } from "@/components/methane-map"
import { MethaneRecordCard, STATUS_BADGE, fmtDate, fmtInt } from "@/components/methane-record"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import { api, type Ch4Pixel, type Ch4Record, type Ch4Region, type Ch4Scene, type Ch4Scenes } from "@/lib/api"
import { useRole } from "@/lib/role"
import { useScenes } from "@/lib/scenes"

/** Colour scale the engine uses when it writes the overlay PNGs (see the methane record builder). */
const LEGEND = {
  prob: { label: "Model probability", ramp: "linear-gradient(90deg,#FFDC00,#FF0000)", lo: "0.5", hi: "1.0", note: "below 0.5 not drawn" },
  mf: { label: "Matched filter (ours)", ramp: "linear-gradient(90deg,#3D00A8,#CC33CC,#FFFF66)", lo: "300", hi: "2,000+ ppm·m", note: "below 300 not drawn" },
}

const regionLabel = (r: string) => r.charAt(0).toUpperCase() + r.slice(1).replaceAll("_", " ")
const pct = (v: number) => `${Math.round(v * 100)}%`

/** Default scene: newest with a confirmed record, else newest with any record, else newest usable one. */
function defaultScene(scenes: Ch4Scene[]) {
  const by = [...scenes].sort((a, b) => b.date_utc.localeCompare(a.date_utc))
  return by.find((s) => s.confirmed > 0) ?? by.find((s) => s.records > 0) ?? by.find((s) => s.status === "ok") ?? by[0]
}

function EmptyCard({ title, children, action }: { title: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <Card><CardContent>
      <Empty><EmptyHeader><EmptyTitle>{title}</EmptyTitle><EmptyDescription>{children}</EmptyDescription></EmptyHeader>
        {action ? <EmptyContent>{action}</EmptyContent> : null}</Empty>
    </CardContent></Card>
  )
}

function Timeline({ scenes, current, clearRule, onPick }: { scenes: Ch4Scene[]; current?: string; clearRule?: number; onPick: (g: string) => void }) {
  const sorted = [...scenes].sort((a, b) => b.date_utc.localeCompare(a.date_utc))
  // two granules from one pass share the same minute: show the granule tail so they can be told apart
  const minute = (s: Ch4Scene) => s.date_utc.slice(0, 16)
  const onRef = React.useRef<HTMLButtonElement>(null)
  // a scene picked from a link may sit far down the list
  React.useEffect(() => { onRef.current?.scrollIntoView({ block: "nearest" }) }, [current])
  const dup = new Set(sorted.filter((s, i) => sorted.findIndex((x) => minute(x) === minute(s)) !== i).map(minute))
  return (
    <ol className="flex max-h-[560px] flex-col gap-1 overflow-y-auto pr-1">
      {sorted.map((s) => {
        const on = s.granule === current
        const bad = s.status === "insufficient_data"
        return (
          <li key={s.granule}>
            <button ref={on ? onRef : undefined} onClick={() => onPick(s.granule)} aria-pressed={on}
              className={`flex w-full flex-col gap-1 rounded-2xl px-3 py-2 text-left transition-colors ${on ? "bg-foreground text-background" : "bg-(--soft) hover:bg-(--soft)/70"} ${bad && !on ? "opacity-55" : ""}`}>
              <span className="flex items-center justify-between gap-2 text-[13px] tabular-nums">
                <span>{fmtDate(s.date_utc)}{dup.has(minute(s)) ? <span className="ml-1.5 font-mono text-[11px] opacity-70">#{s.granule.split("_").pop()}</span> : null}</span>
                {s.records > 0 ? (
                  <span className="flex items-center gap-1 text-[12px]">
                    {s.confirmed > 0 ? <span className="size-2 rounded-full" style={{ background: STATUS_COLOR.confirmed }} /> : null}
                    {s.records - s.confirmed > 0 ? <span className="size-2 rounded-full" style={{ background: STATUS_COLOR.candidate }} /> : null}
                    {s.records} {s.records === 1 ? "record" : "records"}
                  </span>
                ) : null}
              </span>
              <span className={`text-[11.5px] ${on ? "opacity-80" : "text-ink-3"}`}>
                {bad
                  ? `Not enough clear data: ${pct(s.valid_share)} usable${clearRule != null ? `, needs ${pct(clearRule)}` : ""}`
                  : `${pct(s.valid_share)} usable · ${s.confirmed} confirmed${s.nasa_plume_px > 0 ? " · NASA plume in scene" : ""}`}
              </span>
            </button>
          </li>
        )
      })}
    </ol>
  )
}

type PixelState = { lon: number; lat: number; res?: Ch4Pixel; ms?: number; err?: string; busy?: boolean }

function PixelPanel({ px, admin, onClose }: { px: PixelState; admin: boolean; onClose: () => void }) {
  const r = px.res
  const yes = (b: boolean) => (b ? "yes" : "no")
  return (
    <div className="absolute bottom-3 left-3 z-10 flex w-[290px] flex-col gap-1.5 rounded-2xl bg-card/95 p-3 text-[12.5px] shadow-md backdrop-blur">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-[11.5px] tabular-nums">{px.lat.toFixed(5)}, {px.lon.toFixed(5)}</span>
        <span className="flex items-center gap-1.5">
          {px.busy ? <Spinner /> : px.ms != null ? <Badge variant={px.ms < 500 ? "pass" : "fail"} className="tabular-nums">{px.ms.toFixed(0)} ms</Badge> : null}
          <button onClick={onClose} aria-label="Close pixel panel" className="text-ink-3 hover:text-foreground">×</button>
        </span>
      </div>
      {px.err ? <span className="text-fail">{px.err === "outside scene" ? "Outside this scene. Click inside the blue dashed box." : px.err}</span> : null}
      {r && !r.valid ? <span className="text-ink-3">No valid reading here (no data, or masked out by the engine).</span> : null}
      {r && r.valid ? (
        <div className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 tabular-nums">
          <span className="text-ink-2">Methane enhancement</span><span>{r.mf_ppm_m != null ? `${fmtInt(r.mf_ppm_m)} ppm·m` : "–"}</span>
          <span className="text-ink-2">Model probability</span><span>{r.prob != null ? r.prob.toFixed(3) : "–"}</span>
          <span className="text-ink-2">Signal / noise</span><span>{r.snr != null ? r.snr.toFixed(2) : "–"}</span>
          <span className="text-ink-2">SWIR albedo</span><span>{r.albedo != null ? r.albedo.toFixed(3) : "–"}</span>
          <span className="text-ink-2">Cloud flag</span><span>{yes(r.cloud)}</span>
          <span className="text-ink-2">Water flag</span><span>{yes(r.water)}</span>
          <span className="text-ink-2">Inside a NASA plume</span><span>{yes(r.inside_nasa_plume)}</span>
        </div>
      ) : null}
      {r && admin ? <span className="font-mono text-[11px] text-ink-3">row {r.row} · col {r.col} · round trip incl. network</span> : null}
    </div>
  )
}

/** Methane mission: engine records per region and scene, with the overlays and pixel values they came from. */
export function MethanePage() {
  const { role } = useRole()
  const admin = role === "admin"
  const { online } = useScenes()
  const [params, setParams] = useSearchParams()
  const [regions, setRegions] = React.useState<Ch4Region[]>()
  const [regionsErr, setRegionsErr] = React.useState<string>()
  const [scenesData, setScenesData] = React.useState<Ch4Scenes>()
  const [regionRecords, setRegionRecords] = React.useState<Ch4Record[]>([])
  const [records, setRecords] = React.useState<Ch4Record[]>([])
  const [err, setErr] = React.useState<string>()
  const [showProb, setShowProb] = React.useState(true)
  const [showMf, setShowMf] = React.useState(false)
  const [showRecords, setShowRecords] = React.useState(true)
  const [px, setPx] = React.useState<PixelState>()
  const [focusKey, setFocusKey] = React.useState<string | undefined>(params.get("record") ?? undefined)
  const ctrl = React.useRef<AbortController | undefined>(undefined)

  const loadRegions = React.useCallback(() => {
    setRegionsErr(undefined)
    api.ch4Regions().then(setRegions).catch((e) => { setRegions(undefined); setRegionsErr(String(e.message ?? e)) })
  }, [])
  React.useEffect(loadRegions, [loadRegions])
  // engine came back: try again without a click
  React.useEffect(() => { if (online && regionsErr) loadRegions() }, [online])

  const qRegion = params.get("region")
  const region = qRegion ?? [...(regions ?? [])].sort((a, b) => b.confirmed - a.confirmed || b.records - a.records)[0]?.region
  const scenes = scenesData && scenesData.region === region ? scenesData.scenes : []
  const qScene = params.get("scene")
  const scene = scenes.find((s) => s.granule === qScene) ?? (qScene ? undefined : defaultScene(scenes))
  const recordId = params.get("record") ?? undefined
  const selected = records.find((r) => r.id === recordId)

  const update = (next: Record<string, string | undefined>) => setParams((p) => {
    const q = new URLSearchParams(p)
    for (const [k, v] of Object.entries(next)) { if (v) q.set(k, v); else q.delete(k) }
    return q
  }, { replace: true })

  React.useEffect(() => {
    setScenesData(undefined); setRegionRecords([]); setErr(undefined)
    if (!region) return
    let live = true
    api.ch4Scenes(region).then((s) => { if (live) setScenesData(s) }).catch((e) => { if (live) setErr(String(e.message ?? e)) })
    api.ch4Records(region).then((r) => { if (live) setRegionRecords(r) }).catch(() => { /* only used for the clear-scene rule */ })
    return () => { live = false }
  }, [region])

  React.useEffect(() => {
    setRecords([]); setPx(undefined); ctrl.current?.abort()
    if (!region || !scene) return
    let live = true
    api.ch4SceneRecords(region, scene.granule).then((r) => { if (live) setRecords(r) }).catch((e) => { if (live) setErr(String(e.message ?? e)) })
    return () => { live = false }
  }, [region, scene?.granule])

  // the clear-scene rule as the engine wrote it on its records, e.g. ">= 0.2"
  const clearRule = React.useMemo(() => {
    const rule = regionRecords.flatMap((r) => r.checks).find((c) => c.name === "clear_scene")?.rule
    const v = rule ? Number.parseFloat(rule.replace(/[^\d.]/g, "")) : Number.NaN
    return Number.isFinite(v) ? v : undefined
  }, [regionRecords])

  const pick = async (lon: number, lat: number, hitId?: string) => {
    if (!region || !scene) return
    if (hitId) update({ record: hitId })
    ctrl.current?.abort()
    const c = new AbortController()
    ctrl.current = c
    setPx({ lon, lat, busy: true })
    const t0 = performance.now()
    try {
      const res = await api.ch4Pixel(region, scene.granule, lon, lat, c.signal)
      setPx({ lon, lat, res, ms: performance.now() - t0 })
    } catch (e: any) {
      if (e.name !== "AbortError") setPx({ lon, lat, err: String(e.message ?? e), ms: performance.now() - t0 })
    }
  }

  const selectRecord = (id: string) => { update({ record: id }); setFocusKey(`${id}:${Date.now()}`) }

  if (regionsErr) {
    return <EmptyCard title="Engine offline" action={<Button variant="outline" onClick={loadRegions}><RefreshCwIcon />Try again</Button>}>
      Methane records are read from the local engine ({regionsErr}). Start it and this page fills in by itself.
    </EmptyCard>
  }
  if (!regions) {
    return <div className="flex items-center gap-2 text-[13px] text-ink-3"><Spinner />Loading methane regions from the engine</div>
  }
  if (regions.length === 0) {
    return <EmptyCard title="No methane results yet">The engine has no methane regions. Once a region has been processed, its scenes and plume records appear here.</EmptyCard>
  }

  const confirmedFirst = [...records].sort((a, b) => (a.status === b.status ? b.score - a.score : a.status === "confirmed" ? -1 : 1))

  return (
    <div className="grid grid-cols-1 gap-(--space-grid) xl:grid-cols-[300px_minmax(0,1fr)_420px] xl:items-start">
      <Card size="sm">
        <CardHeader>
          <CardTitle className="text-[16px]">Methane plumes</CardTitle>
          <CardDescription>Plume records from NASA EMIT scenes, checked one by one. Pick a region and a pass date.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <NativeSelect aria-label="Region" value={region ?? ""} className="w-full"
            onChange={(e) => update({ region: e.target.value, scene: undefined, record: undefined })}>
            {region && !regions.some((r) => r.region === region) ? <NativeSelectOption value={region}>{regionLabel(region)} (no results)</NativeSelectOption> : null}
            {regions.map((r) => (
              <NativeSelectOption key={r.region} value={r.region}>
                {regionLabel(r.region)} · {r.confirmed} confirmed, {r.records} {r.records === 1 ? "record" : "records"}
              </NativeSelectOption>
            ))}
          </NativeSelect>
          {err ? <div className="rounded-xl bg-fail-muted px-3 py-2 text-[12.5px] text-fail">{err}</div> : null}
          {!scenesData && !err ? <div className="flex items-center gap-2 text-[12.5px] text-ink-3"><Spinner />Loading scenes</div> : null}
          {scenesData && scenes.length === 0 ? <span className="text-[12.5px] text-ink-3">No scenes for this region yet.</span> : null}
          {scenes.length ? (
            <>
              <span className="text-[12px] font-medium text-ink-3 uppercase">Pass dates, newest first</span>
              <Timeline scenes={scenes} current={scene?.granule} clearRule={clearRule}
                onPick={(g) => update({ scene: g, record: undefined })} />
            </>
          ) : null}
        </CardContent>
      </Card>

      <Card size="sm">
        <CardHeader>
          <CardTitle className="text-[16px]">{region ? regionLabel(region) : "Region"}{scene ? ` · ${fmtDate(scene.date_utc)}` : ""}</CardTitle>
          <CardDescription className="flex flex-col gap-0.5">
            {scene ? <span className="font-mono text-[11.5px]">{scene.granule} · {scene.shape.join(" × ")} px · {pct(scene.valid_share)} usable</span> : null}
            {scenesData?.model ? (
              <span className="text-[11.5px]">
                {scenesData.model.primary ? `${scenesData.model.primary}${scenesData.model.vetting_t != null ? `, confirmed when the methane fit t ≥ ${scenesData.model.vetting_t}` : ""}` : `Model threshold ${scenesData.model.threshold}, minimum ${scenesData.model.min_px} px`}
                {scenesData.model.note ? ` · ${scenesData.model.note}` : ""}
                {admin && scenesData.model.feature_version ? ` · ${scenesData.model.feature_version}` : ""}
              </span>
            ) : null}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[12.5px]">
            <label className="flex items-center gap-2"><Switch checked={showProb} onCheckedChange={setShowProb} />Model probability</label>
            <label className="flex items-center gap-2"><Switch checked={showMf} onCheckedChange={setShowMf} />Matched filter (ours)</label>
            <label className="flex items-center gap-2"><Switch checked={showRecords} onCheckedChange={setShowRecords} />Record outlines</label>
          </div>
          {scene?.status === "insufficient_data" ? (
            <div className="rounded-xl bg-review-muted px-3 py-2 text-[12.5px] text-review">
              Only {pct(scene.valid_share)} of this scene was usable{clearRule != null ? ` (needs ${pct(clearRule)})` : ""}, so no plume is judged on this date. Pick another date.
            </div>
          ) : null}
          <div className="relative h-[600px]">
            <MethaneMap region={region ?? ""} granule={scene?.granule} bounds={scene?.bounds} records={records} selectedId={recordId}
              showProb={showProb} showMf={showMf} showRecords={showRecords} marker={px ? [px.lon, px.lat] : undefined}
              focusKey={focusKey} onPick={pick} />
            <span className="pointer-events-none absolute top-3 left-3 flex items-center gap-1.5 rounded-full bg-card/90 px-3 py-1 text-[12px]">
              <CrosshairIcon className="size-3.5" />Click the map to read a pixel; click an outline to open its record
            </span>
            {px ? <PixelPanel px={px} admin={admin} onClose={() => setPx(undefined)} /> : null}
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2 text-[11.5px] text-ink-3">
            {(["prob", "mf"] as const).filter((k) => (k === "prob" ? showProb : showMf)).map((k) => (
              <span key={k} className="flex items-center gap-2">
                {LEGEND[k].label}
                <span className="tabular-nums">{LEGEND[k].lo}</span>
                <span className="h-2 w-20 rounded-full" style={{ background: LEGEND[k].ramp }} />
                <span className="tabular-nums">{LEGEND[k].hi}</span>
                <span>({LEGEND[k].note})</span>
              </span>
            ))}
            {showRecords ? (
              <span className="flex items-center gap-3">
                <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm border-2" style={{ borderColor: STATUS_COLOR.confirmed }} />confirmed</span>
                <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm border-2 border-dashed" style={{ borderColor: STATUS_COLOR.candidate }} />candidate</span>
              </span>
            ) : null}
          </div>
        </CardContent>
      </Card>

      <div className="flex flex-col gap-(--space-grid)">
        <Card size="sm">
          <CardHeader>
            <CardTitle className="text-[16px]">Records on this date</CardTitle>
            <CardDescription>Confirmed first. A candidate failed at least one check; it is listed, not hidden.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-1.5">
            {scene && records.length === 0 ? (
              <span className="text-[12.5px] text-ink-3">
                {scene.status === "insufficient_data" ? "No records: too little clear data on this date." : "No plume passed detection on this date."}
              </span>
            ) : null}
            {confirmedFirst.map((r) => {
              const on = r.id === recordId
              return (
                <button key={r.id} onClick={() => selectRecord(r.id)} aria-pressed={on}
                  className={`flex items-center justify-between gap-2 rounded-2xl px-3 py-2 text-left text-[13px] transition-colors ${on ? "bg-foreground text-background" : "bg-(--soft) hover:bg-(--soft)/70"}`}>
                  <span className="flex items-center gap-2">
                    <Badge variant={STATUS_BADGE[r.status]?.variant ?? "review"}>{STATUS_BADGE[r.status]?.label ?? r.status}</Badge>
                    <span className="font-mono text-[11.5px] tabular-nums">{r.centroid[1].toFixed(4)}, {r.centroid[0].toFixed(4)}</span>
                  </span>
                  <span className="text-[12px] tabular-nums">{fmtInt(r.measurements.max_ppm_m)} ppm·m</span>
                </button>
              )
            })}
          </CardContent>
        </Card>
        {selected && region ? <MethaneRecordCard record={selected} region={regionLabel(region)} /> : records.length ? (
          <span className="px-2 text-[12.5px] text-ink-3">Pick a record above or click an outline on the map to see its checks, NASA reference and source.</span>
        ) : null}
      </div>
    </div>
  )
}
