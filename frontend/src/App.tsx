import React, { Suspense, lazy, useEffect, useState } from 'react';
import { BrowserRouter as Router, Link, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { Lock, WifiOff } from 'lucide-react';
import Sidebar from './components/Sidebar';
import TopNav from './components/TopNav';
import LoginPage from './pages/LoginPage';
import TokenPasswordPage from './pages/TokenPasswordPage';
import FieldPage from './pages/FieldPage';
import { useBackendStatus } from './components/useBackendStatus';
import { AuthProvider, useAuth } from './auth/AuthContext';
import { ThemeProvider } from './components/theme';
import { navFor } from './navigation';
import { ButtonLink, EmptyState, LoadingState, Notice, ToastProvider } from './design';
import * as Field from './field/store';

const DashboardPage = lazy(() => import('./pages/DashboardPage'));
const LiveFireMonitoringPage = lazy(() => import('./pages/LiveFireMonitoringPage'));
const InteractiveFireMapPage = lazy(() => import('./pages/InteractiveFireMapPage'));
const WeatherMonitoringPage = lazy(() => import('./pages/WeatherMonitoringPage'));
const RiskAnalyticsPage = lazy(() => import('./pages/RiskAnalyticsPage'));
const MlPerformancePage = lazy(() => import('./pages/MlPerformancePage'));
const SystemHealthPage = lazy(() => import('./pages/SystemHealthPage'));
const AIAssistantPage = lazy(() => import('./pages/AIAssistantPage'));
const HistoricalRecordsPage = lazy(() => import('./pages/HistoricalRecordsPage'));
const ReportsPage = lazy(() => import('./pages/ReportsPage'));
const BlackoutPage = lazy(() => import('./pages/BlackoutPage'));
const IncidentCommandPage = lazy(() => import('./pages/IncidentCommandPage'));
const IncidentDetailPage = lazy(() => import('./pages/IncidentDetailPage'));
const ResourceManagementPage = lazy(() => import('./pages/ResourceManagementPage'));
const AdministrationPage = lazy(() => import('./pages/AdministrationPage'));
const AccountPage = lazy(() => import('./pages/AccountPage'));
const OrganisationsPage = lazy(() => import('./pages/OrganisationsPage'));
const UsersPage = lazy(() => import('./pages/UsersPage'));
const RolesPage = lazy(() => import('./pages/RolesPage'));
const SatelliteIntelPage = lazy(() => import('./pages/SatelliteIntelPage'));
const EnvironmentIntelPage = lazy(() => import('./pages/EnvironmentIntelPage'));
const DataSourcesPage = lazy(() => import('./pages/DataSourcesPage'));
const ModelsPage = lazy(() => import('./pages/ModelsPage'));
const AlertsPage = lazy(() => import('./pages/AlertsPage'));
const SystemStatusPage = lazy(() => import('./pages/SystemStatusPage'));
const NasaApiMonitorPage = lazy(() => import('./pages/NasaApiMonitorPage'));

/** Route-level permission check (UI only; the API enforces the same permission independently). */
const Guard: React.FC<{ perm?: string; children: React.ReactElement }> = ({ perm, children }) => {
  const { can } = useAuth();
  if (perm && !can(perm)) {
    return (
      <div className="mx-auto mt-10 max-w-lg rounded-lg border border-line bg-surface" role="alert">
        <EmptyState icon={Lock} title="Not available to your role"
          action={<ButtonLink to="/" size="sm">Back to start</ButtonLink>}>
          This page needs the permission <code className="font-mono text-fg">{perm}</code>. Ask your organisation administrator if you need access.
        </EmptyState>
      </div>);
  }
  return children;
};

const COLLAPSE_KEY = 'fireline_nav_collapsed';

function useMediaQuery(q: string): boolean {
  const [m, setM] = useState(() => window.matchMedia?.(q).matches ?? true);
  useEffect(() => {
    const mq = window.matchMedia?.(q);
    if (!mq) return undefined;
    const f = () => setM(mq.matches);
    mq.addEventListener('change', f);
    return () => mq.removeEventListener('change', f);
  }, [q]);
  return m;
}

const Shell: React.FC = () => {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === '1');
  const [mobileOpen, setMobileOpen] = useState(false);
  const wide = useMediaQuery('(min-width: 1024px)'); // tablets get the icon rail automatically
  const status = useBackendStatus();
  const { user, loading, can, serverUnreachable } = useAuth();
  const loc = useLocation();
  useEffect(() => { setMobileOpen(false); }, [loc.pathname]);
  useEffect(() => { localStorage.setItem(COLLAPSE_KEY, collapsed ? '1' : '0'); }, [collapsed]);
  useEffect(() => {
    const here = navFor(loc.pathname);
    document.title = here ? `${here.name} · FIRELINE 360` : 'FIRELINE 360';
  }, [loc.pathname]);

  if (loading) {
    return <div className="flex h-screen items-center justify-center bg-canvas"><div className="w-64"><LoadingState label="Restoring session" /></div></div>;
  }
  if (!user) {
    const hasOffline = !!Field.load().syncedAt;
    return (
      <Routes>
        <Route path="/login" element={<>{serverUnreachable && hasOffline && (
          <div className="fixed inset-x-0 top-0 z-50 p-2">
            <Notice tone="warning" icon={WifiOff} className="mx-auto max-w-2xl">
              The server cannot be reached. <Link to="/field" className="font-medium underline">Open your offline field copy</Link>.
            </Notice>
          </div>)}<LoginPage /></>} />
        <Route path="/activate" element={<TokenPasswordPage kind="activate" />} />
        <Route path="/reset-password" element={<TokenPasswordPage kind="reset" />} />
        {hasOffline && <Route path="/field" element={<div className="min-h-screen bg-canvas p-3 text-fg"><FieldPage offlineMode /></div>} />}
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }
  const home = can('engine.read') ? '/dashboard' : '/incidents';
  const fullBleed = loc.pathname === '/map';
  return (
    <div className="flex h-screen bg-canvas text-fg">
      <a href="#main" className="skip-link">Skip to main content</a>
      <Sidebar collapsed={collapsed || !wide} canExpand={wide} onToggleCollapsed={() => setCollapsed((c) => !c)} mobileOpen={mobileOpen} onCloseMobile={() => setMobileOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <TopNav status={status} onMenu={() => setMobileOpen(true)} />
        <main id="main" tabIndex={-1} className={fullBleed ? 'relative flex-1 overflow-hidden focus:outline-none' : 'flex-1 overflow-auto px-3 py-4 md:px-6 md:py-5 focus:outline-none'}>
          <Suspense fallback={<div className="mx-auto max-w-[1600px] pt-2"><LoadingState variant="kpis" label="Loading page" /></div>}>
            <Routes>
              <Route path="/" element={<Navigate to={home} replace />} />
              <Route path="/login" element={<Navigate to={home} replace />} />
              <Route path="/dashboard" element={<Guard perm="engine.read"><DashboardPage /></Guard>} />
              <Route path="/fires" element={<Guard perm="engine.read"><LiveFireMonitoringPage /></Guard>} />
              <Route path="/map" element={<Guard perm="engine.read"><InteractiveFireMapPage /></Guard>} />
              <Route path="/weather" element={<Guard perm="engine.read"><WeatherMonitoringPage /></Guard>} />
              <Route path="/risk" element={<Guard perm="engine.read"><RiskAnalyticsPage /></Guard>} />
              <Route path="/history" element={<Guard perm="engine.read"><HistoricalRecordsPage /></Guard>} />
              <Route path="/assistant" element={<Guard perm="assistant.use"><AIAssistantPage /></Guard>} />
              <Route path="/reports" element={<Guard perm="engine.read"><ReportsPage /></Guard>} />
              <Route path="/blackout" element={<Guard perm="engine.read"><BlackoutPage /></Guard>} />
              <Route path="/incidents" element={<IncidentCommandPage />} />
              <Route path="/incidents/:id" element={<IncidentDetailPage />} />
              <Route path="/field" element={<FieldPage />} />
              <Route path="/resources" element={<Guard perm="resources.read"><ResourceManagementPage /></Guard>} />
              <Route path="/alerts" element={<AlertsPage />} />
              <Route path="/ml-performance" element={<Guard perm="engine.read"><MlPerformancePage /></Guard>} />
              <Route path="/system-health" element={<Guard perm="engine.read"><SystemHealthPage /></Guard>} />
              <Route path="/system" element={<Guard perm="engine.read"><SystemStatusPage /></Guard>} />
              <Route path="/admin" element={<Guard perm="audit.read"><AdministrationPage /></Guard>} />
              <Route path="/orgs" element={<OrganisationsPage />} />
              <Route path="/users" element={<Guard perm="users.read"><UsersPage /></Guard>} />
              <Route path="/roles" element={<RolesPage />} />
              <Route path="/account" element={<AccountPage />} />
              <Route path="/intel/satellite" element={<Guard perm="engine.read"><SatelliteIntelPage /></Guard>} />
              <Route path="/intel/environment" element={<Guard perm="engine.read"><EnvironmentIntelPage /></Guard>} />
              <Route path="/intel/sources" element={<Guard perm="engine.read"><DataSourcesPage /></Guard>} />
              <Route path="/intel/models" element={<Guard perm="engine.read"><ModelsPage /></Guard>} />
              <Route path="/nasa-api-monitor" element={<Guard perm="engine.read"><NasaApiMonitorPage /></Guard>} />
              <Route path="*" element={<Navigate to={home} replace />} />
            </Routes>
          </Suspense>
        </main>
      </div>
    </div>
  );
};

const App: React.FC = () => (
  <ThemeProvider>
    <ToastProvider>
      <Router>
        <AuthProvider>
          <Shell />
        </AuthProvider>
      </Router>
    </ToastProvider>
  </ThemeProvider>
);

export default App;
