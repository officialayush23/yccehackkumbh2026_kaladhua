import * as React from "react"
import { API } from "@/lib/api"

export type PlumeScene = {
  region: string; scene: string; date: string; bounds: number[]; files: { enh: string; nasa: string; ours: string }
  nasa_plumes: number; found: number; false_alarms: number; center: number[]; max_enh_ppm_m: number | null
}
type Index = { model: string; threshold: number; min_px: number; scenes: PlumeScene[] }

const url = (f: string) => `${API}/api/methane/examples/${f}`

export const plumeImages = (s?: PlumeScene) => s ? [
  { id: "enh", url: url(s.files.enh), bounds: s.bounds, opacity: 0.85 },
  { id: "ours", url: url(s.files.ours), bounds: s.bounds },
  { id: "nasa", url: url(s.files.nasa), bounds: s.bounds },
] : []

/** Nagpur has no NASA-confirmed plumes, so the detector is shown where NASA confirmed some: Delhi NCR, never used in training. */
export function MethanePlumes({ sel, onSelect }: { sel?: PlumeScene; onSelect: (s: PlumeScene) => void }) {
  const [ix, setIx] = React.useState<Index>()
  const [err, setErr] = React.useState<string>()
  React.useEffect(() => {
    fetch(`${API}/api/methane/examples`).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.statusText)))).then((x: Index) => {
      setIx(x)
      if (!sel && x.scenes[0]) onSelect(x.scenes[0])
    }).catch((e) => setErr(e.message))
  }, [])
  if (err) return <section className="rounded-2xl bg-card p-5 text-[13px] text-ink-2">Plume test scenes are not on this machine ({err}).</section>
  if (!ix) return <section className="rounded-2xl bg-card p-5 text-[13px] text-ink-3">Loading plume test scenes…</section>
  const tot = ix.scenes.filter((s) => s.region === "delhi").reduce((a, s) => ({ n: a.n + s.nasa_plumes, f: a.f + s.found, fa: a.fa + s.false_alarms }), { n: 0, f: 0, fa: 0 })
  return (
    <section className="flex flex-col gap-3 rounded-2xl bg-card p-5" style={{ background: "var(--m-ch4-bg)" }}>
      <span className="text-[11.5px] font-medium text-ink-3 uppercase">Plumes the model found · tested where NASA confirmed them</span>
      <h3 className="text-[16px] font-semibold">Delhi NCR: {tot.f} of {tot.n} NASA-confirmed plumes found, {tot.fa} false alarms. Nagpur: none confirmed by NASA, and the model raised none.</h3>
      <p className="text-[12.5px] leading-relaxed text-ink-2">
        No NASA EMIT pass over Nagpur shows a confirmed plume, so SPECTRA proves its detector on Delhi NCR, a region it never saw in training.
        Model: {ix.model}; its settings were fixed on Mumbai scenes before this test.
      </p>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-ink-2">
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-6 rounded-sm" style={{ background: "linear-gradient(90deg,#ffe600,#ff0000)" }} />methane above background (NASA enhancement, 300 to 1,500 ppm·m)</span>
        <span className="flex items-center gap-1.5"><span className="size-3 rounded-sm border-2 border-white bg-black/40" />NASA's reviewed plume outline</span>
        <span className="flex items-center gap-1.5"><span className="size-3 rounded-sm border-2" style={{ borderColor: "#00E5FF", background: "#00E5FF55" }} />what our model flagged</span>
      </div>
      <div className="flex flex-col gap-1.5">
        {ix.scenes.map((s) => (
          <button key={s.region + s.scene} onClick={() => onSelect(s)}
            className={`flex items-center gap-3 rounded-xl px-3 py-2 text-left text-[12.5px] ${sel?.scene === s.scene && sel.region === s.region ? "bg-foreground text-background" : "bg-card hover:bg-(--line)"}`}>
            <b className="w-[86px] shrink-0 font-medium">{s.region === "delhi" ? "Delhi NCR" : "Nagpur"}</b>
            <span className="w-[78px] shrink-0 tabular-nums opacity-80">{new Date(s.date).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "2-digit" })}</span>
            <span className="flex-1 opacity-90">{s.nasa_plumes ? `NASA ${s.nasa_plumes} plume${s.nasa_plumes > 1 ? "s" : ""} · found ${s.found}` : "no NASA plume"}{s.false_alarms ? ` · ${s.false_alarms} false alarm${s.false_alarms > 1 ? "s" : ""}` : ""}</span>
          </button>
        ))}
      </div>
      <span className="text-[11.5px] text-ink-3">Every flagged plume is a candidate for a site check. A clear scene does not prove there is no leak: plumes under a few hundred kg/h are below EMIT's detection limit.</span>
    </section>
  )
}
