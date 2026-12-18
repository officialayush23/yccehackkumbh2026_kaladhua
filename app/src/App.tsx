import { HashRouter, Navigate, Route, Routes } from "react-router-dom"
import { AppShell } from "@/components/app-shell"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { ADMIN_TABS, adminPath } from "@/lib/nav"
import { RoleProvider } from "@/lib/role"
import { SceneProvider } from "@/lib/scenes"
import { AdminPage } from "@/pages/admin"
import { AlertsPage } from "@/pages/alerts"
import { ExplorePage } from "@/pages/explore"
import { MethanePage } from "@/pages/methane"
import { ReportsPage } from "@/pages/reports"
import { WorkspacePage } from "@/pages/workspace"

export default function App() {
  return (
    <HashRouter>
      <TooltipProvider>
        <RoleProvider>
          <SceneProvider>
            <AppShell>
              <Routes>
                <Route path="/" element={<WorkspacePage />} />
                <Route path="/methane" element={<MethanePage />} />
                <Route path="/explore" element={<ExplorePage />} />
                <Route path="/alerts" element={<AlertsPage />} />
                <Route path="/reports" element={<ReportsPage />} />
                <Route path="/admin" element={<AdminPage />} />
                {/* old pages now live in Admin tabs */}
                {ADMIN_TABS.map((t) => <Route key={t.value} path={t.legacy} element={<Navigate to={adminPath(t.value)} replace />} />)}
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </AppShell>
            <Toaster />
          </SceneProvider>
        </RoleProvider>
      </TooltipProvider>
    </HashRouter>
  )
}
