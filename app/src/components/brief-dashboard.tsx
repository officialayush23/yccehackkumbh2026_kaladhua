import Plotly from "plotly.js-dist-min"
import * as React from "react"
import { useTheme } from "@/components/theme-provider"

/** An investigation's computed facts as KPIs and charts. Every number is read from the engine results; the
 *  language model's text is shown below it, never instead of it. */

type Facts = { plan?: any; scenes?: { scene_id: string; acquired?: string }[]; results?: any[]; confounders?: Record<string, any>; temporal?: any }

const cssVar = (n: string) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || "#888"
const pct = (x?: number | null, d = 1) => (x == null ? "–" : `${(x * 100).toFixed(d)}%`)
const n0 = (x?: number | null) => (x == null ? "–" : Math.round(x).toLocaleString())
/** each sampled pixel is every 2nd row and column of a 20 m grid: 40 m x 40 m = 0.16 ha */
const HA_PER_SAMPLED_PX = 0.16

function dateOf(sceneId: string, scenes?: Facts["scenes"]) {
  const s = scenes?.find((x) => x.scene_id === sceneId)
  if (s?.acquired) return s.acquired.slice(0, 10)
  const m = sceneId.match(/_(\d{4})(\d{2})(\d{2})T/)
  return m ? `${m[1]}-${m[2]}-${m[3]}` : sceneId
}

function Line({ x, series, yTitle, height = 220 }: { x: string[]; series: { name: string; y: (number | null)[]; color: string; axis?: "y2" }[]; yTitle: [string, string?]; height?: number }) {
  const el = React.useRef<HTMLDivElement>(null)
  const { theme } = useTheme()
  React.useEffect(() => {
    if (!el.current) return
    const ink = cssVar("--ink-2"), line = cssVar("--line")
    const data = series.map((s) => ({ x, y: s.y, name: s.name, mode: "lines+markers", line: { color: s.color, width: 2 }, marker: { size: 6 }, yaxis: s.axis ?? "y" }))
    Plotly.react(el.current, data as any, {
      height, margin: { l: 48, r: yTitle[1] ? 52 : 12, t: 8, b: 36 }, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
      font: { family: "inherit", size: 11, color: ink }, legend: { orientation: "h", y: -0.25 },
      xaxis: { gridcolor: line, type: "date" }, yaxis: { title: { text: yTitle[0] }, gridcolor: line, zeroline: false },
      ...(yTitle[1] ? { yaxis2: { title: { text: yTitle[1] }, overlaying: "y", side: "right", showgrid: false, zeroline: false } } : {}),
    } as any, { displayModeBar: false, responsive: true })
  }, [x, series, yTitle, height, theme])
  return <div ref={el} className="w-full" />
}

function Kpi({ label, value, note, tone }: { label: string; value: React.ReactNode; note?: string; tone?: string }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-xl bg-card p-3">
      <span className="text-[11px] text-ink-3 uppercase">{label}</span>
      <span className="text-[20px] font-light tabular-nums" style={tone ? { color: tone } : undefined}>{value}</span>
      {note ? <span className="text-[11.5px] text-ink-3">{note}</span> : null}
    </div>
  )
}

function Section({ title, explain, children }: { title: string; explain: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-2 rounded-2xl bg-(--soft) p-3.5">
      <b className="text-[14px] font-medium">{title}</b>
      <span className="text-[12px] leading-relaxed text-ink-2">{explain}</span>
      {children}
    </div>
  )
}

