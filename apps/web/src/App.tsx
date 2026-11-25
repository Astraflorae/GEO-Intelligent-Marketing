import { AnimatePresence, MotionConfig, motion } from "motion/react";
import { useState, type ReactNode } from "react";
import { BrowserRouter, useLocation } from "react-router";
import { AppShell } from "./components/AppShell";
import { ease } from "./motion";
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
};

function Stage() {
  const location = useLocation();
  return (
    <AnimatePresence mode="wait">
      <motion.div
        key={location.pathname}
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -10 }}
        transition={{ duration: 0.4, ease }}
      >
        {pages[location.pathname] ?? <DashboardPage />}
      </motion.div>
    </AnimatePresence>
  );
}

export default function App() {
  const [collapsed, setCollapsed] = useState(false);
  return (
    <MotionConfig reducedMotion="user">
      <StoreProvider>
        <BrowserRouter>
          <AppShell collapsed={collapsed} onToggle={() => setCollapsed((value) => !value)}>
            <Stage />
          </AppShell>
        </BrowserRouter>
      </StoreProvider>
    </MotionConfig>
  );
}
