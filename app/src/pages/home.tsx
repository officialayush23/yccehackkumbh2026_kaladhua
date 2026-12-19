import * as React from "react"
import { Link } from "react-router-dom"
import { ArrowRightIcon } from "lucide-react"
import { useAuth } from "@/lib/auth"
import { SECTOR_LIST, persona, type SectorId } from "@/lib/sectors"
import { listSessions, type SessionRow } from "@/lib/sessions"
import { api, type Ch4Region, type CropsAnswer, type WaterAnswer } from "@/lib/api"
import { useScenes } from "@/lib/scenes"

/** Everything at once: the latest answer of every sector, live from the engine. */
function DistrictGlance() {
  const { scenes, scene } = useScenes()
  const s2 = scene?.instrument === "Sentinel-2" ? scene : scenes.find((x) => x.instrument === "Sentinel-2")
  const [crops, setCrops] = React.useState<CropsAnswer | null>()
  const [water, setWater] = React.useState<WaterAnswer | null>()
  const [ch4, setCh4] = React.useState<Ch4Region[] | null>()
  React.useEffect(() => {
    if (!s2) return
    api.cropsAnswer(s2.scene_id).then(setCrops).catch(() => setCrops(null))
    api.waterAnswer(s2.scene_id).then(setWater).catch(() => setWater(null))
  }, [s2?.scene_id])
  React.useEffect(() => { api.ch4Regions().then(setCh4).catch(() => setCh4(null)) }, [])
  const lake = water?.lakes?.[0]
  const top = crops?.visit_first?.[0]
  const conf = ch4?.reduce((n, r) => n + (r.confirmed ?? 0), 0)
  const box = "flex flex-col gap-2 rounded-(--radius-card) bg-card p-5"
  const big = "text-[28px] leading-tight font-light"
  const wait = <span className="text-[13px] text-ink-3">Reading the engine…</span>
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-baseline justify-between">
        <span className="text-[12px] font-medium text-ink-3 uppercase">Everything at once{crops?.date ? ` · latest pass ${crops.date}` : ""}</span>
        <span className="text-[12px] text-ink-3">For district officers and anyone who needs the whole picture</span>
      </div>
      <div className="grid grid-cols-1 gap-(--space-grid) md:grid-cols-3">
        <Link to="/sector/crops" className={box + " hover:shadow-md"}>
          <span className="text-[13px] font-semibold">Crops</span>
          {crops === undefined ? wait : crops ? (<>
            <span className={big}>{crops.stressed_ha.toFixed(1)} ha</span>
            <span className="text-[13px] text-ink-2">moderate or severe stress{crops.stressed_prev_ha != null ? `, was ${crops.stressed_prev_ha.toFixed(1)} ha on ${crops.prev_date}` : ""}</span>
            {top ? <span className="text-[12.5px] text-ink-3">Visit first: sector {top.sector}, {top.stressed_ha.toFixed(1)} ha stressed</span> : null}
          </>) : <span className="text-[13px] text-ink-3">No crop answer for this area yet</span>}
        </Link>
        <Link to="/sector/water" className={box + " hover:shadow-md"}>
          <span className="text-[13px] font-semibold">Water</span>
          {water === undefined ? wait : lake ? (<>
            <span className={big}>{lake.name}</span>
            <span className="text-[13px] text-ink-2">needs attention first: {(lake.now.algae_classes_pct?.["bloom-risk"] ?? 0).toFixed(0)}% of its water at algae bloom risk{(lake.now.weed_pct ?? 0) >= 1 ? `, weed on ${lake.now.weed_pct?.toFixed(0)}% of the lake` : ", no weed mats on open water"}</span>
            <span className="text-[12.5px] text-ink-3">{water?.lakes.length} lakes ranked on {water?.date}</span>
          </>) : <span className="text-[13px] text-ink-3">No lake found in this area</span>}
        </Link>
        <Link to="/sector/methane" className={box + " hover:shadow-md"}>
          <span className="text-[13px] font-semibold">Methane</span>
          {ch4 === undefined ? wait : ch4 ? (<>
            <span className={big}>{conf} confirmed</span>
            <span className="text-[13px] text-ink-2">plumes across {ch4.length} regions, each checked against its own spectrum</span>
            <span className="text-[12.5px] text-ink-3">{ch4.map((r) => `${r.region} ${r.confirmed}`).join(" · ")}</span>
          </>) : <span className="text-[13px] text-ink-3">No methane records yet</span>}
        </Link>
      </div>
    </div>
  )
}

export function HomePage() {
  const { user, profiles } = useAuth()
  const [recent, setRecent] = React.useState<SessionRow[]>([])
  React.useEffect(() => { listSessions(undefined, 6).then(setRecent).catch(() => setRecent([])) }, [user?.id])
  const name = (user?.user_metadata?.name as string) || user?.email?.split("@")[0]

  return (
    <div className="mx-auto flex max-w-[1180px] flex-col gap-8 py-4">
      <div className="flex flex-col gap-2">
        <h1 className="text-[30px] font-light">Namaste{name ? `, ${name}` : ""}. What are you looking after?</h1>
        <p className="text-[15px] text-ink-2">Pick a sector. Inside it you choose your role, so SPECTRA answers the questions that role actually asks.</p>
      </div>
      <DistrictGlance />
      <div className="grid grid-cols-1 gap-(--space-grid) md:grid-cols-3">
        {SECTOR_LIST.map((s) => {
          const prof = profiles[s.id as SectorId]
          const role = prof ? persona(s.id, prof.persona) : undefined
          return (
            <Link key={s.id} to={`/sector/${s.id}`} className="group flex flex-col gap-4 rounded-(--radius-card) bg-card p-6 transition-shadow hover:shadow-md">
              <span className="flex size-12 items-center justify-center rounded-full" style={{ background: s.bg, color: s.color }}><s.icon className="size-6" /></span>
              <div className="flex flex-col gap-1">
                <span className="text-[20px] font-semibold">{s.label}</span>
                <span className="text-[13.5px] text-ink-2">{s.tagline}</span>
              </div>
              <div className="mt-auto flex items-center justify-between rounded-2xl bg-(--soft) px-4 py-3 text-[13px]">
                {role ? <span>You are: <b className="font-semibold">{role.label}</b></span> : <span className="text-ink-2">Choose your role</span>}
                <ArrowRightIcon className="size-4 transition-transform group-hover:translate-x-0.5" />
              </div>
              <span className="text-[11.5px] text-ink-3">{s.sensor}</span>
            </Link>
          )
        })}
      </div>
      {recent.length ? (
        <div className="flex flex-col gap-3">
          <span className="text-[12px] font-medium text-ink-3 uppercase">Continue where you left off</span>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
            {recent.map((r) => {
              const S = SECTOR_LIST.find((x) => x.id === r.sector)
              return (
                <Link key={r.id} to={`/session/${r.id}`} className="flex items-center gap-3 rounded-2xl bg-card px-4 py-3 hover:bg-(--soft)">
                  {S ? <span className="flex size-8 shrink-0 items-center justify-center rounded-full" style={{ background: S.bg, color: S.color }}><S.icon className="size-4" /></span> : null}
                  <span className="flex min-w-0 flex-col">
                    <span className="truncate text-[13.5px]">{r.title || r.goal || "Session"}</span>
                    <span className="text-[11.5px] text-ink-3">{S?.label} · {persona(r.sector, r.persona ?? undefined)?.label ?? r.persona} · {new Date(r.updated_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</span>
                  </span>
                </Link>
              )
            })}
          </div>
        </div>
      ) : null}
    </div>
  )
}
