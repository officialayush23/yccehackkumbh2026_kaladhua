import * as React from "react"
import type maplibregl from "maplibre-gl"
import { Columns2Icon, CrosshairIcon, FileTextIcon, SquareIcon } from "lucide-react"

import { MapView } from "@/components/map-view"
import { MapTools } from "@/components/map-tools"
import { SpectrumChart, type Trace } from "@/components/spectrum-chart"
import { TemporalPanel } from "@/components/temporal-panel"
import { BriefView } from "@/components/brief-view"
import { Badge } from "@/components/ui/badge"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api, type Brief, type PixelResponse, type References, type SeriesResponse } from "@/lib/api"
import { sceneLabel, useScenes } from "@/lib/scenes"

const CLASS_STYLE: Record<string, { variant: any; label: string }> = {
  vegetation: { variant: "pass", label: "Vegetation" },
  water: { variant: "notphoto", label: "Water" },
  cloud: { variant: "notchecked", label: "Cloud · rejected" },
  cirrus: { variant: "notchecked", label: "Cirrus · rejected" },
  shadow: { variant: "notchecked", label: "Shadow · rejected" },
  bright_builtup: { variant: "review", label: "Bright roof · confounder" },
  bare_soil: { variant: "review", label: "Bare soil · confounder" },
  nodata: { variant: "fail", label: "No data" },
  other: { variant: "phys", label: "Unclassified" },
}
const REF_COLOR: Record<string, string> = { cropland: "#2E7D32", tree: "#1B5E20", grass: "#7CB342", water: "#0277BD", built_up: "#A35F00", bare: "#8D6E63" }
const LABELS: Record<string, string> = { rgb: "True colour", falsecolor: "False colour (NIR)", swir: "SWIR", ndvi: "NDVI", ndre: "NDRE red-edge", ndmi: "NDMI moisture", ndci: "NDCI chlorophyll-a", ndti: "NDTI turbidity", mndwi: "MNDWI water", ch4: "CH₄ enhancement" }

