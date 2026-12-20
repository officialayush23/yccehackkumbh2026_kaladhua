import * as React from "react"
import { Link, useNavigate } from "react-router-dom"

import { SEVERITY_BADGE, STATUS_BADGE, fmtDate, fmtInt } from "@/components/methane-record"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Spinner } from "@/components/ui/spinner"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api, ch4RecordScene, type Brief, type Ch4Record, type MonitorAlert, type MonitorStatus } from "@/lib/api"
import { adminPath } from "@/lib/nav"
import { sceneLabel, useScenes } from "@/lib/scenes"

function EmptyCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card><CardContent>
      <Empty><EmptyHeader><EmptyTitle>{title}</EmptyTitle><EmptyDescription>{children}</EmptyDescription></EmptyHeader></Empty>
    </CardContent></Card>
  )
}

type MethaneRow = Ch4Record & { region: string }

const methanePath = (r: MethaneRow) =>
  `/methane?${new URLSearchParams({ region: r.region, scene: ch4RecordScene(r), record: r.id })}`

/** Methane records from every region the engine has processed: confirmed first, then candidates, newest first. */
function MethaneAlerts() {
  const navigate = useNavigate()
  const [rows, setRows] = React.useState<MethaneRow[]>()
  const [err, setErr] = React.useState<string>()

  React.useEffect(() => {
    let live = true
    api.ch4Regions()
      .then((regions) => Promise.all(regions.map((g) => api.ch4Records(g.region).then((rs) => rs.map((r) => ({ ...r, region: g.region }))))))
      .then((all) => {
        if (!live) return
        const rank = (s: string) => (s === "confirmed" ? 0 : 1)
        setRows(all.flat().sort((a, b) => rank(a.status) - rank(b.status) || b.date_utc.localeCompare(a.date_utc) || b.score - a.score))
      })
      .catch((e) => { if (live) setErr(String(e.message ?? e)) })
    return () => { live = false }
  }, [])

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-[17px]">Methane plumes</CardTitle>
        <CardDescription>
          Plume records from NASA EMIT scenes in every processed region. Confirmed plumes passed every check; candidates failed at least one.
          Click a row to open it on the Methane page.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {err ? <span className="text-[13px] text-ink-3">Methane records are read from the local engine, which is not answering ({err}).</span> : null}
        {!rows && !err ? <div className="flex items-center gap-2 text-[13px] text-ink-3"><Spinner />Loading methane records</div> : null}
        {rows && rows.length === 0 ? <span className="text-[13px] text-ink-3">No methane records in any processed region.</span> : null}
        {rows && rows.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Status</TableHead>
                <TableHead>Date (UTC)</TableHead>
                <TableHead>Region</TableHead>
                <TableHead>Latitude, longitude</TableHead>
                <TableHead>Severity</TableHead>
                <TableHead className="text-right">Peak enhancement</TableHead>
                <TableHead>NASA plume</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => {
                const st = STATUS_BADGE[r.status] ?? STATUS_BADGE.candidate
                const sev = SEVERITY_BADGE[r.severity] ?? SEVERITY_BADGE.low
                return (
                  <TableRow key={r.id} className="cursor-pointer" onClick={() => navigate(methanePath(r))}>
                    <TableCell><Link to={methanePath(r)} onClick={(e) => e.stopPropagation()}><Badge variant={st.variant}>{st.label}</Badge></Link></TableCell>
                    <TableCell className="tabular-nums">{fmtDate(r.date_utc)}</TableCell>
                    <TableCell className="capitalize">{r.region.replaceAll("_", " ")}</TableCell>
                    <TableCell className="font-mono tabular-nums">{r.centroid[1].toFixed(5)}, {r.centroid[0].toFixed(5)}</TableCell>
                    <TableCell><Badge variant={sev.variant}>{sev.label}</Badge></TableCell>
                    <TableCell className="text-right tabular-nums">{fmtInt(r.measurements.max_ppm_m)} ppm·m</TableCell>
                    <TableCell className="text-ink-2">{r.reference?.overlaps_nasa_plume ? "overlaps" : "none"}</TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        ) : null}
      </CardContent>
    </Card>
  )
}

