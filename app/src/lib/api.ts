export const API = (import.meta.env.VITE_SPECTRA_API as string) || "http://127.0.0.1:8765";

export type SceneSummary = {
  scene_id: string; product: string; instrument: string; granule_id: string;
  acquired: string; bbox: number[]; layers: string[]; shape: number[]; units: string;
};

export type PixelResponse = {
  scene_id: string; granule_id: string; acquired: string; row: number; col: number;
  pixel_center: [number, number]; units: string; wavelengths: number[]; values: (number | null)[];
  masked_bands: number; quality_flag: number | null;
  classification?: { class: string; reasons: string[]; features: Record<string, number> };
  agriculture?: Record<string, number>; water?: Record<string, number | string>;
  compare?: { scene_id: string; acquired: string; values: (number | null)[] };
  latency_ms: { read: number; total_server: number };
};

export async function listScenes(): Promise<SceneSummary[]> {
  const r = await fetch(`${API}/api/scenes`);
  if (!r.ok) throw new Error(`scenes: ${r.status}`);
  return r.json();
}

export async function pixel(sceneId: string, lon: number, lat: number, compare?: string, signal?: AbortSignal) {
  const q = new URLSearchParams({ scene_id: sceneId, lon: String(lon), lat: String(lat) });
  if (compare) q.set("compare", compare);
  const t0 = performance.now();
  const r = await fetch(`${API}/api/spectra/pixel?${q}`, { signal });
  if (!r.ok) throw new Error((await r.json()).detail ?? r.statusText);
  const body = (await r.json()) as PixelResponse;
  return { body, networkMs: performance.now() - t0 };
}

export const tileUrl = (sceneId: string, layer: string) => `${API}/tiles/${sceneId}/${layer}/{z}/{x}/{y}.png`;