const CLASS_MEANING: Record<string, string> = {
  vegetation: "Living green plants are here. SPECTRA uses this pixel for the crop-stress check.",
  water: "Open water. SPECTRA uses this pixel for the algae and turbidity check.",
  cloud: "A cloud hides the ground, so SPECTRA ignores this pixel instead of calling it stressed.",
  cirrus: "Thin high cloud blurs the ground, so SPECTRA ignores this pixel.",
  shadow: "Cloud or building shadow makes everything look dark, so SPECTRA ignores this pixel.",
  bright_builtup: "A bright roof or road. It can fool a single-index rule, so SPECTRA drops it.",
  bare_soil: "Bare soil or a harvested field. It looks 'unhealthy' to a naive rule, so SPECTRA drops it.",
  nodata: "The satellite has no valid reading here.",
  other: "None of SPECTRA's rules matched clearly; it is not used for any verdict.",
}
const REASON_MEANING: [RegExp, string][] = [
  [/^NDVI/, "NDVI measures greenness from −1 to 1. Above 0.3 means some living plants; above 0.6 is dense crop."],
  [/^NDWI/, "NDWI is high where there is open water."],
  [/^NDBI/, "NDBI is positive for roofs, roads and dry soil."],
  [/^VIS brightness|^VIS/, "Brightness in visible light; clouds and new roofs are very bright."],
  [/whiteness/, "Low whiteness means all colours are equally bright, like a cloud."],
  [/^SWIR1/, "Short-wave infrared; clouds and dry surfaces are bright here, water is dark."],
  [/mask/, "Taken from the cloud/shadow/water map that ESA ships with the scene."],
  [/clay dip/, "Soils have a small dip near 2200 nm from clay; roofs do not."],
]
const FEATURE_INFO: Record<string, { label: string; what: string; read?: (v: number) => string }> = {
  ndvi: { label: "NDVI (greenness)", what: "How much living plant is in the pixel.", read: (v) => (v < 0.2 ? "sparse" : v < 0.5 ? "moderate" : "dense") },
  ndre: { label: "NDRE (red-edge)", what: "Chlorophyll inside the leaves; drops before the crop looks yellow.", read: (v) => (v < 0.15 ? "low chlorophyll" : v < 0.35 ? "moderate" : "healthy") },
  ndmi: { label: "NDMI (moisture)", what: "Water in the leaves and soil; falls when the crop is thirsty.", read: (v) => (v < 0 ? "dry" : v < 0.2 ? "moderate" : "moist") },
  vari: { label: "VARI (RGB only)", what: "Greenness from colour photos alone; the baseline SPECTRA beats." },
  rep_nm: { label: "Red-edge position", what: "Where reflectance jumps after red. Shifts lower (shorter) when the crop is stressed.", read: (v) => (v < 715 ? "shifted low" : "normal") },
  chlorophyll_well_depth: { label: "Chlorophyll dip", what: "Depth of the red absorption; deeper means more chlorophyll." },
  canopy_water_depth_970: { label: "Canopy water dip", what: "Depth of the 970 nm water dip; deeper means wetter leaves." },
  ndci: { label: "NDCI (algae)", what: "Chlorophyll in the water from algae.", read: (v) => (v < 0 ? "low" : v < 0.1 ? "moderate" : v < 0.2 ? "high" : "bloom risk") },
  ndti: { label: "NDTI (muddiness)", what: "Suspended mud and silt in the water.", read: (v) => (v < 0 ? "clear" : v < 0.1 ? "slightly turbid" : "turbid") },
  ratio_691_667: { label: "Red ratio 691/667", what: "Rises when algae pigment is present." },
  peak_705: { label: "705 nm peak", what: "Height of the algae reflectance bump." },
  bloom_class: { label: "Algae class", what: "SPECTRA's algae category for this water pixel." },
  calibration: { label: "Calibration", what: "Relative index, not a lab mg/m³ value." },
}
const near = (wl: number[], y: (number | null)[], target: number) => {
  let bi = -1, bd = 1e9
  wl.forEach((w, i) => { if (y[i] != null && Math.abs(w - target) < bd) { bd = Math.abs(w - target); bi = i } })
  return bi >= 0 && bd < 60 ? (y[bi] as number) : undefined
}
const pc = (v?: number) => (v == null ? "–" : `${Math.round(v * 100)}%`)

export function ReadCurve({ px }: { px: PixelResponse }) {
  const wl = px.wavelengths, y = px.values
  const red = near(wl, y, 665), nir = near(wl, y, 865) ?? near(wl, y, 842), sw = near(wl, y, 1610)
  const top = px.reference_match?.[0]?.reference.replace("_", " ")
  const lines: string[] = []
  if (red != null && nir != null) {
    lines.push(`This spot reflects ${pc(red)} of red light and ${pc(nir)} of near-infrared (invisible to the eye).`)
    lines.push(nir > red * 2.5
      ? "The big jump after 700 nm is the signature of living leaves: chlorophyll soaks up red, leaf cells bounce near-infrared."
      : nir > red * 1.4
        ? "There is a jump after 700 nm, but a small one: some plants mixed with roofs, roads or soil."
        : "Almost no jump after 700 nm: this is not living vegetation (roof, road, soil, water or cloud).")
  }
  if (sw != null && nir != null) lines.push(sw < nir * 0.6 ? `Short-wave infrared (1610 nm) is low at ${pc(sw)}: the surface holds water.` : `Short-wave infrared (1610 nm) is ${pc(sw)}: a dry surface.`)
  if (top) lines.push(`Its shape is closest to typical ${top} in this scene (the dashed line).`)
  const cmp = px.compare?.values
  if (cmp && red != null && nir != null) {
    const r2 = near(wl, cmp, 665), n2 = near(wl, cmp, 865) ?? near(wl, cmp, 842)
    if (r2 != null && n2 != null) {
      const v1 = (nir - red) / (nir + red), v2 = (n2 - r2) / (n2 + r2)
      const d = v2 - v1
      lines.push(`On ${px.compare?.acquired?.slice(0, 10)} (orange dotted line) greenness was ${v2.toFixed(2)} vs ${v1.toFixed(2)} now: ${Math.abs(d) < 0.05 ? "about the same" : d > 0 ? "greener then" : "greener now"}.`)
    }
  }
  return (
    <div className="flex flex-col gap-1.5 rounded-2xl border border-line p-4">
      <span className="text-[12px] font-medium text-ink-3 uppercase">What this curve says</span>
      <ul className="list-disc pl-5 text-[13px] leading-relaxed text-ink-2">{lines.map((l) => <li key={l}>{l}</li>)}</ul>
      <span className="text-[12px] text-ink-3">Each dot is one Sentinel-2 band; height is the share of sunlight reflected. Grey stripes are wavelengths that water vapour in the air absorbs, so there is no data there.</span>
    </div>
  )
}

