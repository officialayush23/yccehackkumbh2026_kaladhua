import Plotly from "plotly.js-dist-min";
import { useEffect, useRef } from "react";
import { PixelResponse } from "../lib/api";

const BANDS = [
  { x0: 1340, x1: 1450, label: "H₂O" },
  { x0: 1790, x1: 1960, label: "H₂O" },
  { x0: 2200, x1: 2400, label: "CH₄ window" },
];

export function SpectrumPanel({ data, latency }: { data?: PixelResponse; latency?: number }) {
  const el = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!el.current || !data) return;
    const traces: any[] = [
      { x: data.wavelengths, y: data.values, mode: "lines", name: data.acquired?.slice(0, 10) || "pixel", line: { color: "#22d3ee", width: 2 }, connectgaps: false },
    ];
    if (data.compare?.values) {
      traces.push({ x: data.wavelengths, y: data.compare.values, mode: "lines", name: data.compare.acquired?.slice(0, 10), line: { color: "#f59e0b", width: 1.5, dash: "dot" } });
    }
    Plotly.react(el.current, traces, {
      paper_bgcolor: "transparent", plot_bgcolor: "transparent", font: { color: "#cbd5e1", size: 11 },
      margin: { l: 48, r: 12, t: 8, b: 36 }, height: 260,
      xaxis: { title: "wavelength (nm)", range: [380, 2500], gridcolor: "#1e293b" },
      yaxis: { title: data.units || "value", gridcolor: "#1e293b" },
      shapes: BANDS.map((b) => ({ type: "rect", xref: "x", yref: "paper", x0: b.x0, x1: b.x1, y0: 0, y1: 1, fillcolor: "#64748b", opacity: 0.12, line: { width: 0 } })),
      legend: { orientation: "h", y: 1.12 },
    }, { displayModeBar: false, responsive: true });
  }, [data]);

  if (!data) return <div className="panel muted">Click any pixel on the scene to see its spectrum.</div>;
  const c = data.classification;
  const feats = data.agriculture ?? data.water;
  return (
    <div className="panel">
      <div className="row">
        <span className={`badge ${latency !== undefined && latency < 500 ? "ok" : "warn"}`}>
          {latency?.toFixed(0)} ms end-to-end · {data.latency_ms.total_server} ms server
        </span>
        <span className="muted mono">{data.granule_id}</span>
      </div>
      <div ref={el} />
      {c && (
        <div className="row">
          <span className={`class class-${c.class}`}>{c.class.replace("_", " ")}</span>
          <span className="muted">{c.reasons.join(" · ")}</span>
        </div>
      )}
      {feats && (
        <table className="feats"><tbody>
          {Object.entries(feats).map(([k, v]) => (
            <tr key={k}><td>{k}</td><td className="mono">{typeof v === "number" ? v.toFixed(4) : v}</td></tr>
          ))}
        </tbody></table>
      )}
      <div className="muted small">pixel ({data.row}, {data.col}) · {data.pixel_center.map((v) => v.toFixed(5)).join(", ")} · {data.masked_bands} water-vapour bands masked</div>
    </div>
  );
}
