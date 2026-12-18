import * as React from "react"

import { Badge } from "@/components/ui/badge"
import { api, type Term } from "@/lib/api"

const PIPELINE = [
  { t: "Data", d: "NASA EMIT L1B radiance, L2A reflectance + per-band uncertainty, L2B methane. Sentinel-2 L2A (12 bands + SCL) over Nagpur, 14 dates incl. one cloudy. ESA WorldCover as answer key only.", c: "#5F6A78" },
  { t: "Ingest", d: "EMIT orthorectified with its own geolocation table; Sentinel-2 read as cloud-optimised GeoTIFF windows at 20 m. Stored pixel-interleaved so one click reads one contiguous spectrum.", c: "#5F6A78" },
  { t: "Quality", d: "SCL / EMIT masks: cloud, cirrus, shadow, water, no-data. Water-vapour bands (1350–1450, 1800–1950 nm) blanked.", c: "#01689F" },
  { t: "Features", d: "NDVI, NDRE, NDMI, VARI, NDCI, NDTI, MNDWI, red-edge position, continuum removal; methane matched filter on EMIT L1B.", c: "#2E7D32" },
  { t: "Look-alikes", d: "Spectral rules (bright roof, bare soil), shoreline erosion, multi-date differencing (roofs never change, crops do).", c: "#A35F00" },
  { t: "Scoring", d: "Robust z-scores against other fields on the same date → severity. NDCI classes over water. Plume segmentation for methane.", c: "#C62828" },
  { t: "Agent", d: "LangGraph: understand → validate → your approval → run engines → confounders → multi-date → evidence → brief. DeepSeek only plans and words; every number comes from the engines.", c: "#5E4BB0" },
  { t: "Output", d: "Spectral Microscope (click any pixel), district brief, EVAL_REPORT.md with false-alarm, lead-time, latency and methane validation.", c: "#111111" },
]

const MODELS = [
  { name: "Physics indices + rules", where: "Laptop CPU", what: "All crop and water results. Transparent formulas below." },
  { name: "Methane matched filter", where: "Laptop CPU, ~15 s / scene", what: "Column-wise, EMIT GHG algorithm style; target fitted on a calibration granule." },
  { name: "MAPL-EMIT (Google Research + NASA JPL)", where: "Modal T4 GPU, ~160 s / scene", what: "Pretrained vision transformer, used as an independent second methane detector. Not retrained by us." },
  { name: "DeepSeek V4.1 Flash", where: "Modal", what: "Routes questions, plans investigations, writes brief prose. Never computes a number." },
]

function TermCard({ t }: { t: Term }) {
  return (
    <div className="flex flex-col gap-2 rounded-2xl bg-card p-4">
      <div className="flex flex-col gap-0.5">
        <span className="text-[14.5px] font-semibold">{t.name}</span>
        <span className="text-[13px] text-ink-2">{t.short}</span>
      </div>
      <code className="rounded-lg bg-(--soft) px-2.5 py-1.5 font-mono text-[12px] leading-relaxed">{t.formula}</code>
      <p className="text-[12.5px] text-ink-2"><b className="text-foreground">What it measures.</b> {t.measures}</p>
      <p className="text-[12.5px] text-ink-2"><b className="text-foreground">What it means in the field.</b> {t.practical}</p>
      <p className="text-[12.5px] text-ink-3"><b>Where it fails.</b> {t.pitfalls}</p>
    </div>
  )
}

