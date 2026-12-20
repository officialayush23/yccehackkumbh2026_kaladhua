import maplibregl from "maplibre-gl"
import "maplibre-gl/dist/maplibre-gl.css"
import * as React from "react"
import { API, api, tileUrl, type Area, type SceneSummary } from "@/lib/api"

type Props = {
  scene?: SceneSummary
  layer: string
  onPick?: (lon: number, lat: number) => void
  marker?: [number, number]
  syncWith?: React.MutableRefObject<maplibregl.Map | undefined>
  mapRef?: React.MutableRefObject<maplibregl.Map | undefined>
  className?: string
  opacity?: number
  /** drawn on top of `layer`, e.g. clouds & quality or crop severity over true colour */
  overlay?: string
  overlayOpacity?: number
  /** analysis areas outlined on the map; the active one is solid */
  areas?: Area[]
  activeArea?: string
  onAreaClick?: (a: Area) => void
  /** drag a box on the map instead of panning; returns [west, south, east, north] */
  drawing?: boolean
  onDrawn?: (bbox: [number, number, number, number]) => void
  /** georeferenced PNG overlays (e.g. methane plumes), [west, south, east, north] */
  images?: { id: string; url: string; bounds: number[]; opacity?: number }[]
  /** a proposed area, drawn in yellow until it is confirmed */
  proposal?: number[]
  /** fly in on click (to at least this zoom). 0 turns it off */
  clickZoom?: number
  /** first view: the whole district, or the scene */
  start?: "district" | "scene"
}

export const MAPBOX_TOKEN = (import.meta.env.VITE_MAPBOX_TOKEN as string | undefined) || ""
export const DISTRICT_BBOX: [number, number, number, number] = [78.24, 20.58, 79.66, 21.73]

export const BASE: maplibregl.StyleSpecification = {
  version: 8,
  glyphs: "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf",
  sources: MAPBOX_TOKEN
    ? { base: { type: "raster", tiles: [`https://api.mapbox.com/styles/v1/mapbox/satellite-streets-v12/tiles/512/{z}/{x}/{y}@2x?access_token=${MAPBOX_TOKEN}`], tileSize: 512, attribution: "© Mapbox © OpenStreetMap © Maxar" } }
    : { base: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, attribution: "© OpenStreetMap contributors" } },
  layers: [{ id: "base", type: "raster", source: "base", paint: MAPBOX_TOKEN ? { "raster-saturation": -0.35 } : { "raster-saturation": -0.6 } }],
}

const box = (b: number[]) => ({ type: "Polygon" as const, coordinates: [[[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]], [b[0], b[1]]]] })

