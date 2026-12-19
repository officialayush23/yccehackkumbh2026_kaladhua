import * as React from "react"
import { CheckIcon, CircleDashedIcon, DownloadIcon, PlayIcon, XIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Textarea } from "@/components/ui/textarea"
import { api, followInvestigation, reportUrl } from "@/lib/api"
import { DocFrame } from "@/components/doc-frame"
import { BriefDashboard, BriefText } from "@/components/brief-dashboard"
import { useSearchParams } from "react-router-dom"

type Step = { node: string; status: string; ms: number; detail?: unknown }

const GRAPH = [
  { id: "parse_task", label: "Understand task", llm: true },
  { id: "validate_plan", label: "Validate plan (allowlist, India bbox, area)" },
  { id: "approval_gate", label: "Your approval" },
  { id: "discover", label: "Find scenes (downloads them if none are on disk)" },
  { id: "quality_gate", label: "Scene quality gate" },
  { id: "run_agriculture", label: "Agriculture engine" },
  { id: "run_water", label: "Water engine" },
  { id: "run_methane", label: "Methane engine" },
  { id: "confounders", label: "Confounder checks" },
  { id: "temporal", label: "Multi-date comparison" },
  { id: "evidence", label: "Evidence pack" },
  { id: "write_report", label: "Write district brief", llm: true },
]

const EXAMPLES = [
  "Check crop stress around Nagpur between 2026-10-01 and 2026-12-16, rule out clouds and roofs, and write a district brief.",
  "Are Ambazari and Futala lakes showing algal bloom risk this month? Compare with October.",
  "Screen the Nagpur district box for methane plume candidates in the last 90 days.",
]

