import { useNavigate } from "react-router-dom"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { MISSIONS } from "@/lib/nav"
import { useScenes } from "@/lib/scenes"

const SCIENCE: Record<string, string[]> = {
  agriculture: ["NDVI · NDRE (B8A/B05) · NDMI", "EMIT red-edge position, chlorophyll well (550–750 nm), canopy water (970 nm)", "Robust z vs same-pixel history, cropland gate (ESA WorldCover)", "Lead-time vs RGB-only VARI"],
  water: ["Water mask: MNDWI > 0 ∧ SCL water, 1-px shoreline erosion", "Chl-a proxy: NDCI (Mishra & Mishra 2012); EMIT R691/R667 (Indian turbid waters)", "Turbidity: NDTI", "Relative indices, flagged uncalibrated until in-situ data"],
  methane: ["EMIT L1B radiance, 2122–2488 nm window", "Column-wise adaptive matched filter (EMIT GHG ATBD)", "Robust threshold, connected components", "IoU/F1 against NASA EMIT L2B plume complexes; no kg/h without wind"],
}

export function MissionsPage() {
  const { scenes } = useScenes()
  const nav = useNavigate()
  return (
    <div className="grid grid-cols-1 gap-(--space-grid) lg:grid-cols-3">
      {(Object.keys(MISSIONS) as (keyof typeof MISSIONS)[]).map((k) => {
        const m = MISSIONS[k]
        const ready = scenes.filter((s) => m.layers.some((l) => s.layers.includes(l))).length
        return (
          <Card key={k}>
            <CardHeader>
              <span className="w-fit rounded-full px-2.5 py-0.5 text-[11.5px] font-medium" style={{ background: m.bg, color: m.color }}>{m.sdg}</span>
              <CardTitle className="text-[19px]">{m.label}</CardTitle>
              <CardDescription>{ready} scene(s) with {m.layers.join(" / ").toUpperCase()} layers</CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              <ul className="flex flex-col gap-1.5 text-[13px] text-ink-2">{SCIENCE[k].map((s) => <li key={s} className="border-b border-line pb-1.5">{s}</li>)}</ul>
              <div className="flex gap-2">
                <Button size="sm" onClick={() => nav("/")}>Open microscope</Button>
                <Button size="sm" variant="outline" onClick={() => nav("/investigate")}>Investigate</Button>
              </div>
            </CardContent>
          </Card>
        )
      })}
    </div>
  )
}
