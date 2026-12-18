import maplibregl from "maplibre-gl"
import "maplibre-gl/dist/maplibre-gl.css"
import * as React from "react"
import { tileUrl, type SceneSummary } from "@/lib/api"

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
}

export const BASE: maplibregl.StyleSpecification = {
  version: 8,
  sources: { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, attribution: "© OpenStreetMap contributors" } },
  layers: [{ id: "osm", type: "raster", source: "osm", paint: { "raster-saturation": -0.9, "raster-opacity": 0.55 } }],
}

export function MapView({ scene, layer, onPick, marker, syncWith, mapRef, className, opacity = 1, overlay, overlayOpacity = 0.75 }: Props) {
  const el = React.useRef<HTMLDivElement>(null)
  const map = React.useRef<maplibregl.Map | undefined>(undefined)
  const pin = React.useRef<maplibregl.Marker | undefined>(undefined)
  const pick = React.useRef(onPick)
  // isStyleLoaded() is false while tiles load, and "load" fires only once: queue work until the first load instead
  const ready = React.useRef(false)
  const whenReady = React.useRef<(() => void)[]>([])
  const onReady = (f: () => void) => (ready.current ? f() : whenReady.current.push(f))
  pick.current = onPick

  React.useEffect(() => {
    const m = new maplibregl.Map({ container: el.current!, style: BASE, center: [79.09, 21.15], zoom: 10, attributionControl: { compact: true } })
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right")
    m.on("click", (e) => pick.current?.(e.lngLat.lng, e.lngLat.lat))
    m.once("load", () => {
      ready.current = true
      // one failing step must not stop the rest (it used to leave the photo off the map)
      whenReady.current.splice(0).forEach((f) => { try { f() } catch (e) { console.warn("map setup", e) } })
    })
    map.current = m
    if (mapRef) mapRef.current = m
    return () => {
      // React dev mode mounts twice: drop work queued for this map so it never runs on the removed one
      ready.current = false
      whenReady.current = []
      m.remove()
    }
  }, [])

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

  React.useEffect(() => {
    const m = map.current
    if (!m || !scene) return
    const apply = () => {
      if (m.getLayer("scene")) m.removeLayer("scene")
      if (m.getSource("scene")) m.removeSource("scene")
      if (!scene.layers.includes(layer)) return
      const [x0, y0, x1, y1] = scene.bbox
      m.addSource("scene", { type: "raster", tiles: [tileUrl(scene.scene_id, layer)], tileSize: 256, bounds: [x0, y0, x1, y1] })
      m.addLayer({ id: "scene", type: "raster", source: "scene", paint: { "raster-opacity": opacity, "raster-resampling": ["rgb", "falsecolor", "swir"].includes(layer) ? "linear" : "nearest" } })
      if (m.getLayer("overlay")) m.moveLayer("overlay") // overlays always stay above the base layer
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
      m.addLayer({ id: "overlay", type: "raster", source: "overlay", paint: { "raster-opacity": overlayOpacity, "raster-resampling": "nearest" } })
    }
    onReady(apply)
  }, [scene?.scene_id, overlay, scene?.layers.length, layer])

  React.useEffect(() => {
    const m = map.current
    if (m?.getLayer("overlay")) m.setPaintProperty("overlay", "raster-opacity", overlayOpacity)
  }, [overlayOpacity])

  React.useEffect(() => {
    const m = map.current
    if (!m || !scene) return
    const draw = () => {
      const [x0, y0, x1, y1] = scene.bbox
      const data: any = { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]] } }
      const src = m.getSource("footprint") as maplibregl.GeoJSONSource | undefined
      if (src) src.setData(data)
      else {
        m.addSource("footprint", { type: "geojson", data })
        m.addLayer({ id: "footprint", type: "line", source: "footprint", paint: { "line-color": "#0066B3", "line-width": 2, "line-dasharray": [2, 1.5] } })
      }
      m.moveLayer("footprint")
    }
    onReady(draw)
  }, [scene?.scene_id])

  React.useEffect(() => {
    const m = map.current
    if (!m || !scene) return
    const fit = () => m.fitBounds(scene.bbox as [number, number, number, number], { padding: 24, duration: 0 })
    onReady(fit)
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
