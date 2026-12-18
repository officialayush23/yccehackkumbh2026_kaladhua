import * as React from "react"
import type { Session, User } from "@supabase/supabase-js"
import { supabase } from "@/lib/supabase"
import type { SectorId } from "@/lib/sectors"

export type SectorProfile = { sector: SectorId; persona: string; goal: string | null; area: { name: string }; updated_at?: string }

type Ctx = {
  user: User | null
  ready: boolean
  profiles: Partial<Record<SectorId, SectorProfile>>
  reloadProfiles: () => Promise<void>
  saveProfile: (p: SectorProfile) => Promise<void>
  signOut: () => Promise<void>
}

const AuthContext = React.createContext<Ctx | undefined>(undefined)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = React.useState<Session | null>(null)
  const [ready, setReady] = React.useState(false)
  const [profiles, setProfiles] = React.useState<Ctx["profiles"]>({})

  React.useEffect(() => {
    supabase.auth.getSession().then(({ data }) => { setSession(data.session); setReady(true) })
    const { data } = supabase.auth.onAuthStateChange((_e, s) => setSession(s))
    return () => data.subscription.unsubscribe()
  }, [])

  const reloadProfiles = React.useCallback(async () => {
    // read the live session: callers may hold this function from before sign-in
    const { data: cur } = await supabase.auth.getSession()
    if (!cur.session?.user) { setProfiles({}); return }
    const { data } = await supabase.from("sector_profiles").select("sector, persona, goal, area, updated_at").eq("user_id", cur.session.user.id)
    const next: Ctx["profiles"] = {}
    for (const p of (data ?? []) as SectorProfile[]) next[p.sector] = p
    setProfiles(next)
  }, [session?.user?.id])

  React.useEffect(() => { reloadProfiles() }, [reloadProfiles])

  const saveProfile = async (p: SectorProfile) => {
    if (!session?.user) throw new Error("not signed in")
    const { error } = await supabase.from("sector_profiles").upsert({ ...p, user_id: session.user.id, updated_at: new Date().toISOString() })
    if (error) throw new Error(error.message)
    await reloadProfiles()
  }

  const signOut = async () => { await supabase.auth.signOut(); setProfiles({}) }

  return (
    <AuthContext.Provider value={{ user: session?.user ?? null, ready, profiles, reloadProfiles, saveProfile, signOut }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const c = React.useContext(AuthContext)
  if (!c) throw new Error("useAuth outside AuthProvider")
  return c
}
