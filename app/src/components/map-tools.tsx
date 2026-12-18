import type maplibregl from "maplibre-gl"
import * as React from "react"
import { LocateFixedIcon, SquareDashedIcon, Trash2Icon, XIcon } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

/** A rectangle the user drew and named. Stored only in this browser. */
export type Area = { id: string; name: string; bbox: [number, number, number, number]; created: string }

const KEY = "spectra.areas"
const loadAreas = (): Area[] => {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "[]")
    return Array.isArray(v) ? v.filter((a) => a && typeof a.name === "string" && Array.isArray(a.bbox) && a.bbox.length === 4) : []
  } catch { return [] }
}
const saveAreas = (a: Area[]) => { try { localStorage.setItem(KEY, JSON.stringify(a)) } catch { /* storage off */ } }

const box = (b: number[]) => {
  const [x0, y0, x1, y1] = b
  return { type: "Feature" as const, properties: {}, geometry: { type: "Polygon" as const, coordinates: [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]] } }
}
const collection = (bs: number[][]) => ({ type: "FeatureCollection" as const, features: bs.map(box) })

/** Adds a GeoJSON outline once the map style is ready; later calls only update the data. */
function setOutline(m: maplibregl.Map, id: string, data: ReturnType<typeof collection>, color: string, dashed: boolean) {
  const run = () => {
    const src = m.getSource(id) as maplibregl.GeoJSONSource | undefined
    if (src) { src.setData(data); return }
    m.addSource(id, { type: "geojson", data })
    m.addLayer({ id: `${id}-fill`, type: "fill", source: id, paint: { "fill-color": color, "fill-opacity": 0.08 } })
    m.addLayer({ id: `${id}-line`, type: "line", source: id, paint: { "line-color": color, "line-width": 2, ...(dashed ? { "line-dasharray": [1, 1] } : {}) } })
  }
  if (m.isStyleLoaded()) { try { run() } catch (e) { console.warn("map outline", e) } }
  else m.once("idle", () => { try { run() } catch (e) { console.warn("map outline", e) } })
}

type Props = {
  mapRef: React.MutableRefObject<maplibregl.Map | undefined>
  /** true while a drag is drawing, so the page can ignore the click that ends it */
  busyRef: React.MutableRefObject<boolean>
}

/** Locate-me and rectangle-draw controls for one map, plus the list of saved areas. */
export function MapTools({ mapRef, busyRef }: Props) {
  const [areas, setAreas] = React.useState<Area[]>(loadAreas)
  const [drawing, setDrawing] = React.useState(false)
  const [draft, setDraft] = React.useState<[number, number, number, number]>()
  const [name, setName] = React.useState("")
  const [locating, setLocating] = React.useState(false)

  React.useEffect(() => { saveAreas(areas) }, [areas])

  React.useEffect(() => {
    const m = mapRef.current
    if (m) setOutline(m, "areas", collection(areas.map((a) => a.bbox)), "#7B3FA0", false)
  }, [areas, mapRef.current])

  React.useEffect(() => {
    const m = mapRef.current
    if (m) setOutline(m, "area-draft", collection(draft ? [draft] : []), "#7B3FA0", true)
  }, [draft, mapRef.current])

  // drag a rectangle: map panning is off while drawing
  React.useEffect(() => {
    const m = mapRef.current
    if (!m || !drawing) return
    let start: maplibregl.LngLat | undefined
    const canvas = m.getCanvas()
    m.dragPan.disable()
    canvas.style.cursor = "crosshair"
    const toBox = (a: maplibregl.LngLat, b: maplibregl.LngLat): [number, number, number, number] =>
      [Math.min(a.lng, b.lng), Math.min(a.lat, b.lat), Math.max(a.lng, b.lng), Math.max(a.lat, b.lat)]
    const down = (e: maplibregl.MapMouseEvent) => { start = e.lngLat; busyRef.current = true }
    const move = (e: maplibregl.MapMouseEvent) => { if (start) setDraft(toBox(start, e.lngLat)) }
    const up = (e: maplibregl.MapMouseEvent) => {
      if (!start) return
      const b = toBox(start, e.lngLat)
      start = undefined
      // a plain click is not an area
      if (b[2] - b[0] > 1e-5 && b[3] - b[1] > 1e-5) { setDraft(b); setDrawing(false) }
      else setDraft(undefined)
      setTimeout(() => { busyRef.current = false }, 0)
    }
    m.on("mousedown", down); m.on("mousemove", move); m.on("mouseup", up)
    return () => {
      m.off("mousedown", down); m.off("mousemove", move); m.off("mouseup", up)
      m.dragPan.enable()
      canvas.style.cursor = ""
    }
  }, [drawing, mapRef.current])

  const locate = () => {
    if (!("geolocation" in navigator)) return toast.error("This browser cannot share its location")
    setLocating(true)
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setLocating(false)
        mapRef.current?.flyTo({ center: [p.coords.longitude, p.coords.latitude], zoom: 14 })
      },
      (e) => { setLocating(false); toast.error(e.code === e.PERMISSION_DENIED ? "Location permission was refused" : "Could not get your location") },
      { enableHighAccuracy: true, timeout: 10000 },
    )
  }

  const save = () => {
    if (!draft) return
    const n = name.trim()
    if (!n) return toast.error("Give the area a name")
    setAreas((a) => [...a, { id: crypto.randomUUID(), name: n, bbox: draft, created: new Date().toISOString() }])
    setDraft(undefined); setName("")
    toast.success(`Saved area "${n}" in this browser`)
  }

  const fly = (a: Area) => mapRef.current?.fitBounds(a.bbox, { padding: 48, duration: 600 })

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="outline" onClick={locate} disabled={locating}><LocateFixedIcon />{locating ? "Locating" : "Locate me"}</Button>
        <Button size="sm" variant={drawing ? "default" : "outline"} onClick={() => { setDraft(undefined); setDrawing((d) => !d) }}>
          {drawing ? <XIcon /> : <SquareDashedIcon />}{drawing ? "Cancel drawing" : "Draw area"}
        </Button>
        {drawing ? <span className="text-[12.5px] text-ink-3">Drag on the map to draw a rectangle.</span> : null}
      </div>
      {draft && !drawing ? (
        <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); save() }}>
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Area name, e.g. North field" aria-label="Area name" className="h-9 w-[240px]" autoFocus />
          <Button size="sm" type="submit">Save area</Button>
          <Button size="sm" variant="ghost" type="button" onClick={() => setDraft(undefined)}>Discard</Button>
          <span className="font-mono text-[11.5px] text-ink-3 tabular-nums">{draft.map((v) => v.toFixed(4)).join(", ")}</span>
        </form>
      ) : null}
      {areas.length ? (
        <div className="flex flex-col gap-1">
          <span className="text-[12px] font-medium text-ink-3 uppercase">Saved areas (this browser)</span>
          <ul className="flex flex-col divide-y divide-line">
            {areas.map((a) => (
              <li key={a.id} className="flex items-center gap-3 py-1.5 text-[13px]">
                <button onClick={() => fly(a)} className="truncate text-left hover:underline">{a.name}</button>
                <span className="font-mono text-[11.5px] text-ink-3 tabular-nums">{a.bbox.map((v) => v.toFixed(3)).join(", ")}</span>
                <Button size="icon-sm" variant="ghost" className="ml-auto" aria-label={`Delete ${a.name}`} onClick={() => setAreas((x) => x.filter((y) => y.id !== a.id))}><Trash2Icon /></Button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  )
}
