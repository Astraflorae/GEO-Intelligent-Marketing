import { MotionConfig } from "motion/react";
import { lazy, Suspense, useMemo, useState, type ReactNode } from "react";
import { BrowserRouter, useLocation } from "react-router";
import { AppShell } from "./components/AppShell";
import { StoreProvider } from "./StoreProvider";
import { useMerchant } from "./store";
import { InkStage } from "./visual/InkStage";
import type { LandscapeTone } from "./visual/prefs";
import { VisualProvider } from "./visual/VisualProvider";

const AnalyticsPage = lazy(() => import("./pages/AnalyticsPage").then(({ AnalyticsPage }) => ({ default: AnalyticsPage })));
const DashboardPage = lazy(() => import("./pages/DashboardPage").then(({ DashboardPage }) => ({ default: DashboardPage })));
const DiagnosisPage = lazy(() => import("./pages/DiagnosisPage").then(({ DiagnosisPage }) => ({ default: DiagnosisPage })));
const EvaluationPage = lazy(() => import("./pages/EvaluationPage").then(({ EvaluationPage }) => ({ default: EvaluationPage })));
const HelpPage = lazy(() => import("./pages/HelpPage").then(({ HelpPage }) => ({ default: HelpPage })));
const KnowledgePage = lazy(() => import("./pages/KnowledgePage").then(({ KnowledgePage }) => ({ default: KnowledgePage })));
const MerchantsPage = lazy(() => import("./pages/MerchantsPage").then(({ MerchantsPage }) => ({ default: MerchantsPage })));
const MonitorDebugPage = lazy(() => import("./pages/MonitorDebugPage").then(({ MonitorDebugPage }) => ({ default: MonitorDebugPage })));
const MonitorHistoryPage = lazy(() => import("./pages/MonitorHistoryPage").then(({ MonitorHistoryPage }) => ({ default: MonitorHistoryPage })));
const MonitorTasksPage = lazy(() => import("./pages/MonitorTasksPage").then(({ MonitorTasksPage }) => ({ default: MonitorTasksPage })));
const MonitorWizardPage = lazy(() => import("./pages/MonitorWizardPage").then(({ MonitorWizardPage }) => ({ default: MonitorWizardPage })));
const MonitorsPage = lazy(() => import("./pages/MonitorsPage").then(({ MonitorsPage }) => ({ default: MonitorsPage })));
const OptimizePage = lazy(() => import("./pages/OptimizePage").then(({ OptimizePage }) => ({ default: OptimizePage })));
const QaPage = lazy(() => import("./pages/QaPage").then(({ QaPage }) => ({ default: QaPage })));
const RetrievalPage = lazy(() => import("./pages/RetrievalPage").then(({ RetrievalPage }) => ({ default: RetrievalPage })));
const ArtPlayground = lazy(() => import("./visual/ArtPlayground").then(({ ArtPlayground }) => ({ default: ArtPlayground })));

function OptimizeView({ view }: { view: "merchant" | "tasks" | "research" }) {
  const { merchantId, setMerchantId } = useMerchant();
  return <OptimizePage key={`${view}:${merchantId || ""}`} view={view} merchantId={merchantId ?? ""} onMerchantChange={setMerchantId} />;
}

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
  "/optimize": <OptimizeView view="merchant" />,
  "/tasks": <OptimizeView view="tasks" />,
  "/evaluation": <EvaluationPage />,
  "/analytics": <AnalyticsPage />,
  "/research": <OptimizeView view="research" />,
  "/help": <HelpPage />,
  "/art": <ArtPlayground />,
};

function toneFor(path: string): LandscapeTone {
  if (path === "/art") return "immersive";
  return "light";
}

function Stage() {
  const location = useLocation();
  return (
    <InkStage>
      <Suspense fallback={<p role="status" className="p-6 text-sm text-muted">正在加载页面…</p>}>
        {pages[location.pathname] ?? <DashboardPage />}
      </Suspense>
    </InkStage>
  );
}

export default function App() {
  const [collapsed, setCollapsed] = useState(false);
  return (
    <MotionConfig reducedMotion="user">
      <VisualProvider>
        <BrowserRouter>
          <StoreProvider>
            <Shell collapsed={collapsed} onToggle={() => setCollapsed((value) => !value)} />
          </StoreProvider>
        </BrowserRouter>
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
