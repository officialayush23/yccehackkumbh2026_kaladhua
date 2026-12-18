import * as React from "react"
import { api, type SceneSummary } from "@/lib/api"
import { useScenes } from "@/lib/scenes"

const SOURCES = [
  { name: "ESA Sentinel-2 L2A", via: "Microsoft Planetary Computer (free STAC catalogue)", supplies: "Surface reflectance in 12 bands, already corrected for the atmosphere by ESA (Sen2Cor), plus ESA's scene classification map (SCL) marking cloud, thin cloud, shadow, water and snow.", we: "Resample every band to 20 m; compute the indices; mask cloud, shadow and water from SCL and cross-check them with our spectral rules; compare each pixel with its own history across all dates; build severity, lakes and hotspots.", shown: "True colour, every index layer, Crop stress, Clouds & quality, lake rankings, pixel spectra", link: "https://planetarycomputer.microsoft.com/dataset/sentinel-2-l2a" },
  { name: "NASA EMIT L2A reflectance", via: "NASA Earthdata (LP DAAC)", supplies: "Reflectance in 285 narrow bands from 380 to 2500 nm, with a per-band uncertainty for every pixel.", we: "Orthorectify with NASA's geolocation table in 64-row blocks (so it fits in laptop memory); read full spectra in milliseconds; carry the uncertainty into the chart.", shown: "Spectral Microscope with the shaded uncertainty band", link: "https://lpdaac.usgs.gov/products/emitl2arflv001/" },
  { name: "NASA EMIT L1B radiance and L2B methane", via: "NASA Earthdata (LP DAAC)", supplies: "Calibrated radiance, NASA's own methane enhancement map, its uncertainty, and plume outlines reviewed by NASA scientists.", we: "Run our own column-wise matched filter on the radiance; segment plumes; score them against NASA's reviewed plumes. NASA's product is the answer key, never an input to our detector.", shown: "Methane page and evaluation", link: "https://lpdaac.usgs.gov/products/emitl2bch4enhv001/" },
  { name: "ESA WorldCover 2021", via: "ESA / Planetary Computer", supplies: "A 10 m land-cover map (cropland, trees, built-up, water and more).", we: "Used only to grade our results (is a flagged pixel really cropland?). It never decides anything in the app.", shown: "Evaluation page", link: "https://esa-worldcover.org/" },
  { name: "MAPL-EMIT", via: "Google Research and NASA JPL, Kaggle (CC BY 4.0)", supplies: "A trained model that marks methane plumes in EMIT radiance.", we: "Run it on a Modal cloud GPU and compare it with our detector; agreement between the two is the confirmation step.", shown: "Methane page", link: "https://www.kaggle.com/" },
  { name: "DeepSeek (on Modal)", via: "Open-weights language model, served on our Modal account", supplies: "Language only.", we: "Understands the question and writes the reply from the engine's numbers. It never computes or invents a number; if it is unreachable, a rule router takes over.", shown: "The analyst", link: "" },
]

const STEPS = [
  ["Find", "Search the catalogue for every Sentinel-2 pass over the area with usable sky."],
  ["Download", "Fetch only the window over the area (cloud-optimised files), not whole tiles."],
  ["Correct", "Scale digital numbers to reflectance: (DN − 1000) / 10000 for processing baseline 04.00 and later."],
  ["Mask", "Remove cloud, thin cloud, shadow and no-data using ESA's SCL; keep water separately."],
  ["Index", "NDVI, NDRE, NDMI, NDCI, NDTI, MNDWI from the bands (formulas on the Methodology page)."],
  ["Compare", "Each pixel against its own median and spread over all dates (robust z), so a naturally pale field is not called stressed."],
  ["Reject", "Drop look-alikes before scoring: roofs, bare soil, fallow and evergreen trees are flat across dates."],
  ["Answer", "Summarise per field, sector or lake for the role asking; draw the same numbers on the map."],
]

export function SourcesPage() {
  const { scenes } = useScenes()
  const [disk, setDisk] = React.useState<{ data_dir: string; used_mb: number; free_gb: number; scenes: number }>()
  React.useEffect(() => { api.disk().then(setDisk).catch(() => {}) }, [])
  const s2 = scenes.filter((s) => s.instrument === "Sentinel-2").sort((a, b) => a.acquired.localeCompare(b.acquired))
  const other = scenes.filter((s) => s.instrument !== "Sentinel-2")
  return (
    <div className="mx-auto flex max-w-[1180px] flex-col gap-6 py-4">
      <div className="flex flex-col gap-2">
        <h1 className="text-[28px] font-semibold">Where the data comes from</h1>
        <p className="max-w-[820px] text-[15px] text-ink-2">We take calibrated products from ESA and NASA and compute everything after that on this laptop. Clouds come from ESA's own classification, checked by our spectral rules. Nothing on the map is drawn by hand or by the language model.</p>
      </div>
      <div className="overflow-hidden rounded-2xl bg-card">
        <table className="w-full text-left text-[13px]">
          <thead className="bg-(--soft) text-[12px] text-ink-3 uppercase"><tr><th className="p-3">Source</th><th className="p-3">What the agency supplies</th><th className="p-3">What SPECTRA computes</th><th className="p-3">Shown in</th></tr></thead>
          <tbody>
            {SOURCES.map((s) => (
              <tr key={s.name} className="border-t border-line align-top">
                <td className="p-3"><b className="font-semibold">{s.link ? <a href={s.link} target="_blank" rel="noreferrer" className="hover:underline">{s.name}</a> : s.name}</b><br /><span className="text-ink-3">{s.via}</span></td>
                <td className="p-3 text-ink-2">{s.supplies}</td>
                <td className="p-3 text-ink-2">{s.we}</td>
                <td className="p-3 text-ink-2">{s.shown}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex flex-col gap-3">
        <span className="text-[12px] font-medium text-ink-3 uppercase">From satellite to answer</span>
        <ol className="grid grid-cols-1 gap-2 md:grid-cols-4">
          {STEPS.map(([t, d], i) => (
            <li key={t} className="flex flex-col gap-1 rounded-2xl bg-card p-4"><span className="text-[12px] text-ink-3">{i + 1}</span><b className="text-[14px]">{t}</b><span className="text-[12.5px] text-ink-2">{d}</span></li>
          ))}
        </ol>
      </div>
      <div className="flex flex-col gap-3">
        <span className="text-[12px] font-medium text-ink-3 uppercase">Files on this machine right now</span>
        <div className="rounded-2xl bg-card p-4 text-[13px]">
          <p className="text-ink-2">{s2.length} Sentinel-2 dates and {other.length} NASA EMIT scene(s){disk ? ` · ${disk.used_mb.toLocaleString()} MB in ${disk.data_dir}` : ""}.</p>
          <div className="mt-3 grid grid-cols-1 gap-1 md:grid-cols-2">
            {[...s2, ...other].map((s: SceneSummary) => (
              <div key={s.scene_id} className="flex justify-between gap-3 border-b border-line py-1 font-mono text-[11.5px]">
                <span className="truncate">{s.granule_id}</span><span className="shrink-0 text-ink-3">{s.acquired?.slice(0, 10) || "–"} · {s.layers.length} layers</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
