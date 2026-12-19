"""District action brief export. Facts table is generated from computed results;
the narrative (LLM) is clearly labelled and kept separate."""
from __future__ import annotations

import datetime as dt
import html
import re

HA_PER_SAMPLED_PX = 0.16  # engines read every 2nd row and column of the 20 m grid: one sample = 40 m x 40 m


def _date(scene_id: str, facts: dict) -> str:
    for s in facts.get("scenes", []):
        if s.get("scene_id") == scene_id and s.get("acquired"):
            return str(s["acquired"])[:10]
    m = re.search(r"_(\d{4})(\d{2})(\d{2})T", scene_id or "")
    return f"{m[1]}-{m[2]}-{m[3]}" if m else (scene_id or "")


def _by_engine(facts: dict, engine: str) -> list[dict]:
    rows = [dict(r, date=_date(r.get("scene_id", ""), facts)) for r in facts.get("results", []) if r.get("engine") == engine]
    return sorted(rows, key=lambda r: r["date"])


def _ch4(facts: dict) -> dict | None:
    return next((r for r in facts.get("results", []) if r.get("engine") == "methane" and "records" in r), None)


def _conf(facts: dict) -> tuple[int, int]:
    v = [x.get("confounder_false_positives", {}) for x in (facts.get("confounders") or {}).values()]
    return sum(x.get("naive") or 0 for x in v), sum(x.get("spectra") or 0 for x in v)


def _facts_md(facts: dict) -> str:
    out = []
    ag, wa, ch4 = _by_engine(facts, "agriculture"), _by_engine(facts, "water"), _ch4(facts)
    if ag:
        out.append("### Crops (share of green pixels with NDRE below the stress threshold)\n\n| date | flagged | flagged area | green area | median NDRE |\n|---|---|---|---|---|")
        out += [f"| {r['date']} | {(r.get('flagged_fraction') or 0) * 100:.1f}% | {r.get('flagged_px', 0) * HA_PER_SAMPLED_PX:,.0f} ha | "
                f"{r.get('vegetated_px', 0) * HA_PER_SAMPLED_PX:,.0f} ha | {r.get('ndre_median_vegetated', '-')} |" for r in ag]
    if wa:
        out.append("\n### Water (NDCI is a relative algae index; above 0.2 counts as bloom risk)\n\n| date | open water | bloom-risk water | median NDCI | NDCI 95th pct |\n|---|---|---|---|---|")
        out += [f"| {r['date']} | {r.get('water_px', 0) * HA_PER_SAMPLED_PX:,.0f} ha | {r.get('bloom_risk_px', 0) * HA_PER_SAMPLED_PX:,.0f} ha | "
                f"{r['ndci_p50']:.3f} | {r['ndci_p95']:.3f} |" if r.get("ndci_p50") is not None else f"| {r['date']} | no open water | | | |" for r in wa]
    if ch4:
        out.append(f"\n### Methane ({ch4.get('method')})\n\n{ch4.get('passes_scored')} EMIT passes scored, {ch4.get('passes_cloudy_or_no_data')} cloudy or without data: "
                   f"**{ch4.get('confirmed')} confirmed**, {ch4.get('candidates')} candidates to review.\n")
        if ch4.get("records"):
            out.append("| status | date | lat, lon | peak ppm·m | area km² | NASA's estimate |\n|---|---|---|---|---|---|")
            for r in ch4["records"][:15]:
                ne = (r.get("nasa_estimate") or [{}])[0]
                nasa = f"{ne['emission_kg_h']:,.0f} ± {ne['uncertainty_kg_h']:,.0f} kg/h" if ne.get("emission_kg_h") is not None else ("NASA plume, rate NA" if r.get("overlaps_nasa_plume") else "-")
                out.append(f"| {r['status']} | {r['date']} | {r['centroid'][1]:.4f}, {r['centroid'][0]:.4f} | {r.get('max_ppm_m') or 0:,.0f} | {r.get('area_km2') or 0:.1f} | {nasa} |")
    n, k = _conf(facts)
    if facts.get("confounders"):
        out.append(f"\n### Confounder check (sampled pixels)\n\nA naive single-index rule flagged {n} pixels that are clouds, shadows, roofs, water or bare soil; after SPECTRA's checks {k} remain.")
    return "\n".join(out) or "No engine results."


def render_markdown(inv_id: str, rep: dict) -> str:
    facts = rep.get("facts") or {}
    plan = facts.get("plan") or {}
    scenes = "\n".join(f"- `{s.get('granule_id') or s.get('scene_id')}` ({str(s.get('acquired'))[:10]})" for s in facts.get("scenes", []))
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


