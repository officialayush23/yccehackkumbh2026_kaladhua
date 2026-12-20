import * as React from "react"
import { ArrowUpIcon, GripHorizontalIcon, MinusIcon, SparklesIcon } from "lucide-react"
import { Link } from "react-router-dom"
import { api, type Brief, type ChatAction, type ChatCard, type Ch4RecordBrief, type ChatResponse } from "@/lib/api"
import { sessionMessages } from "@/lib/sessions"
import { CardView, RunView } from "@/pages/workspace"
import { IntakeCard } from "@/components/intake-card"
import type { Method } from "@/components/area-picker"

type Msg = { role: "user" | "agent"; text: string; cards?: ChatCard[]; intent?: string; router?: string; ms?: number; runId?: string }

type Props = {
  sessionId: string
  context: { scene_id?: string; sector: string; persona: string; goal?: string | null; point?: [number, number] }
  asks: string[]
  /** map actions from a reply: change date or layer, fly, pick a pixel */
  onActions: (r: ChatResponse) => void
  onScene: (id: string) => void
  onFly: (lon: number, lat: number) => void
  onOpenBrief: (b: Brief) => void
  /** a background task was started from the chat */
  onTask: (id: string) => void
  /** the person answered the "where and what to watch" form */
  onIntake?: (x: { method?: Method; monitor: string[]; place?: string }) => void
  /** the yellow box waiting to be watched, as [width km, height km], or null */
  pendingPlace?: string[] | null
  /** confirm the yellow box; false when there is none */
  onConfirmPlace?: () => boolean
}

// "ok", "yes", "added", "go ahead", "haan": the person agrees to watch the marked place
const CONFIRM = /^\s*(ok|okay|yes|yep|yeah|sure|added|add( it)?|confirm(ed)?|go( ahead)?|start( it)?|do it|watch( it| this( place)?)?|haan|ha|hoy|chalo|theek hai)\s*[.!]*\s*$/i

const STORE = "spectra.analyst.box"

const LC: Record<string, string> = { tree: "#2E7D32", shrub: "#9E9D24", grass: "#C0CA33", cropland: "#F9A825", built_up: "#E53935", bare: "#A1887F", water: "#1E88E5", wetland: "#26A69A", mangroves: "#00897B", moss: "#BDBDBD", snow: "#ECEFF1" }

