"""District action brief for one Sentinel-2 date, computed directly from the cubes.

Deterministic: no LLM. Every number is counted from the scene arrays; hotspot locations are
the centroids of the largest connected severe/moderate patches, converted to lon/lat.
"""
from __future__ import annotations

import datetime as dt
import html

import numpy as np
from scipy import ndimage

from .science import temporal
from .science.water import NDCI_CLASSES
from .store import cache

PIXEL_HA = 0.04  # one 20 m Sentinel-2 pixel


def _ha(n: int) -> str:
    return f"{n * PIXEL_HA:,.1f} ha"


def _hotspots(sc, mask: np.ndarray, z: np.ndarray, k: int = 5) -> list[dict]:
    lab, n = ndimage.label(mask)
    if not n:
        return []
    sizes = ndimage.sum(mask, lab, index=np.arange(1, n + 1))
    out = []
    for i in np.argsort(sizes)[::-1][:k]:
        rr, cc = np.where(lab == i + 1)
        r, c = int(rr.mean()), int(cc.mean())
        lon, lat = sc.rc_to_lonlat(r, c)
        out.append({"lon": round(lon, 5), "lat": round(lat, 5), "area_ha": round(len(rr) * PIXEL_HA, 2),
                    "min_z": round(float(np.nanmin(z[rr, cc])), 2)})
    return out


def build(scene_id: str) -> dict:
    sc = cache.get(scene_id)
    if sc.meta.instrument != "Sentinel-2":
        raise ValueError("district briefs are built from a Sentinel-2 date (multi-date analysis)")
    dates = temporal.s2_dates_for(scene_id)
    ids = [m.scene_id for m in dates]
    i = ids.index(scene_id)
    prev_id = next((ids[j] for j in range(i - 1, -1, -1)), None)

    a = temporal.scene_arrays(scene_id)
    sm = temporal.severity_map(scene_id)
    sev, q = sm["severity"], a["q"]
    total = int(np.isfinite(a["ndvi"]).sum())
    counts = {name: int((sev == code).sum()) for code, name in [(1, "healthy"), (2, "watch"), (3, "moderate"), (4, "severe")]}

    rejected = {
        "cloud / cirrus (SCL)": int(((q & (temporal.Q_CLOUD | temporal.Q_CIRRUS)) > 0).sum()),
        "cloud shadow (SCL)": int(((q & temporal.Q_SHADOW) > 0).sum()),
        "water (SCL), not crop": int(((q & temporal.Q_WATER) > 0).sum()),
        "temporally flat: roofs, bare soil, fallow, evergreen (multi-date differencing)": int(sm["temporally_flat"].sum()),
        "no canopy this date (NDVI < 0.3)": int((a["clear"] & (a["ndvi"] < temporal.CANOPY_NDVI) & ~sm["temporally_flat"]).sum()),
    }

    trend = None
    if prev_id:
        p = temporal.severity_map(prev_id)
        both = sm["assessed"] & p["assessed"]
        pa = temporal.scene_arrays(prev_id)
        d_ndre = float(np.nanmean(a["ndre"][both] - pa["ndre"][both])) if both.any() else None
        trend = {"previous": cache.get(prev_id).meta.acquired[:10],
                 "severe_or_moderate_now": int((sev >= 3).sum()), "severe_or_moderate_before": int((p["severity"] >= 3).sum()),
                 "mean_ndre_change_same_pixels": None if d_ndre is None else round(d_ndre, 4), "pixels_compared": int(both.sum())}

    water = a["clear"] | ((q & temporal.Q_WATER) > 0)
    water &= ((q & temporal.Q_WATER) > 0) & (a["mndwi"] > 0)
    wcounts = {}
    for lo, hi, name in NDCI_CLASSES:
        wcounts[name] = int((water & (a["ndci"] >= lo) & (a["ndci"] < hi)).sum())

    hot = _hotspots(sc, sev >= 3, sm["z"])
    return {
        "scene_id": scene_id, "granule": sc.meta.granule_id, "date": sc.meta.acquired[:10], "bbox": sc.meta.bbox,
        "generated": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "dates_in_stack": [m.acquired[:10] for m in dates], "temporal_differencing": sm["temporal"],
        "pixels_total": total, "assessed": int(sm["assessed"].sum()), "severity_counts": counts,
        "confounders_rejected": rejected, "trend": trend, "water_ndci_counts": wcounts, "water_pixels": int(water.sum()),
        "hotspots": hot, "sources": sc.meta.source_urls, "method": temporal.ALGO_VERSION,
    }


