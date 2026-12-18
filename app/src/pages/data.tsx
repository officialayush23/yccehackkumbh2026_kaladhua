import * as React from "react"
import { DownloadCloudIcon, HardDriveIcon } from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { api, type IngestJob } from "@/lib/api"
import { useScenes } from "@/lib/scenes"

const PRESETS: Record<string, number[]> = {
  "Nagpur city + Ambazari lake (11 km)": [79.0, 21.05, 79.12, 21.17],
  "Gorewada reservoir": [79.02, 21.17, 79.09, 21.22],
  "Nagpur district (large, ~0.5 GB/date)": [78.3, 20.6, 79.6, 21.7],
}
const SOURCES = {
  sentinel2: "Sentinel-2 L2A (12 bands, 20 m, keyless)",
  emit_l2a: "NASA EMIT L2A reflectance (285 bands, 60 m)",
  emit_l1b: "NASA EMIT L1B radiance (methane)",
}
const EST: Record<string, string> = { sentinel2: "~15–40 MB per date for a city box", emit_l2a: "~1.9 GB download per granule, cropped after", emit_l1b: "~1.6 GB per granule" }

export function DataPage() {
  const { refresh, scenes } = useScenes()
  const [source, setSource] = React.useState<keyof typeof SOURCES>("sentinel2")
  const [preset, setPreset] = React.useState(Object.keys(PRESETS)[0])
  const [bbox, setBbox] = React.useState(PRESETS[Object.keys(PRESETS)[0]].join(", "))
  const [start, setStart] = React.useState("2026-10-01")
  const [end, setEnd] = React.useState("2026-12-16")
  const [n, setN] = React.useState(3)
  const [jobs, setJobs] = React.useState<IngestJob[]>([])
  const [disk, setDisk] = React.useState<{ used_mb: number; free_gb: number; data_dir: string }>()

  const poll = React.useCallback(async () => {
    try {
      const j = await api.jobs()
      setJobs((prev) => {
        if (prev.some((p) => p.status !== "completed" && j.find((x) => x.id === p.id)?.status === "completed")) refresh()
        return j
      })
      setDisk(await api.disk())
    } catch { /* engine offline */ }
  }, [refresh])

  React.useEffect(() => { poll(); const t = setInterval(poll, 2000); return () => clearInterval(t) }, [poll])

  const start_ = async () => {
    const b = bbox.split(",").map((x) => parseFloat(x.trim()))
    if (b.length !== 4 || b.some(Number.isNaN)) return toast.error("bbox must be lon0, lat0, lon1, lat1")
    try {
      await api.ingest({ source, bbox: b, start, end, n })
      toast.success("Ingest queued: runs on this computer, one job at a time")
      poll()
    } catch (e: any) { toast.error(e.message) }
  }

  return (
    <div className="grid grid-cols-1 gap-(--space-grid) xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      <Card>
        <CardHeader>
          <CardTitle className="text-[17px]">Ingest real satellite cubes</CardTitle>
          <CardDescription>Only the pixels inside your box are read. Raw downloads are deleted after processing.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3 text-[13px]">
          <label className="flex flex-col gap-1">Source
            <NativeSelect value={source} onChange={(e) => setSource(e.target.value as any)}>
              {Object.entries(SOURCES).map(([k, v]) => <NativeSelectOption key={k} value={k}>{v}</NativeSelectOption>)}
            </NativeSelect>
            <span className="text-[12px] text-ink-3">{EST[source]}</span>
          </label>
          <label className="flex flex-col gap-1">Area
            <NativeSelect value={preset} onChange={(e) => { setPreset(e.target.value); setBbox(PRESETS[e.target.value].join(", ")) }}>
              {Object.keys(PRESETS).map((k) => <NativeSelectOption key={k} value={k}>{k}</NativeSelectOption>)}
            </NativeSelect>
          </label>
          <label className="flex flex-col gap-1">Bounding box (lon0, lat0, lon1, lat1)<Input value={bbox} onChange={(e) => setBbox(e.target.value)} className="font-mono" /></label>
          <div className="grid grid-cols-3 gap-2">
            <label className="flex flex-col gap-1">From<Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></label>
            <label className="flex flex-col gap-1">To<Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></label>
            <label className="flex flex-col gap-1">Scenes<Input type="number" min={1} max={12} value={n} onChange={(e) => setN(+e.target.value)} /></label>
          </div>
          <Button onClick={start_}><DownloadCloudIcon />Ingest</Button>
          {disk ? (
            <div className="flex items-center gap-2 rounded-xl bg-(--soft) px-4 py-3 text-[12.5px] text-ink-2">
              <HardDriveIcon className="size-4" /> {scenes.length} scenes · {disk.used_mb.toFixed(0)} MB used · {disk.free_gb} GB free · <span className="truncate font-mono">{disk.data_dir}</span>
            </div>
          ) : null}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle className="text-[17px]">Jobs</CardTitle><CardDescription>Processed on this machine; one at a time to protect memory.</CardDescription></CardHeader>
        <CardContent className="flex flex-col gap-2">
          {jobs.length === 0 ? <span className="text-[13px] text-ink-3">No jobs yet.</span> : null}
          {jobs.map((j) => (
            <div key={j.id} className="flex flex-col gap-1 rounded-2xl bg-(--soft) p-3 text-[13px]">
              <div className="flex items-center gap-2">
                <Badge variant={j.status === "completed" ? "pass" : j.status === "failed" ? "fail" : "review"}>{j.status}</Badge>
                <span className="font-mono text-[12px]">{String(j.request.source)} · {(j.request.bbox as number[]).join(", ")}</span>
              </div>
              <span className="text-ink-2">{j.message}</span>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}
