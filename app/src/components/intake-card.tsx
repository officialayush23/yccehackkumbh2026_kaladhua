import * as React from "react"
import { LocateFixedIcon, MousePointerClickIcon, SearchIcon, SquareDashedIcon } from "lucide-react"
import { MONITOR, type Method } from "@/components/area-picker"
import type { ChatCard } from "@/lib/api"

type Intake = Extract<ChatCard, { type: "intake" }>

/** The analyst's question as a form: tick what to watch, choose how to give the place. */
export function IntakeCard({ c, onSubmit }: { c: Intake; onSubmit: (x: { method?: Method; monitor: string[]; place?: string }) => void }) {
  const opts = MONITOR[c.sector] ?? []
  const [monitor, setMonitor] = React.useState<string[]>(c.monitor.length ? c.monitor : opts.slice(0, 2).map((o) => o.id))
  const [place, setPlace] = React.useState(c.place ?? "")
  const go = (method: Method) => onSubmit({ method, monitor, place: method === "search" ? place : undefined })
  return (
    <div className="flex flex-col gap-2.5 rounded-2xl border border-line bg-card p-3.5">
      <span className="text-[13px] font-medium">{c.question}</span>
      <div className="flex flex-wrap gap-1.5">
        {opts.map((o) => (
          <button key={o.id} title={o.note} onClick={() => setMonitor((x) => (x.includes(o.id) ? x.filter((y) => y !== o.id) : [...x, o.id]))}
            className={`h-7 rounded-full px-2.5 text-[12px] ${monitor.includes(o.id) ? "bg-foreground text-background" : "bg-(--soft) text-ink-2"}`}>{o.label}</button>
        ))}
      </div>
      <form onSubmit={(e) => { e.preventDefault(); if (place.trim()) go("search") }} className="flex gap-1.5">
        <input value={place} onChange={(e) => setPlace(e.target.value)} placeholder="Village, lake, taluka…" className="h-8 min-w-0 flex-1 rounded-full bg-(--soft) px-3 text-[12.5px] outline-none" />
        <button type="submit" disabled={!place.trim()} className="flex h-8 items-center gap-1 rounded-full bg-foreground px-3 text-[12px] text-background disabled:opacity-40"><SearchIcon className="size-3.5" />Find</button>
      </form>
      <div className="flex flex-wrap gap-1.5 text-[12px]">
        <button onClick={() => go("location")} className="flex h-7 items-center gap-1 rounded-full bg-(--soft) px-2.5 hover:bg-(--line)"><LocateFixedIcon className="size-3.5" />My location</button>
        <button onClick={() => go("draw")} className="flex h-7 items-center gap-1 rounded-full bg-(--soft) px-2.5 hover:bg-(--line)"><SquareDashedIcon className="size-3.5" />Draw on the map</button>
        <button onClick={() => go("click")} className="flex h-7 items-center gap-1 rounded-full bg-(--soft) px-2.5 hover:bg-(--line)"><MousePointerClickIcon className="size-3.5" />Click the map</button>
      </div>
    </div>
  )
}
