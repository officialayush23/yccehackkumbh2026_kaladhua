import { HashRouter, Navigate, Route, Routes } from "react-router-dom"
import { AppShell } from "@/components/app-shell"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { AuthProvider, useAuth } from "@/lib/auth"
import { RoleProvider } from "@/lib/role"
import { SceneProvider } from "@/lib/scenes"
import { AdminPage } from "@/pages/admin"
import { AlertsPage } from "@/pages/alerts"
import { DataPage } from "@/pages/data"
import { EvaluationPage } from "@/pages/evaluation"
import { ExplorePage } from "@/pages/explore"
import { HomePage } from "@/pages/home"
import { InvestigatePage } from "@/pages/investigate"
import { MethanePage } from "@/pages/methane"
import { MethodsPage } from "@/pages/methods"
import { MissionsPage } from "@/pages/missions"
import { ReportsPage } from "@/pages/reports"
import { SectorPage } from "@/pages/sector"
import { SessionPage } from "@/pages/session"
import { SignInPage } from "@/pages/signin"
import { SourcesPage } from "@/pages/sources"
import { SpectrumPage } from "@/pages/spectrum"
import { WorkspacePage } from "@/pages/workspace"

function Gate() {
  const { user, ready } = useAuth()
  if (!ready) return <div className="flex min-h-screen items-center justify-center text-[14px] text-ink-3">Starting SPECTRA…</div>
  if (!user) return <SignInPage />
  return (
    <SceneProvider>
      <AppShell>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/sector/:sector" element={<SectorPage />} />
          <Route path="/session/:id" element={<SessionPage />} />
          <Route path="/sources" element={<SourcesPage />} />
          <Route path="/workspace" element={<WorkspacePage />} />
          <Route path="/explore" element={<ExplorePage />} />
          <Route path="/methods" element={<MethodsPage />} />
          <Route path="/spectrum" element={<SpectrumPage />} />
          <Route path="/missions" element={<MissionsPage />} />
          <Route path="/investigate" element={<InvestigatePage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/data" element={<DataPage />} />
          <Route path="/evaluation" element={<EvaluationPage />} />
          <Route path="/methane" element={<MethanePage />} />
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/admin" element={<AdminPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AppShell>
    </SceneProvider>
  )
}

export default function App() {
  return (
    <HashRouter>
      <TooltipProvider>
        <AuthProvider>
          <RoleProvider>
            <Gate />
          </RoleProvider>
        </AuthProvider>
        <Toaster />
      </TooltipProvider>
    </HashRouter>
  )
}
