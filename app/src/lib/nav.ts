import { ActivityIcon, BotIcon, DatabaseIcon, FileTextIcon, LayersIcon, MicroscopeIcon } from "lucide-react"

export const NAV = [
  { id: "explore", to: "/", end: true, label: "Spectral Microscope", icon: MicroscopeIcon, group: "analyse" },
  { id: "missions", to: "/missions", label: "Missions", icon: LayersIcon, group: "analyse" },
  { id: "investigate", to: "/investigate", label: "Agent investigations", icon: BotIcon, group: "agent" },
  { id: "reports", to: "/reports", label: "District briefs", icon: FileTextIcon, group: "agent" },
  { id: "data", to: "/data", label: "Satellite data", icon: DatabaseIcon, group: "system" },
  { id: "evaluation", to: "/evaluation", label: "Evaluation", icon: ActivityIcon, group: "system" },
] as const

export const GROUP_COLOR: Record<string, string> = { analyse: "var(--m-agri)", agent: "var(--blue-2)", system: "var(--ws-sys)" }

export const MISSIONS = {
  agriculture: { label: "Crop stress", sdg: "SDG 2", color: "var(--m-agri)", bg: "var(--m-agri-bg)", layers: ["ndvi", "ndre", "ndmi"] },
  water: { label: "Water quality", sdg: "SDG 6", color: "var(--m-water)", bg: "var(--m-water-bg)", layers: ["ndci", "ndti", "mndwi"] },
  methane: { label: "Methane plumes", sdg: "SDG 13", color: "var(--m-ch4)", bg: "var(--m-ch4-bg)", layers: ["ch4"] },
} as const
