import * as React from "react"

/** The role only changes which sections are shown, never the data behind them. */
export const ROLES = [
  { value: "farmer", label: "Farmer" },
  { value: "officer", label: "Officer" },
  { value: "admin", label: "Admin" },
] as const
export type Role = (typeof ROLES)[number]["value"]

const KEY = "spectra.role"
const isRole = (v: unknown): v is Role => ROLES.some((r) => r.value === v)

type Ctx = { role: Role; setRole: (r: Role) => void }
const RoleContext = React.createContext<Ctx | undefined>(undefined)

export function RoleProvider({ children }: { children: React.ReactNode }) {
  const [role, setRoleState] = React.useState<Role>(() => {
    try {
      const saved = localStorage.getItem(KEY)
      if (isRole(saved)) return saved
    } catch { /* storage off */ }
    return "admin"
  })
  const setRole = React.useCallback((r: Role) => {
    setRoleState(r)
    try { localStorage.setItem(KEY, r) } catch { /* storage off */ }
  }, [])
  // keep several open tabs on the same role
  React.useEffect(() => {
    const onStorage = (e: StorageEvent) => { if (e.key === KEY && isRole(e.newValue)) setRoleState(e.newValue) }
    window.addEventListener("storage", onStorage)
    return () => window.removeEventListener("storage", onStorage)
  }, [])
  return <RoleContext.Provider value={{ role, setRole }}>{children}</RoleContext.Provider>
}

export function useRole() {
  const c = React.useContext(RoleContext)
  if (!c) throw new Error("useRole outside RoleProvider")
  return c
}
