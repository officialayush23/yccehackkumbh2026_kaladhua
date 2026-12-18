import * as React from "react"
import { api, type SceneSummary } from "@/lib/api"

type Ctx = {
  scenes: SceneSummary[]
  scene?: SceneSummary
  sceneId?: string
  setSceneId: (id: string) => void
  refresh: () => Promise<void>
  online: boolean | null
  error?: string
}

const SceneContext = React.createContext<Ctx | undefined>(undefined)

export function SceneProvider({ children }: { children: React.ReactNode }) {
  const [scenes, setScenes] = React.useState<SceneSummary[]>([])
  const [sceneId, setSceneId] = React.useState<string>()
  const [online, setOnline] = React.useState<boolean | null>(null)
  const [error, setError] = React.useState<string>()

  const refresh = React.useCallback(async () => {
    try {
      const s = (await api.scenes()).sort((a, b) => (b.acquired ?? "").localeCompare(a.acquired ?? ""))
      setScenes(s)
      setOnline(true)
      setError(undefined)
      // default: the newest date of the area with the most dates (the main study area), not whichever area was added last
      const key = (x: SceneSummary) => `${x.instrument}|${x.bbox.map((v) => v.toFixed(3)).join(",")}`
      const n = new Map<string, number>()
      s.forEach((x) => n.set(key(x), (n.get(key(x)) ?? 0) + 1))
      const main = s.find((x) => n.get(key(x)) === Math.max(...n.values()))
      setSceneId((cur) => (cur && s.some((x) => x.scene_id === cur) ? cur : main?.scene_id ?? s[0]?.scene_id))
    } catch (e) {
      setOnline(false)
      setError(String(e))
    }
  }, [])

  React.useEffect(() => {
    refresh()
    const t = setInterval(() => api.health().then(() => setOnline(true)).catch(() => setOnline(false)), 5000)
    return () => clearInterval(t)
  }, [refresh])

  const scene = scenes.find((s) => s.scene_id === sceneId)
  return <SceneContext.Provider value={{ scenes, scene, sceneId, setSceneId, refresh, online, error }}>{children}</SceneContext.Provider>
}

export function useScenes() {
  const c = React.useContext(SceneContext)
  if (!c) throw new Error("useScenes outside SceneProvider")
  return c
}

export const sceneLabel = (s: SceneSummary) => `${s.instrument} · ${s.acquired?.slice(0, 10) ?? "?"}`