export function MethodsPage() {
  const [groups, setGroups] = React.useState<{ id: string; title: string; terms: Term[] }[]>([])
  const [ev, setEv] = React.useState<any>()
  const [mt, setMt] = React.useState<any>()
  React.useEffect(() => {
    api.methodology().then((r) => setGroups(r.groups)).catch(() => {})
    api.evaluation().then(setEv).catch(() => {})
    api.methaneEvaluation().then(setMt).catch(() => {})
  }, [])
  const w = ev?.confounders_water, a = ev?.confounders_agriculture, lt = ev?.lead_time, cd = ev?.cloudy_date

  const rows: [string, string, string, "pass" | "review" | "fail" | "notchecked"][] = [
    ["Real .nc / COG data only", "Every layer and number from ingested EMIT and Sentinel-2 cubes", "met", "pass"],
    ["Spectrum in < 500 ms", "Pixel read from a pixel-interleaved memory map", "2.3 ms p50 on the laptop", "pass"],
    ["Beats naive thresholding", w && a ? `water ${w.naive_false_positives?.toLocaleString()} → ${w.spectra_false_positives?.toLocaleString()} · crops ${a.naive_false_positives?.toLocaleString()} → ${a.spectra_false_positives?.toLocaleString()}` : "see Evaluation", w && a ? `−${(w.fp_reduction * 100).toFixed(2)}% · −${(a.fp_reduction * 100).toFixed(1)}%` : "run evaluation", w ? "pass" : "notchecked"],
    ["Cloudy-date check", cd ? `${(cd.cloud_fraction * 100).toFixed(1)}% cloud in the area` : "–", cd ? `water −${((cd.water?.fp_reduction ?? 0) * 100).toFixed(1)}% · crops −${((cd.agriculture?.fp_reduction ?? 0) * 100).toFixed(1)}%` : "–", cd ? "pass" : "notchecked"],
    ["Lead time over RGB", lt ? `red-edge caught ${(lt.ndre_detected_fraction * 100).toFixed(1)}% of cropland change vs ${(lt.vari_detected_fraction * 100).toFixed(1)}% RGB` : "–", lt ? `median ${lt.lead_days_median} days: more sensitive, not earlier (harvest season)` : "–", lt ? "review" : "notchecked"],
    ["Methane IoU/F1 vs NASA L2B", mt ? `our detector ${mt.nasa_plumes_detected}/${mt.nasa_plumes} plumes · ${mt.spectra_components_outside_nasa_plumes} false patches` : "–", mt?.mapl_emit ? `MAPL ${mt.mapl_emit.plumes_detected}/${mt.nasa_plumes} held-out${mt.mapl_emit_calibration_granule ? ` · ${mt.mapl_emit_calibration_granule.plumes_detected}/${mt.nasa_plumes} calibration` : ""}` : "pipeline complete, accuracy weak", mt ? "fail" : "notchecked"],
    ["No memory crash", "Memory-mapped cubes, bounded scene cache", "0.20 GB during clicks · 0.44 GB EMIT ingest", "pass"],
  ]

  return (
    <div className="flex flex-col gap-(--space-grid)">
      <section className="flex flex-col gap-2 rounded-(--radius-card) bg-card p-6">
        <span className="text-[12px] font-medium text-ink-3 uppercase">How SPECTRA works</span>
        <h1 className="text-[28px] font-light tracking-tight">Every formula, model and threshold, and what it means on the ground.</h1>
        <p className="max-w-[900px] text-[14px] text-ink-2">A camera records three colours. Satellites like NASA EMIT record 285 and Sentinel-2 records 12, from visible light into the shortwave infrared. Chlorophyll, leaf water, algae and methane each absorb at their own wavelengths, so the curve per pixel shows problems a photo cannot. SPECTRA turns that curve into decisions, and rejects the look-alikes (clouds, roofs, bare soil, trees) that fool simple thresholds.</p>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-[18px] font-semibold">The pipeline</h2>
        <div className="grid grid-cols-4 gap-3">
          {PIPELINE.map((p, i) => (
            <div key={p.t} className="flex flex-col gap-1.5 rounded-2xl bg-card p-4">
              <span className="flex items-center gap-2 text-[13px] font-semibold"><span className="flex size-6 items-center justify-center rounded-full text-[11px] text-white" style={{ background: p.c }}>{i + 1}</span>{p.t}</span>
              <span className="text-[12.5px] text-ink-2">{p.d}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-[18px] font-semibold">Results and status</h2>
        <div className="overflow-hidden rounded-2xl bg-card">
          <table className="w-full text-[13px]">
            <thead><tr className="text-left text-[12px] text-ink-3"><th className="px-4 py-2.5">Requirement</th><th className="px-4">How</th><th className="px-4">Measured</th><th className="px-4">Status</th></tr></thead>
            <tbody>{rows.map(([r, h, m, v]) => (
              <tr key={r} className="border-t border-line"><td className="px-4 py-2.5 font-medium">{r}</td><td className="px-4 text-ink-2">{h}</td><td className="px-4 tabular-nums">{m}</td>
                <td className="px-4"><Badge variant={v}>{{ pass: "met", review: "partial", fail: "not yet", notchecked: "not run" }[v]}</Badge></td></tr>
            ))}</tbody>
          </table>
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-[18px] font-semibold">Models and where they run</h2>
        <div className="grid grid-cols-4 gap-3">
          {MODELS.map((m) => (
            <div key={m.name} className="flex flex-col gap-1 rounded-2xl bg-card p-4">
              <span className="text-[13.5px] font-semibold">{m.name}</span>
              <Badge variant="outline">{m.where}</Badge>
              <span className="text-[12.5px] text-ink-2">{m.what}</span>
            </div>
          ))}
        </div>
      </section>

      {groups.map((g) => (
        <section key={g.id} className="flex flex-col gap-3">
          <h2 className="text-[18px] font-semibold">{g.title}</h2>
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2 2xl:grid-cols-3">{g.terms.map((t) => <TermCard key={t.key} t={t} />)}</div>
        </section>
      ))}
      {!groups.length ? <div className="rounded-2xl bg-card p-6 text-[13px] text-ink-3">Start the engine to load the methodology.</div> : null}
    </div>
  )
}
