import Plotly from "plotly.js-dist-min"
import * as React from "react"

import { Badge } from "@/components/ui/badge"
import type { SeriesResponse } from "@/lib/api"

const SEV: Record<string, any> = { severe: "fail", moderate: "review", watch: "notchecked", healthy: "pass", "not assessed": "phys" }

function css(name: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#888"
}

/** Temporal change at the clicked pixel: indices on every ingested date, deltas, severity, multi-date differencing. */
export function TemporalPanel({ data, current }: { data: SeriesResponse; current?: string }) {
  const el = React.useRef<HTMLDivElement>(null)
  const rows = data.series
  React.useEffect(() => {
    if (!el.current || !rows.length) return
    const x = rows.map((r) => r.date)
    const line = (y: (number | null)[], name: string, color: string, dash = "solid") =>
      ({ x, y, name, mode: "lines+markers", line: { color, width: 2, dash }, marker: { size: 6, symbol: rows.map((r) => (r.quality === "clear" ? "circle" : "x")) } })
    Plotly.react(el.current, [
      line(rows.map((r) => r.ndvi), "NDVI", "#2E7D32"),
      line(rows.map((r) => r.ndre), "NDRE red-edge", "#0066B3"),
      line(rows.map((r) => r.vari), "VARI (RGB only)", "#A35F00", "dot"),
    ], {
      height: 210, margin: { l: 40, r: 10, t: 8, b: 30 }, paper_bgcolor: "transparent", plot_bgcolor: "transparent",
      font: { family: "inherit", size: 11, color: css("--ink-2") }, legend: { orientation: "h", y: -0.25 },
      xaxis: { gridcolor: css("--line") }, yaxis: { gridcolor: css("--line"), zeroline: false },
      shapes: current ? [{ type: "line", x0: current, x1: current, yref: "paper", y0: 0, y1: 1, line: { color: css("--ink-3"), dash: "dot", width: 1 } }] : [],
    }, { displayModeBar: false, responsive: true })
  }, [rows, current])

  const now = rows.find((r) => r.date === current) ?? rows[rows.length - 1]
  const td = data.temporal_differencing
  return (
    <div className="flex flex-col gap-2 rounded-2xl bg-(--soft) p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[12px] font-medium text-ink-3 uppercase">Temporal change · {rows.length} dates</span>
        {now ? <Badge variant={SEV[now.severity] ?? "phys"}>red-edge: {now.severity}</Badge> : null}
        {now ? <Badge variant={SEV[now.rgb_severity] ?? "phys"}>RGB only: {now.rgb_severity}</Badge> : null}
      </div>
      <div ref={el} />
      {td ? (
        <div className="text-[13px] text-ink-2">
          <b>Multi-date differencing:</b> max NDVI {td.max_ndvi}, change {td.amplitude} over {td.dates_used} clear dates → {td.verdict}.
        </div>
      ) : null}
      {data.lead_time ? (
        <div className="text-[13px] text-ink-2">
          <b>Before RGB?</b> red-edge onset {data.lead_time.spectral_onset ?? "none"}, RGB onset {data.lead_time.rgb_onset ?? "none"}
          {data.lead_time.days_earlier_than_rgb != null ? ` → ${data.lead_time.days_earlier_than_rgb} days earlier than RGB.` : "."}
          {data.lead_time.note ? ` ${data.lead_time.note}.` : ""}
        </div>
      ) : null}
      <table className="w-full text-[12px] tabular-nums">
        <thead><tr className="text-ink-3"><th className="text-left">date</th><th>quality</th><th>NDVI</th><th>NDRE</th><th>ΔNDRE</th><th>z red-edge</th><th>z RGB</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.date} className={`border-t border-line ${r.date === current ? "font-semibold" : ""}`}>
              <td>{r.date}</td><td className="text-center">{r.quality}</td><td className="text-center">{r.ndvi?.toFixed(3) ?? "–"}</td>
              <td className="text-center">{r.ndre?.toFixed(3) ?? "–"}</td><td className="text-center">{r.delta?.ndre != null ? (r.delta.ndre > 0 ? "+" : "") + r.delta.ndre.toFixed(3) : "–"}</td>
              <td className="text-center">{r.z_ndre ?? "–"}</td><td className="text-center">{r.z_vari ?? "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