function LatencyBadge({ ms, server }: { ms?: number; server?: number }) {
  if (ms === undefined) return null
  const ok = ms < 500
  return <Badge variant={ok ? "pass" : "fail"} className="tabular-nums">{ms.toFixed(0)} ms click→curve · {server?.toFixed(1)} ms engine</Badge>
}

function Features({ title, data }: { title: string; data?: Record<string, number | string | null> }) {
  if (!data) return null
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-[12px] font-medium text-ink-3 uppercase">{title}</span>
      <div className="grid grid-cols-2 gap-x-6 gap-y-1">
        {Object.entries(data).map(([k, v]) => {
          const info = FEATURE_INFO[k]
          return (
            <div key={k} className="flex flex-col border-b border-line py-1.5 text-[13px]">
              <div className="flex justify-between gap-2">
                <span className="text-ink-2">{info?.label ?? k.replaceAll("_", " ")}</span>
                <span className="font-mono tabular-nums">{typeof v === "number" ? v.toFixed(3) : String(v ?? "–")}
                  {typeof v === "number" && info?.read ? <span className="ml-1.5 font-sans text-ink-3">· {info.read(v)}</span> : null}</span>
              </div>
              {info ? <span className="text-[11.5px] text-ink-3">{info.what}</span> : null}
            </div>
          )
        })}
      </div>
    </div>
  )
}

