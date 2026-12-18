# Building on the methane records

This guide is for a developer adding farmer, eco-officer or mining-officer features. Read records from the API and treat them as the only source of truth. Do not recompute detections or re-read the raw arrays. The API serves files written by the records step, and no model runs on a request.

Base URL: `http://127.0.0.1:8765`, or `VITE_SPECTRA_API` in the app.

## Endpoints

| call | returns | errors |
|---|---|---|
| `GET /api/ch4/regions` | `[{region, scenes, records, confirmed, bounds:[W,S,E,N] or null}]` | none: unreadable regions are skipped |
| `GET /api/ch4/{region}/scenes` | `{region, model, scenes:[{granule, date_utc, bounds, shape, valid_share, status, records, confirmed, nasa_plume_px}]}` | 400 bad region name, 404 unknown region |
| `GET /api/ch4/{region}/records?status=confirmed` | list of records for every scene of the region; `status` is optional, `confirmed` or `candidate` | 400 bad region or status |
| `GET /api/ch4/{region}/{granule}/records` | records of one scene | 400 bad granule id, 404 unknown scene |
| `GET /api/ch4/{region}/{granule}/overlay/{prob or mf}.png` | RGBA PNG covering exactly the scene `bounds` (`prob` = LinkNet probability, `mf` = MAPL enhancement in ppm*m) | 400, 404 |
| `GET /api/ch4/{region}/{granule}/pixel?lon=..&lat=..` | `{row, col, valid, prob, mf_ppm_m, snr, albedo, cloud, water, inside_nasa_plume}` | 404 outside the scene, 400 bad ids or non-finite lon/lat |

Region names are `^[a-z0-9_]+$`. Granule ids are `YYYYMMDDTHHMMSS_ORBIT7_SCENE3`, e.g. `20260222T055246_2605304_013`. Use `scene.granule` from `/scenes` or `ch4RecordScene()` in `app/src/lib/api.ts`. A 500 means the files on disk are broken: rebuild with `python -m scripts.ch4_build`. The pixel endpoint took 5.6 ms at the 95th percentile over 200 calls in `tests/test_ch4_api.py`.

## Record fields to use