export function MapView({ scene, layer, onPick, marker, syncWith, mapRef, className, opacity = 1, overlay, overlayOpacity = 0.75,
  areas, activeArea, onAreaClick, drawing, onDrawn, proposal, images, clickZoom = 14, start = "district" }: Props) {
  const el = React.useRef<HTMLDivElement>(null)
  const map = React.useRef<maplibregl.Map | undefined>(undefined)
  const pin = React.useRef<maplibregl.Marker | undefined>(undefined)
  const pick = React.useRef(onPick)
  const areaClick = React.useRef(onAreaClick)
  const drawn = React.useRef(onDrawn)
  const drawingRef = React.useRef(drawing)
  const zoomRef = React.useRef(clickZoom)
  const areasRef = React.useRef(areas)
  // isStyleLoaded() is false while tiles load, and "load" fires only once: queue work until the first load instead
  const ready = React.useRef(false)
  const whenReady = React.useRef<(() => void)[]>([])
  const onReady = (f: () => void) => (ready.current ? f() : whenReady.current.push(f))
  pick.current = onPick; areaClick.current = onAreaClick; drawn.current = onDrawn; drawingRef.current = drawing; zoomRef.current = clickZoom; areasRef.current = areas

  React.useEffect(() => {
    const m = new maplibregl.Map({ container: el.current!, style: BASE, bounds: DISTRICT_BBOX, fitBoundsOptions: { padding: 20 }, attributionControl: { compact: true }, maxZoom: 18 })
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right")
    m.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right")

    // click: a click on an area outline selects it; anywhere else picks the point and flies in
    m.on("click", (e) => {
      if (drawingRef.current) return
      const hit = m.getLayer("areas-fill") ? m.queryRenderedFeatures(e.point, { layers: ["areas-fill"] }) : []
      const z = zoomRef.current
      if (z && m.getZoom() < z) m.flyTo({ center: e.lngLat, zoom: z, duration: 800 })
      if (hit.length && areaClick.current) {
        const a = areasRef.current?.find((x) => x.id === hit[0].properties?.id)
        if (a) areaClick.current(a)
      }
      pick.current?.(e.lngLat.lng, e.lngLat.lat)
    })

    // drag a box while drawing
    let startPt: maplibregl.LngLat | undefined
    m.on("mousedown", (e) => {
      if (!drawingRef.current) return
      e.preventDefault()
      m.dragPan.disable()
      startPt = e.lngLat
    })
    m.on("mousemove", (e) => {
      if (!startPt) return
      const b = [Math.min(startPt.lng, e.lngLat.lng), Math.min(startPt.lat, e.lngLat.lat), Math.max(startPt.lng, e.lngLat.lng), Math.max(startPt.lat, e.lngLat.lat)]
      ;(m.getSource("draw") as maplibregl.GeoJSONSource | undefined)?.setData({ type: "Feature", properties: {}, geometry: box(b) })
    })
    let lastPt: maplibregl.LngLat | undefined
    m.on("mousemove", (e) => { if (startPt) lastPt = e.lngLat })
    const finish = (end?: maplibregl.LngLat) => {
      if (!startPt) return
      const e = end ?? lastPt ?? startPt
      let b: [number, number, number, number] = [Math.min(startPt.lng, e.lng), Math.min(startPt.lat, e.lat), Math.max(startPt.lng, e.lng), Math.max(startPt.lat, e.lat)]
      startPt = undefined; lastPt = undefined
      m.dragPan.enable()
      // a box drawn zoomed far in, or a single click, still counts: grow it to at least about 1 km around its centre
      const MIN = 0.01
      if (b[2] - b[0] < MIN || b[3] - b[1] < MIN) {
        const cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2
        const hx = Math.max(b[2] - b[0], MIN) / 2, hy = Math.max(b[3] - b[1], MIN) / 2
        b = [+(cx - hx).toFixed(4), +(cy - hy).toFixed(4), +(cx + hx).toFixed(4), +(cy + hy).toFixed(4)]
      }
      drawn.current?.(b)
    }
    m.on("mouseup", (e) => finish(e.lngLat))
    // released outside the map (over a panel): still finish the box
    window.addEventListener("mouseup", () => { if (startPt) finish() })

    m.once("load", () => {
      ready.current = true
      m.addSource("district", { type: "geojson", data: "/nagpur-district.geojson" })
      m.addLayer({ id: "district", type: "line", source: "district", paint: { "line-color": "#FFFFFF", "line-width": 2.2, "line-opacity": 0.9 } })
      m.addLayer({ id: "district-shadow", type: "line", source: "district", paint: { "line-color": "#0B1F33", "line-width": 4, "line-opacity": 0.35 } }, "district")
      m.addSource("areas", { type: "geojson", data: { type: "FeatureCollection", features: [] } })
      m.addLayer({ id: "areas-fill", type: "fill", source: "areas", paint: { "fill-color": "#00B3FF", "fill-opacity": ["case", ["get", "active"], 0.0, 0.08] } })
      m.addLayer({ id: "areas-line", type: "line", source: "areas", paint: { "line-color": ["case", ["get", "pending"], "#FDD835", "#00B3FF"], "line-width": ["case", ["get", "active"], 3, 2], "line-dasharray": [2, 1.2] } })
      m.addSource("area-labels", { type: "geojson", data: { type: "FeatureCollection", features: [] } })
      m.addLayer({ id: "areas-label", type: "symbol", source: "area-labels", layout: { "text-field": ["get", "label"], "text-font": ["Open Sans Semibold"], "text-size": 12, "text-anchor": "bottom-left", "text-offset": [0.2, -0.3], "text-allow-overlap": true }, paint: { "text-color": "#FFFFFF", "text-halo-color": "#0B1F33", "text-halo-width": 1.6 } })
      m.addSource("draw", { type: "geojson", data: { type: "FeatureCollection", features: [] } })
      m.addLayer({ id: "draw", type: "fill", source: "draw", paint: { "fill-color": "#FDD835", "fill-opacity": 0.18 } })
      m.addLayer({ id: "draw-line", type: "line", source: "draw", paint: { "line-color": "#FDD835", "line-width": 2.5 } })
      m.on("mouseenter", "areas-fill", () => { if (!drawingRef.current) m.getCanvas().style.cursor = "pointer" })
      m.on("mouseleave", "areas-fill", () => { m.getCanvas().style.cursor = "" })
      // one failing step must not stop the rest (it used to leave the photo off the map)
      whenReady.current.splice(0).forEach((f) => { try { f() } catch (e) { console.warn("map setup", e) } })
    })

    // without a Mapbox token, the district context is live Sentinel-2 true colour from Planetary Computer
    if (!MAPBOX_TOKEN) {
      api.basemap().then((b) => onReady(() => {
        if (m.getSource("context")) return
        m.addSource("context", { type: "raster", tiles: [`${API}/api/context/tiles/{z}/{x}/{y}.png`], tileSize: 256, minzoom: b.minzoom, maxzoom: 13, bounds: b.district_bbox as [number, number, number, number], attribution: b.source })
        m.addLayer({ id: "context", type: "raster", source: "context", paint: { "raster-opacity": 0.95 } }, m.getLayer("scene") ? "scene" : "district-shadow")
      })).catch(() => { /* offline: the street map stays */ })
    }

    map.current = m
    if (mapRef) mapRef.current = m
    return () => {
      // React dev mode mounts twice: drop work queued for this map so it never runs on the removed one
      ready.current = false
      whenReady.current = []
      m.remove()
    }
  }, [])

  React.useEffect(() => {
    const m = map.current
    if (!m) return
    m.getCanvas().style.cursor = drawing ? "crosshair" : ""
    if (!drawing) onReady(() => (m.getSource("draw") as maplibregl.GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features: [] }))
  }, [drawing])

  React.useEffect(() => {
    const m = map.current
    if (!m) return
    onReady(() => {
      const src = m.getSource("draw") as maplibregl.GeoJSONSource | undefined
      if (!src) return
      if (proposal) {
        src.setData({ type: "Feature", properties: {}, geometry: box(proposal) })
        m.fitBounds(proposal as [number, number, number, number], { padding: 80, duration: 800, maxZoom: 14 })
      } else if (!drawing) src.setData({ type: "FeatureCollection", features: [] })
    })
  }, [proposal?.join(",")])

  React.useEffect(() => {
    const m = map.current
    if (!m) return
    const apply = () => {
      for (const l of m.getStyle().layers.filter((x) => x.id.startsWith("img-"))) m.removeLayer(l.id)
      for (const s of Object.keys(m.getStyle().sources).filter((x) => x.startsWith("img-"))) m.removeSource(s)
      for (const im of images ?? []) {
        const [w, s, e, n] = im.bounds
        m.addSource(`img-${im.id}`, { type: "image", url: im.url, coordinates: [[w, n], [e, n], [e, s], [w, s]] })
        m.addLayer({ id: `img-${im.id}`, type: "raster", source: `img-${im.id}`, paint: { "raster-opacity": im.opacity ?? 1, "raster-resampling": "nearest" } }, below(m))
      }
    }
    onReady(apply)
  }, [JSON.stringify(images)])

  // keep two maps in lock-step for the side-by-side RGB vs spectral view
  React.useEffect(() => {
    const a = map.current, b = syncWith?.current
    if (!a || !b) return
    let busy = false
    const follow = (src: maplibregl.Map, dst: maplibregl.Map) => () => {
      if (busy) return
      busy = true
      dst.jumpTo({ center: src.getCenter(), zoom: src.getZoom() })
      busy = false
    }
    const fa = follow(a, b), fb = follow(b, a)
    a.on("move", fa); b.on("move", fb)
    return () => { a.off("move", fa); b.off("move", fb) }
  }, [syncWith?.current])

  // the layers SPECTRA computed sit between the base map and the outlines
  const below = (m: maplibregl.Map) => (m.getLayer("district-shadow") ? "district-shadow" : undefined)

  React.useEffect(() => {
    const m = map.current
    if (!m || !scene) return
    const apply = () => {
      if (m.getLayer("scene")) m.removeLayer("scene")
      if (m.getSource("scene")) m.removeSource("scene")
      if (!scene.layers.includes(layer)) return
      const [x0, y0, x1, y1] = scene.bbox
      m.addSource("scene", { type: "raster", tiles: [tileUrl(scene.scene_id, layer)], tileSize: 256, bounds: [x0, y0, x1, y1] })
      m.addLayer({ id: "scene", type: "raster", source: "scene", paint: { "raster-opacity": opacity, "raster-resampling": ["rgb", "falsecolor", "swir"].includes(layer) ? "linear" : "nearest" } }, below(m))
      if (m.getLayer("overlay")) m.moveLayer("overlay", below(m)) // overlays always stay above the base layer
    }
    onReady(apply)
  }, [scene?.scene_id, layer, scene?.layers.length])

  React.useEffect(() => {
    const m = map.current
    if (!m || !scene) return
    const apply = () => {
      if (m.getLayer("overlay")) m.removeLayer("overlay")
      if (m.getSource("overlay")) m.removeSource("overlay")
      if (!overlay || !scene.layers.includes(overlay)) return
      const [x0, y0, x1, y1] = scene.bbox
      m.addSource("overlay", { type: "raster", tiles: [tileUrl(scene.scene_id, overlay)], tileSize: 256, bounds: [x0, y0, x1, y1] })
      m.addLayer({ id: "overlay", type: "raster", source: "overlay", paint: { "raster-opacity": overlayOpacity, "raster-resampling": "nearest" } }, below(m))
    }
    onReady(apply)
  }, [scene?.scene_id, overlay, scene?.layers.length, layer])

  React.useEffect(() => {
    const m = map.current
    if (m?.getLayer("overlay")) m.setPaintProperty("overlay", "raster-opacity", overlayOpacity)
  }, [overlayOpacity])

  // the analysis areas, plus the current scene when no area list is given
  React.useEffect(() => {
    const m = map.current
    if (!m) return
    const list: { id: string; name: string; bbox: number[]; pending?: boolean }[] = areas ?? (scene ? [{ id: scene.scene_id, name: "Satellite photo", bbox: scene.bbox }] : [])
    const data: any = {
      type: "FeatureCollection",
      features: list.map((a) => ({ type: "Feature", properties: { id: a.id, label: a.pending ? `${a.name} (downloading)` : a.name, pending: !!a.pending, active: a.id === activeArea }, geometry: box(a.bbox) })),
    }
    const labels: any = { type: "FeatureCollection", features: data.features.map((f: any, i: number) => ({ type: "Feature", properties: f.properties, geometry: { type: "Point", coordinates: [list[i].bbox[0], list[i].bbox[3]] } })) }
    onReady(() => {
      (m.getSource("areas") as maplibregl.GeoJSONSource | undefined)?.setData(data)
      ;(m.getSource("area-labels") as maplibregl.GeoJSONSource | undefined)?.setData(labels)
    })
  }, [JSON.stringify(areas?.map((a) => [a.id, a.pending, a.name])), activeArea, scene?.scene_id])

  React.useEffect(() => {
    const m = map.current
    if (!m || !scene || start !== "scene") return
    onReady(() => m.fitBounds(scene.bbox as [number, number, number, number], { padding: 24, duration: 0 }))
  }, [scene?.scene_id])

  React.useEffect(() => {
    const m = map.current
    if (!m) return
    if (m.getLayer("scene")) m.setPaintProperty("scene", "raster-opacity", opacity)
  }, [opacity])

  React.useEffect(() => {
    if (!map.current || !marker) return
    pin.current ??= new maplibregl.Marker({ color: "#0066B3" })
    pin.current.setLngLat(marker).addTo(map.current)
  }, [marker?.[0], marker?.[1]])

  return <div ref={el} className={`sp-map-crosshair h-full w-full overflow-hidden rounded-(--radius-card) ${className ?? ""}`} />
}
