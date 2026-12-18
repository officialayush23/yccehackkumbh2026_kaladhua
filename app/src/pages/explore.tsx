import * as React from "react"
import type maplibregl from "maplibre-gl"
import { Columns2Icon, CrosshairIcon, FileTextIcon, SquareIcon } from "lucide-react"

import { MapView } from "@/components/map-view"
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
        {Object.entries(data).map(([k, v]) => (
          <div key={k} className="flex justify-between border-b border-line py-1 text-[13px]">
            <span className="text-ink-2">{k.replaceAll("_", " ")}</span>
            <span className="font-mono tabular-nums">{typeof v === "number" ? v.toFixed(4) : String(v ?? "–")}</span>
          </div>
        ))}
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

  React.useEffect(() => {
    setPx(undefined); setRefs(undefined); setSeries(undefined)
    if (scene) api.references(scene.scene_id).then(setRefs).catch(() => setRefs(undefined))
    if (scene && !scene.layers.includes(layer)) setLayer("rgb")
  }, [scene?.scene_id])

  const pick = async (lon: number, lat: number) => {
    if (!scene) return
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
                <MapView scene={scene} layer="rgb" onPick={pick} marker={px?.pixel_center} mapRef={left} syncWith={right} />
                <span className="absolute top-3 left-3 rounded-full bg-card/90 px-3 py-1 text-[12px]">What a camera sees (RGB)</span>
              </div>
            ) : null}
            <div className="relative">
              <MapView scene={scene} layer={layer} onPick={pick} marker={px?.pixel_center} mapRef={right} syncWith={split ? left : undefined} />
              <span className="absolute top-3 left-3 flex items-center gap-1.5 rounded-full bg-card/90 px-3 py-1 text-[12px]"><CrosshairIcon className="size-3.5" />Click any pixel · {LABELS[layer] ?? layer}</span>
            </div>
          </div>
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
            <div className="flex h-[300px] items-center justify-center rounded-2xl bg-(--soft) text-[13px] text-ink-3">Click a pixel on the map: farmland, a lake, a roof or a cloud.</div>
          ) : (
            <>
              <SpectrumChart wavelengths={px.wavelengths} traces={traces} units={px.units} sparse={sparse} />
              {cls && px.classification ? (
                <div className="flex flex-col gap-1.5 rounded-2xl bg-(--soft) p-4">
                  <div className="flex items-center gap-2"><Badge variant={cls.variant}>{cls.label}</Badge><span className="text-[12px] text-ink-3">why:</span></div>
                  <ul className="list-disc pl-5 text-[13px] text-ink-2">{px.classification.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                </div>
              ) : null}
              {px.reference_match?.length ? (
                <div className="flex flex-col gap-1.5">
                  <span className="text-[12px] font-medium text-ink-3 uppercase">Closest reference signatures (spectral angle)</span>
                  <div className="flex flex-wrap gap-1.5">
                    {px.reference_match.map((m) => {
                      const on = showRefs.includes(m.reference)
                      return (
                        <button key={m.reference} onClick={() => setShowRefs((s) => (on ? s.filter((x) => x !== m.reference) : [...s, m.reference]))}
                          className={`h-7 rounded-full px-3 text-[12px] tabular-nums ${on ? "bg-foreground text-background" : "bg-(--soft) text-ink-2"}`}>
                          {m.reference.replace("_", " ")} · {m.sam_rad.toFixed(3)} rad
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
              <Features title="Crop-stress features" data={px.agriculture} />
              <Features title="Water-quality features" data={px.water as any} />
              <div className="text-[11.5px] text-ink-3 tabular-nums">
                pixel ({px.row}, {px.col}) · {px.pixel_center.map((v) => v.toFixed(5)).join(", ")} · {px.masked_bands} water-vapour bands masked · quality flag {px.quality_flag ?? "n/a"}
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
