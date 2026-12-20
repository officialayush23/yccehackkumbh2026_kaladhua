import * as React from "react"
import { CrosshairIcon, LoaderIcon, LocateFixedIcon, SearchIcon, SquareDashedIcon, XIcon } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { api, type Area } from "@/lib/api"
import type { SectorId } from "@/lib/sectors"
import { addWatch, bboxKm, myLocation, searchPlaces, squareAround, type Place } from "@/lib/watch"

export const MONITOR: Record<SectorId, { id: string; label: string; note?: string }[]> = {
  crops: [
    { id: "stress", label: "Crop stress" },
    { id: "chlorophyll", label: "Chlorophyll" },
    { id: "leaf_water", label: "Leaf water" },
    { id: "growth_stage", label: "Growth stage" },
    { id: "weak_patches", label: "Weak patches", note: "Low chlorophyll with normal water points to nutrients, pests or disease. A satellite cannot name the disease: someone has to look." },
  ],
  water: [
    { id: "algae", label: "Algae bloom risk" },
    { id: "mud", label: "Muddiness" },
    { id: "weed", label: "Floating weed" },
    { id: "extent", label: "Shrinking water" },
  ],
  methane: [
    { id: "plumes", label: "Plumes on EMIT passes" },
    { id: "rate", label: "Emission rate (with wind)" },
    { id: "regional", label: "Regional methane (Sentinel-5P)" },
  ],
}

export type Method = "search" | "location" | "draw" | "click"

type Props = {
  sector: SectorId
  sessionId: string
  /** pre-filled from an agent form */
  initial?: { method?: Method; monitor?: string[]; place?: string   /** farmer: start with a 1 km box around the place */
  small?: boolean
  /** filled with a function that confirms the yellow box, for the analyst */
  confirmRef?: React.MutableRefObject<(() => boolean) | null>
}
  proposal?: number[]
  setProposal: (b?: number[]) => void
  drawing: boolean
  setDrawing: (on: boolean) => void
  onAdded: (areaId: string) => void
  onClose: () => void
  /** areas already downloaded on this machine: watch one without downloading again */
  existing?: Area[]
}

