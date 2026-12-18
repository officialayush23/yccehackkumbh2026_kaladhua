import * as React from "react"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { api } from "@/lib/api"

export function ReportsPage() {
  const [rows, setRows] = React.useState<Awaited<ReturnType<typeof api.investigations>>>([])
  const [err, setErr] = React.useState<string>()
  React.useEffect(() => { api.investigations().then(setRows).catch((e) => setErr(String(e))) }, [])
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-[17px]">District briefs</CardTitle>
        <CardDescription>Investigations saved to Supabase: plan, step log, computed results and narrative, kept separately.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {err ? <span className="text-fail">{err}</span> : null}
        {rows.length === 0 ? <span className="text-[13px] text-ink-3">No saved investigations yet. Run one from Agent investigations.</span> : null}
        {rows.map((r) => (
          <details key={r.id} className="rounded-2xl bg-(--soft) p-4">
            <summary className="flex cursor-pointer items-center gap-2 text-[13.5px]">
              <Badge variant={r.status === "completed" ? "pass" : r.status === "failed" ? "fail" : "review"}>{r.status}</Badge>
              <span className="truncate">{r.task}</span>
              <span className="ml-auto text-[12px] text-ink-3">{new Date(r.created_at).toLocaleString()}</span>
            </summary>
            {r.narrative ? <pre className="mt-3 text-[13px] whitespace-pre-wrap">{r.narrative}</pre> : null}
          </details>
        ))}
      </CardContent>
    </Card>
  )
}