The full schema and a real example are in [README.md](README.md#record-schema).

| use | field |
|---|---|
| where | `geometry` (GeoJSON polygon), `centroid` and `peak` as `[lon, lat]` |
| when | `date_utc` = time of the satellite pass |
| how sure | `status`, then `checks` / `reasons` to say why |
| how strong | `measurements.max_ppm_m`, `mean_ppm_m` (column enhancement, ppm*m), `severity` (our bands: >= 1500 high, >= 800 moderate) |
| how big | `measurements.area_km2`, `area_px` (60 m pixels) |
| NASA cross-check | `reference.overlaps_nasa_plume`, `reference.nasa.plumes[]` (NASA's plume id, max ppm*m, emission estimate, wind) |
| audit trail | `id` (stable across rebuilds), `provenance` |

Scene-level context matters for "nothing found" answers. A scene with `status: "insufficient_data"` (valid share < 0.2) or with a low `valid_share` was mostly cloud or outside the swath. Its empty record list does not mean "no methane".

## Status semantics

- **`confirmed`** means the MAPL plume is on a clear scene, has no cloud flag in the patch and is under 50 % water. In addition, at least one supporting check passed: a methane absorption fit in the radiance (t >= 3, positive enhancement), LinkNet flagging the same place, or our matched filter flagging it. Look at `checks` to see which ones. It means "passed our automated checks". It does not mean a leak verified on the ground, and it is not a regulatory finding. A record supported by only one check is weaker than one supported by all three.
- **`candidate`** means a detector flagged the patch and at least one check failed; `reasons` lists which ones. It is not an alert. Show candidates, if at all, as unverified signals with their reasons. Never send them as notifications.
- There is no "no plume" record. The absence of records only covers clear pixels of the passes listed in `/scenes`.

## What not to claim

- **No emission rates of our own.** The pipeline does not estimate kg/h. `reference.nasa.plumes[].emission_kg_h` and `emission_uncertainty_kg_h` are NASA's estimates. Show them only with that attribution ("NASA EMIT estimate"), always with the uncertainty, and only when the record overlaps a NASA plume.
- **No source attribution.** A record gives a location, not a facility, owner or cause. Wording like "near X" is fine. "X is leaking" is not.
- **No concentrations at ground level.** ppm*m is a column enhancement along the light path. It is not an air-quality or health value.
- **No accuracy claims beyond RESULTS.md.** Recall against NASA's catalogue was low in every test so far, and the benchmark of the pretrained detectors is reported separately.
- **No trend claims from a few passes.** EMIT revisits irregularly (31 usable Mumbai passes from 2023 to 2026). A record date is the date of a pass, not the start of a leak.

## Persona notes

- **Farmer.** "Was methane seen near my field?" Filter `confirmed` records by distance from the field to `centroid`, or by intersection with `geometry`. Use `/pixel` for a field click. Say when the last clear pass was, using scene `date_utc` and `valid_share`.
- **Eco-officer.** Start from `confirmed` records with their NASA cross-check, and show `checks` so the officer sees the evidence. Candidates can go in a separate review list with `reasons`.
- **Mining officer.** Look for repeat detections at the same place across dates: group records whose centroids are within a few hundred metres. Show `severity` and `max_ppm_m`. Use NASA's kg/h only when attributed as NASA's.

## Minimal Python

```python
import requests

API = "http://127.0.0.1:8765"
region = "mumbai"

r = requests.get(f"{API}/api/ch4/{region}/records", params={"status": "confirmed"}, timeout=30)
r.raise_for_status()
for rec in r.json():
    lon, lat = rec["centroid"]
    nasa = (rec["reference"] or {}).get("nasa", {}).get("plumes", [])
    nasa_note = f", NASA estimate {nasa[0]['emission_kg_h']} kg/h" if nasa and nasa[0]["emission_kg_h"] is not None else ""
    print(f"{rec['date_utc']} {rec['id']} at {lat:.4f}N {lon:.4f}E: "
          f"max {rec['measurements']['max_ppm_m']} ppm*m, {rec['measurements']['area_km2']} km2, "
          f"{rec['severity']}{nasa_note}")
```

## Minimal TypeScript

```ts
const API = "http://127.0.0.1:8765"

type Ch4Check = { name: string; passed: boolean; rule: string; value?: number | null }
type Ch4Record = {
  id: string
  status: "confirmed" | "candidate"
  date_utc: string
  geometry: { type: string; coordinates: unknown }
  centroid: [number, number]
  severity: "high" | "moderate" | "low"
  measurements: { max_ppm_m: number | null; area_km2: number; [k: string]: number | null }
  checks: Ch4Check[]
  reasons: string[]
  reference: { overlaps_nasa_plume: boolean; nasa?: { plumes: { plume_id: string; emission_kg_h: number | null }[] } } | null
}

export async function methaneRecords(region: string, status?: "confirmed" | "candidate"): Promise<Ch4Record[]> {
  const q = status ? `?status=${status}` : ""
  const r = await fetch(`${API}/api/ch4/${encodeURIComponent(region)}/records${q}`)
  if (!r.ok) throw new Error(`methane records ${r.status}: ${(await r.json()).detail}`)
  return r.json()
}

// usage
const recs = await methaneRecords("mumbai", "confirmed")
for (const rec of recs) console.log(rec.date_utc, rec.id, rec.centroid, rec.measurements.max_ppm_m, rec.reasons)
```

The app's existing `Ch4Record` type in `app/src/lib/api.ts` was written for the older U-Net records. Pretrained records have extra fields: `measurements.spectral_fit_ppm_m` and `spectral_fit_r`. Their `provenance.model` holds `primary`, `unit_factor_ppm_m_per_raw`, `second_opinion` and `vetting` instead of `weights`, `threshold` and `min_px`, and `score` may be `null`. Use a looser type like the one above, or extend the app type.
