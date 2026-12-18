import { HashRouter, Route, Routes } from "react-router-dom"
import { AppShell } from "@/components/app-shell"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { SceneProvider } from "@/lib/scenes"
import { DataPage } from "@/pages/data"
import { EvaluationPage } from "@/pages/evaluation"
import { ExplorePage } from "@/pages/explore"
import { InvestigatePage } from "@/pages/investigate"
import { MissionsPage } from "@/pages/missions"
import { ReportsPage } from "@/pages/reports"
import { WorkspacePage } from "@/pages/workspace"
import { MethodsPage } from "@/pages/methods"
import { SpectrumPage } from "@/pages/spectrum"

export default function App() {
  return (
    <HashRouter>
      <TooltipProvider>
        <SceneProvider>
          <AppShell>
            <Routes>
              <Route path="/" element={<WorkspacePage />} />
              <Route path="/explore" element={<ExplorePage />} />
              <Route path="/methods" element={<MethodsPage />} />
              <Route path="/spectrum" element={<SpectrumPage />} />
              <Route path="/missions" element={<MissionsPage />} />
              <Route path="/investigate" element={<InvestigatePage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/data" element={<DataPage />} />
              <Route path="/evaluation" element={<EvaluationPage />} />
            </Routes>
          </AppShell>
          <Toaster />
        </SceneProvider>
      </TooltipProvider>
    </HashRouter>
  )
}
