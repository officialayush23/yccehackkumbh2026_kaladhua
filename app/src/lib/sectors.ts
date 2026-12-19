import { DropletsIcon, FlameIcon, SproutIcon, type LucideIcon } from "lucide-react"

export type SectorId = "crops" | "water" | "methane"

export type Persona = {
  id: string
  label: string
  who: string
  /** what the home screen answers first */
  first: string
  /** goals offered as one-tap choices; the person can also type their own */
  goals: string[]
  /** questions shown as starters in the analyst */
  asks: string[]
  /** plain = decisions first, science folded away; full = every index and spectrum open */
  depth: "plain" | "full"
  /** farmer and resident pick a single spot (their field or lake) */
  pointScale?: boolean
}

export type Sector = {
  id: SectorId
  label: string
  tagline: string
  icon: LucideIcon
  color: string
  bg: string
  mission: "agriculture" | "water" | "methane"
  /** map overlays offered in this sector, first = default */
  layers: { id: string; label: string; meaning: string }[]
  sensor: string
  personas: Persona[]
}

const SCIENCE = (s: string) => [
  { id: "researcher", label: "Researcher", who: "You want every index, spectrum, uncertainty band and the raw files.", first: "All layers, spectra and the evaluation behind every number", goals: ["Check the method against ground truth", "Compare indices across dates", "Export data for my own analysis"], asks: [`How accurate is the ${s} result?`, "What baselines do you compare against?", "Where does the data come from?"], depth: "full" as const },
  { id: "student", label: "Student or curious", who: "You want to understand what the satellite sees and why it works.", first: "What you are looking at, explained step by step", goals: ["Learn how satellites see " + s, "Understand the colours on the map", "See a real example"], asks: ["What am I looking at?", "Why can a satellite see this?", "What is a spectrum?"], depth: "full" as const },
]

