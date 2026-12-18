import * as React from "react"
import { DownloadIcon, MapPinIcon, PrinterIcon } from "lucide-react"

import { DocFrame } from "@/components/doc-frame"
import { Badge } from "@/components/ui/badge"
import { briefUrl, type Brief } from "@/lib/api"

const HA = 0.04 // one 20 m Sentinel-2 pixel
const ha = (n: number) => `${(n * HA).toLocaleString(undefined, { maximumFractionDigits: 1 })} ha`
const pct = (a: number, b: number) => (b ? `${((a / b) * 100).toFixed(1)}%` : "–")

const SEV = [
  { k: "severe", label: "Severe", color: "#C62828", mean: "Chlorophyll far below other fields today (z ≤ −2.5). Visit first." },
  { k: "moderate", label: "Moderate", color: "#F57C00", mean: "Clearly below other fields (z ≤ −1.5). Visit this week." },
  { k: "watch", label: "Watch", color: "#FDD835", mean: "Slightly below (z ≤ −1). Re-check on the next clear date." },
  { k: "healthy", label: "Healthy", color: "#2E7D32", mean: "Within the normal range of fields on this date." },
] as const

const NDCI_MEAN: Record<string, string> = {
  low: "little algae",
  moderate: "some algae: normal for many urban lakes",
  high: "nutrient-rich: watch for growth",
  "bloom-risk": "enough chlorophyll-a to sample now",
}

function Section({ title, kicker, children }: { title: string; kicker?: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-3 rounded-2xl bg-card p-5">
      <div className="flex flex-col gap-0.5">
        <h3 className="text-[15px] font-semibold">{title}</h3>
        {kicker ? <p className="text-[12.5px] text-ink-3">{kicker}</p> : null}
      </div>
      {children}
    </section>
  )
}

