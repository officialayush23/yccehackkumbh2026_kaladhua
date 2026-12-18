import { createClient } from "@supabase/supabase-js"

// The publishable key is meant to ship in apps: every table is protected by row-level security,
// so a signed-in person reads and writes only their own profiles and sessions.
const URL = (import.meta.env.VITE_SUPABASE_URL as string) || "https://hdznhfhhqrtogwtcymrb.supabase.co"
const KEY = (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string) || "sb_publishable_YBj5uHxFjZMouFjE1dHwIg_HeLP47vW"

export const supabase = createClient(URL, KEY, {
  auth: { persistSession: true, autoRefreshToken: true, storageKey: "spectra.auth" },
})