/** Tell SPECTRA where to look: search a place, use my location, draw a box or click the map; then what to watch there. */
export function AreaPicker({ sector, sessionId, initial, proposal, setProposal, drawing, setDrawing, onAdded, onClose, existing, small, confirmRef }: Props) {
  const [q, setQ] = React.useState(initial?.place ?? "")
  const [results, setResults] = React.useState<Place[]>()
  const [busy, setBusy] = React.useState<string>()
  const [name, setName] = React.useState("")
  const [monitor, setMonitor] = React.useState<string[]>(initial?.monitor?.length ? initial.monitor : MONITOR[sector].slice(0, 2).map((m) => m.id))
  // a farmer watches one farm: 1 km around it; officers and lakes cells start with 6 km
  const [size, setSize] = React.useState(small ? 1 : 6)
  const [dates, setDates] = React.useState(6)

  React.useEffect(() => {
    if (initial?.method === "draw") setDrawing(true)
    if (initial?.method === "location") locate()
    if (initial?.method === "search" && initial.place) search(initial.place, true)
  }, [])

  async function search(text = q, pickFirst = false) {
    if (!text.trim()) return
    setBusy("search")
    try {
      const found = await searchPlaces(text)
      // asked for by name in the chat: mark the best match on the map at once; the other matches stay listed to switch
      if (pickFirst && found.length) { choose(found[0]); setResults(found.length > 1 ? found.slice(1) : undefined) }
      else setResults(found)
    } catch (e: any) { toast.error(e.message) } finally { setBusy(undefined) }
  }

  async function locate() {
    setBusy("location")
    try {
      const [lon, lat] = await myLocation()
      setProposal(squareAround(lon, lat, size)); setName((n) => n || "Around my location")
    } catch (e: any) { toast.error(`${e.message}. Search for the place or draw a box instead.`) } finally { setBusy(undefined) }
  }

  function choose(p: Place) {
    const b = !small && p.bbox && p.bbox[2] - p.bbox[0] > 0.01 && p.bbox[2] - p.bbox[0] < 0.25 && p.bbox[3] - p.bbox[1] < 0.25 ? p.bbox : squareAround(p.lon, p.lat, size)
    setProposal(b.map((v) => +v.toFixed(4))); setName(p.name); setResults(undefined)
  }

  // the analyst can confirm the yellow box ("ok", "yes", the chat's Watch button)
  if (confirmRef) confirmRef.current = () => { if (!proposal || busy === "add") return false; confirm(); return true }

  async function confirm() {
    if (!proposal) return
    setBusy("add")
    try {
      const a = await api.addArea({ name: name.trim() || "My area", bbox: proposal, dates })
      await addWatch({ session_id: sessionId, sector, kind: "area", name: a.name, bbox: a.bbox, monitor, source: drawing ? "drawn" : results ? "search" : "picked", area_id: a.id })
        .catch((e) => toast.warning(`Area is downloading, but it was not saved to your account: ${e.message}`))
      toast.success(`Downloading ${dates} satellite passes for ${a.name}. You can keep working; it appears on the map when ready.`)
      setProposal(undefined); setDrawing(false)
      onAdded(a.id)
    } catch (e: any) { toast.error(e.message) } finally { setBusy(undefined) }
  }

  async function watchExisting(a: Area) {
    setBusy(`have:${a.id}`)
    try {
      await addWatch({ session_id: sessionId, sector, kind: "area", name: a.name, bbox: a.bbox, monitor, source: "picked", area_id: a.id })
      toast.success(`Watching ${a.name}: ${a.dates.length} passes already on this machine, nothing to download.`)
      setProposal(undefined); setDrawing(false)
      onAdded(a.id)
    } catch (e: any) { toast.error(`Could not save the place: ${e.message}`) } finally { setBusy(undefined) }
  }

  const km = proposal ? bboxKm(proposal) : undefined
  return (
    <section className="flex flex-col gap-3 rounded-2xl border border-line bg-card p-5">
      <div className="flex items-center">
        <span className="text-[11.5px] font-medium text-ink-3 uppercase">Add a place to watch</span>
        <button onClick={() => { setProposal(undefined); setDrawing(false); onClose() }} className="ml-auto rounded-full p-1 hover:bg-(--soft)" aria-label="Close"><XIcon className="size-4" /></button>
      </div>

      <div className="flex flex-col gap-1.5">
        <span className="text-[13px] font-medium">1. Where? <span className="font-normal text-ink-3">Find a real place, or draw a box. You name it in step 3.</span></span>
        <form onSubmit={(e) => { e.preventDefault(); search() }} className="flex gap-1.5">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a real place: village, taluka, lake" className="h-9 flex-1 rounded-full bg-(--soft) px-3.5 text-[13px] outline-none" />
          <Button type="submit" size="sm" variant="outline" disabled={busy === "search"}>{busy === "search" ? <LoaderIcon className="animate-spin" /> : <SearchIcon />}Search</Button>
        </form>
        {results ? (
          <div className="flex flex-col gap-1">
            {results.length === 0 ? <span className="text-[12.5px] text-ink-3">No place called that inside Nagpur district. To use your own name, draw a box instead and type the name in step 3.</span> : results.map((p, i) => (
              <button key={i} onClick={() => choose(p)} className="flex flex-col rounded-xl bg-(--soft) px-3 py-1.5 text-left text-[12.5px] hover:bg-(--line)">
                <b className="font-medium">{p.name}</b><span className="truncate text-ink-3">{p.detail}</span>
              </button>
            ))}
          </div>
        ) : null}
        <div className="flex flex-wrap gap-1.5">
          <Button size="sm" variant="outline" onClick={locate} disabled={busy === "location"}>{busy === "location" ? <LoaderIcon className="animate-spin" /> : <LocateFixedIcon />}My location</Button>
          <Button size="sm" variant={drawing ? "default" : "outline"} onClick={() => setDrawing(!drawing)}><SquareDashedIcon />{drawing ? "Drag a box on the map…" : "Draw a box"}</Button>
          <span className="flex items-center gap-1 text-[12px] text-ink-3"><CrosshairIcon className="size-3.5" />or click the map outside the blue boxes</span>
        </div>
      </div>

      {existing?.length ? (
        <div className="flex flex-col gap-1.5">
          <span className="text-[12.5px] text-ink-2">Or watch an area that is already downloaded (no wait):</span>
          <div className="flex flex-wrap gap-1.5">
            {existing.map((a) => (
              <Button key={a.id} size="sm" variant="outline" disabled={!monitor.length || busy === `have:${a.id}`} onClick={() => watchExisting(a)}>
                {busy === `have:${a.id}` ? <LoaderIcon className="animate-spin" /> : null}{a.name} · {a.dates.length} passes
              </Button>
            ))}
          </div>
        </div>
      ) : null}

      <div className="flex flex-col gap-1.5">
        <span className="text-[13px] font-medium">2. What should SPECTRA watch there?</span>
        <div className="flex flex-wrap gap-1.5">
          {MONITOR[sector].map((m) => (
            <button key={m.id} title={m.note} onClick={() => setMonitor((x) => (x.includes(m.id) ? x.filter((y) => y !== m.id) : [...x, m.id]))}
              className={`h-8 rounded-full px-3 text-[12.5px] ${monitor.includes(m.id) ? "bg-foreground text-background" : "bg-(--soft) text-ink-2"}`}>{m.label}</button>
          ))}
        </div>
        {monitor.includes("weak_patches") ? <span className="text-[12px] text-ink-3">{MONITOR.crops.find((m) => m.id === "weak_patches")!.note}</span> : null}
      </div>

      {proposal ? (
        <div className="flex flex-col gap-2 rounded-xl bg-(--soft) p-3">
          <span className="text-[13px] font-medium">3. Confirm</span>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name for this place, e.g. testsite2" className="h-9 rounded-full bg-card px-3.5 text-[13px] outline-none" />
          <span className="text-[12px] text-ink-2">Box {km?.[0]} × {km?.[1]} km (yellow on the map). SPECTRA downloads the {dates} clearest Sentinel-2 passes of the last 90 days for it in the background, about 1 to 2 minutes per pass.</span>
          <div className="flex flex-wrap items-center gap-2 text-[12px] text-ink-2">
            {sector === "methane" ? null : <label className="flex items-center gap-1.5">Passes <select value={dates} onChange={(e) => setDates(+e.target.value)} className="rounded-full bg-card px-2 py-1">{[4, 6, 8, 10].map((n) => <option key={n}>{n}</option>)}</select></label>}
            {!drawing ? <label className="flex items-center gap-1.5">Box size <select value={size} onChange={(e) => { const s = +e.target.value; setSize(s); const cx = (proposal[0] + proposal[2]) / 2, cy = (proposal[1] + proposal[3]) / 2; setProposal(squareAround(cx, cy, s)) }} className="rounded-full bg-card px-2 py-1">{[1, 2, 4, 6, 10, 15, 20].map((n) => <option key={n} value={n}>{n} km</option>)}</select></label> : null}
          </div>
          <div className="flex gap-2">
            <Button onClick={confirm} disabled={busy === "add" || !monitor.length}>{busy === "add" ? <LoaderIcon className="animate-spin" /> : null}Watch this place</Button>
            <Button variant="outline" onClick={() => setProposal(undefined)}>Pick again</Button>
          </div>
          {sector === "methane" ? <span className="text-[12px] text-ink-3">Methane needs NASA EMIT passes, which are occasional. SPECTRA downloads Sentinel-2 for context now and checks the EMIT archive for this box.</span> : null}
        </div>
      ) : null}
    </section>
  )
}
