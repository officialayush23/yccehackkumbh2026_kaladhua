import * as React from "react"
import { toast } from "sonner"
import { CheckIcon, CircleCheckIcon, CircleXIcon, CopyIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import type { Ch4Record, NasaPlume } from "@/lib/api"
import { useRole } from "@/lib/role"

/** Plain wording for each check the engine writes. Unknown checks fall back to their raw name. */
export const CHECK_LABEL: Record<string, string> = {
  clear_scene: "Enough of the scene is clear to judge",
  not_cloud: "No cloud over the plume",
  not_water: "Not over water",
  signal_strength: "Signal stands well above the noise",
  size: "Large enough to be a real plume",
  two_detectors_agree: "Two independent detectors agree",
  spectral_fit: "Light spectrum shows methane absorption",
  linknet_agrees: "Second model (LinkNet) also flags it",
  matched_filter_agrees: "Physics matched filter also flags it",
}
export const checkLabel = (name: string) => CHECK_LABEL[name] ?? name.replaceAll("_", " ")

export const STATUS_BADGE = {
  confirmed: { variant: "fail" as const, label: "Confirmed" },
  candidate: { variant: "review" as const, label: "Candidate" },
}
export const SEVERITY_BADGE = {
  high: { variant: "fail" as const, label: "High" },
  moderate: { variant: "review" as const, label: "Moderate" },
  low: { variant: "notchecked" as const, label: "Low" },
}

export const fmtDate = (iso: string) => `${iso.slice(0, 10)} ${iso.slice(11, 16)} UTC`
export const fmtInt = (v: number) => Math.round(v).toLocaleString()
const num = (v: number | string) => (typeof v === "number" ? v : Number.NaN)

/** Great-circle distance in km, used only to show how far NASA's plume point is from our outline centre. */
function km(a: [number, number], b: [number, number]) {
  const r = Math.PI / 180
  const dLat = (b[1] - a[1]) * r, dLon = (b[0] - a[0]) * r
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * r) * Math.cos(b[1] * r) * Math.sin(dLon / 2) ** 2
  return 2 * 6371 * Math.asin(Math.sqrt(h))
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-[12px] font-medium text-ink-3 uppercase">{title}</span>
      {children}
    </div>
  )
}

function Row({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="flex flex-col border-b border-line py-1.5 text-[13px]">
      <div className="flex justify-between gap-3"><span className="text-ink-2">{label}</span><span className="text-right tabular-nums">{value}</span></div>
      {hint ? <span className="text-[11.5px] text-ink-3">{hint}</span> : null}
    </div>
  )
}

function NasaPlumeRow({ p, from }: { p: NasaPlume; from: [number, number] }) {
  const e = num(p.emission_kg_h), u = num(p.emission_uncertainty_kg_h), w = num(p.wind_m_s), mx = num(p.max_ppm_m)
  const d = km(from, [p.lon, p.lat])
  return (
    <div className="flex flex-col gap-1 rounded-xl bg-card p-3 text-[13px]">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-[12px]">{p.plume_id}</span>
        <span className="text-[12px] text-ink-3 tabular-nums">{d < 1 ? `${(d * 1000).toFixed(0)} m` : `${d.toFixed(1)} km`} from this outline</span>
      </div>
      <span className="text-ink-2">
        NASA's emission estimate:{" "}
        {Number.isFinite(e)
          ? <b className="tabular-nums">{fmtInt(e)}{Number.isFinite(u) ? ` ± ${fmtInt(u)}` : ""} kg/h</b>
          : <span className="text-ink-3">NASA gives no estimate for this plume</span>}
      </span>
      <span className="text-[12px] text-ink-3 tabular-nums">
        NASA peak {Number.isFinite(mx) ? `${fmtInt(mx)} ppm·m` : "not given"}
        {Number.isFinite(w) ? ` · wind ${w.toFixed(1)} m/s (NASA)` : ""}
        {` · ${p.lat.toFixed(4)}, ${p.lon.toFixed(4)}`}
      </span>
    </div>
  )
}

function CopyJson({ record }: { record: Ch4Record }) {
  const [done, setDone] = React.useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(record, null, 2))
      setDone(true)
      setTimeout(() => setDone(false), 1500)
    } catch {
      toast.error("Copy failed: the browser blocked clipboard access")
    }
  }
  return (
    <Button variant="outline" size="sm" onClick={copy} aria-label="Copy record JSON">
      {done ? <CheckIcon /> : <CopyIcon />}{done ? "Copied" : "Copy JSON"}
    </Button>
  )
}

