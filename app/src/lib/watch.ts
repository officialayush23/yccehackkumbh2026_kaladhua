import { supabase } from "@/lib/supabase"
import { MAPBOX_TOKEN, DISTRICT_BBOX } from "@/components/map-view"
import type { SectorId } from "@/lib/sectors"

export type WatchItem = {
  id: string; session_id: string | null; sector: SectorId; kind: "area" | "field" | "lake" | "site"; name: string
  bbox: number[]; monitor: string[]; source: string; area_id: string | null; created_at: string
}

const COLS = "id, session_id, sector, kind, name, bbox, monitor, source, area_id, created_at"

const wkt = (b: number[]) => `SRID=4326;POLYGON((${b[0]} ${b[1]},${b[2]} ${b[1]},${b[2]} ${b[3]},${b[0]} ${b[3]},${b[0]} ${b[1]}))`

export async function listWatch(sector?: SectorId): Promise<WatchItem[]> {
  let q = supabase.from("watch_items").select(COLS).order("created_at", { ascending: false })
  if (sector) q = q.eq("sector", sector)
  const { data, error } = await q
  if (error) throw new Error(error.message)
  return (data ?? []) as WatchItem[]
}

export async function addWatch(w: Omit<WatchItem, "id" | "created_at">): Promise<WatchItem> {
  const { data: u } = await supabase.auth.getUser()
  if (!u.user) throw new Error("not signed in")
  const { data, error } = await supabase.from("watch_items").insert({ ...w, user_id: u.user.id, geom: wkt(w.bbox) }).select(COLS).single()
  if (error) throw new Error(error.message)
  return data as WatchItem
}

export async function deleteWatch(id: string) {
  const { error } = await supabase.from("watch_items").delete().eq("id", id)
  if (error) throw new Error(error.message)
}

export type Place = { name: string; detail: string; lon: number; lat: number; bbox?: number[] }

/** Place search inside Nagpur district: Mapbox when a token is set, otherwise OpenStreetMap Nominatim. */
export async function searchPlaces(q: string): Promise<Place[]> {
  const [x0, y0, x1, y1] = DISTRICT_BBOX
  if (MAPBOX_TOKEN) {
    // Mapbox first; if it fails or finds nothing, fall through to OpenStreetMap so a search never dead-ends
    try {
      const u = new URL("https://api.mapbox.com/search/geocode/v6/forward")
      u.search = new URLSearchParams({ q, access_token: MAPBOX_TOKEN, country: "in", proximity: "79.09,21.15", bbox: `${x0},${y0},${x1},${y1}`, limit: "6", language: "en" }).toString()
      const r = await fetch(u)
      if (r.ok) {
        const j = await r.json()
        const out = (j.features ?? []).map((f: any) => ({
          name: f.properties?.name ?? q, detail: f.properties?.place_formatted ?? "", lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1],
          bbox: f.properties?.bbox,
        }))
        if (out.length) return out
      }
    } catch { /* blocked or offline: use OpenStreetMap below */ }
  }
  const u = new URL("https://nominatim.openstreetmap.org/search")
  u.search = new URLSearchParams({ q, format: "jsonv2", viewbox: `${x0},${y1},${x1},${y0}`, bounded: "1", limit: "6", countrycodes: "in" }).toString()
  const r = await fetch(u, { headers: { "Accept-Language": "en" } })
  if (!r.ok) throw new Error(`place search failed (${r.status})`)
  return ((await r.json()) as any[]).map((p) => ({
    name: p.name || p.display_name.split(",")[0], detail: p.display_name, lon: Number(p.lon), lat: Number(p.lat),
    bbox: p.boundingbox ? [Number(p.boundingbox[2]), Number(p.boundingbox[0]), Number(p.boundingbox[3]), Number(p.boundingbox[1])] : undefined,
  }))
}

/** A square around a point, `km` on a side (Nagpur latitude: 1 deg lon ~ 104 km, 1 deg lat ~ 111 km). */
export const squareAround = (lon: number, lat: number, km = 6): [number, number, number, number] => {
  const dx = km / 2 / 104, dy = km / 2 / 111
  return [+(lon - dx).toFixed(4), +(lat - dy).toFixed(4), +(lon + dx).toFixed(4), +(lat + dy).toFixed(4)]
}

export const bboxKm = (b: number[]) => [((b[2] - b[0]) * 104).toFixed(1), ((b[3] - b[1]) * 111).toFixed(1)]

export function myLocation(): Promise<[number, number]> {
  return new Promise((ok, fail) => {
    if (!("geolocation" in navigator)) return fail(new Error("location is not available in this window"))
    navigator.geolocation.getCurrentPosition((p) => ok([p.coords.longitude, p.coords.latitude]),
      (e) => fail(new Error(e.code === 1 ? "location permission was refused (Windows Settings → Privacy → Location)" : "could not read your location")),
      { enableHighAccuracy: true, timeout: 10000 })
  })
}
