import { Ch4Product } from "@/components/ch4-product"
import * as React from "react"
import { FalseAlarmProof } from "@/components/false-alarms"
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
        <CardTitle>Earlier methane study: two Gujarat scenes (kept for the record)</CardTitle>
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

function Baselines({ r, m, cons, md, bench }: { r: any; m: any; cons: any; md?: any; bench?: any }) {
  const w = r?.confounders_water, g = r?.confounders_agriculture, lt = r?.lead_time, cd = r?.cloudy_date
  const pct = (x?: number, d = 1) => (x == null ? "–" : `${(Math.floor(x * 10 ** (d + 2)) / 10 ** d).toFixed(d)}%`)
  const hits = (cons?.runs ?? []).map((q: any) => q.evaluation.plumes_detected) as number[]
  const rows: { q: string; truth: string; base: string; ours: string; read: string }[] = [
    { q: "Crops: false alarms on things that are not crops", truth: "ESA WorldCover 2021 cropland (no SPECTRA step reads it)",
      base: g ? `NDRE below the scene's 10th percentile: ${g.naive_false_positives.toLocaleString()} px off cropland` : "–",
      ours: g ? `${g.spectra_false_positives.toLocaleString()} px, ${pct(g.fp_reduction)} fewer${cd?.agriculture ? `; ${pct(cd.agriculture.fp_reduction)} on a cloudy date` : ""}` : "–",
      read: "Strong. Most remaining false alarms are trees and grass that change through the season like crops." },
    { q: "Water: algae alarms on land", truth: "ESA WorldCover water class",
      base: w ? `NDCI > 0.2 over the whole photo: ${w.naive_false_positives.toLocaleString()} px not water` : "–",
      ours: w ? `${w.spectra_false_positives} px, ${pct(w.fp_reduction, 2)} fewer` : "–",
      read: "Strong for 'is this alarm on water'. The algae level itself is a relative index, not mg/m³." },
    { q: "Crops: earlier warning than a camera", truth: "the same pixels scored by an RGB-only index (VARI)",
      base: lt ? `RGB flags ${pct(lt.vari_detected_fraction)} of cropland` : "–",
      ours: lt ? `red-edge flags ${pct(lt.ndre_detected_fraction)}; lead median ${lt.lead_days_median ?? "–"} d, mean ${lt.lead_days_mean?.toFixed?.(1) ?? "–"} d` : "–",
      read: "Weak. Red-edge catches more, but is not consistently earlier in an Oct–Dec harvest window with 5–10 day revisits." },
    ...(() => {
      const rows2 = md?.rows ?? []
      const nasa = rows2.find((x: any) => x.detector.startsWith("NASA enhancement")), seg = rows2.find((x: any) => /SegFormer/.test(x.detector))
      const mapl = bench?.regions?.delhi?.find((x: any) => x.method === "MAPL-EMIT v4 (frozen)")
      const ours = bench?.regions?.delhi?.find((x: any) => x.method.startsWith("MAPL-EMIT v4 + core spectral vetting t>=2"))
      const out: { q: string; truth: string; base: string; ours: string; read: string }[] = []
      if (nasa && seg) out.push({ q: "Methane: NASA-confirmed plumes found in a city no detector trained on (Delhi NCR, 27 passes)", truth: "NASA EMIT L2B plume complexes (human-reviewed)",
        base: `NASA's own enhancement map with a threshold: ${nasa.delhi.hit}/${nasa.delhi.plumes} found, ${nasa.delhi.fa} false alarms`,
        ours: `our SegFormer: ${seg.delhi.hit}/${seg.delhi.plumes} found, ${seg.delhi.fa} false alarms (plume F1 ${seg.delhi.f1.toFixed(2)} vs ${nasa.delhi.f1.toFixed(2)})`,
        read: "Better than every baseline on the same test; still misses 4 of 9. One plume moves the rate by 11 points." })
      if (mapl && ours) out.push({ q: "Methane alerts confirmed by our spectrum check (product path, Delhi, 3 passes)", truth: "NASA EMIT L2B plume complexes",
        base: `MAPL-EMIT alone: ${mapl.events_touched}/${mapl.events} found, ${mapl.touch_false_alerts} false alerts`,
        ours: `MAPL + our check: ${ours.events_touched}/${ours.events} confirmed, ${ours.touch_false_alerts} false alerts; the rest are listed for review`,
        read: "Confirmed alerts are precise; recall comes from the review list, not the confirmed list. Mumbai (used to set the cut-off): 9/10 found by MAPL, 6/10 confirmed with 3 false." })
      if (!out.length) out.push({ q: "Methane: NASA-confirmed plumes found on an unseen scene", truth: "NASA EMIT L2B plume complexes (human-reviewed)",
        base: m ? `matched filter alone: ${m.nasa_plumes_detected}/${m.nasa_plumes}` : "–", ours: hits.length ? `consensus ${Math.min(...hits)}/${m?.nasa_plumes}` : "–", read: "Earlier two-scene study." })
      return out
    })(),
  ]
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-[17px]">What we compare against, and by how much</CardTitle>
        <CardDescription>Every row is computed from the scenes on this machine by the evaluation scripts. The baseline is the simple method a team without SPECTRA would use; the truth is an independent dataset that SPECTRA's rules never read.</CardDescription>
      </CardHeader>
      <CardContent>
        <table className="w-full text-[13px]">
          <thead><tr className="text-left text-ink-3"><th className="py-1.5 pr-3 font-normal">question</th><th className="pr-3 font-normal">graded against</th><th className="pr-3 font-normal">baseline</th><th className="pr-3 font-normal">SPECTRA</th><th className="font-normal">honest reading</th></tr></thead>
          <tbody>{rows.map((x) => (
            <tr key={x.q} className="border-t border-line align-top"><td className="py-2 pr-3 font-medium">{x.q}</td><td className="pr-3 text-ink-2">{x.truth}</td><td className="pr-3 tabular-nums">{x.base}</td><td className="pr-3 font-semibold tabular-nums">{x.ours}</td><td className="text-ink-2">{x.read}</td></tr>
          ))}</tbody>
        </table>
      </CardContent>
    </Card>
  )
}

