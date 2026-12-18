import * as React from "react"

import { Badge } from "@/components/ui/badge"
import { api, type References } from "@/lib/api"
import { useScenes } from "@/lib/scenes"

// Sentinel-2 bands as ingested (backend/spectra/ingest/sentinel2.py): ESA MSI centre wavelengths and bandwidths
const S2 = [
  { b: "B01", nm: 442.7, w: 21, region: "Coastal aerosol", use: "Haze and aerosol over water. Not used for indices (60 m native).", used: false },
  { b: "B02", nm: 492.4, w: 66, region: "Blue", use: "True colour; part of VARI (the RGB-only baseline).", used: true },
  { b: "B03", nm: 559.8, w: 36, region: "Green", use: "True colour; MNDWI water mask; NDTI turbidity; VARI.", used: true },
  { b: "B04", nm: 664.6, w: 31, region: "Red", use: "Chlorophyll absorbs here: NDVI, NDCI, NDTI, VARI.", used: true },
  { b: "B05", nm: 704.1, w: 15, region: "Red edge 1", use: "Start of the red edge: NDRE (with B07) and NDCI algae (with B04).", used: true },
  { b: "B06", nm: 740.5, w: 15, region: "Red edge 2", use: "Middle of the red edge: red-edge position.", used: true },
  { b: "B07", nm: 782.8, w: 20, region: "Red edge 3", use: "Top of the red edge: NDRE.", used: true },
  { b: "B08", nm: 832.8, w: 106, region: "NIR (broad)", use: "Leaf structure reflects strongly; false-colour composite.", used: true },
  { b: "B8A", nm: 864.7, w: 21, region: "NIR (narrow)", use: "NDVI and NDMI: a cleaner NIR band at 20 m.", used: true },
  { b: "B09", nm: 945.1, w: 20, region: "Water vapour", use: "Atmospheric water vapour. Not used for indices.", used: false },
  { b: "B11", nm: 1613.7, w: 91, region: "SWIR 1", use: "Leaf and soil water: NDMI; water absorbs it: MNDWI.", used: true },
  { b: "B12", nm: 2202.4, w: 175, region: "SWIR 2", use: "Soil, minerals, dry vegetation; SWIR composite.", used: true },
]

const REGIONS = [
  { a: 400, b: 700, name: "Visible", c: "#E8EEF8", note: "What eyes and cameras see. Chlorophyll absorbs blue and red." },
  { a: 700, b: 750, name: "Red edge", c: "#E6F4EC", note: "Steep rise in green leaves; shifts with chlorophyll. Earliest stress signal." },
  { a: 750, b: 1000, name: "NIR", c: "#F3F0FA", note: "Leaf cells scatter strongly; drops with canopy damage or loss." },
  { a: 1000, b: 1800, name: "SWIR 1", c: "#FFF4E0", note: "Leaf and soil water absorb; separates water from land." },
  { a: 1800, b: 2500, name: "SWIR 2", c: "#FDF0E6", note: "Minerals, dry plant matter, and methane absorption near 2300 nm." },
]
const VAPOUR = [[1340, 1450], [1790, 1960], [2450, 2500]] // marked unusable in every chart (science/spectral.py)

const FEATURES = [
  { nm: 680, label: "Chlorophyll absorption", what: "Healthy leaves absorb red light for photosynthesis. A weaker dip = less chlorophyll." },
  { nm: 705, label: "Algae peak (water)", what: "Algae cells scatter at 705 nm; NDCI compares it with 665 nm for chlorophyll-a in lakes." },
  { nm: 720, label: "Red edge", what: "Where reflectance jumps from red to NIR. Moves to shorter wavelengths when chlorophyll falls." },
  { nm: 970, label: "Canopy water", what: "Weak water absorption inside leaves; deeper when the canopy is well watered (EMIT)." },
  { nm: 1450, label: "Water (strong)", what: "Strong water absorption; atmosphere also absorbs here, so these bands are not used." },
  { nm: 1940, label: "Water (strong)", what: "Same as 1450 nm, stronger. Atmospheric water vapour makes it unusable from space." },
  { nm: 2100, label: "Cellulose / lignin", what: "Dry plant matter (straw, residue) absorbs; separates residue from bare soil (EMIT)." },
  { nm: 2200, label: "Clay minerals", what: "Clay soils absorb; helps tell bare soil and quarries from crops." },
  { nm: 2300, label: "Methane", what: "Methane absorbs in narrow lines around 2300 nm. Only a hyperspectral sensor like EMIT resolves them." },
]

