import * as React from "react"
import { Link } from "react-router-dom"
import { api, type Ch4Region } from "@/lib/api"

type Row = { method: string; ours: boolean; granules: number; events: number; events_touched: number; touch_false_alerts: number; touch_false_alerts_per_granule: number }
type Bench = { regions: Record<string, Row[]>; found_means: string; false_means: string; vetting_rule: string }

const SHOW = ["MAPL-EMIT v4 (frozen)", "MAPL-EMIT v4 + core spectral vetting t>=2 (ours)", "Mag1c-SAS + LinkNet p>0.16 (frozen)"]
const LABEL: Record<string, string> = {
  "MAPL-EMIT v4 (frozen)": "Pretrained: MAPL-EMIT (Google + NASA JPL), all alerts",
  "MAPL-EMIT v4 + core spectral vetting t>=2 (ours)": "Our product: MAPL alerts confirmed by our methane spectrum check",
  "Mag1c-SAS + LinkNet p>0.16 (frozen)": "Pretrained: Mag1c-SAS + LinkNet",
}

/** The methane product path: MAPL-EMIT proposes plumes, our check confirms them. Records per region and the benchmark behind them. */
export function Ch4Product({ compact = false }: { compact?: boolean }) {
  const [regions, setRegions] = React.useState<Ch4Region[]>()
  const [bench, setBench] = React.useState<Bench | null>()
  React.useEffect(() => {
    api.ch4Regions().then(setRegions).catch(() => setRegions([]))
    api.ch4Benchmark().then((b) => setBench(b as Bench)).catch(() => setBench(null))
  }, [])
  if (!regions?.length && !bench) return null
  return (
    <div className="flex flex-col gap-3 rounded-(--radius-card) bg-card p-5 text-[13px]">
      <span className="text-[11.5px] font-medium text-ink-3 uppercase">Plume records · MAPL-EMIT proposes, our check confirms</span>
      <b className="text-[16px] font-medium">Every plume MAPL finds becomes a record. "Confirmed" needs a clear, dry pixel and methane in the plume's own spectrum; the rest wait for a person.</b>
      {regions?.length ? (
        <div className="flex flex-wrap gap-2">
          {regions.map((r) => (
            <Link key={r.region} to="/methane" className="rounded-2xl bg-(--soft) px-3 py-2 hover:bg-(--line)">
              <b className="font-medium capitalize">{r.region}</b> · {r.scenes} passes · <b className="text-fail">{r.confirmed} confirmed</b> · {r.records - r.confirmed} to review
            </Link>
          ))}
        </div>
      ) : null}
      {bench && !compact ? Object.entries(bench.regions).filter(([n]) => n !== "nagpur").map(([name, rows]) => {
        const shown = SHOW.map((m) => rows.find((r) => r.method === m)).filter(Boolean) as Row[]
        if (!shown.length) return null
        return (
          <table key={name} className="w-full text-[12.5px] tabular-nums">
            <thead><tr className="text-left text-ink-3"><th className="py-1 font-normal capitalize">{name} · {shown[0].granules} passes · {shown[0].events} NASA plumes</th><th className="pr-3 font-normal">found</th><th className="font-normal">false alerts</th></tr></thead>
            <tbody>{shown.map((r) => (
              <tr key={r.method} className={`border-t border-line ${r.ours ? "font-semibold" : ""}`}>
                <td className="py-1 pr-2">{LABEL[r.method] ?? r.method}</td>
                <td className="pr-3">{r.events_touched} / {r.events}</td>
                <td>{r.touch_false_alerts} ({r.touch_false_alerts_per_granule} per pass)</td>
              </tr>
            ))}</tbody>
          </table>
        )
      }) : null}
      {bench && !compact ? (
        <span className="text-[11.5px] text-ink-3">
          Found = {bench.found_means}. False = {bench.false_means}. The spectrum cut-off was chosen on Mumbai only, so Delhi is an unseen test. Few plumes: one more or less moves the rate a lot.
          Nagpur: no NASA plume in its pass; every method raised 0 alerts there.
        </span>
      ) : null}
    </div>
  )
}
