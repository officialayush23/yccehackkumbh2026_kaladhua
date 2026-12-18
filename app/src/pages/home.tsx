import * as React from "react"
import { Link } from "react-router-dom"
import { ArrowRightIcon } from "lucide-react"
import { useAuth } from "@/lib/auth"
import { SECTOR_LIST, persona, type SectorId } from "@/lib/sectors"
import { listSessions, type SessionRow } from "@/lib/sessions"

export function HomePage() {
  const { user, profiles } = useAuth()
  const [recent, setRecent] = React.useState<SessionRow[]>([])
  React.useEffect(() => { listSessions(undefined, 6).then(setRecent).catch(() => setRecent([])) }, [user?.id])
  const name = (user?.user_metadata?.name as string) || user?.email?.split("@")[0]

  return (
    <div className="mx-auto flex max-w-[1180px] flex-col gap-8 py-4">
      <div className="flex flex-col gap-2">
        <h1 className="text-[30px] font-light">Namaste{name ? `, ${name}` : ""}. What are you looking after?</h1>
        <p className="text-[15px] text-ink-2">Pick a sector. Inside it you choose your role, so SPECTRA answers the questions that role actually asks.</p>
      </div>
      <div className="grid grid-cols-1 gap-(--space-grid) md:grid-cols-3">
        {SECTOR_LIST.map((s) => {
          const prof = profiles[s.id as SectorId]
          const role = prof ? persona(s.id, prof.persona) : undefined
          return (
            <Link key={s.id} to={`/sector/${s.id}`} className="group flex flex-col gap-4 rounded-(--radius-card) bg-card p-6 transition-shadow hover:shadow-md">
              <span className="flex size-12 items-center justify-center rounded-full" style={{ background: s.bg, color: s.color }}><s.icon className="size-6" /></span>
              <div className="flex flex-col gap-1">
                <span className="text-[20px] font-semibold">{s.label}</span>
                <span className="text-[13.5px] text-ink-2">{s.tagline}</span>
              </div>
              <div className="mt-auto flex items-center justify-between rounded-2xl bg-(--soft) px-4 py-3 text-[13px]">
                {role ? <span>You are: <b className="font-semibold">{role.label}</b></span> : <span className="text-ink-2">Choose your role</span>}
                <ArrowRightIcon className="size-4 transition-transform group-hover:translate-x-0.5" />
              </div>
              <span className="text-[11.5px] text-ink-3">{s.sensor}</span>
            </Link>
          )
        })}
      </div>
      {recent.length ? (
        <div className="flex flex-col gap-3">
          <span className="text-[12px] font-medium text-ink-3 uppercase">Continue where you left off</span>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
            {recent.map((r) => {
              const S = SECTOR_LIST.find((x) => x.id === r.sector)
              return (
                <Link key={r.id} to={`/session/${r.id}`} className="flex items-center gap-3 rounded-2xl bg-card px-4 py-3 hover:bg-(--soft)">
                  {S ? <span className="flex size-8 shrink-0 items-center justify-center rounded-full" style={{ background: S.bg, color: S.color }}><S.icon className="size-4" /></span> : null}
                  <span className="flex min-w-0 flex-col">
                    <span className="truncate text-[13.5px]">{r.title || r.goal || "Session"}</span>
                    <span className="text-[11.5px] text-ink-3">{S?.label} · {persona(r.sector, r.persona ?? undefined)?.label ?? r.persona} · {new Date(r.updated_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</span>
                  </span>
                </Link>
              )
            })}
          </div>
        </div>
      ) : null}
    </div>
  )
}