function SmallCard({ c, onFly }: { c: ChatCard; onFly: (lon: number, lat: number) => void }) {
  if (c.type === "lakes") return (
    <div className="flex flex-col gap-1.5 rounded-2xl bg-(--soft) p-3 text-[12.5px]">
      <span className="text-[11px] font-medium text-ink-3 uppercase">Lakes ranked · {c.date}</span>
      {c.lakes.map((l, i) => (
        <button key={l.name} onClick={() => onFly(l.lon, l.lat)} className="flex items-center gap-2 rounded-xl bg-card px-2.5 py-1.5 text-left hover:bg-(--line)">
          <span className="w-4 text-ink-3">{i + 1}</span><b className="flex-1 truncate font-medium">{l.name}</b><span className="text-ink-2">algae {l.algae} · weed {l.weed_pct}%</span>
        </button>
      ))}
    </div>
  )
  if (c.type === "landcover") return (
    <div className="flex flex-col gap-1.5 rounded-2xl bg-(--soft) p-3 text-[12.5px]">
      <span className="text-[11px] font-medium text-ink-3 uppercase">Land cover · {c.date}</span>
      <div className="flex h-3 overflow-hidden rounded-full">{c.classes.map((r) => <div key={r.class} style={{ width: `${r.pct}%`, background: LC[r.class] ?? "#999" }} title={`${r.class} ${r.pct}%`} />)}</div>
      {c.classes.slice(0, 6).map((r) => <span key={r.class} className="flex items-center gap-2"><span className="size-2.5 rounded-sm" style={{ background: LC[r.class] ?? "#999" }} />{r.class.replace("_", " ")} <span className="ml-auto tabular-nums text-ink-2">{r.ha.toLocaleString()} ha · {r.pct}%</span></span>)}
      <span className="text-[11px] text-ink-3">{c.source}</span>
    </div>
  )
  if (c.type === "capabilities") return <div className="rounded-2xl bg-(--soft) p-3 text-[12.5px] text-ink-2">{c.can}</div>
  if (c.type === "ch4_records") {
    const row = (r: Ch4RecordBrief) => (
      <button key={r.id} onClick={() => onFly(r.centroid[0], r.centroid[1])} className="flex items-center gap-2 rounded-xl bg-card px-2.5 py-1.5 text-left hover:bg-(--line)">
        <span className={`rounded-full px-1.5 py-0.5 text-[10.5px] font-medium ${r.status === "confirmed" ? "bg-fail-muted text-fail" : "bg-(--soft) text-ink-2"}`}>{r.status}</span>
        <span className="tabular-nums">{r.date}</span>
        <span className="ml-auto tabular-nums text-ink-2">{r.max_ppm_m != null ? `${Math.round(r.max_ppm_m)} ppm·m` : ""}{r.overlaps_nasa_plume ? " · NASA plume" : ""}{r.nasa_estimate?.[0]?.emission_kg_h != null ? ` · NASA: ${Math.round(r.nasa_estimate[0].emission_kg_h)} kg/h` : ""}</span>
      </button>
    )
    return (
      <div className="flex flex-col gap-1.5 rounded-2xl bg-(--soft) p-3 text-[12.5px]">
        <span className="text-[11px] font-medium text-ink-3 uppercase">Methane plume records · {c.method}</span>
        {c.area ? <span className="text-ink-2">{c.area.name}: {c.area.passes} pass(es) scored, {c.area.confirmed} confirmed, {c.area.candidates} to review</span> : null}
        {c.area?.records.slice(0, 5).map(row)}
        {c.regions.filter((g) => g.passes).map((g) => (
          <div key={g.region} className="flex flex-col gap-1">
            <span className="mt-1 font-medium capitalize">{g.region}: {g.confirmed} confirmed · {g.candidates} to review · {g.passes} passes</span>
            {g.top.map(row)}
          </div>
        ))}
        <span className="text-[11px] text-ink-3">{c.rule}. <Link to="/methane" className="text-blue-2">Open all records</Link></span>
      </div>
    )
  }
  return null
}

/**
 * The analyst floats above every screen of a session: drag it by its bar, resize it from the corner, fold it to a pill.
 * Investigations it starts run as background tasks, so the person keeps working while they run.
 */
