import * as React from "react"
import { LoaderIcon } from "lucide-react"
import { supabase } from "@/lib/supabase"
import { useAuth } from "@/lib/auth"
import { SECTOR_LIST, persona as findPersona, type SectorId } from "@/lib/sectors"

const EMAIL = import.meta.env.VITE_DEMO_EMAIL as string | undefined
const PASSWORD = import.meta.env.VITE_DEMO_PASSWORD as string | undefined

// one ready session per persona, seeded by backend/scripts/seed_demo.py
const DEMOS: Record<SectorId, string[]> = {
  crops: ["farmer", "officer", "state", "researcher"],
  water: ["lakes_cell", "pollution_board", "resident", "researcher"],
  methane: ["pollution_board", "researcher"],
}

/** One click: sign in to the demo account as a persona and open that persona's prepared session. */
export function DemoProfiles() {
  const [busy, setBusy] = React.useState<string>()
  const [err, setErr] = React.useState<string>()
  const { reloadProfiles } = useAuth()
  if (!EMAIL || !PASSWORD) return null

  async function open(sector: SectorId, id: string) {
    const key = `${sector}:${id}`
    setBusy(key); setErr(undefined)
    try {
      const { data, error } = await supabase.auth.signInWithPassword({ email: EMAIL!, password: PASSWORD! })
      if (error) throw error
      const p = findPersona(sector, id)
      const { data: s } = await supabase.from("chat_sessions").select("id, goal").eq("state->>demo", key).limit(1).maybeSingle()
      const up = await supabase.from("sector_profiles").upsert({ user_id: data.user.id, sector, persona: id, goal: s?.goal ?? p?.goals[0] ?? null, area: { name: "Nagpur" }, updated_at: new Date().toISOString() })
      if (up.error) throw up.error
      // sign-in already loaded the previous role; load the one just saved
      await reloadProfiles()
      window.location.hash = s ? `#/session/${s.id}` : `#/sector/${sector}`
    } catch (e: any) {
      setErr(String(e?.message ?? e))
      setBusy(undefined)
    }
  }

  return (
    <div className="flex flex-col gap-2.5 border-t border-line pt-5">
      <span className="text-[13px] font-medium">Or try a ready demo profile</span>
      {SECTOR_LIST.map((s) => (
        <div key={s.id} className="flex flex-wrap items-center gap-1.5">
          <span className="flex w-[78px] items-center gap-1.5 text-[12.5px] text-ink-2"><s.icon className="size-3.5" style={{ color: s.color }} />{s.label}</span>
          {DEMOS[s.id].map((id) => {
            const p = findPersona(s.id, id)
            return (
              <button key={id} type="button" disabled={!!busy} onClick={() => open(s.id, id)}
                className="flex h-8 items-center gap-1.5 rounded-full bg-(--soft) px-3 text-[12.5px] hover:bg-(--line) disabled:opacity-50">
                {busy === `${s.id}:${id}` ? <LoaderIcon className="size-3.5 animate-spin" /> : null}{p?.label.replace(" or curious", "") ?? id}
              </button>
            )
          })}
        </div>
      ))}
      {err ? <span className="text-[12.5px] text-fail">{err}</span> : null}
      <span className="text-[11.5px] text-ink-3">Each profile opens a session with its role, goal, area and tracked places already set.</span>
    </div>
  )
}
