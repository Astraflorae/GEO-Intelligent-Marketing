import { MotionConfig } from "motion/react";
import { useMemo, useState, type ReactNode } from "react";
import { BrowserRouter, useLocation } from "react-router";
import { AppShell } from "./components/AppShell";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DiagnosisPage } from "./pages/DiagnosisPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { MerchantsPage } from "./pages/MerchantsPage";
import { MonitorDebugPage } from "./pages/MonitorDebugPage";
import { MonitorHistoryPage } from "./pages/MonitorHistoryPage";
import { MonitorTasksPage } from "./pages/MonitorTasksPage";
import { MonitorWizardPage } from "./pages/MonitorWizardPage";
import { MonitorsPage } from "./pages/MonitorsPage";
import { OptimizePage } from "./pages/OptimizePage";
import { QaPage } from "./pages/QaPage";
import { RetrievalPage } from "./pages/RetrievalPage";
import { StoreProvider } from "./store";
import { ArtPlayground } from "./visual/ArtPlayground";
import { InkStage } from "./visual/InkStage";
import type { LandscapeTone } from "./visual/prefs";
import { VisualProvider } from "./visual/VisualProvider";

const pages: Record<string, ReactNode> = {
  "/": <DashboardPage />,
  "/merchants": <MerchantsPage />,
  "/monitors": <MonitorsPage />,
  "/monitors/new": <MonitorWizardPage />,
  "/monitors/history": <MonitorHistoryPage />,
  "/monitors/tasks": <MonitorTasksPage />,
  "/monitors/debug": <MonitorDebugPage />,
  "/diagnosis": <DiagnosisPage />,
  "/knowledge": <KnowledgePage />,
  "/retrieval": <RetrievalPage />,
  "/qa": <QaPage />,
  "/optimize": <OptimizePage />,
  "/analytics": <AnalyticsPage />,
  "/art": <ArtPlayground />,
};

function toneFor(path: string): LandscapeTone {
  if (path === "/" || path === "/art") return "immersive";
  return "light";
}

function Stage() {
  const location = useLocation();
  return <InkStage>{pages[location.pathname] ?? <DashboardPage />}</InkStage>;
}

export default function App() {
  const [collapsed, setCollapsed] = useState(false);
  return (
    <MotionConfig reducedMotion="user">
      <VisualProvider>
        <StoreProvider>
          <BrowserRouter>
            <Shell collapsed={collapsed} onToggle={() => setCollapsed((value) => !value)} />
          </BrowserRouter>
        </StoreProvider>
      </VisualProvider>
    </MotionConfig>
  );
}

function Shell({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const location = useLocation();
  const tone = useMemo(() => toneFor(location.pathname), [location.pathname]);
  return (
    <AppShell collapsed={collapsed} onToggle={onToggle} tone={tone}>
      <Stage />
    </AppShell>
  );
}
