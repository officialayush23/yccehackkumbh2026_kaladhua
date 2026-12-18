import { supabase } from "@/lib/supabase"
import type { SectorId } from "@/lib/sectors"

export type SessionRow = {
  id: string
  title: string | null
  sector: SectorId
  persona: string | null
  goal: string | null
  state: { scene_id?: string; layer?: string; point?: [number, number]; lake?: string }
  context?: Record<string, unknown>
  created_at: string
  updated_at: string
}

const COLS = "id, title, sector, persona, goal, state, context, created_at, updated_at"

export async function listSessions(sector?: SectorId, limit = 30): Promise<SessionRow[]> {
  let q = supabase.from("chat_sessions").select(COLS).order("updated_at", { ascending: false }).limit(limit)
  if (sector) q = q.eq("sector", sector)
  const { data, error } = await q
  if (error) throw new Error(error.message)
  return (data ?? []) as SessionRow[]
}

export async function getSession(id: string): Promise<SessionRow> {
  const { data, error } = await supabase.from("chat_sessions").select(COLS).eq("id", id).single()
  if (error) throw new Error(error.message)
  return data as SessionRow
}

export async function createSession(sector: SectorId, persona: string, goal: string | null, title?: string): Promise<SessionRow> {
  const { data: u } = await supabase.auth.getUser()
  if (!u.user) throw new Error("not signed in")
  const id = crypto.randomUUID()
  const { data, error } = await supabase.from("chat_sessions")
    .insert({ id, user_id: u.user.id, sector, persona, goal, title: title ?? null, state: {} })
    .select(COLS).single()
  if (error) throw new Error(error.message)
  return data as SessionRow
}

export async function saveState(id: string, state: SessionRow["state"]) {
  await supabase.from("chat_sessions").update({ state, updated_at: new Date().toISOString() }).eq("id", id)
}

export async function renameSession(id: string, title: string) {
  await supabase.from("chat_sessions").update({ title }).eq("id", id)
}

export async function deleteSession(id: string) {
  const { error } = await supabase.from("chat_sessions").delete().eq("id", id)
  if (error) throw new Error(error.message)
}

export type StoredMessage = { role: "user" | "agent"; text: string; intent?: string; router?: string; cards?: any[]; actions?: any[]; ms?: number }

export async function sessionMessages(id: string): Promise<StoredMessage[]> {
  const { data, error } = await supabase.from("chat_messages").select("role, text, intent, router, cards, actions, ms").eq("session_id", id).order("id")
  if (error) throw new Error(error.message)
  return (data ?? []) as StoredMessage[]
}
