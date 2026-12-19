import * as React from "react"
import { api } from "@/lib/api"

/** How SPECTRA removes false alarms, step by step, and how we know they are false.
 *  Every number comes from data/eval_results.json (GET /api/eval); ESA WorldCover only grades, no SPECTRA rule reads it. */

const CLASS_LABEL: Record<string, string> = {
  built_up: "Roofs and roads", water: "Water", tree: "Trees", grass: "Grass", bare: "Bare soil",
  shrub: "Shrubs", cropland: "Cropland",
}

const CROP_STEPS: { match: RegExp; title: string; why: string }[] = [
  { match: /^naive/, title: "Naive rule: lowest 10% of chlorophyll (NDRE) in the photo", why: "What a single-index dashboard does. Roofs, water and bare soil have low NDRE too, so they get flagged as 'stressed crop'." },
  { match: /^anomaly/, title: "Compare each pixel with its own 12 other dates", why: "A roof or a lake is low on every date, so it is never 'lower than usual' and drops out. Only pixels that changed stay." },
  { match: /SCL quality/, title: "Remove cloud, thin cloud, shadow and water (ESA's own mask)", why: "Cloud and shadow change the colours of everything under them. Those pixels are not scored at all." },
  { match: /canopy present/, title: "Keep only green plant cover (NDVI above 0.3)", why: "No leaves means nothing to be stressed: bare soil, roads and roofs drop out." },
  { match: /multi-temporal/, title: "Keep only pixels that behave like a crop over the season", why: "A crop greens up and is harvested (peak NDVI at least 0.5, swing at least 0.2). Trees and grass stay steady, so they drop out." },
]

function Bar({ crop, other, max }: { crop: number; other: number; max: number }) {
  const w = (n: number) => `${Math.max(0.4, (n / max) * 100)}%`
  return (
    <div className="flex h-3.5 w-full overflow-hidden rounded-full bg-(--soft)">
      <div style={{ width: w(crop), background: "#2E7D32" }} title={`${crop.toLocaleString()} on cropland`} />
      <div style={{ width: w(other), background: "#E53935" }} title={`${other.toLocaleString()} not cropland`} />
    </div>
  )
}

export function FalseAlarmProof({ mission }: { mission: "agriculture" | "water" }) {
  const [ev, setEv] = React.useState<any>()
  React.useEffect(() => { api.evaluation().then(setEv).catch(() => setEv(null)) }, [])
  if (!ev) return null
  const r = mission === "agriculture" ? ev.confounders_agriculture : ev.confounders_water
  if (!r) return null
  const target = mission === "agriculture" ? "cropland" : "water"
  const pct = (x: number) => `${(x * 100).toFixed(1)}%`

  // steps: the ablation for crops; naive vs SPECTRA for water
  const steps: { title: string; why: string; flagged: number; fp: number }[] =
    mission === "agriculture" && Array.isArray(r.ablation)
      ? r.ablation.map((s: any) => {
          const d = CROP_STEPS.find((c) => c.match.test(s.step))
          return { title: d?.title ?? s.step, why: d?.why ?? "", flagged: s.flagged, fp: s.false_positives }
        })
      : [
          { title: "Naive rule: algae index (NDCI) above 0.2 anywhere in the photo", why: "Trees, crops and grass have a red edge too, so the algae index lights up on land.", flagged: r.naive_flagged, fp: r.naive_false_positives },
          { title: "SPECTRA: only confirmed open water, edge trimmed, no cloud or shadow", why: "Water on at least 40% of clear dates, water-index above 0, the shore pixel removed so reeds and banks do not count.", flagged: r.spectra_flagged, fp: r.spectra_false_positives },
        ]
  const max = Math.max(...steps.map((s) => s.flagged))
  const classes = Object.keys(CLASS_LABEL).filter((k) => k !== target && ((r.naive_fp_by_class?.[k] ?? 0) + (r.spectra_fp_by_class?.[k] ?? 0)) > 0)
    .sort((a, b) => (r.naive_fp_by_class?.[b] ?? 0) - (r.naive_fp_by_class?.[a] ?? 0))

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1.5 rounded-2xl bg-(--soft) p-4">
        <span className="text-[13px] font-semibold">How we know an alarm is false</span>
        <p className="text-[13px] leading-relaxed text-ink-2">
          ESA WorldCover is an independent 10 m land-cover map of the whole world, made by the European Space Agency. A {mission === "agriculture" ? "crop-stress" : "algae"} alarm
          that lands on {mission === "agriculture" ? "a roof, a lake or a tree" : "a field, a tree or a roof"} cannot be right, so we count it as a false alarm.
          No SPECTRA rule ever reads this map: it is the answer key, used only to grade.
        </p>
        <p className="text-[12px] text-ink-3">Scene {String(r.scene).slice(0, 38)} · green = alarm on {target}, red = alarm on something else</p>
      </div>

      <div className="flex flex-col gap-3">
        {steps.map((s, i) => {
          const ok = s.flagged - s.fp
          return (
            <div key={i} className="flex flex-col gap-1.5">
              <div className="flex items-baseline justify-between gap-3">
                <span className="text-[13px] font-medium">{i + 1}. {s.title}</span>
                <span className="shrink-0 text-[12px] text-ink-2 tabular-nums">{s.flagged.toLocaleString()} flagged · <b style={{ color: "#E53935" }}>{s.fp.toLocaleString()} false</b> · {pct(ok / Math.max(s.flagged, 1))} right</span>
              </div>
              <Bar crop={ok} other={s.fp} max={max} />
              {s.why ? <span className="text-[12px] leading-snug text-ink-3">{s.why}</span> : null}
            </div>
          )
        })}
      </div>

      {classes.length ? (
        <div className="flex flex-col gap-2">
          <span className="text-[13px] font-semibold">What the false alarms actually were</span>
          <div className="grid grid-cols-[1fr_auto_auto] gap-x-4 gap-y-1 text-[12.5px] tabular-nums">
            <span className="text-ink-3">landed on</span><span className="text-right text-ink-3">naive rule</span><span className="text-right text-ink-3">SPECTRA</span>
            {classes.map((k) => (
              <React.Fragment key={k}>
                <span>{CLASS_LABEL[k]}</span>
                <span className="text-right">{(r.naive_fp_by_class?.[k] ?? 0).toLocaleString()}</span>
                <span className="text-right font-medium">{(r.spectra_fp_by_class?.[k] ?? 0).toLocaleString()}</span>
              </React.Fragment>
            ))}
          </div>
          {mission === "agriculture" ? (
            <p className="text-[12px] leading-snug text-ink-3">
              What is left is mostly trees and roofs at field edges: a 20 m pixel there is part crop, part something else. WorldCover is from 2021, so a field that became a plot since then also counts as false.
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