export function FloatingAnalyst({ sessionId, context, asks, onActions, onScene, onFly, onOpenBrief, onTask, onIntake, pendingPlace, onConfirmPlace }: Props) {
  const [open, setOpen] = React.useState(true)
  const [box, setBox] = React.useState(() => {
    try { return JSON.parse(localStorage.getItem(STORE) ?? "") as { x: number; y: number; w: number; h: number } } catch { /* first time */ }
    return { x: window.innerWidth - 424, y: Math.max(90, window.innerHeight - 560), w: 400, h: 480 }
  })
  const [msgs, setMsgs] = React.useState<Msg[]>([])
  const [input, setInput] = React.useState("")
  const [busy, setBusy] = React.useState(false)
  const list = React.useRef<HTMLDivElement>(null)
  const panel = React.useRef<HTMLDivElement>(null)
  const ctxRef = React.useRef(context); ctxRef.current = context

  React.useEffect(() => { try { localStorage.setItem(STORE, JSON.stringify(box)) } catch { /* storage off */ } }, [box])
  React.useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" }) }, [msgs, open])

  // this session's conversation, from Supabase; a new session gets a greeting shaped by the role
  const loaded = React.useRef<string | undefined>(undefined)
  React.useEffect(() => {
    if (loaded.current === sessionId) return
    loaded.current = sessionId
    setMsgs([])
    sessionMessages(sessionId).then((m) => {
      // keep anything sent while the history was loading (otherwise a fresh question and its run card vanish)
      if (m.length) setMsgs((cur) => [...m.map((x) => ({ role: x.role, text: x.text, cards: x.cards ?? undefined, intent: x.intent, router: x.router, ms: x.ms })), ...cur])
      else send("hi", true)
    }).catch(() => send("hi", true))
  }, [sessionId])

  // remember the panel size when the person resizes it from the corner
  React.useEffect(() => {
    const el = panel.current
    if (!el || !open) return
    const ro = new ResizeObserver(() => setBox((b) => (Math.abs(b.w - el.offsetWidth) > 2 || Math.abs(b.h - el.offsetHeight) > 2 ? { ...b, w: el.offsetWidth, h: el.offsetHeight } : b)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [open])

  function drag(e: React.PointerEvent) {
    const sx = e.clientX, sy = e.clientY, start = box
    const move = (ev: PointerEvent) => setBox({ ...start,
      x: Math.min(window.innerWidth - 120, Math.max(0, start.x + ev.clientX - sx)),
      y: Math.min(window.innerHeight - 60, Math.max(0, start.y + ev.clientY - sy)) })
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up) }
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up)
  }

  function confirmPlace(userText?: string) {
    if (!onConfirmPlace?.()) return false
    setMsgs((m) => [...m, ...(userText ? [{ role: "user" as const, text: userText }] : []),
      { role: "agent" as const, text: `Started: downloading the satellite passes for the yellow box (${pendingPlace?.[0]} × ${pendingPlace?.[1]} km) in the background. It turns blue on the map when ready; you can keep working.` }])
    setInput("")
    return true
  }

  async function send(text: string, silent = false) {
    if (!text.trim() || busy) return
    if (!silent && pendingPlace && CONFIRM.test(text) && confirmPlace(text)) return
    setBusy(true)
    if (!silent) setMsgs((m) => [...m, { role: "user", text }])
    setInput("")
    try {
      const c = ctxRef.current
      const r = await api.chat(text, sessionId, { ...c }, silent)
      const run = r.actions.find((a) => a.type === "start_investigation") as Extract<ChatAction, { type: "start_investigation" }> | undefined
      let runId: string | undefined
      if (run) { runId = (await api.startInvestigation(run.task, undefined, sessionId)).id; onTask(runId) }
      setMsgs((m) => [...m, { role: "agent", text: r.reply, cards: r.cards, intent: r.intent, router: r.router, ms: r.ms, runId }])
      onActions(r)
      // a place named in words ("watch Butibori", "mark my field near Hingna") or a way chosen in words ("draw", "my location")
      // opens the place form straight away, already searching, instead of asking again
      const intake = !silent ? r.cards?.find((x) => x.type === "intake") as Extract<typeof r.cards[number], { type: "intake" }> | undefined : undefined
      if (intake && onIntake && (intake.place || intake.method)) {
        onIntake({ method: intake.place ? "search" : (intake.method as Method), monitor: intake.monitor, place: intake.place ?? undefined })
      }
    } catch (e: any) {
      setMsgs((m) => [...m, { role: "agent", text: `The engine did not answer (${e.message}). Check that the engine is running; the map and answers keep working from what is loaded.` }])
    } finally { setBusy(false) }
  }

  if (!open) {
    return (
      <button onClick={() => setOpen(true)} className="fixed right-6 bottom-6 z-40 flex h-12 items-center gap-2 rounded-full bg-foreground px-5 text-[14px] text-background shadow-lg">
        <SparklesIcon className="size-4" />Ask the analyst{busy ? " · thinking…" : ""}
      </button>
    )
  }

  return (
    <div ref={panel} className="fixed z-40 flex min-h-[320px] min-w-[340px] flex-col overflow-hidden rounded-(--radius-card) border border-line bg-card shadow-2xl"
      style={{ left: box.x, top: box.y, width: box.w, height: box.h, resize: "both", maxWidth: "90vw", maxHeight: "90vh" }}>
      <div onPointerDown={drag} className="flex cursor-grab items-center gap-2 border-b border-line px-3 py-2.5 select-none active:cursor-grabbing">
        <span className="flex size-7 items-center justify-center rounded-full bg-foreground text-background"><SparklesIcon className="size-3.5" /></span>
        <div className="flex min-w-0 flex-col">
          <span className="text-[13.5px] font-semibold">SPECTRA analyst</span>
          <span className="truncate text-[11px] text-ink-3">Plans with DeepSeek · every number from the engine · saved to this session</span>
        </div>
        <GripHorizontalIcon className="ml-auto size-4 text-ink-3" />
        <button onPointerDown={(e) => e.stopPropagation()} onClick={() => setOpen(false)} aria-label="Fold the analyst" className="flex size-7 items-center justify-center rounded-full hover:bg-(--soft)"><MinusIcon className="size-4" /></button>
      </div>
      <div ref={list} className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-3 py-3">
        {msgs.map((m, i) => (
          <div key={i} className={`flex flex-col gap-2 ${m.role === "user" ? "items-end" : "items-start"}`}>
            <div className={`max-w-[94%] rounded-2xl px-3.5 py-2.5 text-[13.5px] leading-relaxed ${m.role === "user" ? "bg-foreground text-background" : "bg-(--soft)"}`}>{m.text}</div>
            {m.cards?.filter((c) => c.type !== "context").map((c, j) => <div key={j} className="w-full">{c.type === "intake" ? (onIntake ? <IntakeCard c={c} onSubmit={onIntake} /> : null) : c.type === "ch4_records" || c.type === "lakes" || c.type === "landcover" || c.type === "capabilities" ? <SmallCard c={c} onFly={onFly} /> : <CardView c={c} onScene={onScene} onFly={onFly} onOpenBrief={onOpenBrief} />}</div>)}
            {m.runId ? <div className="w-full"><RunView id={m.runId} onBrief={() => {}} /></div> : null}
            {m.role === "agent" && m.intent ? <span className="text-[10.5px] text-ink-3">{m.intent} · {m.router === "llm" ? "DeepSeek router" : "rule router"}{m.ms ? ` · ${(m.ms / 1000).toFixed(1)} s` : ""}</span> : null}
          </div>
        ))}
        {busy ? <span className="text-[12px] text-ink-3">Working on it…</span> : null}
      </div>
      {pendingPlace ? (
        <div className="mx-3 mb-2 flex items-center gap-2 rounded-2xl bg-[#FFF8E1] px-3 py-2 text-[12.5px]">
          <span className="flex-1">Yellow box ready: {pendingPlace[0]} × {pendingPlace[1]} km. Watch it?</span>
          <button onClick={() => confirmPlace()} className="h-8 shrink-0 rounded-full bg-foreground px-3 text-[12.5px] text-background">Watch this place</button>
        </div>
      ) : null}
      <div className="flex gap-1.5 overflow-x-auto px-3 pb-2 [scrollbar-width:none]">
        {asks.map((s) => <button key={s} onClick={() => send(s)} className="h-7 shrink-0 rounded-full bg-(--soft) px-3 text-[12px] text-ink-2 hover:text-foreground">{s}</button>)}
      </div>
      <form onSubmit={(e) => { e.preventDefault(); send(input) }} className="flex items-end gap-2 border-t border-line p-2.5">
        <textarea value={input} onChange={(e) => setInput(e.target.value)} rows={2} placeholder="Ask in English, Hindi or Marathi…"
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input) } }}
          className="min-h-[44px] flex-1 resize-none rounded-2xl bg-(--soft) px-3 py-2 text-[13.5px] outline-none" />
        <button type="submit" disabled={busy || !input.trim()} aria-label="Send" className="flex size-10 items-center justify-center rounded-full bg-foreground text-background disabled:opacity-40"><ArrowUpIcon className="size-4" /></button>
      </form>
    </div>
  )
}
