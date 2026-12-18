import * as React from "react"
import { CheckCircle2Icon, ChevronDownIcon, CloudDownloadIcon, LoaderIcon, XCircleIcon } from "lucide-react"
import { api, type IngestJob } from "@/lib/api"
import { useScenes } from "@/lib/scenes"

/** Header drop-down: every satellite download, with an animated count while any is running. */
export function Downloads() {
  const { refresh } = useScenes()
  const [jobs, setJobs] = React.useState<IngestJob[]>([])
  const [open, setOpen] = React.useState(false)
  const prev = React.useRef<Record<string, string>>({})
  const running = jobs.filter((j) => ["queued", "running"].includes(j.status))

  const load = React.useCallback(async () => {
    try {
      const js = await api.jobs()
      // a download that just finished: reload the scene list so its dates appear everywhere at once
      if (js.some((j) => j.status === "completed" && prev.current[j.id] && prev.current[j.id] !== "completed")) refresh()
      prev.current = Object.fromEntries(js.map((j) => [j.id, j.status]))
      setJobs(js)
    } catch { /* engine offline: the status pill says so */ }
  }, [refresh])

  React.useEffect(() => {
    load()
    const t = setInterval(load, running.length ? 3000 : 10000)
    return () => clearInterval(t)
  }, [load, running.length])

  return (
    <div className="relative">
      <button onClick={() => setOpen((o) => !o)} className="flex h-10 items-center gap-2 rounded-full bg-card px-4 text-[13px] text-ink-2 hover:text-foreground" aria-label="Satellite downloads">
        {running.length ? <LoaderIcon className="size-4 animate-spin text-blue-2" /> : <CloudDownloadIcon className="size-4" />}
        {running.length ? <span className="font-medium text-foreground">Downloading {running.length}</span> : "Downloads"}
        {jobs.length ? <span className={`flex h-5 min-w-5 items-center justify-center rounded-full px-1.5 text-[11px] tabular-nums ${running.length ? "animate-pulse bg-blue-2 text-white" : "bg-(--soft)"}`}>{running.length || jobs.length}</span> : null}
        <ChevronDownIcon className={`size-3.5 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open ? (
        <div className="absolute top-12 right-0 z-40 flex w-[380px] flex-col gap-2 rounded-2xl border border-line bg-card p-3 shadow-xl">
          <span className="text-[11.5px] font-medium text-ink-3 uppercase">Satellite downloads on this computer</span>
          {jobs.length === 0 ? <span className="text-[13px] text-ink-2">None yet. Add a place in a session, or use Satellite data.</span> : jobs.slice(0, 8).map((j) => {
            const b = (j.request as any)?.bbox as number[] | undefined
            return (
              <div key={j.id} className="flex items-start gap-2 rounded-xl bg-(--soft) px-3 py-2 text-[12.5px]">
                {j.status === "completed" ? <CheckCircle2Icon className="mt-0.5 size-4 text-pass-dot" /> : j.status === "failed" ? <XCircleIcon className="mt-0.5 size-4 text-fail" /> : <LoaderIcon className="mt-0.5 size-4 animate-spin" />}
                <div className="flex min-w-0 flex-col">
                  <span className="font-medium">{String((j.request as any)?.source ?? "").replace("sentinel2", "Sentinel-2").replace("emit_", "EMIT ")} · {j.status}</span>
                  <span className="truncate text-ink-2">{j.message}</span>
                  {b ? <span className="text-[11px] text-ink-3">{b.map((v) => v.toFixed(3)).join(", ")}</span> : null}
                </div>
              </div>
            )
          })}
        </div>
      ) : null}
    </div>
  )
}
