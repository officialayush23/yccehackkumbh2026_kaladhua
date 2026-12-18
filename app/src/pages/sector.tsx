import * as React from "react"
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom"
import { CheckIcon, PlusIcon, Trash2Icon } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/lib/auth"
import { SECTORS, persona as findPersona, type SectorId } from "@/lib/sectors"
import { createSession, deleteSession, listSessions, type SessionRow } from "@/lib/sessions"

function RoleSetup({ sector, onDone }: { sector: SectorId; onDone: (persona: string, goal: string) => void }) {
  const S = SECTORS[sector]
  const { profiles, saveProfile } = useAuth()
  const cur = profiles[sector]
  const [pid, setPid] = React.useState<string | undefined>(cur?.persona)
  const [goal, setGoal] = React.useState(cur?.goal ?? "")
  const [busy, setBusy] = React.useState(false)
  const p = pid ? findPersona(sector, pid) : undefined

  async function save() {
    if (!p) return
    setBusy(true)
    try {
      const g = goal.trim() || p.goals[0]
      await saveProfile({ sector, persona: p.id, goal: g, area: { name: "Nagpur" } })
      onDone(p.id, g)
    } catch (e: any) { toast.error(`Could not save: ${e.message}`) } finally { setBusy(false) }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <span className="text-[12px] font-medium text-ink-3 uppercase">Step 1 of 2</span>
        <h2 className="text-[22px] font-semibold">Who are you in {S.label.toLowerCase()}?</h2>
        <p className="text-[14px] text-ink-2">Your role decides what SPECTRA answers first and how much science it shows. You can change it any time.</p>
      </div>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
        {S.personas.map((x) => (
          <button key={x.id} onClick={() => { setPid(x.id); if (!goal) setGoal("") }}
            className={`flex flex-col gap-2 rounded-2xl p-4 text-left transition-colors ${pid === x.id ? "bg-foreground text-background" : "bg-card hover:bg-(--soft)"}`}>
            <span className="flex items-center justify-between text-[15px] font-semibold">{x.label}{pid === x.id ? <CheckIcon className="size-4" /> : null}</span>
            <span className={`text-[13px] ${pid === x.id ? "opacity-80" : "text-ink-2"}`}>{x.who}</span>
            <span className={`text-[12px] ${pid === x.id ? "opacity-70" : "text-ink-3"}`}>First answer: {x.first}</span>
          </button>
        ))}
      </div>
      {p ? (
        <div className="flex flex-col gap-3 rounded-2xl bg-card p-5">
          <span className="text-[12px] font-medium text-ink-3 uppercase">Step 2 of 2</span>
          <h3 className="text-[18px] font-semibold">What do you want to do?</h3>
          <div className="flex flex-wrap gap-2">
            {p.goals.map((g) => (
              <button key={g} onClick={() => setGoal(g)} className={`h-8 rounded-full px-3.5 text-[13px] ${goal === g ? "bg-foreground text-background" : "bg-(--soft) text-ink-2 hover:text-foreground"}`}>{g}</button>
            ))}
          </div>
          <Input value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="Or say it in your own words" />
          {p.pointScale ? <span className="text-[12.5px] text-ink-3">In the session, click your {sector === "crops" ? "field" : "lake"} on the map once; SPECTRA remembers it.</span> : null}
          <div><Button onClick={save} disabled={busy}>{busy ? "Saving…" : "Save and start"}</Button></div>
        </div>
      ) : null}
    </div>
  )
}

export function SectorPage() {
  const { sector = "crops" } = useParams() as { sector: SectorId }
  const S = SECTORS[sector]
  const nav = useNavigate()
  const [qs, setQs] = useSearchParams()
  const { profiles } = useAuth()
  const prof = profiles[sector]
  const [rows, setRows] = React.useState<SessionRow[]>()
  const editing = qs.get("role") === "1" || !prof

  // a person sees only the sessions of the role they are in now; other roles keep theirs
  const load = React.useCallback(() => { listSessions(sector).then((r) => setRows(prof ? r.filter((x) => x.persona === prof.persona) : r)).catch(() => setRows([])) }, [sector, prof?.persona])
  React.useEffect(() => { load() }, [load])

  async function start() {
    if (!prof) return
    try {
      const s = await createSession(sector, prof.persona, prof.goal)
      nav(`/session/${s.id}`)
    } catch (e: any) { toast.error(`Could not start a session: ${e.message}`) }
  }

  if (!S) return null
  const role = prof ? findPersona(sector, prof.persona) : undefined

  return (
    <div className="mx-auto flex max-w-[1180px] flex-col gap-6 py-4">
      <div className="flex items-center gap-4">
        <span className="flex size-14 items-center justify-center rounded-full" style={{ background: S.bg, color: S.color }}><S.icon className="size-7" /></span>
        <div className="flex flex-col">
          <h1 className="text-[26px] font-semibold">{S.label}</h1>
          <span className="text-[13.5px] text-ink-2">{S.tagline} · {S.sensor}</span>
        </div>
      </div>
      {editing ? (
        <RoleSetup sector={sector} onDone={async (pid, g) => {
          // straight into a session with the new role, so the person sees answers at once
          try { const s = await createSession(sector, pid, g); nav(`/session/${s.id}`) } catch (e: any) { toast.error(e.message); setQs({}) }
        }} />
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-card px-5 py-4">
            <div className="flex flex-col">
              <span className="text-[14px]">You are: <b className="font-semibold">{role?.label}</b></span>
              <span className="text-[13px] text-ink-2">Goal: {prof?.goal}</span>
            </div>
            <div className="flex gap-2">
              <Button variant="outline" onClick={() => setQs({ role: "1" })}>Change role or goal</Button>
              <Button onClick={start}><PlusIcon /> New session</Button>
            </div>
          </div>
          <div className="flex flex-col gap-2">
            <span className="text-[12px] font-medium text-ink-3 uppercase">Your sessions as {role?.label ?? "this role"}</span>
            {rows === undefined ? <span className="text-[13px] text-ink-3">Loading…</span> : rows.length === 0 ? (
              <div className="rounded-2xl bg-card p-6 text-[14px] text-ink-2">No sessions yet. A session keeps its map, answers, conversation and tasks together. <button className="underline" onClick={start}>Start the first one</button>.</div>
            ) : rows.map((r) => (
              <div key={r.id} className="flex items-center gap-3 rounded-2xl bg-card px-5 py-3">
                <Link to={`/session/${r.id}`} className="flex min-w-0 flex-1 flex-col hover:underline">
                  <span className="truncate text-[14px]">{r.title || r.goal || "Session"}</span>
                  <span className="text-[12px] text-ink-3">{findPersona(sector, r.persona ?? undefined)?.label ?? r.persona} · updated {new Date(r.updated_at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</span>
                </Link>
                <button aria-label="Delete session" onClick={async () => { if (confirm("Delete this session and its conversation?")) { await deleteSession(r.id).catch((e) => toast.error(e.message)); load() } }}
                  className="flex size-8 items-center justify-center rounded-full text-ink-3 hover:bg-(--soft) hover:text-foreground"><Trash2Icon className="size-4" /></button>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  )
}