export function InvestigatePage() {
  const [task, setTask] = React.useState(EXAMPLES[0])
  const [doc, setDoc] = React.useState(false)
  const [steps, setSteps] = React.useState<Step[]>([])
  const [report, setReport] = React.useState<string>()
  const [facts, setFacts] = React.useState<any>()
  const [plan, setPlan] = React.useState<any>()
  const [params] = useSearchParams()
  const [pending, setPending] = React.useState<{ id: string; plan: any }>()
  const [invId, setInvId] = React.useState<string>()
  const [busy, setBusy] = React.useState(false)
  const [err, setErr] = React.useState<string>()

  const stopRef = React.useRef<() => void>(undefined)
  const seqRef = React.useRef(0)
  React.useEffect(() => () => stopRef.current?.(), [])

  const listen = (id: string, since: number) => {
    stopRef.current?.()
    stopRef.current = followInvestigation(id, since, (m) => {
      if (m.type === "step") setSteps((s) => [...s, ...m.log])
      if (m.type === "interrupt") { setPending({ id, plan: m.data?.[0]?.plan }); setPlan(m.data?.[0]?.plan) }
      if (m.report) { setReport(m.report.narrative); setFacts(m.report.facts); if (m.report.facts?.plan) setPlan(m.report.facts.plan) }
      if (m.type === "error") setErr(m.error)
    }, (final, seq) => { seqRef.current = seq; if (final) setBusy(false) },
    (msg) => { setErr(msg); setBusy(false) })
  }

  // opened from the Tasks tray (/investigate?id=...): replay that investigation and follow it live
  React.useEffect(() => {
    const id = params.get("id")
    if (!id || id === invId) return
    setSteps([]); setReport(undefined); setFacts(undefined); setPlan(undefined); setPending(undefined); setErr(undefined)
    setInvId(id); setBusy(true); seqRef.current = 0
    listen(id, 0)
  }, [params])

  const run = async () => {
    setSteps([]); setReport(undefined); setFacts(undefined); setPlan(undefined); setPending(undefined); setErr(undefined); setBusy(true)
    try {
      const { id } = await api.startInvestigation(task)
      setInvId(id)
      seqRef.current = 0
      listen(id, 0)
    } catch (e: any) { setErr(e.message); setBusy(false) }
  }

  const decide = async (ok: boolean) => {
    if (!pending) return
    const id = pending.id
    setPending(undefined); setBusy(true)
    try {
      await api.approve(id, ok)
      listen(id, seqRef.current)
    } catch (e: any) { setErr(e.message); setBusy(false) }
  }

  const byNode = new Map(steps.map((s) => [s.node, s]))

  return (
    <div className="grid grid-cols-1 gap-(--space-grid) xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      {doc && invId ? <DocFrame url={reportUrl(invId, "html")} title="Investigation brief" onClose={() => setDoc(false)} /> : null}
      <Card>
        <CardHeader>
          <CardTitle className="text-[17px]">New investigation</CardTitle>
          <CardDescription>The model only plans and writes. Every number comes from the science engines, which run on this computer.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <Textarea value={task} onChange={(e) => setTask(e.target.value)} rows={4} />
          <div className="flex flex-wrap gap-1.5">
            {EXAMPLES.map((x) => (
              <button key={x} onClick={() => setTask(x)} className="rounded-full bg-(--soft) px-3 py-1 text-left text-[12px] text-ink-2 hover:text-foreground">{x.slice(0, 58)}…</button>
            ))}
          </div>
          <Button onClick={run} disabled={busy}><PlayIcon />{busy ? "Running…" : "Investigate"}</Button>
          {err ? <div className="rounded-xl bg-fail-muted px-4 py-3 text-[13px] text-fail">{err}</div> : null}
          {pending ? (
            <div className="flex flex-col gap-2 rounded-2xl border border-dashed border-(--blue-2) p-4">
              <span className="text-[13px] font-medium">Approve this plan before any analysis runs?</span>
              <pre className="max-h-56 overflow-auto rounded-xl bg-(--soft) p-3 font-mono text-[11.5px]">{JSON.stringify(pending.plan, null, 2)}</pre>
              <div className="flex gap-2">
                <Button size="sm" onClick={() => decide(true)}><CheckIcon />Approve</Button>
                <Button size="sm" variant="outline" onClick={() => decide(false)}><XIcon />Reject</Button>
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-[17px]">LangGraph execution</CardTitle>
          <CardDescription>Live node-by-node progress. Purple nodes call the language model; the rest are deterministic.</CardDescription>
          {invId && report ? (
            <CardAction className="flex gap-2">
              <Button size="sm" variant="outline" nativeButton={false} render={<a href={reportUrl(invId, "md")} />}><DownloadIcon />Brief .md</Button>
              <Button size="sm" variant="outline" onClick={() => setDoc(true)}>Open / PDF</Button>
            </CardAction>
          ) : null}
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <ol className="flex flex-col">
            {GRAPH.map((g) => {
              const s = byNode.get(g.id)
              const mission = ({ run_agriculture: "agriculture", run_water: "water", run_methane: "methane" } as Record<string, string>)[g.id]
              const notAsked = !s && mission && plan?.missions && !plan.missions.includes(mission)
              const color = !s ? "var(--nc-dot)" : s.status === "failed" ? "var(--fail-dot)" : s.status === "skipped" ? "var(--nc-dot)" : s.status === "inconclusive" ? "var(--review-dot)" : "var(--pass-dot)"
              return (
                <li key={g.id} className="flex items-center gap-3 border-b border-line py-2 text-[13px]">
                  {s ? <span className="size-2.5 rounded-full" style={{ background: color }} /> : <CircleDashedIcon className="size-3 text-ink-3" />}
                  <span className={s ? "text-foreground" : "text-ink-3"}>{g.label}</span>
                  {g.llm ? <Badge variant="phys">LLM</Badge> : null}
                  <span className="ml-auto font-mono text-[11.5px] text-ink-3 tabular-nums">{s ? `${s.status} · ${s.ms >= 1000 ? `${(s.ms / 1000).toFixed(1)} s` : `${s.ms} ms`}` : notAsked ? "not asked in this task" : busy ? "waiting" : ""}</span>
                </li>
              )
            })}
          </ol>
          {busy && !report && !pending ? <span className="text-[12.5px] text-ink-3">Running: the next step lights up when it finishes. You can leave this page; the task keeps running and stays in Tasks.</span> : null}
          {facts ? <BriefDashboard facts={facts} /> : null}
          {report ? (
            <div className="flex flex-col gap-2 rounded-2xl border border-line p-4">
              <span className="text-[11.5px] font-medium text-ink-3 uppercase">District brief · written by the language model from the numbers above</span>
              <BriefText text={report} />
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  )
}
