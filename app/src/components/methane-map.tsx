import maplibregl from "maplibre-gl"
import "maplibre-gl/dist/maplibre-gl.css"
import * as React from "react"
import { BASE } from "@/components/map-view"
import { ch4OverlayUrl, type Bounds, type Ch4Record } from "@/lib/api"

// outline colours chosen to stay visible on the yellow-to-red probability overlay
export const STATUS_COLOR = { confirmed: "#003D7A", candidate: "#7B1FA2" } as const

type Props = {
  region: string
  granule?: string
  bounds?: Bounds
  records: Ch4Record[]
  selectedId?: string
  showProb: boolean
  showMf: boolean
  showRecords: boolean
  marker?: [number, number]
  /** fly to the selected record when this changes (selection from a list or a link, not a map click) */
  focusKey?: string
  onPick?: (lon: number, lat: number, recordId?: string) => void
  className?: string
}

const corners = ([w, s, e, n]: Bounds): [[number, number], [number, number], [number, number], [number, number]] => [[w, n], [e, n], [e, s], [w, s]]
const EMPTY: any = { type: "FeatureCollection", features: [] }

/** Methane scene map: engine PNG overlays pinned to the scene corners, record outlines and the scene footprint. */
export function MethaneMap({ region, granule, bounds, records, selectedId, showProb, showMf, showRecords, marker, focusKey, onPick, className }: Props) {
  const el = React.useRef<HTMLDivElement>(null)
  const map = React.useRef<maplibregl.Map | undefined>(undefined)
  const pin = React.useRef<maplibregl.Marker | undefined>(undefined)
  const pick = React.useRef(onPick)
  const ready = React.useRef(false)
  const whenReady = React.useRef<(() => void)[]>([])
  const onReady = (f: () => void) => (ready.current ? f() : whenReady.current.push(f))
  pick.current = onPick

  React.useEffect(() => {
    const m = new maplibregl.Map({ container: el.current!, style: BASE, center: [79.09, 21.15], zoom: 10, attributionControl: { compact: true } })
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right")
    m.on("click", (e) => {
      const hit = m.getLayer("rec-fill") ? m.queryRenderedFeatures(e.point, { layers: ["rec-fill"] })[0] : undefined
      pick.current?.(e.lngLat.lng, e.lngLat.lat, hit?.properties?.id as string | undefined)
    })
    m.on("mouseenter", "rec-fill", () => { m.getCanvas().style.cursor = "pointer" })
    m.on("mouseleave", "rec-fill", () => { m.getCanvas().style.cursor = "" })
    m.once("load", () => {
      // records and footprint sit above the image overlays, which are inserted below "rec-fill"
      m.addSource("records", { type: "geojson", data: EMPTY })
      m.addSource("footprint", { type: "geojson", data: EMPTY })
      m.addLayer({ id: "footprint", type: "line", source: "footprint", paint: { "line-color": "#0066B3", "line-width": 2, "line-dasharray": [2, 1.5] } })
      m.addLayer({ id: "rec-fill", type: "fill", source: "records", paint: { "fill-color": ["get", "color"], "fill-opacity": ["case", ["get", "selected"], 0.28, 0.12] } })
      m.addLayer({ id: "rec-casing", type: "line", source: "records", paint: { "line-color": "#FFFFFF", "line-width": ["case", ["get", "selected"], 5, 3.5], "line-opacity": 0.9 } })
      m.addLayer({ id: "rec-line", type: "line", source: "records", filter: ["==", ["get", "status"], "confirmed"], paint: { "line-color": ["get", "color"], "line-width": ["case", ["get", "selected"], 3, 1.8] } })
      m.addLayer({ id: "rec-line-cand", type: "line", source: "records", filter: ["!=", ["get", "status"], "confirmed"], paint: { "line-color": ["get", "color"], "line-width": ["case", ["get", "selected"], 3, 1.8], "line-dasharray": [2, 1] } })
      ready.current = true
      whenReady.current.splice(0).forEach((f) => { try { f() } catch (e) { console.warn("map setup", e) } })
    })
    map.current = m
    return () => {
      ready.current = false
      whenReady.current = []
      m.remove()
    }
  }, [])

  // image overlays: replaced whenever the scene or a toggle changes
  React.useEffect(() => {
    const m = map.current
    if (!m) return
    onReady(() => {
      for (const k of ["prob", "mf"] as const) {
        if (m.getLayer(`ov-${k}`)) m.removeLayer(`ov-${k}`)
        if (m.getSource(`ov-${k}`)) m.removeSource(`ov-${k}`)
      }
      if (!granule || !bounds) return
      // matched filter below, model probability above it
      for (const k of ["mf", "prob"] as const) {
        if (k === "mf" ? !showMf : !showProb) continue
        m.addSource(`ov-${k}`, { type: "image", url: ch4OverlayUrl(region, granule, k), coordinates: corners(bounds) })
        m.addLayer({ id: `ov-${k}`, type: "raster", source: `ov-${k}`, paint: { "raster-resampling": "nearest", "raster-fade-duration": 0 } }, "footprint")
      }
    })
  }, [region, granule, bounds?.join(","), showProb, showMf])

  React.useEffect(() => {
    const m = map.current
    if (!m) return
    onReady(() => {
      const [w, s, e, n] = bounds ?? [0, 0, 0, 0]
      const data: any = bounds ? { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } } : EMPTY
      ;(m.getSource("footprint") as maplibregl.GeoJSONSource).setData(data)
      if (bounds) m.fitBounds([w, s, e, n], { padding: 24, duration: 0 })
    })
  }, [granule, bounds?.join(",")])

  React.useEffect(() => {
    const m = map.current
    if (!m) return
    onReady(() => {
      const features = showRecords ? records.map((r) => ({
        type: "Feature", geometry: r.geometry,
        properties: { id: r.id, status: r.status, color: STATUS_COLOR[r.status] ?? STATUS_COLOR.candidate, selected: r.id === selectedId },
      })) : []
      ;(m.getSource("records") as maplibregl.GeoJSONSource).setData({ type: "FeatureCollection", features } as any)
    })
  }, [records, selectedId, showRecords])

  React.useEffect(() => {
    const m = map.current
    const r = records.find((x) => x.id === selectedId)
    if (!m || !r || !focusKey) return
    onReady(() => {
      const ring: [number, number][] = (r.geometry.type === "MultiPolygon" ? r.geometry.coordinates.flat(2) : r.geometry.coordinates.flat(1))
      if (!ring.length) return
      const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1])
      m.fitBounds([Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], { padding: 80, maxZoom: 14, duration: 600 })
    })
  }, [focusKey, records])

  React.useEffect(() => {
    if (!map.current) return
    if (!marker) { pin.current?.remove(); return }
    pin.current ??= new maplibregl.Marker({ color: "#0066B3", scale: 0.7 })
    pin.current.setLngLat(marker).addTo(map.current)
  }, [marker?.[0], marker?.[1]])

  return <div ref={el} className={`sp-map-crosshair h-full w-full overflow-hidden rounded-(--radius-card) ${className ?? ""}`} />
}