function Models({ d }: { d: any }) {
  const rt = d?.retrievals, md = d?.methane_detectors
  const s2 = rt?.prosail_training?.sentinel2?.per_variable, em = rt?.prosail_training?.emit?.per_variable
  const ct = rt?.prosail_apply?.confounder_totals_all_dates as Record<string, any> | undefined
  const lakes = rt?.mdn_apply?.lake_temporal_stability as Record<string, any> | undefined
  const r2 = (x?: any) => (x?.r2 == null ? "–" : x.r2.toFixed(2))
  const pick = (k: string) => (ct ? Object.entries(ct).find(([n]) => n.startsWith(k))?.[1] : undefined)
  const prec = (x?: any) => (x?.precision == null ? "–" : `${(x.precision * 100).toFixed(1)}%`)
  const det = (x?: any) => (x ? `${x.hit}/${x.plumes} found, ${x.fa} false alarms` : "–")
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-[17px]">Why indices first, and what the trained models add</CardTitle>
        <CardDescription>
          An index such as NDRE or NDCI measures a known absorption feature directly and needs no training labels, so it cannot overfit. No field labels for crop stress or lake chlorophyll exist for Nagpur.
          But an index is relative. Each model below is compared with the index or detector it would replace, on the same pixels.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 text-[13px]">
        <div className="flex flex-col gap-2">
          <b>Crops: leaf chlorophyll, leaf water and leaf area from a PROSAIL hybrid retrieval</b>
          <span className="text-ink-2">A neural-network ensemble trained on 40,000 canopy spectra simulated by the PROSPECT-D + 4SAIL radiative-transfer model, the approach of ESA's Sentinel-2 biophysical processor. The physics provides the labels.</span>
          {s2 ? (
            <table className="w-full tabular-nums">
              <thead><tr className="text-left text-ink-3"><th className="py-1 font-normal">held-out simulations, R²</th><th className="font-normal">Our model, Sentinel-2</th><th className="font-normal">Our model, EMIT</th><th className="font-normal">Baseline: NDRE straight-line fit</th></tr></thead>
              <tbody>{(["cab", "ccc", "cw"] as const).map((k) => (
                <tr key={k} className="border-t border-line"><td className="py-1">{({ cab: "leaf chlorophyll", ccc: "canopy chlorophyll", cw: "leaf water" } as any)[k]}</td><td className="font-semibold">{r2(s2[k]?.model)}</td><td className="font-semibold">{r2(em?.[k]?.model)}</td><td>{r2(s2[k]?.ndre_linear_baseline)}</td></tr>
              ))}</tbody>
            </table>
          ) : <span className="text-ink-3">Not run on this machine yet.</span>}
          {ct ? (
            <span className="text-ink-2">On real Nagpur fields it does <b>not</b> cut false alarms: share of flagged pixels that are cropland is {prec(pick("index + masks + multi-date"))} for the index pipeline against {prec(pick("model CCC p10 + masks + multi-date"))} for the model. So alerts stay on the index; the model adds chlorophyll in µg/cm², leaf water and leaf area. Simulations are not field measurements.</span>
          ) : null}
        </div>
        <div className="flex flex-col gap-2">
          <b>Lakes: chlorophyll-a in mg/m³ (MDN, Pahlevan et al. 2020), pretrained, not validated locally</b>
          {lakes ? (
            <table className="w-full tabular-nums">
              <thead><tr className="text-left text-ink-3"><th className="py-1 font-normal">lake</th><th className="font-normal">Our model: median chl-a over 13 dates</th><th className="font-normal">range</th><th className="font-normal">agrees with baseline NDCI across dates (Spearman)</th></tr></thead>
              <tbody>{Object.entries(lakes).map(([n, v]) => (
                <tr key={n} className="border-t border-line"><td className="py-1">{n}</td><td className="font-semibold">{v.median_of_medians?.toFixed(0)} mg/m³</td><td>{v.min?.toFixed(0)}–{v.max?.toFixed(0)}</td><td>{v.spearman_lake_median_chla_vs_ndci_over_dates?.toFixed(2)}</td></tr>
              ))}</tbody>
            </table>
          ) : <span className="text-ink-3">Not run on this machine yet.</span>}
          <span className="text-ink-3">Trained by its authors on 2,943 in-situ samples worldwide. No Nagpur lake samples exist to check these numbers; the algae class stays on NDCI.</span>
        </div>
        <div className="flex flex-col gap-2">
          <b>Methane: detectors tested on regions none of them trained on</b>
          <Ch4Product />
          {md ? (
            <>
              <span className="text-ink-2">{md.test}. Thresholds were chosen on Mumbai scenes, then frozen.</span>
              <table className="w-full tabular-nums">
                <thead><tr className="text-left text-ink-3"><th className="py-1 font-normal">detector</th><th className="font-normal">setting</th><th className="font-normal">Delhi NCR</th><th className="font-normal">Nagpur (no NASA plumes)</th></tr></thead>
                <tbody>{md.rows.map((x: any) => (
                  <tr key={x.detector} className="border-t border-line align-top"><td className="py-1 pr-3"><span className="text-ink-3">{/\(ours\)/.test(x.detector) ? "Our model: " : "Baseline: "}</span>{x.detector.replace(" (ours)", "")}</td><td className="pr-3 text-ink-2">{x.setting}</td><td className="pr-3 font-semibold">{det(x.delhi)}</td><td>{x.nagpur ? `${x.nagpur.fa} false alarms` : "–"}</td></tr>
                ))}</tbody>
              </table>
              <span className="text-ink-3">A plume counts as found when a detection overlaps NASA's human-reviewed outline. With 9 plumes in the test set, one plume more or less changes the rate by 11 points.</span>
            </>
          ) : <span className="text-ink-3">Results not on this machine yet.</span>}
        </div>
      </CardContent>
    </Card>
  )
}
export function EvaluationPage() {
  const [models, setModels] = React.useState<any>()
  const [bench, setBench] = React.useState<any>()
  const [r, setR] = React.useState<any>()
  const [m, setM] = React.useState<any>()
  const [cons, setCons] = React.useState<any>()
  const [busy, setBusy] = React.useState(false)
  const [err, setErr] = React.useState<string>()
  React.useEffect(() => {
    api.evaluation().then(setR).catch(() => undefined)
    api.methaneEvaluation().then(setM).catch(() => undefined)
    api.methaneAnswer().then((x) => setCons(x.consensus)).catch(() => undefined)
    api.evalModels().then(setModels).catch(() => undefined)
    api.evalHeadline().then(setHead).catch(() => undefined)
    api.ch4Benchmark().then(setBench).catch(() => undefined)
  }, [])
  const [head, setHead] = React.useState<{ metric: string; value: string; kind: string; detail: string; truth: string }[]>()
  const run = async () => { setBusy(true); try { setR(await api.runEvaluation()); setErr(undefined) } catch (e: any) { setErr(e.message) } setBusy(false) }
  const w = r?.confounders_water, g = r?.confounders_agriculture, lt = r?.lead_time
  return (
    <div className="flex flex-col gap-(--space-grid)">
      {head?.length ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-[17px]">Headline results</CardTitle>
            <CardDescription>Each number is read from a result file on this machine and graded against data SPECTRA never reads (ESA WorldCover, NASA's human-reviewed plume list).</CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-2 gap-3 xl:grid-cols-3">
            {head.map((h) => (
              <div key={h.metric} className="flex flex-col gap-1 rounded-2xl bg-(--soft) p-4">
                <span className="text-[12px] text-ink-3 uppercase">{h.kind}</span>
                <span className="text-[28px] leading-tight font-medium">{h.value}</span>
                <span className="text-[13.5px] font-medium">{h.metric}</span>
                <span className="text-[12px] text-ink-2">{h.detail}</span>
                <span className="text-[11.5px] text-ink-3">Truth: {h.truth}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      ) : null}
      <div className="grid grid-cols-1 gap-(--space-grid) xl:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="text-[17px]">Crops: how false alarms are removed</CardTitle><CardDescription>Each step, the alarms it keeps, and what the removed ones really were.</CardDescription></CardHeader>
          <CardContent><FalseAlarmProof mission="agriculture" /></CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-[17px]">Water: how false alarms are removed</CardTitle><CardDescription>The algae index on the whole photo vs on confirmed open water only.</CardDescription></CardHeader>
          <CardContent><FalseAlarmProof mission="water" /></CardContent>
        </Card>
      </div>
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
      {r ? <Baselines r={r} m={m} cons={cons} md={models?.methane_detectors} bench={bench} /> : null}
      <Models d={models} />
      <div className="grid grid-cols-1 gap-(--space-grid) lg:grid-cols-2">
        {w ? <Card><CardHeader><CardTitle>Water confounders</CardTitle><CardDescription>Naive: {w.naive_rule} · SPECTRA: {w.spectra_rule}</CardDescription></CardHeader><CardContent><FpTable d={w} /></CardContent></Card> : null}
        {g ? <Card><CardHeader><CardTitle>Agriculture confounders</CardTitle><CardDescription>Naive: {g.naive_rule} · SPECTRA: {g.spectra_rule}</CardDescription></CardHeader><CardContent><FpTable d={g} /><p className="mt-2 text-[12px] text-ink-3">{g.note}</p></CardContent></Card> : null}
        <Ablation g={g} />
        {m ? <MethaneCard m={m} cons={cons} /> : null}
      </div>
    </div>
  )
}