/** Continuous monitoring: new passes fetched in the background, alerts raised, emailed when set up. */
function MonitorPanel() {
  const [st, setSt] = React.useState<MonitorStatus>()
  const [al, setAl] = React.useState<MonitorAlert[]>([])
  const [note, setNote] = React.useState<string>()
  const load = React.useCallback(() => {
    api.monitor().then(setSt).catch(() => setSt(undefined))
    api.monitorAlerts().then(setAl).catch(() => setAl([]))
  }, [])
  React.useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t) }, [load])
  const when = (t: number | null) => (t ? new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "not yet")
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-[17px]">Continuous monitoring</CardTitle>
        <CardDescription>
          Every {st?.interval_h ?? 6} hours SPECTRA looks for new Sentinel-2 passes over every watched area, downloads them in the background, compares each with the
          previous pass and raises an alert. Last check {when(st?.last_run ?? null)}{st?.next_run ? `, next ${when(st.next_run)}` : ""}.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <button className="rounded-full bg-ink px-4 py-1.5 text-[13px] text-white disabled:opacity-50" disabled={st?.running}
            onClick={() => api.monitorRun().then(() => { setNote("Checking every area now; downloads run in the background."); setTimeout(load, 3000) })}>
            {st?.running ? "Checking…" : "Check now"}
          </button>
          {st?.email.configured ? (
            <>
              <Badge variant="outline">Email alerts to {st.email.to}</Badge>
              <button className="rounded-full border px-3 py-1 text-[12.5px]" onClick={() => api.monitorTestEmail().then((r) => setNote(`Test email: ${r.result}`))}>Send a test email</button>
            </>
          ) : (
            <span className="text-[12.5px] text-ink-3">Email is off: set SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD and SMTP_FROM_EMAIL in backend\.env (ALERT_EMAIL_TO is optional) and restart the engine. Alerts are still kept here.</span>
          )}
          {note ? <span className="text-[12.5px] text-ink-2">{note}</span> : null}
        </div>
        {st?.areas?.length ? (
          <Table>
            <TableHeader><TableRow><TableHead>Watched area</TableHead><TableHead>Newest pass on disk</TableHead><TableHead>Last check</TableHead></TableRow></TableHeader>
            <TableBody>{st.areas.map((a) => (
              <TableRow key={a.area}><TableCell>{a.area}</TableCell><TableCell>{a.latest ?? "–"}</TableCell><TableCell className="text-ink-2">{a.status}{a.message ? ` · ${a.message}` : ""}</TableCell></TableRow>
            ))}</TableBody>
          </Table>
        ) : <span className="text-[12.5px] text-ink-3">The first check runs about 2 minutes after the engine starts.</span>}
        {al.length ? (
          <div className="flex flex-col gap-2">
            <span className="text-[13px] font-semibold">Alerts</span>
            {al.slice(0, 20).map((a) => (
              <div key={a.id} className="flex flex-col gap-0.5 rounded-xl bg-(--soft) px-3 py-2">
                <span className="text-[13px] font-medium">{a.title}</span>
                <span className="text-[12.5px] text-ink-2">{a.detail}</span>
                <span className="text-[11.5px] text-ink-3">{a.area} · pass {a.date}{a.prev_date ? ` vs ${a.prev_date}` : ""}{a.email ? ` · email: ${a.email}` : ""}</span>
              </div>
            ))}
          </div>
        ) : null}
      </CardContent>
    </Card>
  )
}

export function AlertsPage() {
  return (
    <>
      <MonitorPanel />
      <MethaneAlerts />
      <CropAlerts />
    </>
  )
}

/** Hotspot records computed by the engine for the selected scene. Nothing is listed unless the engine returned it. */
function CropAlerts() {
  const { scene, scenes, online } = useScenes()
  const [brief, setBrief] = React.useState<Brief>()
  const [loading, setLoading] = React.useState(false)
  const [err, setErr] = React.useState<string>()
  const s2 = scene?.instrument === "Sentinel-2"

  React.useEffect(() => {
    setBrief(undefined); setErr(undefined)
    if (!scene || !s2) return
    let live = true
    setLoading(true)
    api.brief(scene.scene_id)
      .then((b) => { if (live) setBrief(b) })
      .catch((e) => { if (live) setErr(String(e.message ?? e)) })
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [scene?.scene_id, s2])

  if (online === false && scenes.length === 0) {
    return <EmptyCard title="Engine offline">Alerts are read from the local engine. Start it, then hotspot records for the selected scene will appear here.</EmptyCard>
  }
  if (!scene) {
    return <EmptyCard title="No alerts yet">Ingest a Sentinel-2 scene in <Link to={adminPath("data")}>Admin, Satellite data</Link>. Crop-stress hotspots found in that scene will be listed here, largest first.</EmptyCard>
  }
  if (!s2) {
    return <EmptyCard title={`No hotspot records for ${sceneLabel(scene)}`}>Hotspot records are computed for Sentinel-2 scenes. Pick a Sentinel-2 scene in the scene list at the top and its hotspots will be listed here.</EmptyCard>
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-[17px]">Crop-stress hotspots</CardTitle>
        <CardDescription>
          Crop-stress hotspots for {sceneLabel(scene)}: connected patches of severe or moderate stress, largest first.
          Worst z is how far below normal the worst pixel in the patch is.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {err ? <div className="rounded-xl bg-fail-muted px-4 py-3 text-[13px] text-fail">{err}</div> : null}
        {loading ? <div className="flex items-center gap-2 text-[13px] text-ink-3"><Spinner />Computing hotspots from the scene cube</div> : null}
        {brief && brief.hotspots.length === 0 ? (
          <span className="text-[13px] text-ink-3">No hotspots in this scene. {brief.assessed.toLocaleString()} of {brief.pixels_total.toLocaleString()} pixels were assessed.</span>
        ) : null}
        {brief && brief.hotspots.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-12">#</TableHead>
                <TableHead>Latitude, longitude</TableHead>
                <TableHead className="text-right">Area</TableHead>
                <TableHead>Severity</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {brief.hotspots.map((h, i) => (
                <TableRow key={`${h.lat},${h.lon}`}>
                  <TableCell className="tabular-nums">{i + 1}</TableCell>
                  <TableCell className="font-mono tabular-nums">{h.lat.toFixed(5)}, {h.lon.toFixed(5)}</TableCell>
                  <TableCell className="text-right tabular-nums">{h.area_ha} ha</TableCell>
                  <TableCell><Badge variant={h.min_z <= -2.5 ? "fail" : "review"}>worst z {h.min_z}</Badge></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : null}
        {brief ? <span className="text-[12px] text-ink-3">Generated {brief.generated} from {brief.granule}.</span> : null}
      </CardContent>
    </Card>
  )
}
