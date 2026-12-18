import { useEffect, useRef, useState } from "react";
import { AgentPanel } from "./components/AgentPanel";
import { MapView } from "./components/MapView";
import { SpectrumPanel } from "./components/SpectrumPanel";
import { listScenes, pixel, PixelResponse, SceneSummary } from "./lib/api";

const LAYERS = ["rgb", "falsecolor", "swir"];

export default function App() {
  const [scenes, setScenes] = useState<SceneSummary[]>([]);
  const [sceneId, setSceneId] = useState<string>();
  const [compareId, setCompareId] = useState<string>();
  const [layer, setLayer] = useState("rgb");
  const [px, setPx] = useState<PixelResponse>();
  const [latency, setLatency] = useState<number>();
  const [err, setErr] = useState<string>();
  const [tab, setTab] = useState<"explore" | "investigate">("explore");
  const inflight = useRef<AbortController>();

  useEffect(() => {
    listScenes().then((s) => { setScenes(s); setSceneId(s[0]?.scene_id); }).catch((e) => setErr(String(e)));
  }, []);

  const scene = scenes.find((s) => s.scene_id === sceneId);

  const onPick = async (lon: number, lat: number) => {
    if (!sceneId) return;
    inflight.current?.abort();
    inflight.current = new AbortController();
    try {
      const t0 = performance.now();
      const { body } = await pixel(sceneId, lon, lat, compareId, inflight.current.signal);
      setPx(body);
      requestAnimationFrame(() => setLatency(performance.now() - t0)); // includes render
      setErr(undefined);
    } catch (e: any) {
      if (e.name !== "AbortError") setErr(e.message);
    }
  };

  return (
    <div className="app">
      <header>
        <b>SPECTRA</b>
        <nav>
          <button className={tab === "explore" ? "on" : ""} onClick={() => setTab("explore")}>Explore</button>
          <button className={tab === "investigate" ? "on" : ""} onClick={() => setTab("investigate")}>Investigate</button>
        </nav>
        <select value={sceneId} onChange={(e) => setSceneId(e.target.value)}>
          {scenes.map((s) => <option key={s.scene_id} value={s.scene_id}>{s.instrument} {s.product} · {s.acquired?.slice(0, 10)}</option>)}
        </select>
        <select value={compareId ?? ""} onChange={(e) => setCompareId(e.target.value || undefined)}>
          <option value="">compare: none</option>
          {scenes.filter((s) => s.scene_id !== sceneId).map((s) => <option key={s.scene_id} value={s.scene_id}>vs {s.acquired?.slice(0, 10)}</option>)}
        </select>
        <select value={layer} onChange={(e) => setLayer(e.target.value)}>
          {(scene?.layers?.length ? scene.layers : LAYERS).map((l) => <option key={l}>{l}</option>)}
        </select>
      </header>
      <main>
        <MapView scene={scene} layer={layer} onPick={onPick} marker={px?.pixel_center} />
        <aside>
          {err && <div className="panel error">{err}</div>}
          {tab === "explore" ? <SpectrumPanel data={px} latency={latency} /> : <AgentPanel />}
        </aside>
      </main>
    </div>
  );
}
