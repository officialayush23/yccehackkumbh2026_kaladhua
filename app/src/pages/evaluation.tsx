import * as React from "react"
import { RefreshCwIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { api } from "@/lib/api"

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="flex flex-col gap-1 rounded-2xl bg-(--soft) p-4">
      <span className="text-[12px] text-ink-3">{label}</span>
      <span className="text-[28px] font-light tracking-[-0.03em] tabular-nums">{value}</span>
      {sub ? <span className="text-[12px] text-ink-2">{sub}</span> : null}
    </div>
  )
}

function FpTable({ d }: { d: any }) {
  const keys = [...new Set([...Object.keys(d.naive_fp_by_class), ...Object.keys(d.spectra_fp_by_class)])].filter((k) => d.naive_fp_by_class[k] || d.spectra_fp_by_class[k])
  return (
    <table className="w-full text-[13px] tabular-nums">
      <thead><tr className="text-left text-ink-3"><th className="py-1.5 font-normal">truth class</th><th className="font-normal">naive FP</th><th className="font-normal">SPECTRA FP</th></tr></thead>
      <tbody>{keys.map((k) => <tr key={k} className="border-t border-line"><td className="py-1.5">{k}</td><td>{(d.naive_fp_by_class[k] ?? 0).toLocaleString()}</td><td>{(d.spectra_fp_by_class[k] ?? 0).toLocaleString()}</td></tr>)}</tbody>
    </table>
  )
}

function Ablation({ g }: { g: any }) {
  if (!g?.ablation) return null
  return (
    <Card className="lg:col-span-2">
      <CardHeader>
        <CardTitle>Crops: where each false alarm is removed</CardTitle>
        <CardDescription>Each row adds one SPECTRA step to the one above. False positives are flagged pixels that ESA WorldCover says are not cropland. No step reads WorldCover; it is only the answer key.</CardDescription>
      </CardHeader>
      <CardContent>
        <table className="w-full text-[13px] tabular-nums">
          <thead><tr className="text-left text-ink-3"><th className="py-1.5 font-normal">step</th><th className="font-normal">pixels flagged</th><th className="font-normal">false positives</th><th className="font-normal">on cropland</th><th className="font-normal">precision</th></tr></thead>
          <tbody>{g.ablation.map((a: any, i: number) => (
            <tr key={i} className={`border-t border-line ${i === g.ablation.length - 1 ? "font-semibold" : ""}`}><td className="py-1.5 pr-4">{a.step}</td><td>{a.flagged.toLocaleString()}</td><td>{a.false_positives.toLocaleString()}</td><td>{a.on_cropland.toLocaleString()}</td><td>{(a.precision * 100).toFixed(1)}%</td></tr>
          ))}</tbody>
        </table>
        <p className="mt-2 text-[12px] text-ink-3">Honest limits: trees are the one class SPECTRA flags more than the naive rule (deciduous trees green up and drop leaves across dates, as crops do), and some genuine crop stress is dropped along with the look-alikes. Precision rises from {(g.ablation[0].precision * 100).toFixed(1)}% to {(g.ablation.at(-1).precision * 100).toFixed(1)}%.</p>
      </CardContent>
    </Card>
  )
}