export function BriefDashboard({ facts }: { facts?: Facts }) {
  if (!facts) return null
  const res = facts.results ?? []
  const missions: string[] = facts.plan?.missions ?? []
  const ag = res.filter((r) => r.engine === "agriculture").map((r) => ({ ...r, date: dateOf(r.scene_id, facts.scenes) })).sort((a, b) => a.date.localeCompare(b.date))
  const wa = res.filter((r) => r.engine === "water").map((r) => ({ ...r, date: dateOf(r.scene_id, facts.scenes) })).sort((a, b) => a.date.localeCompare(b.date))
  const ch4 = res.find((r) => r.engine === "methane" && r.records)
  const conf = Object.entries(facts.confounders ?? {})
  const naive = conf.reduce((s, [, v]) => s + (v?.confounder_false_positives?.naive ?? 0), 0)
  const kept = conf.reduce((s, [, v]) => s + (v?.confounder_false_positives?.spectra ?? 0), 0)
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-1.5 text-[12px]">
        {["agriculture", "water", "methane"].map((m) => (
          <span key={m} className={`rounded-full px-2.5 py-1 ${missions.includes(m) ? "bg-foreground text-background" : "bg-(--soft) text-ink-3"}`}>
            {m === "agriculture" ? "Crops" : m === "water" ? "Water" : "Methane"}{missions.includes(m) ? "" : " · not asked in this task"}
          </span>
        ))}
        {facts.plan?.bbox ? <span className="rounded-full bg-(--soft) px-2.5 py-1 text-ink-2">area [{facts.plan.bbox.map((v: number) => v.toFixed(2)).join(", ")}] · {facts.plan.date_start} to {facts.plan.date_end}</span> : null}
      </div>

      {ag.length ? (() => {
        const first = ag[0], last = ag[ag.length - 1]
        const worst = ag.reduce((w, r) => (r.flagged_fraction > w.flagged_fraction ? r : w), ag[0])
        return (
          <Section title={`Crops: ${ag.length} satellite passes screened`}
            explain={`Share of green pixels (NDVI > 0.3) whose red-edge chlorophyll index NDRE is below ${first.ndre_threshold}: a single-date screen, so harvest and ripening also count. The field-by-field severity on the map compares each field with its own history instead.`}>
            <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
              <Kpi label={`flagged on ${last.date}`} value={pct(last.flagged_fraction)} note={`${pct(first.flagged_fraction)} on ${first.date}`} tone={last.flagged_fraction > first.flagged_fraction ? "var(--fail)" : undefined} />
              <Kpi label="worst pass" value={pct(worst.flagged_fraction)} note={worst.date} />
              <Kpi label="flagged area, latest" value={`${n0(last.flagged_px * HA_PER_SAMPLED_PX)} ha`} note={`of ${n0(last.vegetated_px * HA_PER_SAMPLED_PX)} ha green`} />
              <Kpi label="median NDRE, latest" value={last.ndre_median_vegetated ?? "–"} note={first.ndre_median_vegetated != null ? `${first.ndre_median_vegetated} on ${first.date}` : undefined} />
            </div>
            <Line x={ag.map((r) => r.date)} yTitle={["flagged share (%)", ag.some((r) => r.ndre_median_vegetated != null) ? "median NDRE" : undefined]}
              series={[{ name: "flagged share (%)", y: ag.map((r) => +(r.flagged_fraction * 100).toFixed(2)), color: "#E65100" },
                ...(ag.some((r) => r.ndre_median_vegetated != null) ? [{ name: "median NDRE (green pixels)", y: ag.map((r) => r.ndre_median_vegetated ?? null), color: "#2E7D32", axis: "y2" as const }] : [])]} />
            {last.samples?.length ? (
              <div className="flex flex-col gap-1 text-[12px]">
                <span className="text-ink-3">Lowest-NDRE spots on {last.date} (one per 1 km cell): visit these first</span>
                {last.samples.slice(0, 5).map((s: number[], i: number) => <span key={i} className="font-mono tabular-nums">{i + 1}. {s[1].toFixed(5)}, {s[0].toFixed(5)} · NDRE {Number(s[2]).toFixed(3)}</span>)}
              </div>
            ) : null}
          </Section>
        )
      })() : null}

      {wa.length ? (() => {
        const last = wa[wa.length - 1]
        return (
          <Section title={`Water: ${wa.length} passes screened`} explain="Open water is MNDWI > 0. NDCI is a relative algae index (higher = more chlorophyll in the water); above 0.2 is counted as bloom risk. It is not a lab concentration.">
            <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
              <Kpi label={`open water, ${last.date}`} value={`${n0(last.water_px * HA_PER_SAMPLED_PX)} ha`} />
              <Kpi label="bloom-risk water" value={`${n0(last.bloom_risk_px * HA_PER_SAMPLED_PX)} ha`} tone={last.bloom_risk_px ? "var(--fail)" : undefined} />
              <Kpi label="median NDCI" value={last.ndci_p50?.toFixed(3) ?? "–"} />
              <Kpi label="NDCI 95th pct" value={last.ndci_p95?.toFixed(3) ?? "–"} />
            </div>
            <Line x={wa.map((r) => r.date)} yTitle={["NDCI"]} series={[{ name: "median NDCI", y: wa.map((r) => r.ndci_p50), color: "#0277BD" }, { name: "95th percentile", y: wa.map((r) => r.ndci_p95), color: "#C62828" }]} />
          </Section>
        )
      })() : null}

      {ch4 ? (
        <Section title={`Methane: ${ch4.passes_scored} NASA EMIT passes scored`} explain={`${ch4.method}. ${ch4.rule}. Strength is in ppm·m; kg/h is NASA's own estimate, shown only where a record overlaps a NASA plume.`}>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
            <Kpi label="confirmed plumes" value={ch4.confirmed} tone={ch4.confirmed ? "var(--fail)" : undefined} />
            <Kpi label="candidates to review" value={ch4.candidates} />
            <Kpi label="cloudy or no-data passes" value={ch4.passes_cloudy_or_no_data} />
            <Kpi label="records" value={ch4.records_total} />
          </div>
          {ch4.records?.length ? (
            <table className="w-full text-[12px] tabular-nums">
              <thead><tr className="text-left text-ink-3"><th className="py-1 font-normal">status</th><th className="font-normal">date</th><th className="font-normal">where</th><th className="font-normal">peak ppm·m</th><th className="font-normal">NASA estimate</th></tr></thead>
              <tbody>{ch4.records.slice(0, 8).map((r: any) => (
                <tr key={r.id} className="border-t border-line"><td className={`py-1 ${r.status === "confirmed" ? "text-fail" : ""}`}>{r.status}</td><td>{r.date}</td><td className="font-mono">{r.centroid[1].toFixed(4)}, {r.centroid[0].toFixed(4)}</td><td>{n0(r.max_ppm_m)}</td>
                  <td>{r.nasa_estimate?.[0]?.emission_kg_h != null ? `${n0(r.nasa_estimate[0].emission_kg_h)} ± ${n0(r.nasa_estimate[0].uncertainty_kg_h)} kg/h` : r.overlaps_nasa_plume ? "NASA plume, rate NA" : "–"}</td></tr>
              ))}</tbody>
            </table>
          ) : <span className="text-[12px] text-ink-3">{ch4.hint ?? "No plume in the scored passes."}</span>}
        </Section>
      ) : null}

      {conf.length ? (
        <Section title="Confounder check" explain="A random sample of pixels from the first passes: how many a naive single-index rule would flag that are really clouds, shadows, roofs, water or bare soil, and how many SPECTRA's checks still flag.">
          <div className="grid grid-cols-2 gap-2 md:grid-cols-3">
            <Kpi label="naive false alarms" value={naive} />
            <Kpi label="after SPECTRA's checks" value={kept} tone="var(--pass)" />
            <Kpi label="removed" value={naive ? pct(1 - kept / naive, 0) : "–"} />
          </div>
        </Section>
      ) : null}
    </div>
  )
}

