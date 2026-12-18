import { useState } from "react";
import { API } from "../lib/api";

type Step = { node: string; status: string; ms: number; detail?: unknown };

export function AgentPanel() {
  const [task, setTask] = useState("Check crop stress and lake water quality around Nagpur for the last 60 days, rule out clouds, and write a district brief.");
  const [steps, setSteps] = useState<Step[]>([]);
  const [report, setReport] = useState<string>();
  const [pending, setPending] = useState<{ id: string; plan: unknown }>();
  const [busy, setBusy] = useState(false);

  const listen = (id: string) => {
    const es = new EventSource(`${API}/api/investigations/${id}/events`);
    es.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.type === "step") setSteps((s) => [...s, ...m.log]);
      if (m.type === "interrupt") setPending({ id, plan: m.data?.[0]?.plan });
      if (m.report) setReport(m.report.narrative);
      if (m.type === "error") setSteps((s) => [...s, { node: "error", status: "failed", ms: 0, detail: m.error }]);
      if (m.type === "end") { es.close(); setBusy(false); }
    };
  };

  const run = async () => {
    setSteps([]); setReport(undefined); setPending(undefined); setBusy(true);
    const r = await fetch(`${API}/api/investigations`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ task }) });
    const { id } = await r.json();
    listen(id);
  };

  const decide = async (ok: boolean) => {
    if (!pending) return;
    const id = pending.id;
    setPending(undefined); setBusy(true);
    listen(id);
    await fetch(`${API}/api/investigations/${id}/approve?approved=${ok}`, { method: "POST" });
  };

  return (
    <div className="panel">
      <textarea value={task} onChange={(e) => setTask(e.target.value)} rows={3} />
      <button disabled={busy} onClick={run}>{busy ? "Running…" : "Investigate"}</button>
      {pending && (
        <div className="approval">
          <pre className="mono small">{JSON.stringify(pending.plan, null, 1)}</pre>
          <button onClick={() => decide(true)}>Approve plan</button>
          <button className="ghost" onClick={() => decide(false)}>Reject</button>
        </div>
      )}
      <ol className="steps">
        {steps.map((s, i) => (
          <li key={i} className={`step ${s.status}`}><b>{s.node}</b> <span className="muted">{s.status} · {s.ms} ms</span></li>
        ))}
      </ol>
      {report && <pre className="report">{report}</pre>}
    </div>
  );
}