function MethaneCard({ m, cons }: { m: any; cons?: any }) {
  const x = m.mapl_emit
  const c = m.chosen_on_calibration
  const r = (v: any) => (typeof v === "number" ? v.toFixed(2) : "–")
  const runs = (cons?.runs ?? []) as any[]
  const span = (k: string) => { const v = runs.map((q) => q.evaluation[k]); return v.length ? (Math.min(...v) === Math.max(...v) ? String(v[0]) : `${Math.min(...v)}–${Math.max(...v)}`) : "–" }
  const rows: [string, string, string, string][] = [
    ["NASA plumes hit", `${m.nasa_plumes_detected} / ${m.nasa_plumes}`, x ? `${x.plumes_detected} / ${m.nasa_plumes}` : "–", runs.length ? `${span("plumes_detected")} / ${m.nasa_plumes}` : "–"],
    ["Detections outside NASA plumes", String(m.spectra_components_outside_nasa_plumes), x ? String(x.false_components) : "–", span("false_components")],
    ["Plume-level F1", r(m.object_f1), x ? r(x.object_f1) : "–", runs.length ? runs.map((q) => r(q.evaluation.object_f1)).join(" / ") : "–"],
    ["Mean window F1", r(m.mean_window_f1), x ? r(x.mean_window_f1) : "–", "–"],
    ["Pearson r vs NASA enhancement", r(m.agreement_vs_nasa_enhancement?.pearson_r), x ? r(x.agreement_vs_nasa_enhancement?.pearson_r) : "–", "–"],
  ]
  return (
    <Card className="lg:col-span-2">
      <CardHeader>
        <CardTitle>Methane vs NASA EMIT L2B plume complexes</CardTitle>
        <CardDescription>
          Scored on {m.eval_granule?.replace(".nc", "")}. SPECTRA's setting ({c ? `${c.smooth_px} px smoothing, ${c.sigma}σ` : "?"}) was chosen on a different granule ({m.calibration_granule?.replace(".nc", "")}).
          {x ? ` MAPL-EMIT: ${x.model}.` : " MAPL-EMIT has not run on this granule yet."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <table className="w-full text-[13px] tabular-nums">
          <thead><tr className="text-left text-ink-3"><th className="py-1.5 font-normal">metric</th><th className="font-normal">SPECTRA matched filter</th><th className="font-normal">MAPL-EMIT</th><th className="font-normal">Consensus (MAPL proposes, physics confirms)</th></tr></thead>
          <tbody>{rows.map(([k, a, b, c]) => <tr key={k} className="border-t border-line"><td className="py-1.5">{k}</td><td>{a}</td><td>{b}</td><td className="font-semibold">{c}</td></tr>)}</tbody>
        </table>
        {runs.length ? <p className="mt-2 text-[12px] text-ink-3">Consensus: {cons.method} Ranges cover {runs.length} random seeds of the permutation test. Two scenes are too few to claim a rate.</p> : null}
        {m.untuned_baseline ? <p className="mt-2 text-[12px] text-ink-3">Untuned baseline ({m.untuned_baseline.setting}): {m.untuned_baseline.nasa_plumes_detected} / {m.nasa_plumes} plumes hit, {m.untuned_baseline.false_components} detections outside NASA plumes.</p> : null}
      </CardContent>
    </Card>
  )
}

export function EvaluationPage() {
  const [r, setR] = React.useState<any>()
  const [m, setM] = React.useState<any>()
  const [cons, setCons] = React.useState<any>()
  const [busy, setBusy] = React.useState(false)
  const [err, setErr] = React.useState<string>()
  React.useEffect(() => {
    api.evaluation().then(setR).catch(() => undefined)
    api.methaneEvaluation().then(setM).catch(() => undefined)
    api.methaneAnswer().then((x) => setCons(x.consensus)).catch(() => undefined)
  }, [])
  const run = async () => { setBusy(true); try { setR(await api.runEvaluation()); setErr(undefined) } catch (e: any) { setErr(e.message) } setBusy(false) }
  const w = r?.confounders_water, g = r?.confounders_agriculture, lt = r?.lead_time
  return (
    <div className="flex flex-col gap-(--space-grid)">
      <Card>
        <CardHeader>
          <CardTitle className="text-[17px]">Evaluation on ingested scenes</CardTitle>
          <CardDescription>{r ? `Computed ${r.generated} over ${r.scenes?.length} scenes. Truth labels from ESA WorldCover and Sentinel-2 SCL.` : "Not run yet."}</CardDescription>
          <CardAction><Button onClick={run} disabled={busy}><RefreshCwIcon />{busy ? "Computing…" : "Recompute"}</Button></CardAction>
        </CardHeader>
        {err ? <CardContent><span className="text-fail">{err}</span></CardContent> : null}
        {r ? (
          <CardContent className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {w ? <Stat label="Water: false-positive reduction" value={`${(w.fp_reduction * 100).toFixed(2)}%`} sub={`${w.naive_false_positives.toLocaleString()} → ${w.spectra_false_positives.toLocaleString()} non-water px`} /> : null}
            {g ? <Stat label="Agriculture: false-positive reduction" value={`${(g.fp_reduction * 100).toFixed(2)}%`} sub={`${g.naive_false_positives.toLocaleString()} → ${g.spectra_false_positives.toLocaleString()} off-cropland px`} /> : null}
            {lt?.ndre_detected_fraction !== undefined ? <Stat label="Red-edge vs RGB sensitivity" value={`${(lt.ndre_detected_fraction * 100).toFixed(1)}% vs ${(lt.vari_detected_fraction * 100).toFixed(1)}%`} sub="cropland pixels flagged" /> : null}
            {lt?.lead_days_mean !== undefined && lt?.lead_days_mean !== null ? <Stat label="Lead time (mean, red-edge − RGB)" value={`${lt.lead_days_mean >= 0 ? "+" : ""}${lt.lead_days_mean.toFixed(1)} d`} sub={`earlier ${(lt.share_ndre_earlier * 100).toFixed(0)}% · same ${(lt.share_same_date * 100).toFixed(0)}% · later ${(lt.share_vari_earlier * 100).toFixed(0)}%. Below zero: no earlier-warning claim yet.`} /> : null}
          </CardContent>
        ) : null}
      </Card>
      <div className="grid grid-cols-1 gap-(--space-grid) lg:grid-cols-2">
        {w ? <Card><CardHeader><CardTitle>Water confounders</CardTitle><CardDescription>Naive: {w.naive_rule} · SPECTRA: {w.spectra_rule}</CardDescription></CardHeader><CardContent><FpTable d={w} /></CardContent></Card> : null}
        {g ? <Card><CardHeader><CardTitle>Agriculture confounders</CardTitle><CardDescription>Naive: {g.naive_rule} · SPECTRA: {g.spectra_rule}</CardDescription></CardHeader><CardContent><FpTable d={g} /><p className="mt-2 text-[12px] text-ink-3">{g.note}</p></CardContent></Card> : null}
        <Ablation g={g} />
        {m ? <MethaneCard m={m} cons={cons} /> : null}
      </div>
    </div>
  )
}