export const SECTORS: Record<SectorId, Sector> = {
  crops: {
    id: "crops", label: "Crops", tagline: "Crop health, stress and growth stage, every 5 days", icon: SproutIcon,
    color: "var(--m-agri)", bg: "var(--m-agri-bg)", mission: "agriculture", sensor: "ESA Sentinel-2, 20 m, every 5 days",
    layers: [
      { id: "severity", label: "Crop stress", meaning: "Green healthy, yellow watch, orange moderate, red severe; compared with other crop fields on the same date; only fields that behave like a crop over the season are scored" },
      { id: "ndre", label: "Chlorophyll (NDRE)", meaning: "Red-edge index: falls when leaves lose chlorophyll, before they look yellow" },
      { id: "ndmi", label: "Moisture (NDMI)", meaning: "Water in leaves and soil: falls when the crop is thirsty" },
      { id: "ndvi", label: "Greenness (NDVI)", meaning: "How much living plant there is" },
      { id: "quality", label: "Clouds", meaning: "Cyan cloud, light blue thin cloud, purple shadow, navy water: never scored" },
    ],
    personas: [
      { id: "farmer", label: "Farmer", who: "You look after your own field.", first: "How your field is doing, which part is behind, and whether it looks like water or nutrients", goals: ["Know if my crop needs water", "Find the weak part of my field", "Track my crop through the season"], asks: ["How is my crop doing?", "Does my field need water?", "Which part of my field is behind?"], depth: "plain", pointScale: true },
      { id: "officer", label: "Taluka or district agriculture officer", who: "You plan field visits and verify crop loss.", first: "Which sectors need a field visit first, in hectares, and whether stress is rising", goals: ["Plan this week's field visits", "Verify crop-loss claims", "Report stressed area to the district"], asks: ["Where should I send field staff first?", "How many hectares are stressed?", "Is stress rising or falling?"], depth: "plain" },
      { id: "state", label: "State agriculture department", who: "You watch trends across districts and issue advisories.", first: "Stressed area over the season and where it is concentrated", goals: ["Watch the trend across the season", "Decide where to issue an advisory", "Check insurance assessments"], asks: ["How has stress changed this season?", "Where is it concentrated?", "How reliable is this?"], depth: "plain" },
      ...SCIENCE("crops"),
    ],
  },
  water: {
    id: "water", label: "Water", tagline: "Algae, muddiness, weed and shrinking lakes", icon: DropletsIcon,
    color: "var(--m-water)", bg: "var(--m-water-bg)", mission: "water", sensor: "ESA Sentinel-2, 20 m, every 5 days",
    layers: [
      { id: "algae", label: "Algae", meaning: "On lakes only (NDCI): green low, yellow moderate, orange high, red bloom risk; bright green is floating weed" },
      { id: "mud", label: "Muddiness", meaning: "On lakes only (NDTI): blue clear, tan slightly muddy, brown muddy" },
      { id: "weed", label: "Weed", meaning: "Bright green is floating weed such as water hyacinth; blue is open water" },
      { id: "mndwi", label: "Water extent (MNDWI)", meaning: "The raw water index over the whole photo: high where there is open water" },
      { id: "quality", label: "Clouds", meaning: "Cyan cloud, light blue thin cloud, purple shadow, navy water" },
    ],
    personas: [
      { id: "lakes_cell", label: "Municipal lakes cell", who: "You decide which lakes get cleanup and when.", first: "Every lake ranked by algae and weed, and what changed since October", goals: ["Decide which lake to clean first", "Check if a cleanup worked", "Track weed regrowth"], asks: ["Which lake needs action first?", "Is the weed coming back in Ambazari?", "Which lakes have algae risk?"], depth: "plain" },
      { id: "pollution_board", label: "Pollution control board", who: "You inspect for effluent and sewage reaching water.", first: "Where algae or muddiness is rising, which can point to effluent or sewage", goals: ["Target inspections", "Find lakes getting worse", "Build evidence for a notice"], asks: ["Where is algae rising?", "Which lake got muddier?", "How sure are you?"], depth: "plain" },
      { id: "farmer", label: "Farmer using a lake or canal", who: "You irrigate from nearby water.", first: "Whether the water near you is still there and clean enough to use", goals: ["Know if water is available", "Check if the water is muddy or green"], asks: ["Is there still water in the lake near me?", "Is the water clean?"], depth: "plain", pointScale: true },
      { id: "irrigation", label: "Irrigation or fisheries department", who: "You manage stored water and fish stocks.", first: "Open water area over time, and muddiness", goals: ["Watch storage shrink or grow", "Watch for algae that harms fish"], asks: ["Is open water shrinking?", "Which lake is greenest?"], depth: "plain" },
      { id: "resident", label: "Resident or lake committee", who: "You care about one lake and want it to get better.", first: "Is your lake getting worse, and is the cleanup working", goals: ["Know if my lake is improving", "Show the civic body what is happening"], asks: ["Is Ambazari getting better?", "How much weed is on the lake?"], depth: "plain", pointScale: true },
      ...SCIENCE("water"),
    ],
  },
  methane: {
    id: "methane", label: "Methane", tagline: "Plumes from landfills, mines and plants, on NASA EMIT passes", icon: FlameIcon,
    color: "var(--m-ch4)", bg: "var(--m-ch4-bg)", mission: "methane", sensor: "NASA EMIT, 60 m, on irregular passes",
    layers: [
      { id: "rgb", label: "True colour", meaning: "What a camera sees" },
      { id: "swir", label: "Short-wave infrared", meaning: "The part of light methane absorbs (2100 to 2450 nm)" },
    ],
    personas: [
      { id: "pollution_board", label: "Pollution control board", who: "You enforce emission rules at landfills, mines and plants.", first: "Was a plume seen over a known site, how strong, and do two detectors agree", goals: ["Check known sites after each pass", "Get evidence before an inspection"], asks: ["Was there a plume over a landfill?", "How reliable is the detection?", "What does NASA see there?"], depth: "plain" },
      { id: "swm", label: "Municipal solid-waste department", who: "You run a landfill and want to cut its methane.", first: "Whether your site shows methane, and whether it changed after capping", goals: ["See if our landfill emits", "Check the effect of capping"], asks: ["Does our landfill show methane?", "What can the satellite see and not see?"], depth: "plain" },
      ...SCIENCE("methane"),
    ],
  },
}

export const SECTOR_LIST = [SECTORS.crops, SECTORS.water, SECTORS.methane]

export const persona = (sector: SectorId, id?: string) => SECTORS[sector].personas.find((p) => p.id === id)