const REF_COLOR: Record<string, string> = { cropland: "#2E7D32", tree: "#1B5E20", grass: "#7CB342", water: "#0277BD", built_up: "#A35F00", bare: "#8D6E63" }

const W = 1100, H = 370, PADL = 48, PADR = 24, PADT = 20, PADB = 78
const x = (nm: number) => PADL + ((nm - 400) / 2100) * (W - PADL - PADR)

function Chart({ refs, hover, setHover }: { refs?: References; hover?: string; setHover: (b?: string) => void }) {
  const ymax = 0.5
  const y = (v: number) => PADT + (1 - Math.min(v, ymax) / ymax) * (H - PADT - PADB)
  const lines = refs ? Object.entries(refs.references) : []
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Spectrum regions, Sentinel-2 bands and typical spectra">
      {REGIONS.map((r) => <rect key={r.name} x={x(r.a)} y={PADT} width={x(r.b) - x(r.a)} height={H - PADT - PADB} fill={r.c} />)}
      {VAPOUR.map(([a, b]) => <rect key={a} x={x(a)} y={PADT} width={x(b) - x(a)} height={H - PADT - PADB} fill="#9AA3AE" opacity={0.25} />)}
      {REGIONS.map((r) => <text key={r.name} x={(x(r.a) + x(r.b)) / 2} y={PADT + 14} textAnchor="middle" fontSize={12} fill="#4D4D4D">{r.name}</text>)}
      {[0, 0.1, 0.2, 0.3, 0.4, 0.5].map((v) => (
        <g key={v}><line x1={PADL} x2={W - PADR} y1={y(v)} y2={y(v)} stroke="#000" opacity={0.06} /><text x={PADL - 8} y={y(v) + 4} textAnchor="end" fontSize={11} fill="#757575">{v}</text></g>
      ))}
      {lines.map(([k, r]) => {
        const pts = refs!.wavelengths.map((nm, i) => [nm, r.values[i]] as const).filter(([nm, v]) => v != null && !VAPOUR.some(([a, b]) => nm >= a && nm <= b))
        return <polyline key={k} fill="none" stroke={REF_COLOR[k] ?? "#888"} strokeWidth={2} points={pts.map(([nm, v]) => `${x(nm)},${y(v as number)}`).join(" ")} />
      })}
      {S2.map((s, i) => {
        const on = hover === s.b
        const ly = H - PADB + (i % 2 ? 50 : 36) // alternate rows so close bands do not overlap
        return (
          <g key={s.b} onMouseEnter={() => setHover(s.b)} onMouseLeave={() => setHover(undefined)} style={{ cursor: "pointer" }}>
            <rect x={x(s.nm - s.w / 2)} y={H - PADB + 6} width={Math.max(3, x(s.nm + s.w / 2) - x(s.nm - s.w / 2))} height={16} rx={3}
              fill={s.used ? (on ? "#004B8D" : "#0066B3") : "#BDBDBD"} />
            <text x={x(s.nm)} y={ly} textAnchor="middle" fontSize={10.5} fill={on ? "#111" : "#757575"} fontWeight={on ? 600 : 400}>{s.b}</text>
            <line x1={x(s.nm)} x2={x(s.nm)} y1={PADT} y2={H - PADB + 6} stroke="#0066B3" opacity={on ? 0.5 : 0} />
          </g>
        )
      })}
      {[500, 1000, 1500, 2000, 2500].map((nm) => <text key={nm} x={x(nm)} y={H - 4} textAnchor={nm === 2500 ? "end" : "middle"} fontSize={11} fill="#757575">{nm} nm</text>)}
    </svg>
  )
}