/** One methane record as the engine wrote it. Role changes the amount of detail shown, never the values. */
export function MethaneRecordCard({ record: r, region }: { record: Ch4Record; region: string }) {
  const { role } = useRole()
  const admin = role === "admin"
  const st = STATUS_BADGE[r.status] ?? STATUS_BADGE.candidate
  const sev = SEVERITY_BADGE[r.severity] ?? SEVERITY_BADGE.low
  const m = r.measurements
  const ref = r.reference
  const plumes = [...(ref?.nasa?.plumes ?? [])].sort((a, b) => km(r.centroid, [a.lon, a.lat]) - km(r.centroid, [b.lon, b.lat]))
  const weights = Object.entries(r.provenance.model.weights ?? {})

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-[16px]">
          <Badge variant={st.variant}>{st.label}</Badge>
          <span>Methane plume</span>
        </CardTitle>
        <CardDescription>{fmtDate(r.date_utc)} · {region}</CardDescription>
        <CardAction><CopyJson record={r} /></CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <p className="text-[13px] text-ink-2">
          {r.status === "confirmed"
            ? (r.reasons.length
                ? `The required checks passed, so this is reported as a confirmed methane plume. Not every supporting check agreed: ${r.reasons.map(checkLabel).join("; ")}.`
                : "Every check below passed, so this is reported as a confirmed methane plume.")
            : `This is a candidate, not a confirmed plume, because ${r.reasons.length === 1 ? "this check" : "these checks"} failed: ${r.reasons.map(checkLabel).join("; ")}.`}
        </p>

        <Section title="Where">
          <Row label="Centre of the outline" value={<span className="font-mono">{r.centroid[1].toFixed(5)}, {r.centroid[0].toFixed(5)}</span>} />
          <Row label="Strongest point" value={<span className="font-mono">{r.peak[1].toFixed(5)}, {r.peak[0].toFixed(5)}</span>} />
          <Row label="Severity" value={<Badge variant={sev.variant}>{sev.label}</Badge>} />
        </Section>

        <Section title="What was measured">
          <Row label="Strongest methane enhancement" value={`${fmtInt(m.max_ppm_m)} ppm·m`}
            hint="ppm·m is extra methane in the air column above the ground, compared with the surroundings. It is not a leak rate." />
          <Row label="Average over the outline" value={`${fmtInt(m.mean_ppm_m)} ppm·m`} />
          <Row label="Area" value={`${m.area_km2} km² (${m.area_px} pixels)`} />
          <Row label="Signal strength" value={`${m.max_snr.toFixed(1)} × noise`} hint="How far the strongest pixel stands above the scene's own noise level." />
          <Row label="Model confidence" value={`${(m.max_prob * 100).toFixed(1)}%`} hint={`Highest model probability in the outline; record score ${r.score}.`} />
          <span className="text-[12px] text-ink-3">SPECTRA does not estimate emissions in kg/h. Where NASA has published an estimate, it is shown below as NASA's.</span>
        </Section>

        <Section title="Checks">
          {admin ? (
            <ul className="flex flex-col">
              {r.checks.map((c) => (
                <li key={c.name} className="flex flex-col gap-0.5 border-b border-line py-1.5 text-[12.5px]">
                  <span className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-2"><Badge variant={c.passed ? "pass" : "fail"}>{c.passed ? "pass" : "fail"}</Badge><span className="font-mono">{c.name}</span></span>
                    <span className="font-mono tabular-nums">{c.value ?? "–"}</span>
                  </span>
                  <span className="text-[11.5px] text-ink-3">{checkLabel(c.name)} · rule: <span className="font-mono">{c.rule}</span></span>
                </li>
              ))}
            </ul>
          ) : (
            <ul className="flex flex-col gap-1.5">
              {r.checks.map((c) => (
                <li key={c.name} className="flex items-start gap-2 text-[13px]">
                  {c.passed ? <CircleCheckIcon className="mt-0.5 size-4 shrink-0 text-pass" /> : <CircleXIcon className="mt-0.5 size-4 shrink-0 text-fail" />}
                  <span className="flex flex-col">
                    <span className="text-ink-2">{checkLabel(c.name)}{c.passed ? "" : " (failed)"}</span>
                    <span className="text-[11.5px] text-ink-3">Rule: {c.rule}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="NASA reference">
          {!ref ? (
            <span className="text-[13px] text-ink-3">No NASA reference was attached to this record.</span>
          ) : ref.overlaps_nasa_plume ? (
            <div className="flex flex-col gap-2 rounded-2xl p-3" style={{ background: "var(--m-ch4-bg)" }}>
              <span className="text-[13px]" style={{ color: "var(--m-ch4)" }}>
                NASA's own plume list ({ref.source}) also has a plume over this outline. The numbers below are NASA's, not SPECTRA's.
              </span>
              {plumes.map((p) => <NasaPlumeRow key={p.plume_id} p={p} from={r.centroid} />)}
            </div>
          ) : (
            <span className="text-[13px] text-ink-2">NASA's plume list ({ref.source}) has no plume overlapping this outline.</span>
          )}
        </Section>

        <Section title="Source">
          {admin ? (
            <>
              <Row label="Radiance granule" value={<span className="font-mono text-[11.5px] break-all">{r.provenance.granule}</span>} />
              <Row label="Cloud mask granule" value={<span className="font-mono text-[11.5px] break-all">{r.provenance.mask_granule}</span>} />
              {weights.map(([name, hash]) => (
                <Row key={name} label="Model weights" value={<span className="font-mono text-[11.5px] break-all">{name} · {hash}</span>} />
              ))}
              <Row label="Threshold, minimum size" value={<span className="font-mono">{r.provenance.model.threshold} · {r.provenance.model.min_px} px</span>} />
              <Row label="Feature, record version" value={<span className="font-mono">{r.provenance.feature_version} · {r.provenance.record_version}</span>} />
              <Row label="Code commit" value={<span className="font-mono">{r.provenance.code_commit ?? "not recorded"}</span>} />
              <Row label="Record id" value={<span className="font-mono text-[11.5px] break-all">{r.id}</span>} />
            </>
          ) : (
            <span className="text-[12px] text-ink-3">
              From NASA EMIT scene <span className="font-mono">{r.provenance.granule}</span>
              {weights[0] ? <>, model weights <span className="font-mono">{weights.map(([, h]) => h).join(", ")}</span></> : null}
              , code <span className="font-mono">{r.provenance.code_commit ?? "not recorded"}</span>. Switch to Admin for the full trail.
            </span>
          )}
        </Section>
      </CardContent>
    </Card>
  )
}
