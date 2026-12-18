import { ActivityIcon, AudioWaveformIcon, BellIcon, BookOpenIcon, BotIcon, DatabaseIcon, DropletsIcon, FlameIcon, HouseIcon, LibraryIcon, MicroscopeIcon, SproutIcon } from "lucide-react"

export const NAV = [
  { id: "home", to: "/", end: true, label: "Home: choose a sector", icon: HouseIcon, group: "agent" },
  { id: "crops", to: "/sector/crops", label: "Crops", icon: SproutIcon, group: "agent" },
  { id: "water", to: "/sector/water", label: "Water", icon: DropletsIcon, group: "agent" },
  { id: "methane", to: "/sector/methane", label: "Methane", icon: FlameIcon, group: "agent" },
  { id: "ch4records", to: "/methane", label: "Methane plume records (MAPL-EMIT)", icon: FlameIcon, group: "analyse" },
  { id: "alerts", to: "/alerts", label: "Alerts", icon: BellIcon, group: "analyse" },
  { id: "explore", to: "/explore", label: "Spectral Microscope", icon: MicroscopeIcon, group: "analyse" },
  { id: "investigate", to: "/investigate", label: "Background tasks log", icon: BotIcon, group: "analyse" },
  { id: "sources", to: "/sources", label: "Where the data comes from", icon: LibraryIcon, group: "system" },
  { id: "evaluation", to: "/evaluation", label: "Accuracy and baselines", icon: ActivityIcon, group: "system" },
  { id: "spectrum", to: "/spectrum", label: "Spectrum and bands", icon: AudioWaveformIcon, group: "system" },
  { id: "methods", to: "/methods", label: "Every formula and model", icon: BookOpenIcon, group: "system" },
  { id: "data", to: "/data", label: "Satellite data on this machine", icon: DatabaseIcon, group: "system" },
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
