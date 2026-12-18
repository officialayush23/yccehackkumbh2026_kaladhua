import { BellIcon, FileTextIcon, FlameIcon, MapIcon, SettingsIcon, SparklesIcon } from "lucide-react"

export const NAV = [
  { id: "home", to: "/", end: true, label: "Home", icon: SparklesIcon, group: "agent" },
  { id: "methane", to: "/methane", label: "Methane", icon: FlameIcon, group: "analyse" },
  { id: "map", to: "/explore", label: "Map", icon: MapIcon, group: "analyse" },
  { id: "alerts", to: "/alerts", label: "Alerts", icon: BellIcon, group: "analyse" },
  { id: "briefs", to: "/reports", label: "Briefs", icon: FileTextIcon, group: "analyse" },
  { id: "admin", to: "/admin", label: "Admin", icon: SettingsIcon, group: "system", adminOnly: true },
] as const

/** Admin tabs: each one is an existing page reused as-is. `legacy` is the old route that now redirects here. */
export const ADMIN_TABS = [
  { value: "data", label: "Satellite data", legacy: "/data" },
  { value: "evaluation", label: "Evaluation", legacy: "/evaluation" },
  { value: "investigate", label: "Investigation log", legacy: "/investigate" },
  { value: "missions", label: "Missions", legacy: "/missions" },
  { value: "spectrum", label: "Spectrum and bands", legacy: "/spectrum" },
  { value: "methods", label: "Methodology", legacy: "/methods" },
] as const
export type AdminTab = (typeof ADMIN_TABS)[number]["value"]

export const adminPath = (tab: AdminTab) => `/admin?tab=${tab}`

export const GROUP_COLOR: Record<string, string> = { analyse: "var(--m-agri)", agent: "var(--blue-2)", system: "var(--ws-sys)" }

export const MISSIONS = {
  agriculture: { label: "Crop stress", sdg: "SDG 2", color: "var(--m-agri)", bg: "var(--m-agri-bg)", layers: ["ndvi", "ndre", "ndmi"] },
  water: { label: "Water quality", sdg: "SDG 6", color: "var(--m-water)", bg: "var(--m-water-bg)", layers: ["ndci", "ndti", "mndwi"] },
  methane: { label: "Methane plumes", sdg: "SDG 13", color: "var(--m-ch4)", bg: "var(--m-ch4-bg)", layers: ["ch4"] },
} as const