/** The district brief as a readable page: every number with what it means on the ground. */
export function BriefView({ b, onFly }: { b: Brief; onFly?: (lon: number, lat: number) => void }) {
  const s = b.severity_counts
  const flagged = s.severe + s.moderate
  const water = Object.values(b.water_ndci_counts).reduce((a, x) => a + x, 0)
  const rejectedTotal = Object.values(b.confounders_rejected).reduce((a, x) => a + x, 0)
  const t = b.trend
  const worse = t ? t.severe_or_moderate_now - t.severe_or_moderate_before : 0
  const [doc, setDoc] = React.useState(false)

  return (
    <div className="flex flex-col gap-3">
      {doc ? <DocFrame url={briefUrl(b.scene_id, "html")} title={`District brief ${b.date}`} onClose={() => setDoc(false)} /> : null}
      <div className="flex flex-wrap items-start justify-between gap-3 rounded-2xl bg-foreground p-5 text-background">
        <div className="flex flex-col gap-1">
          <span className="text-[12px] uppercase opacity-70">District action brief · Sentinel-2 · {b.date}</span>
          <span className="text-[22px] font-light leading-tight">
            {flagged ? <>{ha(flagged)} of crops need a field visit</> : <>No crop stress needing a visit on this date</>}
            {b.water_ndci_counts["bloom-risk"] ? <>, and {ha(b.water_ndci_counts["bloom-risk"])} of water shows bloom risk</> : null}.
          </span>
          <span className="text-[12px] opacity-70">Computed from the satellite cubes by SPECTRA, {b.generated}. No manual edits.</span>
        </div>
        <div className="flex gap-2">
          <button onClick={() => setDoc(true)} className="flex h-8 items-center gap-1.5 rounded-full bg-background/15 px-3 text-[12.5px]"><PrinterIcon className="size-3.5" />Print / PDF</button>
          <a href={briefUrl(b.scene_id, "md")} download className="flex h-8 items-center gap-1.5 rounded-full bg-background/15 px-3 text-[12.5px]"><DownloadIcon className="size-3.5" />Markdown</a>
        </div>
      </div>

      <Section title="Crop condition" kicker={`${b.assessed.toLocaleString()} crop pixels assessed (${ha(b.assessed)}): clear sky, green canopy, and changing across dates like a real crop. Severity compares each field's red-edge chlorophyll (NDRE) with all other fields on the same day.`}>
        <div className="flex h-3 overflow-hidden rounded-full bg-(--soft)">
          {SEV.map((x) => <div key={x.k} style={{ width: pct(s[x.k], b.assessed), background: x.color }} title={`${x.label}: ${s[x.k]}`} />)}
        </div>
        <div className="grid grid-cols-2 gap-2">
          {SEV.map((x) => (
            <div key={x.k} className="flex gap-3 rounded-xl bg-(--soft) p-3">
              <span className="mt-1 size-2.5 shrink-0 rounded-full" style={{ background: x.color }} />
              <div className="flex flex-col gap-0.5">
                <span className="text-[13px] font-medium">{x.label} · {ha(s[x.k])} <span className="font-normal text-ink-3">({pct(s[x.k], b.assessed)})</span></span>
                <span className="text-[12px] text-ink-2">{x.mean}</span>
              </div>
            </div>
          ))}
        </div>
        {t ? (
          <p className="text-[13px] text-ink-2">
            <b>Since {t.previous}:</b> fields needing a visit went from {ha(t.severe_or_moderate_before)} to {ha(t.severe_or_moderate_now)}
            {" "}({worse > 0 ? "worsening" : worse < 0 ? "improving" : "unchanged"}). Average red-edge change on the same {t.pixels_compared.toLocaleString()} pixels: {t.mean_ndre_change_same_pixels != null ? (t.mean_ndre_change_same_pixels > 0 ? "+" : "") + t.mean_ndre_change_same_pixels.toFixed(4) : "–"}
            {t.mean_ndre_change_same_pixels != null ? (t.mean_ndre_change_same_pixels < -0.01 ? ": canopies are losing chlorophyll overall (stress or harvest/senescence)." : t.mean_ndre_change_same_pixels > 0.01 ? ": canopies are greening overall." : ": stable overall.") : ""}
          </p>
        ) : null}
      </Section>

      {b.hotspots.length ? (
        <Section title="Where to send field officers first" kicker="Largest connected patches of severe or moderate stress, biggest first. Worst z is how far below normal the worst pixel in the patch is.">
          <div className="flex flex-col divide-y divide-line">
            {b.hotspots.map((h, i) => (
              <div key={i} className="flex items-center gap-3 py-2 text-[13px]">
                <span className="flex size-6 items-center justify-center rounded-full bg-(--soft) text-[12px] font-medium">{i + 1}</span>
                <span className="font-mono tabular-nums text-ink-2">{h.lat.toFixed(5)}, {h.lon.toFixed(5)}</span>
                <span className="tabular-nums">{h.area_ha} ha</span>
                <Badge variant={h.min_z <= -2.5 ? "fail" : "review"}>worst z {h.min_z}</Badge>
                {onFly ? <button onClick={() => onFly(h.lon, h.lat)} className="ml-auto flex items-center gap-1 text-[12.5px] text-blue-2"><MapPinIcon className="size-3.5" />Show</button> : null}
              </div>
            ))}
          </div>
        </Section>
      ) : null}

      <Section title="Water bodies" kicker={`${b.water_pixels.toLocaleString()} open-water pixels (${ha(b.water_pixels)}). NDCI measures chlorophyll-a: how much algae is in the water.`}>
        <div className="grid grid-cols-2 gap-2">
          {Object.entries(b.water_ndci_counts).map(([k, v]) => (
            <div key={k} className="flex flex-col rounded-xl bg-(--soft) p-3">
              <span className="text-[13px] font-medium">{k} · {pct(v, water)}</span>
              <span className="text-[12px] text-ink-2">{ha(v)} · {NDCI_MEAN[k] ?? ""}</span>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Look-alikes rejected before scoring" kicker="These pixels could have caused false alarms. They were removed first, so nothing below was counted as stress or algae.">
        <div className="flex flex-col gap-1.5">
          {Object.entries(b.confounders_rejected).map(([k, v]) => (
            <div key={k} className="flex items-center gap-3 text-[13px]">
              <div className="h-2 w-28 overflow-hidden rounded-full bg-(--soft)"><div className="h-full bg-ink-3" style={{ width: pct(v, rejectedTotal) }} /></div>
              <span className="w-24 tabular-nums">{ha(v)}</span>
              <span className="text-ink-2">{k}</span>
            </div>
          ))}
        </div>
      </Section>

      <Section title="How far to trust this">
        <ul className="list-disc pl-5 text-[13px] text-ink-2">
          <li>{b.temporal_differencing ? `Multi-date differencing used ${b.dates_in_stack.length} dates (${b.dates_in_stack[0]} → ${b.dates_in_stack[b.dates_in_stack.length - 1]}).` : "Fewer than 3 dates, so multi-date differencing was not applied."}</li>
          <li>Severity ranks fields against each other on this date. It says where to look first, not how much yield is lost.</li>
          <li>Graded against ESA WorldCover, this method cuts crop false alarms by about 92% versus a plain NDRE threshold (see Evaluation).</li>
          <li>Satellite-indicated. Confirm in the field before acting.</li>
        </ul>
        <details className="text-[12px] text-ink-3">
          <summary className="cursor-pointer">Provenance</summary>
          <div className="mt-1 flex flex-col gap-0.5 font-mono break-all">{b.sources.map((x) => <span key={x}>{x}</span>)}<span>method {b.method} · scene {b.scene_id}</span></div>
        </details>
      </Section>
    </div>
  )
}