# ------------------------------------------------------------------ HTML / PDF

def _md_html(text: str) -> str:
    """Small Markdown subset: headings, bold, bullets, tables, paragraphs. Input is escaped first."""
    def inline(s: str) -> str:
        s = html.escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        return re.sub(r"`(.+?)`", r"<code>\1</code>", s)

    out, lines, i = [], text.replace("\r", "").split("\n"), 0
    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln.strip():
            i += 1
            continue
        if ln.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                head = "".join(f"<th>{inline(c)}</th>" for c in rows[0])
                body = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
                out.append(f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", ln)
        if m:
            lvl = min(len(m[1]) + 1, 4)
            out.append(f"<h{lvl}>{inline(m[2])}</h{lvl}>")
            i += 1
            continue
        if re.match(r"^\s*([-*]|\d+\.)\s", ln):
            items = []
            while i < len(lines) and re.match(r"^\s*([-*]|\d+\.)\s", lines[i]):
                item = re.sub(r'^\s*([-*]|\d+\.)\s', '', lines[i])
                items.append(f"<li>{inline(item)}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,4}\s|\s*[-*]\s|\s*\|)", lines[i]):
            para.append(lines[i].strip())
            i += 1
        out.append(f"<p>{inline(' '.join(para))}</p>")
    return "\n".join(out)


def _svg_line(dates: list[str], series: list[tuple[str, list, str]], unit: str, w: int = 640, h: int = 200) -> str:
    """A static line chart (no JavaScript, so it prints). series = [(name, values, colour)], one value per date."""
    vals = [v for _, ys, _ in series for v in ys if v is not None]
    if len(dates) < 2 or not vals:
        return ""
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-9:
        hi = lo + 1
    pad = (hi - lo) * 0.1
    lo, hi = lo - pad, hi + pad
    L, R, T, B = 48, 12, 12, 34
    X = lambda i: L + i * (w - L - R) / (len(dates) - 1)  # noqa: E731
    Y = lambda v: T + (hi - v) * (h - T - B) / (hi - lo)  # noqa: E731
    g = [f'<svg viewBox="0 0 {w} {h}" width="100%" xmlns="http://www.w3.org/2000/svg" font-size="10" font-family="Segoe UI,system-ui">']
    for k in range(5):
        v = lo + k * (hi - lo) / 4
        g.append(f'<line x1="{L}" x2="{w - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="#e5e5e5"/><text x="{L - 6}" y="{Y(v) + 3:.1f}" text-anchor="end" fill="#777">{v:.2f}</text>')
    step = max(1, len(dates) // 7)
    for i, d in enumerate(dates):
        if i % step == 0 or i == len(dates) - 1:
            g.append(f'<text x="{X(i):.1f}" y="{h - 16}" text-anchor="middle" fill="#777">{d[5:]}</text>')
    for name, ys, col in series:
        pts = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(ys) if v is not None)
        g.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2"/>')
        g += [f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="2.8" fill="{col}"/>' for i, v in enumerate(ys) if v is not None]
    lx = L
    for name, _, col in series:
        g.append(f'<rect x="{lx}" y="{h - 9}" width="10" height="3" fill="{col}"/><text x="{lx + 14}" y="{h - 5}" fill="#444">{html.escape(name)}</text>')
        lx += 14 + 7 * len(name) + 18
    g.append(f'<text x="4" y="{T + 2}" fill="#999">{html.escape(unit)}</text></svg>')
    return "".join(g)


def _kpi(label: str, value: str, note: str = "", tone: str = "") -> str:
    return f'<div class="kpi"><span class="kl">{html.escape(label)}</span><span class="kv" style="{f"color:{tone}" if tone else ""}">{html.escape(str(value))}</span><span class="kn">{html.escape(note)}</span></div>'


def render_html(inv_id: str, rep: dict) -> str:
    facts = rep.get("facts") or {}
    plan = facts.get("plan") or {}
    ag, wa, ch4 = _by_engine(facts, "agriculture"), _by_engine(facts, "water"), _ch4(facts)
    sec = []
    if ag:
        f, l = ag[0], ag[-1]
        worst = max(ag, key=lambda r: r.get("flagged_fraction") or 0)
        kp = [_kpi(f"flagged on {l['date']}", f"{l['flagged_fraction'] * 100:.1f}%", f"{f['flagged_fraction'] * 100:.1f}% on {f['date']}", "#C62828" if l["flagged_fraction"] > f["flagged_fraction"] else ""),
              _kpi("worst pass", f"{worst['flagged_fraction'] * 100:.1f}%", worst["date"]),
              _kpi("flagged area, latest", f"{l['flagged_px'] * HA_PER_SAMPLED_PX:,.0f} ha", f"of {l['vegetated_px'] * HA_PER_SAMPLED_PX:,.0f} ha green"),
              _kpi("median NDRE, latest", l.get("ndre_median_vegetated", "-"), f"{f.get('ndre_median_vegetated', '-')} on {f['date']}")]
        ser = [("flagged share (%)", [round(r["flagged_fraction"] * 100, 2) for r in ag], "#E65100")]
        chart2 = _svg_line([r["date"] for r in ag], [("median NDRE, green pixels", [r.get("ndre_median_vegetated") for r in ag], "#2E7D32")], "NDRE") if any(r.get("ndre_median_vegetated") is not None for r in ag) else ""
        spots = "".join(f"<li>{s[1]:.5f}, {s[0]:.5f} · NDRE {float(s[2]):.3f}</li>" for s in (l.get("samples") or [])[:5])
        sec.append(f"""<section><h2>Crops: {len(ag)} satellite passes screened</h2>
<p class="ex">Share of green pixels (NDVI &gt; 0.3) whose red-edge chlorophyll index NDRE is below {f.get('ndre_threshold')}. A single-date screen: harvest and ripening also count, so read it with the multi-date severity map.</p>
<div class="kpis">{''.join(kp)}</div><div class="chart">{_svg_line([r['date'] for r in ag], ser, '%')}</div>{f'<div class="chart">{chart2}</div>' if chart2 else ''}
{f'<h3>Visit first: lowest-NDRE spots on {l["date"]} (one per 1 km cell)</h3><ol class="mono">{spots}</ol>' if spots else ''}</section>""")
    if wa:
        l = wa[-1]
        kp = [_kpi(f"open water, {l['date']}", f"{l['water_px'] * HA_PER_SAMPLED_PX:,.0f} ha"), _kpi("bloom-risk water", f"{l['bloom_risk_px'] * HA_PER_SAMPLED_PX:,.0f} ha", "", "#C62828" if l["bloom_risk_px"] else ""),
              _kpi("median NDCI", f"{l['ndci_p50']:.3f}" if l.get("ndci_p50") is not None else "-"), _kpi("NDCI 95th pct", f"{l['ndci_p95']:.3f}" if l.get("ndci_p95") is not None else "-")]
        sec.append(f"""<section><h2>Water: {len(wa)} passes screened</h2><p class="ex">Open water is MNDWI &gt; 0. NDCI is a relative algae index; above 0.2 counts as bloom risk. Not a lab concentration.</p>
<div class="kpis">{''.join(kp)}</div><div class="chart">{_svg_line([r['date'] for r in wa], [('median NDCI', [r.get('ndci_p50') for r in wa], '#0277BD'), ('95th percentile', [r.get('ndci_p95') for r in wa], '#C62828')], 'NDCI')}</div></section>""")
    if ch4:
        rows = ""
        for r in (ch4.get("records") or [])[:15]:
            ne = (r.get("nasa_estimate") or [{}])[0]
            nasa = f"{ne['emission_kg_h']:,.0f} ± {ne['uncertainty_kg_h']:,.0f} kg/h" if ne.get("emission_kg_h") is not None else ("NASA plume, rate NA" if r.get("overlaps_nasa_plume") else "–")
            rows += f"<tr><td class='{'bad' if r['status'] == 'confirmed' else ''}'>{r['status']}</td><td>{r['date']}</td><td class='mono'>{r['centroid'][1]:.4f}, {r['centroid'][0]:.4f}</td><td>{r.get('max_ppm_m') or 0:,.0f}</td><td>{r.get('area_km2') or 0:.1f}</td><td>{nasa}</td></tr>"
        kp = [_kpi("confirmed plumes", ch4.get("confirmed"), "", "#C62828" if ch4.get("confirmed") else ""), _kpi("candidates to review", ch4.get("candidates")),
              _kpi("passes scored", ch4.get("passes_scored")), _kpi("cloudy / no data", ch4.get("passes_cloudy_or_no_data"))]
        sec.append(f"""<section><h2>Methane</h2><p class="ex">{html.escape(str(ch4.get('method')))}. {html.escape(str(ch4.get('rule')))}. Strength in ppm·m; kg/h is NASA's own estimate, shown only where a record overlaps a NASA plume.</p>
<div class="kpis">{''.join(kp)}</div>{f'<table><thead><tr><th>status</th><th>date</th><th>lat, lon</th><th>peak ppm·m</th><th>area km²</th><th>NASA estimate</th></tr></thead><tbody>{rows}</tbody></table>' if rows else '<p>No plume in the scored passes.</p>'}</section>""")
    if facts.get("confounders"):
        n, k = _conf(facts)
        sec.append(f"""<section><h2>Confounder check</h2><p class="ex">Sampled pixels from the first passes: how many a naive single-index rule flags that are really clouds, shadows, roofs, water or bare soil, and how many remain after SPECTRA's checks.</p>
<div class="kpis">{_kpi('naive false alarms', n)}{_kpi("after SPECTRA's checks", k, '', '#2E7D32')}{_kpi('removed', f'{(1 - k / n) * 100:.0f}%' if n else '-')}</div></section>""")
    scenes = "".join(f"<li><code>{html.escape(str(s.get('granule_id') or s.get('scene_id')))}</code> · {str(s.get('acquired'))[:10]}</li>" for s in facts.get("scenes", []))
    missions = ", ".join({"agriculture": "Crops", "water": "Water", "methane": "Methane"}.get(m, m) for m in plan.get("missions", []))
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>SPECTRA brief {inv_id[:8]}</title>
<style>
*{{box-sizing:border-box}} body{{font:13.5px/1.55 'Segoe UI',system-ui,sans-serif;max-width:900px;margin:0 auto;padding:28px 32px;color:#151515;background:#fff}}
header{{border-bottom:2px solid #151515;padding-bottom:12px;margin-bottom:18px}} header h1{{font-size:22px;margin:0 0 4px}} .meta{{color:#555;font-size:12.5px}}
.bar{{display:flex;gap:8px;justify-content:flex-end;margin-bottom:10px}} .bar button{{font:inherit;border:1px solid #151515;background:#151515;color:#fff;border-radius:999px;padding:6px 16px;cursor:pointer}}
section{{border:1px solid #e4e4e4;border-radius:14px;padding:14px 16px;margin:12px 0;break-inside:avoid}} h2{{font-size:16px;margin:0 0 4px}} h3{{font-size:13.5px;margin:12px 0 4px}} h4{{font-size:13px;margin:10px 0 2px}}
.ex{{color:#555;font-size:12.5px;margin:0 0 10px}} .kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}}
.kpi{{background:#f5f5f5;border-radius:10px;padding:8px 10px;display:flex;flex-direction:column}} .kl{{font-size:10.5px;text-transform:uppercase;color:#777}} .kv{{font-size:20px;font-weight:300}} .kn{{font-size:11px;color:#888}}
.chart{{margin-top:10px}} table{{width:100%;border-collapse:collapse;font-size:12.5px;margin-top:8px}} th{{text-align:left;color:#777;font-weight:400;border-bottom:1px solid #ddd;padding:4px 6px}} td{{border-bottom:1px solid #eee;padding:4px 6px}}
.mono,code{{font-family:Consolas,monospace;font-size:12px}} .bad{{color:#C62828;font-weight:600}} .ai{{border-color:#c9d7f2;background:#f7f9fd}} .tag{{font-size:10.5px;text-transform:uppercase;color:#4a63a8;letter-spacing:.03em}}
.src{{font-size:11.5px;color:#666}} footer{{font-size:11.5px;color:#777;margin-top:16px;border-top:1px solid #e4e4e4;padding-top:8px}}
@media print{{.bar{{display:none}} body{{padding:0}} section{{border-color:#ccc}}}}
</style></head><body>
<div class="bar"><button onclick="print()">Save as PDF</button></div>
<header><h1>SPECTRA district action brief{f" · {html.escape(plan['district'])}" if plan.get('district') else ''}</h1>
<div class="meta">{missions} · {plan.get('date_start')} to {plan.get('date_end')} · area [{', '.join(f'{v:.3f}' for v in plan.get('bbox', []))}] · investigation {inv_id[:8]} · generated {dt.datetime.now().strftime('%d %b %Y, %H:%M')}</div></header>
{''.join(sec) or '<section><p>No engine results.</p></section>'}
<section class="ai"><span class="tag">Written by the language model from the numbers above</span>{_md_html(rep.get('narrative', ''))}</section>
<section><h2>Source scenes</h2><ul class="src">{scenes or '<li>none</li>'}</ul></section>
<footer>Every number above is computed by SPECTRA's engines from the listed ESA Sentinel-2 and NASA EMIT scenes. Satellite-indicated findings: verify in the field before acting.</footer>
</body></html>"""