/** Minimal markdown for the language model's brief: headings, bold, bullets, paragraphs. */
export function BriefText({ text }: { text: string }) {
  const bold = (s: string) => s.split(/(\*\*[^*]+\*\*)/).map((p, i) => (p.startsWith("**") && p.endsWith("**") ? <b key={i} className="font-semibold">{p.slice(2, -2)}</b> : p))
  const blocks = text.replace(/\r/g, "").split(/\n{2,}/)
  return (
    <div className="flex flex-col gap-2 text-[13px] leading-relaxed text-ink-2">
      {blocks.map((b, i) => {
        const lines = b.split("\n").filter(Boolean)
        if (lines[0]?.startsWith("#")) return <b key={i} className="text-[15px] font-semibold text-foreground">{bold(lines[0].replace(/^#+\s*/, ""))}{lines.length > 1 ? <span className="block text-[13px] font-normal text-ink-2">{bold(lines.slice(1).join(" "))}</span> : null}</b>
        if (lines.every((l) => /^\s*[-*]\s/.test(l))) return <ul key={i} className="list-disc pl-5">{lines.map((l, j) => <li key={j}>{bold(l.replace(/^\s*[-*]\s/, ""))}</li>)}</ul>
        return <p key={i}>{bold(lines.join(" "))}</p>
      })}
    </div>
  )
}