export function SpectrumPage() {
  const { scene, scenes } = useScenes()
  const [refs, setRefs] = React.useState<References>()
  const [hover, setHover] = React.useState<string>()
  const s2 = scene?.instrument === "Sentinel-2" ? scene : scenes.find((s) => s.instrument === "Sentinel-2")
  React.useEffect(() => { if (s2) api.references(s2.scene_id).then(setRefs).catch(() => setRefs(undefined)) }, [s2?.scene_id])
  const hb = S2.find((s) => s.b === hover)

  return (
    <div className="flex flex-col gap-(--space-grid)">
      <section className="flex flex-col gap-2 rounded-(--radius-card) bg-card p-6">
        <span className="text-[12px] font-medium text-ink-3 uppercase">Spectrum and bands</span>
        <h1 className="text-[28px] font-light tracking-tight">Every material reflects light in its own pattern. The bands are where we look.</h1>
        <p className="max-w-[920px] text-[14px] text-ink-2">A photo keeps 3 numbers per pixel. Sentinel-2 keeps 12 bands from blue to shortwave infrared; NASA EMIT keeps 285, one every ~7.5 nm from 381 to 2493 nm. Plotting reflectance against wavelength gives a curve (the spectrum). Chlorophyll, leaf water, algae, soil minerals and methane each leave a dip or a jump at known wavelengths, so the curve shows what a photo cannot.</p>
      </section>

      <section className="flex flex-col gap-3 rounded-(--radius-card) bg-card p-5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[15px] font-semibold">The spectrum, with real typical curves from {s2 ? `Sentinel-2 ${s2.acquired.slice(0, 10)}` : "a Sentinel-2 date"}</span>
          {refs ? Object.entries(refs.references).map(([k, r]) => (
            <Badge key={k} variant="outline"><span className="mr-1 inline-block size-2 rounded-full" style={{ background: REF_COLOR[k] ?? "#888" }} />{k.replace("_", " ")} · median of {r.n_pixels?.toLocaleString() ?? "?"} px</Badge>
          )) : <span className="text-[12px] text-ink-3">Start the engine to draw real curves.</span>}
        </div>
        <Chart refs={refs} hover={hover} setHover={setHover} />
        <span className="text-[12px] text-ink-3">Bars under the axis: Sentinel-2 bands (blue = used for analysis, grey = atmosphere only). Grey columns: water-vapour windows, never used.</span>
        <div className="min-h-[48px] rounded-xl bg-(--soft) px-4 py-3 text-[13px] text-ink-2">
          {hb ? <><b className="text-foreground">{hb.b} · {hb.nm} nm · {hb.region}</b> ({hb.w} nm wide). {hb.use}</> : "Hover a band to see what it is used for. Notice how water (blue) goes dark beyond 750 nm, green vegetation jumps at the red edge (B05 → B07), and built-up and bare soil are brighter than vegetation in visible light but rise only gently where vegetation jumps."}
        </div>
      </section>

      <section className="grid grid-cols-1 gap-3 lg:grid-cols-5">
        {REGIONS.map((r) => (
          <div key={r.name} className="flex flex-col gap-1 rounded-2xl p-4" style={{ background: r.c }}>
            <span className="text-[13.5px] font-semibold">{r.name} · {r.a}–{r.b} nm</span>
            <span className="text-[12.5px] text-ink-2">{r.note}</span>
          </div>
        ))}
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-[18px] font-semibold">Sentinel-2: the 12 bands we ingest</h2>
        <div className="overflow-hidden rounded-2xl bg-card">
          <table className="w-full text-[13px]">
            <thead><tr className="text-left text-[12px] text-ink-3"><th className="px-4 py-2.5">Band</th><th className="px-4">Centre</th><th className="px-4">Width</th><th className="px-4">Region</th><th className="px-4">What we use it for</th></tr></thead>
            <tbody>{S2.map((s) => (
              <tr key={s.b} className={`border-t border-line ${s.used ? "" : "text-ink-3"}`}><td className="px-4 py-2 font-mono">{s.b}</td><td className="px-4 tabular-nums">{s.nm} nm</td><td className="px-4 tabular-nums">{s.w} nm</td><td className="px-4">{s.region}</td><td className="px-4 text-ink-2">{s.use}</td></tr>
            ))}</tbody>
          </table>
        </div>
        <p className="text-[12.5px] text-ink-3">B10 (cirrus, 1375 nm) is a top-of-atmosphere band and is not in the L2A surface-reflectance product we use; cirrus comes from the SCL layer instead.</p>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-[18px] font-semibold">Absorption features we look for</h2>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          {FEATURES.map((f) => (
            <div key={f.label + f.nm} className="flex flex-col gap-1 rounded-2xl bg-card p-4">
              <span className="text-[13.5px] font-semibold">{f.nm} nm · {f.label}</span>
              <span className="text-[12.5px] text-ink-2">{f.what}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <div className="flex flex-col gap-2 rounded-2xl bg-card p-5">
          <span className="text-[15px] font-semibold">How Sentinel-2 is processed</span>
          <ol className="list-decimal pl-5 text-[13px] text-ink-2 [&>li]:mb-1.5">
            <li><b>Find:</b> STAC search on Microsoft Planetary Computer (sentinel-2-l2a), sorted by cloud cover, keeping only tiles that fully contain the area.</li>
            <li><b>Read only the area:</b> HTTP range requests into each band's Cloud-Optimised GeoTIFF; nothing outside the box is downloaded.</li>
            <li><b>One grid:</b> 10 m and 60 m bands resampled to 20 m. Spectral bands use averaging; the SCL class layer uses nearest-neighbour so classes are not blended.</li>
            <li><b>Reflectance:</b> (DN − 1000) / 10000 for processing baseline 04.00 and later (ESA's BOA offset), DN / 10000 before. Wrong scaling would shift every index.</li>
            <li><b>Quality bits from SCL:</b> cloud (8, 9), cirrus (10), shadow (3), water (6), snow (11), no data (0, 1).</li>
            <li><b>Store:</b> cube.npy (rows × cols × 12), mask.npy, meta.json with wavelengths, widths and provenance; map layers as COGs.</li>
          </ol>
        </div>
        <div className="flex flex-col gap-2 rounded-2xl bg-card p-5">
          <span className="text-[15px] font-semibold">How NASA EMIT is processed</span>
          <ol className="list-decimal pl-5 text-[13px] text-ink-2 [&>li]:mb-1.5">
            <li><b>Find and download:</b> earthaccess / NASA CMR search; NetCDF granules from LP DAAC (token sent only to NASA hosts).</li>
            <li><b>Products:</b> L2A surface reflectance + per-band uncertainty for crops and water; L1B at-sensor radiance for methane; L2B methane enhancement, uncertainty, sensitivity and plume complexes as NASA's reference.</li>
            <li><b>Orthorectify:</b> the sensor sees a tilted swath. The geolocation lookup table (glt_x, glt_y) says which sensor pixel belongs in each map pixel; we fill the map grid 64 rows at a time, so a 1.8 GB granule fits in laptop memory.</li>
            <li><b>Band quality:</b> NASA's good-wavelength flags plus our water-vapour windows (1340–1450, 1790–1960, above 2450 nm) are marked unusable and greyed out.</li>
            <li><b>Store:</b> the same cube.npy layout (rows × cols × 285) plus unc.npy (±1σ per band) and the NASA methane layers.</li>
          </ol>
        </div>
      </section>

      <section className="flex flex-col gap-2 rounded-2xl bg-card p-5">
        <span className="text-[15px] font-semibold">Why a click takes milliseconds</span>
        <p className="text-[13px] text-ink-2">Both satellites end up in one layout: pixel-interleaved, all bands of a pixel next to each other on disk, opened as a memory map. A click converts longitude/latitude to row/column with the scene's geotransform, then reads one contiguous run of 12 or 285 numbers. The operating system loads only that part of the file, which is why the spectrum appears in about 2 ms on the laptop and memory stays near 0.2 GB.</p>
      </section>
    </div>
  )
}
