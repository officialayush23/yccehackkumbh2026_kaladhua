"""District action brief export. Facts table is generated from computed results;
the narrative (LLM) is clearly labelled and kept separate."""
from __future__ import annotations

import datetime as dt
import html
import json


def _facts_md(facts: dict) -> str:
    out = []
    for r in facts.get("results", []):
        e = r.get("engine")
        if e == "water":
            out.append(f"| Water | `{r['scene_id'][:38]}` | water px {r.get('water_px')} · NDCI p50 {r.get('ndci_p50') and round(r['ndci_p50'],3)} · p95 {r.get('ndci_p95') and round(r['ndci_p95'],3)} · bloom-risk px {r.get('bloom_risk_px')} | {r.get('calibration')} |")
        elif e == "agriculture":
            out.append(f"| Agriculture | `{r['scene_id'][:38]}` | vegetated px {r.get('vegetated_px')} · flagged {r.get('flagged_px')} ({(r.get('flagged_fraction') or 0)*100:.2f}%) | NDRE < {r.get('ndre_threshold')} |")
        elif e == "methane":
            n = len(r.get("plumes", []))
            out.append(f"| Methane | `{r['scene_id'][:38]}` | {n} plume candidates · {r.get('status','')} | ppm·m, no emission rate |")
    conf = facts.get("confounders", {})
    rows = []
    for k, v in conf.items():
        fp = v.get("confounder_false_positives", {})
        rows.append(f"| {k.split(':')[0]} | {fp.get('naive')} | {fp.get('spectra')} | {fp.get('reduction')} |")
    md = "| Mission | Scene | Measurement | Notes |\n|---|---|---|---|\n" + "\n".join(out or ["| none | | | |"])
    if rows:
        md += "\n\n**Confounders checked** (sampled pixels):\n\n| mission | naive flags on confounders | SPECTRA flags on confounders | reduction |\n|---|---|---|---|\n" + "\n".join(rows)
    return md


def render_markdown(inv_id: str, rep: dict) -> str:
    facts = rep.get("facts") or {}
    plan = facts.get("plan") or {}
    scenes = "\n".join(f"- `{s.get('granule_id')}` ({s.get('acquired')})" for s in facts.get("scenes", []))
    return f"""# SPECTRA district action brief

**Investigation** `{inv_id}` · generated {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}
**Area** {plan.get('district') or ''} bbox {plan.get('bbox')} · **Period** {plan.get('date_start')} → {plan.get('date_end')}
**Missions** {', '.join(plan.get('missions', []))}

## Computed facts
{_facts_md(facts)}

## Narrative (AI-written from the facts above)
{rep.get('narrative', '')}

## Source scenes
{scenes or '- none'}

_Satellite-indicated findings. Verify in the field before acting._
"""


def render_html(inv_id: str, rep: dict) -> str:
    md = render_markdown(inv_id, rep)
    body = html.escape(md)
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>SPECTRA brief {inv_id[:8]}</title>
<style>body{{font:14px/1.55 'Segoe UI',system-ui,sans-serif;max-width:860px;margin:40px auto;color:#111}}pre{{white-space:pre-wrap}}
@media print{{button{{display:none}}}}</style></head><body><button onclick="print()">Save as PDF</button>
<pre>{body}</pre><script>const f={json.dumps(rep.get('facts', {}), default=str)[:200000]};</script></body></html>"""