export function ExplorePage() {
  const { scene, scenes } = useScenes()
  const [layer, setLayer] = React.useState("rgb")
  const [split, setSplit] = React.useState(false)
  const [compare, setCompare] = React.useState<string>("")
  const [px, setPx] = React.useState<PixelResponse>()
  const [ms, setMs] = React.useState<number>()
  const [err, setErr] = React.useState<string>()
  const [refs, setRefs] = React.useState<References>()
  const [series, setSeries] = React.useState<SeriesResponse>()
  const [showBrief, setShowBrief] = React.useState(false)
  const [briefData, setBriefData] = React.useState<Brief>()
  React.useEffect(() => { if (showBrief && scene) api.brief(scene.scene_id).then(setBriefData).catch(() => setShowBrief(false)) }, [showBrief, scene?.scene_id])
  const [showRefs, setShowRefs] = React.useState<string[]>([])
  const ctrl = React.useRef<AbortController | undefined>(undefined)
  const left = React.useRef<maplibregl.Map | undefined>(undefined)
  const right = React.useRef<maplibregl.Map | undefined>(undefined)
  // true while an area is being drawn, so the drag does not also read a pixel
  const drawingArea = React.useRef(false)

  React.useEffect(() => {
    setPx(undefined); setRefs(undefined); setSeries(undefined); last.current = undefined
    if (scene) api.references(scene.scene_id).then(setRefs).catch(() => setRefs(undefined))
    if (scene && !scene.layers.includes(layer)) setLayer("rgb")
  }, [scene?.scene_id])

  const last = React.useRef<[number, number] | undefined>(undefined)
  const pick = async (lon: number, lat: number) => {
    if (!scene || drawingArea.current) return
    last.current = [lon, lat]
    ctrl.current?.abort()
    ctrl.current = new AbortController()
    const t0 = performance.now()
    try {
      const r = await api.pixel(scene.scene_id, lon, lat, compare || undefined, ctrl.current.signal)
      setPx(r)
      setErr(undefined)
      requestAnimationFrame(() => requestAnimationFrame(() => setMs(performance.now() - t0))) // includes chart paint
      const top = r.reference_match?.[0]?.reference
      if (top) setShowRefs([top])
      // temporal change loads after the curve, so it never slows the <500 ms click-to-curve path
      setSeries(undefined)
      api.series(lon, lat).then((s) => setSeries(s.series.length > 1 ? s : undefined)).catch(() => setSeries(undefined))
    } catch (e: any) {
      if (e.name !== "AbortError") setErr(e.message)
    }
  }

  // changing the compare date re-reads the pixel already picked
  React.useEffect(() => { if (last.current) pick(...last.current) }, [compare])

  const traces: Trace[] = React.useMemo(() => {
    if (!px) return []
    const u = px.uncertainty
    const band = u ? {
      lo: px.values.map((v, i) => (v === null || u[i] === null ? null : v - (u[i] as number))),
      hi: px.values.map((v, i) => (v === null || u[i] === null ? null : v + (u[i] as number))),
    } : undefined
    const t: Trace[] = [{ name: `pixel ${px.acquired?.slice(0, 10)}${u ? " ±1σ" : ""}`, y: px.values, color: "#0066B3", width: 2.4, band }]
    if (px.compare?.values) t.push({ name: `same pixel ${px.compare.acquired?.slice(0, 10)}`, y: px.compare.values, color: "#E69500", dash: "dot" })
    for (const r of showRefs) {
      const ref = refs?.references[r]
      if (ref) t.push({ name: `typical ${r.replace("_", " ")} (scene median)`, y: ref.values, color: REF_COLOR[r] ?? "#888", dash: "dash", width: 1.5, band: ref.p25 && ref.p75 ? { lo: ref.p25, hi: ref.p75 } : undefined })
    }
    return t
  }, [px, showRefs, refs])

  if (!scene) {
    return (
      <Card><CardContent>
        <Empty><EmptyHeader><EmptyTitle>No satellite scenes yet</EmptyTitle>
          <EmptyDescription>Open <b>Satellite data</b> and ingest a Sentinel-2 or EMIT scene over your district. Every map layer and spectrum here is computed from those real cubes.</EmptyDescription>
        </EmptyHeader></Empty>
      </CardContent></Card>
    )
  }

  const cls = px?.classification ? CLASS_STYLE[px.classification.class] ?? CLASS_STYLE.other : undefined
  const sparse = (px?.wavelengths.length ?? 0) < 20

  return (
    <div className="grid grid-cols-1 gap-(--space-grid) xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
      {showBrief ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/30" onClick={() => setShowBrief(false)}>
          <div className="h-full w-[640px] overflow-y-auto bg-background p-4" onClick={(e) => e.stopPropagation()}>
            {briefData ? <BriefView b={briefData} /> : <div className="p-6 text-[13px] text-ink-3">Computing the brief from the cubes…</div>}
          </div>
        </div>
      ) : null}
      <Card className="min-h-[640px]">
        <CardHeader>
          <CardTitle className="text-[17px]">{sceneLabel(scene)}</CardTitle>
          <CardDescription className="font-mono text-[11.5px]">{scene.granule_id} · {scene.shape.join(" × ")} · {scene.units}</CardDescription>
          <CardAction className="flex items-center gap-2">
            {scene.instrument === "Sentinel-2" ? (
              <button onClick={() => setShowBrief(true)}
                className="flex h-8 items-center gap-1.5 rounded-full bg-(--soft) px-3 text-[12.5px] text-ink-2 hover:text-foreground">
                <FileTextIcon className="size-3.5" />District brief
              </button>
            ) : null}
            <ToggleGroup value={[split ? "split" : "single"]} onValueChange={(v) => setSplit(v[0] === "split")}>
              <ToggleGroupItem value="single" aria-label="Single map"><SquareIcon /></ToggleGroupItem>
              <ToggleGroupItem value="split" aria-label="RGB vs spectral side by side"><Columns2Icon /></ToggleGroupItem>
            </ToggleGroup>
          </CardAction>
        </CardHeader>
        <CardContent className="flex flex-1 flex-col gap-3">
          <div className="flex flex-wrap gap-1.5">
            {scene.layers.filter((l) => l !== "worldcover").map((l) => (
              <button key={l} onClick={() => setLayer(l)} data-slot="filter-chip" aria-pressed={layer === l}
                className={`h-8 rounded-full px-3.5 text-[12.5px] transition-colors ${layer === l ? "bg-foreground text-background" : "bg-(--soft) text-ink-2 hover:text-foreground"}`}>
                {LABELS[l] ?? l}
              </button>
            ))}
          </div>
          <div className={`grid min-h-[520px] flex-1 gap-2 ${split ? "grid-cols-2" : "grid-cols-1"}`}>
            {split ? (
              <div className="relative">
                <MapView start="scene" scene={scene} layer="rgb" onPick={pick} marker={px?.pixel_center} mapRef={left} syncWith={right} />
                <span className="absolute top-3 left-3 rounded-full bg-card/90 px-3 py-1 text-[12px]">What a camera sees (RGB)</span>
              </div>
            ) : null}
            <div className="relative">
              <MapView start="scene" scene={scene} layer={layer} onPick={pick} marker={px?.pixel_center} mapRef={right} syncWith={split ? left : undefined} />
              <button onClick={() => right.current?.fitBounds(scene.bbox as [number, number, number, number], { padding: 24, duration: 600 })}
                className="absolute top-3 left-3 flex items-center gap-1.5 rounded-full bg-card/90 px-3 py-1 text-left text-[12px] hover:bg-card">
                <CrosshairIcon className="size-3.5" />Click inside the blue dashed box (the satellite photo, about {(scene.shape[1] * (scene.instrument === "Sentinel-2" ? 0.02 : 0.06)).toFixed(0)} × {(scene.shape[0] * (scene.instrument === "Sentinel-2" ? 0.02 : 0.06)).toFixed(0)} km) · {LABELS[layer] ?? layer} · zoom to photo
              </button>
            </div>
          </div>
          <MapTools mapRef={right} busyRef={drawingArea} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-[17px]">Spectral Microscope</CardTitle>
          <CardDescription>Raw {sparse ? "multi-band" : "380–2500 nm"} spectrum read straight from the scene cube.</CardDescription>
          <CardAction><LatencyBadge ms={ms} server={px?.latency_ms.total_server} /></CardAction>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[12.5px] text-ink-3">Compare date</span>
            <NativeSelect size="sm" value={compare} onChange={(e) => setCompare(e.target.value)} className="w-[230px]">
              <NativeSelectOption value="">none</NativeSelectOption>
              {scenes.filter((s) => s.scene_id !== scene.scene_id && s.instrument === scene.instrument).map((s) => (
                <NativeSelectOption key={s.scene_id} value={s.scene_id}>{sceneLabel(s)}</NativeSelectOption>
              ))}
            </NativeSelect>
          </div>
          {err ? <div className="rounded-xl bg-fail-muted px-4 py-3 text-[13px] text-fail">{err}</div> : null}
          {!px ? (
            <div className="flex h-[300px] items-center justify-center rounded-2xl bg-(--soft) text-[13px] text-ink-3">Click inside the blue dashed box on the map: a field, a lake, a roof or a cloud. You will see how that spot reflects light, band by band, and what it means.</div>
          ) : (
            <>
              <GroundVerdict px={px} />
              <SpectrumChart wavelengths={px.wavelengths} traces={traces} units={px.units} sparse={sparse} />
              <ReadCurve px={px} />
              {cls && px.classification ? (
                <div className="flex flex-col gap-1.5 rounded-2xl bg-(--soft) p-4">
                  <div className="flex items-center gap-2"><Badge variant={cls.variant}>{cls.label}</Badge><span className="text-[12px] text-ink-3">what SPECTRA decided</span></div>
                  <p className="text-[13px] text-ink-2">{CLASS_MEANING[px.classification.class] ?? CLASS_MEANING.other}</p>
                  <ul className="list-disc pl-5 text-[13px] text-ink-2">{px.classification.reasons.map((r) => {
                    const m = REASON_MEANING.find(([re]) => re.test(r))?.[1]
                    return <li key={r}><span className="font-mono">{r.replace(">", " > ").replace("<", " < ")}</span>{m ? <span className="text-ink-3"> · {m}</span> : null}</li>
                  })}</ul>
                  {px.classification.underneath ? (
                    <p className="text-[12.5px] text-ink-2">Underneath the {px.classification.class}{px.classification.also_flagged?.length ? ` (also flagged: ${px.classification.also_flagged.join(", ")})` : ""}, the curve reads as <b className="font-medium">{px.classification.underneath.class.replace("_", " ")}</b> ({px.classification.underneath.reasons.join("; ")}). Not scored: {px.classification.underneath.note.split("because ")[1]}.</p>
                  ) : null}
                  {px.classification.class === "vegetation" && ["built_up", "bare"].includes(px.reference_match?.[0]?.reference ?? "") ? (
                    <p className="text-[12.5px] text-ink-3">Mixed pixel: there is enough green to count as vegetation, but the curve's shape is closest to {px.reference_match![0].reference.replace("_", " ")}. One 20 m pixel here likely holds trees and roofs together.</p>
                  ) : null}
                </div>
              ) : null}
              {px.reference_match?.length ? (
                <div className="flex flex-col gap-1.5">
                  <span className="text-[12px] font-medium text-ink-3 uppercase">Which surface does this curve look most like?</span>
                  <span className="text-[12px] text-ink-3">The spectral angle compares the shape of two curves and ignores brightness. 0° is an identical shape; under about 6° is a close match. Each typical curve is the median of that land type in this photo. Click one to draw it.</span>
                  <div className="flex flex-wrap gap-1.5">
                    {px.reference_match.map((m) => {
                      const on = showRefs.includes(m.reference)
                      return (
                        <button key={m.reference} onClick={() => setShowRefs((s) => (on ? s.filter((x) => x !== m.reference) : [...s, m.reference]))}
                          className={`h-7 rounded-full px-3 text-[12px] tabular-nums ${on ? "bg-foreground text-background" : "bg-(--soft) text-ink-2"}`}>
                          {m.reference.replace("_", " ")} · {(m.sam_rad * 57.2958).toFixed(1)}°
                        </button>
                      )
                    })}
                  </div>
                </div>
              ) : null}
              {px.uncertainty_source ? <span className="text-[12px] text-ink-3">Shaded band: {px.uncertainty_source}.</span> : null}
              {px.methane ? (
                <div className="grid grid-cols-2 gap-3 rounded-2xl p-4" style={{ background: "var(--m-ch4-bg)" }}>
                  <div className="flex flex-col"><span className="text-[12px]" style={{ color: "var(--m-ch4)" }}>SPECTRA CH₄ enhancement</span>
                    <span className="text-[22px] font-light tabular-nums">{px.methane.ch4 ?? "–"} <span className="text-[13px]">ppm·m</span></span></div>
                  <div className="flex flex-col"><span className="text-[12px]" style={{ color: "var(--m-ch4)" }}>NASA L2B reference</span>
                    <span className="text-[22px] font-light tabular-nums">{px.methane.ch4_ref ?? "–"}{px.methane.ch4_unc != null ? ` ± ${px.methane.ch4_unc}` : ""} <span className="text-[13px]">ppm·m</span></span>
                    <span className="text-[11.5px] text-ink-3">sensitivity {px.methane.ch4_sens ?? "–"}</span></div>
                </div>
              ) : null}
              {series ? <TemporalPanel data={series} current={px.acquired?.slice(0, 10)} /> : null}
              <Features title="Crop health numbers for this pixel" data={px.agriculture} />
              <Features title="Water quality numbers for this pixel" data={px.water as any} />
              <div className="text-[11.5px] text-ink-3 tabular-nums">
                row {px.row}, column {px.col} of the photo · lon/lat {px.pixel_center.map((v) => v.toFixed(5)).join(", ")} · {px.masked_bands} bands hidden by water vapour · quality flag {px.quality_flag ?? "n/a"} (0 = clean; set bits mean cloud, shadow, water or no data)
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

/** The practical reading of one pixel: is the crop healthy, is the water clean, or why the spot is not scored. */
export function GroundVerdict({ px }: { px: PixelResponse }) {
  const c = px.classification?.class ?? "other"
  const ag = px.agriculture ?? {}, w = px.water ?? {}
  const n = (k: string, o: Record<string, any>) => (typeof o[k] === "number" ? (o[k] as number) : undefined)
  let tone = "var(--soft)", head = "", lines: string[] = []
  if (c === "vegetation") {
    const ndre = n("ndre", ag), ndmi = n("ndmi", ag), ndvi = n("ndvi", ag)
    const chl = ndre == null ? undefined : ndre < 0.15 ? "low" : ndre < 0.3 ? "normal" : "high"
    const wet = ndmi == null ? undefined : ndmi < -0.1 ? "dry" : ndmi < 0.1 ? "moderate" : "well watered"
    head = chl === "low" ? "Plants here look stressed: chlorophyll is low." : "Plants here look healthy."
    tone = chl === "low" ? "#FFF3E0" : "#E8F5E9"
    lines = [
      `Chlorophyll (red-edge NDRE ${ndre?.toFixed(2) ?? "–"}): ${chl ?? "unknown"}. Low chlorophyll with normal water points to nutrients, pests or disease; walk the field to check.`,
      `Leaf and soil water (NDMI ${ndmi?.toFixed(2) ?? "–"}): ${wet ?? "unknown"}.`,
      `Greenness (NDVI ${ndvi?.toFixed(2) ?? "–"}): ${ndvi == null ? "unknown" : ndvi < 0.4 ? "thin or young crop" : ndvi < 0.6 ? "growing crop" : "dense crop or trees"}.`,
      "Compare with other dates in the Temporal change panel: a field is judged against its own history, not one snapshot.",
    ]
  } else if (c === "water") {
    const ndci = n("ndci", w), ndti = n("ndti", w)
    const algae = String(w.bloom_class ?? (ndci == null ? "unknown" : ndci < 0 ? "low" : ndci < 0.1 ? "moderate" : ndci < 0.2 ? "high" : "bloom-risk"))
    const mud = ndti == null ? "unknown" : ndti < 0 ? "clear" : ndti < 0.1 ? "slightly muddy" : "muddy"
    head = algae === "bloom-risk" || algae === "high" ? `Water here shows ${algae} algae: possible contamination.` : `Water here looks ${mud === "clear" ? "clean" : mud}.`
    tone = algae === "bloom-risk" ? "#FFEBEE" : algae === "high" ? "#FFF3E0" : "#E3F2FD"
    lines = [
      `Algae (NDCI ${ndci?.toFixed(2) ?? "–"}): ${algae}. High algae often follows sewage or fertiliser run-off; a lab sample confirms species and toxins.`,
      `Muddiness (NDTI ${ndti?.toFixed(2) ?? "–"}): ${mud}. Muddy water can mean run-off, dredging or an inflow nearby.`,
    ]
  } else if (["cloud", "cirrus", "shadow"].includes(c)) {
    head = "Not scored: a cloud or its shadow hides the ground on this date."
    lines = ["Pick another date in the passes bar to see the ground here."]
  } else if (c === "bright_builtup") {
    head = "A roof or road, not a crop: no health score."
    lines = ["Naive rules call bright roofs 'stressed vegetation'; SPECTRA drops them."]
  } else if (c === "bare_soil") {
    head = "Bare soil or a harvested field: no crop to score on this date."
    lines = ["If you expect a crop here, check an earlier date: it may have been harvested."]
  } else {
    head = "Mixed or unclear surface: SPECTRA does not score it."
    lines = ["One 20 m pixel can hold trees, roofs and soil together. Click the middle of a field or a lake."]
  }
  return (
    <div className="flex flex-col gap-1.5 rounded-2xl p-4" style={{ background: tone }}>
      <span className="text-[11.5px] font-medium text-ink-3 uppercase">What this spot means on the ground</span>
      <b className="text-[15px] font-semibold">{head}</b>
      <ul className="list-disc pl-5 text-[13px] text-ink-2">{lines.map((l) => <li key={l}>{l}</li>)}</ul>
    </div>
  )
}