def markdown(b: dict) -> str:
    sc = b["severity_counts"]
    L = [f"# District action brief — {b['date']}", "",
         f"Area {b['bbox']} · Sentinel-2 L2A `{b['granule']}` · generated {b['generated']} by SPECTRA (no manual edits).", "",
         "## Crop condition (Mission A)", "",
         f"Assessed crop pixels (clear, canopy, active across dates; no land-cover map used): **{b['assessed']:,}** ({_ha(b['assessed'])}) of {b['pixels_total']:,} in the area. "
         f"Severity is the red-edge NDRE robust z-score against all assessed fields on the same date.", "",
         "| severity | pixels | area |", "|---|---|---|"]
    meaning = {"severe": "far below other fields today: visit first", "moderate": "clearly below: visit this week",
               "watch": "slightly below: re-check next clear date", "healthy": "within the normal range"}
    L[-2] = "| severity | pixels | area | what it means |"
    L[-1] = "|---|---|---|---|"
    for k in ("severe", "moderate", "watch", "healthy"):
        L.append(f"| {k} | {sc[k]:,} | {_ha(sc[k])} | {meaning[k]} |")
    if b["trend"]:
        t = b["trend"]
        L += ["", f"**Trend vs {t['previous']}:** severe+moderate pixels {t['severe_or_moderate_before']:,} → {t['severe_or_moderate_now']:,}; "
              f"mean NDRE change on the same {t['pixels_compared']:,} pixels {t['mean_ndre_change_same_pixels']:+.4f}." if t["mean_ndre_change_same_pixels"] is not None else ""]
    if b["hotspots"]:
        L += ["", "**Field visits, largest stressed patches first:**", "", "| # | lon | lat | area | worst z |", "|---|---|---|---|---|"]
        for n, h in enumerate(b["hotspots"], 1):
            L.append(f"| {n} | {h['lon']} | {h['lat']} | {h['area_ha']} ha | {h['min_z']} |")
    L += ["", "## Water bodies (Mission B)", "", f"Open-water pixels (SCL water ∧ MNDWI > 0): **{b['water_pixels']:,}** ({_ha(b['water_pixels'])}).", "",
          "| NDCI chlorophyll-a class | pixels |", "|---|---|"]
    for k, v in b["water_ndci_counts"].items():
        L.append(f"| {k} | {v:,} |")
    L += ["", "## Confounders rejected before scoring", "", "| reason | pixels |", "|---|---|"]
    for k, v in b["confounders_rejected"].items():
        L.append(f"| {k} | {v:,} |")
    L += ["", "## Recommended actions", ""]
    if sc["severe"] or sc["moderate"]:
        L.append(f"- Extension officers: visit the listed patches first ({_ha(sc['severe'] + sc['moderate'])} severe or moderate). Check nitrogen, irrigation and pests.")
    else:
        L.append("- No severe or moderate crop stress on this date. Keep routine monitoring.")
    if b["water_ndci_counts"].get("bloom-risk"):
        L.append(f"- Water authority: {b['water_ndci_counts']['bloom-risk']:,} water pixels show bloom-risk chlorophyll-a. Sample those reaches.")
    L += ["", "## Limits", "",
          f"- Multi-date differencing used {len(b['dates_in_stack'])} dates ({', '.join(b['dates_in_stack'])})." if b["temporal_differencing"]
          else "- Fewer than 3 dates ingested, so multi-date differencing was not applied.",
          "- Severity is relative to fields on the same date, not an absolute yield loss. Sentinel-2 has no per-pixel reflectance uncertainty; EMIT scenes carry it in the Spectral Microscope.",
          "- Satellite-indicated findings. Verify in the field before acting.", "", "## Provenance", ""]
    L += [f"- {s}" for s in b["sources"]] + [f"- method `{b['method']}`, scene `{b['scene_id']}`"]
    return "\n".join(L) + "\n"


def _inline(t: str) -> str:
    import re
    t = html.escape(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", t)


def to_html(md: str, title: str) -> str:
    """Small Markdown → HTML for the brief (headings, paragraphs, lists, tables), styled for print."""
    out, table, lst = [], [], False

    def flush_table():
        nonlocal table
        if table:
            rows = [r for r in table if not set(r.replace("|", "").strip()) <= set("-: ")]
            head, body = rows[0], rows[1:]
            cell = lambda r, tag: "".join(f"<{tag}>{_inline(c.strip())}</{tag}>" for c in r.strip().strip("|").split("|"))  # noqa: E731
            out.append("<table><thead><tr>" + cell(head, "th") + "</tr></thead><tbody>"
                       + "".join("<tr>" + cell(r, "td") + "</tr>" for r in body) + "</tbody></table>")
            table = []

    for line in md.splitlines():
        if line.startswith("|"):
            table.append(line)
            continue
        flush_table()
        if lst and not line.startswith("- "):
            out.append("</ul>")
            lst = False
        if line.startswith("# "):
            out.append(f"<h1>{_inline(line[2:])}</h1>")
        elif line.startswith("## "):
            out.append(f"<h2>{_inline(line[3:])}</h2>")
        elif line.startswith("- "):
            if not lst:
                out.append("<ul>")
                lst = True
            out.append(f"<li>{_inline(line[2:])}</li>")
        elif line.strip():
            out.append(f"<p>{_inline(line)}</p>")
    flush_table()
    if lst:
        out.append("</ul>")
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
body{{font:14px/1.55 'Segoe UI',system-ui,sans-serif;max-width:860px;margin:32px auto;padding:0 24px;color:#111}}
h1{{font-weight:400;font-size:26px;letter-spacing:-.02em;margin:0 0 6px}} h2{{font-size:16px;margin:26px 0 8px;padding-top:14px;border-top:1px solid #ECECEC}}
p,li{{color:#333}} table{{border-collapse:collapse;width:100%;margin:6px 0 10px;font-variant-numeric:tabular-nums}}
th,td{{text-align:left;padding:6px 10px;border-bottom:1px solid #ECECEC}} th{{color:#757575;font-weight:500;font-size:12.5px}}
code{{font:12px Consolas,monospace;background:#F5F5F5;padding:1px 4px;border-radius:4px}}
button{{position:fixed;top:16px;right:16px;border:0;border-radius:999px;background:#111;color:#fff;padding:8px 16px;cursor:pointer}}
@media print{{button{{display:none}} body{{margin:0}}}}
</style></head><body><button onclick="print()">Save as PDF</button>{"".join(out)}</body></html>"""
