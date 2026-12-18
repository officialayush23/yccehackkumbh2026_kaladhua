import Plotly from "plotly.js-dist-min"
import * as React from "react"
import { useTheme } from "@/components/theme-provider"

export type Trace = { name: string; y: (number | null)[]; color: string; dash?: "solid" | "dot" | "dash"; width?: number; band?: { lo: (number | null)[]; hi: (number | null)[] } }

const ABSORPTION = [
  { x0: 1340, x1: 1450, label: "H₂O" },
  { x0: 1790, x1: 1960, label: "H₂O" },
  { x0: 2200, x1: 2400, label: "CH₄" },
]
const FEATURES = [
  { x: 680, label: "chlorophyll" },
  { x: 720, label: "red edge" },
  { x: 970, label: "canopy H₂O" },
]

function cssVar(name: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#888"
}

export function SpectrumChart({ wavelengths, traces, units, height = 340, sparse }: { wavelengths: number[]; traces: Trace[]; units: string; height?: number; sparse?: boolean }) {
  const el = React.useRef<HTMLDivElement>(null)
  const { theme } = useTheme()

  React.useEffect(() => {
    if (!el.current) return
    const ink = cssVar("--ink-2"), line = cssVar("--line"), ink3 = cssVar("--ink-3")
    const data: any[] = []
    for (const t of traces) {
      if (t.band) {
        data.push({ x: wavelengths, y: t.band.hi, mode: "lines", line: { width: 0 }, hoverinfo: "skip", showlegend: false })
        data.push({ x: wavelengths, y: t.band.lo, mode: "lines", line: { width: 0 }, fill: "tonexty", fillcolor: t.color + "22", hoverinfo: "skip", showlegend: false })
      }
      data.push({
        x: wavelengths, y: t.y, name: t.name, mode: sparse ? "lines+markers" : "lines", connectgaps: false,
        line: { color: t.color, width: t.width ?? 2, dash: t.dash ?? "solid", shape: "linear" }, marker: { size: 6 },
        hovertemplate: "%{x:.0f} nm · %{y:.4f}<extra>" + t.name + "</extra>",
      })
    }
    Plotly.react(el.current, data, {
      paper_bgcolor: "transparent", plot_bgcolor: "transparent", height,
      font: { family: "Segoe UI Variable Text, Segoe UI, system-ui, sans-serif", color: ink, size: 11.5 },
      margin: { l: 52, r: 12, t: 38, b: 44 },
      xaxis: { title: { text: "wavelength (nm)" }, range: [370, 2510], gridcolor: line, zeroline: false },
      yaxis: { title: { text: units || "value" }, gridcolor: line, zeroline: false, rangemode: "tozero" },
      shapes: [
        ...ABSORPTION.map((b) => ({ type: "rect", xref: "x", yref: "paper", x0: b.x0, x1: b.x1, y0: 0, y1: 1, fillcolor: ink3, opacity: 0.1, line: { width: 0 } })),
        ...FEATURES.map((f) => ({ type: "line", xref: "x", yref: "paper", x0: f.x, x1: f.x, y0: 0, y1: 1, line: { color: ink3, width: 1, dash: "dot" }, opacity: 0.5 })),
      ],
      annotations: [...ABSORPTION, ...FEATURES.map((f) => ({ x0: f.x, x1: f.x, label: f.label }))].map((a: any) => ({
        x: (a.x0 + a.x1) / 2, y: 1, xref: "x", yref: "paper", yanchor: "bottom", yshift: a.label === "red edge" ? 13 : 2, xanchor: a.label === "chlorophyll" ? "right" : a.label === "red edge" ? "left" : "center", text: a.label, showarrow: false, font: { size: 9.5, color: ink3 },
      })),
      legend: { orientation: "h", y: -0.3, yanchor: "top", font: { size: 11 } },
      hovermode: "x unified",
    } as any, { displayModeBar: false, responsive: true })
  }, [wavelengths, traces, units, height, theme, sparse])

  React.useEffect(() => () => { if (el.current) Plotly.purge(el.current) }, [])
  return <div ref={el} className="w-full" />
}
