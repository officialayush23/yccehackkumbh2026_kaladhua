import * as React from "react"
import { Link } from "react-router-dom"

import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Spinner } from "@/components/ui/spinner"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api, type Brief } from "@/lib/api"
import { adminPath } from "@/lib/nav"
import { sceneLabel, useScenes } from "@/lib/scenes"

function EmptyCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card><CardContent>
      <Empty><EmptyHeader><EmptyTitle>{title}</EmptyTitle><EmptyDescription>{children}</EmptyDescription></EmptyHeader></Empty>
    </CardContent></Card>
  )
}

/** Hotspot records computed by the engine for the selected scene. Nothing is listed unless the engine returned it. */
export function AlertsPage() {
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
        <CardTitle className="text-[17px]">Alerts</CardTitle>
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
