import { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { TooltipProvider } from "@/components/ui/tooltip";
import { LoginPage } from "@/components/shared/LoginPage";
import { AuthProvider, useAuth } from "@/context/AuthContext";
import { SafetyDataProvider } from "@/context/SafetyDataContext";
import { AppLayout } from "@/layouts/AppLayout";

const DashboardPage = lazy(() => import("@/pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const DepartmentsPage = lazy(() => import("@/pages/DepartmentsPage").then((m) => ({ default: m.DepartmentsPage })));
const IncidentsAlertsPage = lazy(() =>
  import("@/pages/IncidentsAlertsPage").then((m) => ({ default: m.IncidentsAlertsPage })),
);
const LiveMonitoringPage = lazy(() =>
  import("@/pages/LiveMonitoringPage").then((m) => ({ default: m.LiveMonitoringPage })),
);
const ReportsAnalyticsPage = lazy(() =>
  import("@/pages/ReportsAnalyticsPage").then((m) => ({ default: m.ReportsAnalyticsPage })),
);
const SafetyRulesPage = lazy(() => import("@/pages/SafetyRulesPage").then((m) => ({ default: m.SafetyRulesPage })));
const SafetyZonesPage = lazy(() => import("@/pages/SafetyZonesPage").then((m) => ({ default: m.SafetyZonesPage })));
const SettingsPage = lazy(() => import("@/pages/SettingsPage").then((m) => ({ default: m.SettingsPage })));
const VirtualScenariosPage = lazy(() =>
  import("@/pages/VirtualScenariosPage").then((m) => ({ default: m.VirtualScenariosPage })),
);
const WorkerManagementPage = lazy(() =>
  import("@/pages/WorkerManagementPage").then((m) => ({ default: m.WorkerManagementPage })),
);

function RouteFallback() {
  return (
    <div className="flex min-h-[240px] items-center justify-center text-sm text-muted-foreground">
      Loading page...
    </div>
  );
}

function AuthGate() {
  const { authReady, authRequired, isAuthenticated } = useAuth();

  if (!authReady) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F4F8F9] text-sm text-muted-foreground">
        Checking authentication...
      </div>
    );
  }

  if (authRequired && !isAuthenticated) {
    return <LoginPage />;
  }

  return (
    <SafetyDataProvider>
      <BrowserRouter>
        <Suspense fallback={<RouteFallback />}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/live-monitoring" element={<LiveMonitoringPage />} />
              <Route path="/departments" element={<DepartmentsPage />} />
              <Route path="/workers" element={<WorkerManagementPage />} />
              <Route path="/safety-zones" element={<SafetyZonesPage />} />
              <Route path="/incidents" element={<IncidentsAlertsPage />} />
              <Route path="/reports" element={<ReportsAnalyticsPage />} />
              <Route path="/safety-rules" element={<SafetyRulesPage />} />
              <Route path="/scenarios" element={<VirtualScenariosPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
          </Routes>
        </Suspense>
      </BrowserRouter>
    </SafetyDataProvider>
  );
}

export function App() {
  return (
    <TooltipProvider delayDuration={200}>
      <AuthProvider>
        <AuthGate />
      </AuthProvider>
    </TooltipProvider>
  );
}

export default App;
