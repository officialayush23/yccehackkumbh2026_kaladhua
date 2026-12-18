import * as React from "react"
import { CloudIcon, MapPinIcon } from "lucide-react"
import { api, type LayerStats } from "@/lib/api"

const ha = (v: number) => (v >= 100 ? `${Math.round(v).toLocaleString()} ha` : `${v.toFixed(1)} ha`)
const fmt = (d: string) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short" })

/** What the layer on the map says: colours, hectares per colour, where it is highest and lowest, and for clouds which dates had them. */
export function LayerPanel({ sceneId, layer, onFly, onScene }: { sceneId?: string; layer: string; onFly: (lon: number, lat: number) => void; onScene: (id: string) => void }) {
  const [s, setS] = React.useState<LayerStats>()
  const [err, setErr] = React.useState<string>()
  React.useEffect(() => {
    setS(undefined); setErr(undefined)
    if (!sceneId || !layer || ["rgb", "swir", "falsecolor"].includes(layer)) return
    api.layerStats(sceneId, layer).then(setS).catch((e) => setErr(e.message))
  }, [sceneId, layer])
  if (!layer || ["rgb", "swir", "falsecolor"].includes(layer)) return null
  if (err) return <section className="rounded-2xl bg-card p-5 text-[13px] text-ink-2">Map statistics not available: {err}</section>
  if (!s) return <section className="rounded-2xl bg-card p-5 text-[13px] text-ink-3">Reading the map layer…</section>
  if (!s.classes) return null
  const total = s.classes.reduce((a, c) => a + c.ha, 0) || 1
  const isCloud = layer === "quality"
  const cloudToday = (s.cloud_pct ?? 0) + (s.shadow_pct ?? 0)
  return (
    <section className="flex flex-col gap-3 rounded-2xl bg-card p-5">
      <span className="text-[11.5px] font-medium text-ink-3 uppercase">On the map · {fmt(s.date)}</span>
      <h3 className="text-[16px] font-semibold">{s.title}</h3>
      {isCloud ? (
        <div className="flex flex-col gap-2 text-[13px]">
          <p className="text-ink-2">
            {cloudToday < 0.5 ? <>No cloud or cloud shadow over this area on {fmt(s.date)}: every pixel could be scored.</>
              : <>On {fmt(s.date)}: <b>{s.cloud_pct}%</b> cloud and <b>{s.shadow_pct}%</b> cloud shadow. Those pixels are never scored, so they cannot raise a false alarm.</>}
          </p>
          {s.cloudiest?.some((c) => c.cloud_pct + c.shadow_pct >= 1) ? (
            <div className="flex flex-col gap-1.5">
              <span className="text-[12px] text-ink-3">Cloudiest passes this season (click to show):</span>
              {s.cloudiest.filter((c) => c.cloud_pct + c.shadow_pct >= 1).map((c) => (
                <button key={c.scene_id} onClick={() => onScene(c.scene_id)} className="flex items-center gap-2 rounded-xl bg-(--soft) px-3 py-1.5 text-left hover:bg-(--line)">
                  <CloudIcon className="size-4 text-ink-3" /><b className="w-14 font-medium">{fmt(c.date)}</b>
                  <span className="text-ink-2">{c.cloud_pct}% cloud · {c.shadow_pct}% shadow</span>
                </button>
              ))}
            </div>
          ) : <span className="text-[12px] text-ink-3">No pass this season had more than 1% cloud over this area.</span>}
        </div>
      ) : null}
      <div className="flex h-3 overflow-hidden rounded-full bg-(--soft)">
        {s.classes.map((c) => <div key={c.label} title={`${c.label}: ${ha(c.ha)}`} style={{ width: `${(c.ha / total) * 100}%`, background: c.color }} />)}
      </div>
      <div className="flex flex-col gap-1.5">
        {s.classes.map((c) => (
          <div key={c.label} className="flex items-start gap-2 text-[12.5px]">
            <span className="mt-1 size-3 shrink-0 rounded-sm" style={{ background: c.color }} />
            <span className="w-[110px] shrink-0 font-medium">{c.label}</span>
            <span className="flex-1 text-ink-2">{c.meaning}</span>
            <span className="tabular-nums text-ink-2">{ha(c.ha)}</span>
          </div>
        ))}
      </div>
      {s.lowest?.length ? (
        <div className="grid grid-cols-2 gap-2 text-[12.5px]">
          {([["Lowest", s.lowest], ["Highest", s.highest ?? []]] as const).map(([k, rows]) => (
            <div key={k} className="flex flex-col gap-1">
              <span className="text-[12px] text-ink-3">{k} in 2 km sectors</span>
              {rows.map((r) => (
                <button key={r.sector} onClick={() => onFly(r.lon, r.lat)} className="flex items-center gap-2 rounded-xl bg-(--soft) px-2.5 py-1.5 text-left hover:bg-(--line)">
                  <b className="w-7">{r.sector}</b><span className="flex-1 tabular-nums text-ink-2">median {r.median}</span><MapPinIcon className="size-3.5 text-ink-3" />
                </button>
              ))}
            </div>
          ))}
        </div>
      ) : null}
      {s.comparison ? <BaselineVsModel c={s.comparison} /> : null}
      {s.lowest?.length ? <span className="text-[11.5px] text-ink-3">Sectors: rows A–F north to south, columns 1–6 west to east. Click one to fly there.</span> : null}
    </section>
  )
}

/** Baseline next to our model, with the number that compares them. Used under every map layer and on the methane card. */
export function BaselineVsModel({ c }: { c: NonNullable<LayerStats["comparison"]> }) {
  const v = c.model.value
  return (
    <div className="flex flex-col gap-2 rounded-xl border border-line p-3 text-[12.5px]">
      <span className="text-[11.5px] font-medium text-ink-3 uppercase">Baseline vs our model</span>
      <div className="grid grid-cols-2 gap-2">
        <div className="flex flex-col gap-1 rounded-lg bg-(--soft) p-2.5">
          <span className="text-[11px] text-ink-3 uppercase">Baseline</span>
          <b className="font-medium">{c.baseline.name}</b>
          <span className="text-ink-2">{c.baseline.what}</span>
          <span className="text-ink-2">{c.baseline.score}</span>
        </div>
        <div className="flex flex-col gap-1 rounded-lg p-2.5" style={{ background: "#E3F2FD" }}>
          <span className="text-[11px] text-ink-3 uppercase">Our model</span>
          <b className="font-medium">{c.model.name}</b>
          <span className="text-ink-2">{c.model.what}</span>
          {v ? <span>On this date: median <b>{v.median}</b> {c.model.unit} (10th–90th percentile {v.p10}–{v.p90}) over {v.pixels.toLocaleString()} pixels</span> : null}
          <span className="text-ink-2">{c.model.score}</span>
        </div>
      </div>
      {c.verdict ? <span className="text-ink-2">{c.verdict}</span> : null}
    </div>
  )
}
