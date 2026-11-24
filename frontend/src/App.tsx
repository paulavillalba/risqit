import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useNavigate } from "react-router";
import { ApiError, setPasswordChangeRequiredHandler, setUnauthorizedHandler } from "./api/client";
import { Layout } from "./components/Layout";
import { Loading, Notice, PageHeader } from "./components/ui";
import { AuthProvider, markSessionExpired, useAuth } from "./lib/auth";
import { ThemeProvider } from "./lib/theme";
import { LAB_READ, P, homePath } from "./lib/nav";
import { AccountPage } from "./pages/Account";
import { AlertDetailPage, AlertsPage } from "./pages/Alerts";
import { AuditPage } from "./pages/Audit";
import { ClassifyPage } from "./pages/Classify";
import { ComparisonDetailPage, ComparisonPage } from "./pages/Comparison";
import { DashboardPage } from "./pages/Dashboard";
import { DatasetDetailPage, DatasetsPage, NewDatasetPage } from "./pages/Datasets";
import { HistoryPage } from "./pages/History";
import { FORCED_CHANGE_PATH, ForcedChangePage, LoginPage, RecoverPage, ResetPage } from "./pages/Login";
import { ModelsPage } from "./pages/Models";
import { ProfilesPage } from "./pages/Profiles";
import { SettingsPage } from "./pages/Settings";
import { SimulationPage } from "./pages/Simulation";
import { SystemStatusPage } from "./pages/SystemStatus";
import { TrainingDetailPage, TrainingsPage } from "./pages/Trainings";
import { UsersPage } from "./pages/Users";

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (count, error) => !(error instanceof ApiError && error.status < 500 && error.status > 0) && count < 2,
        refetchOnWindowFocus: false,
      },
    },
  });
}

const PUBLIC_PATHS = ["/login", "/recuperar", "/restablecer"];

/** Sends the user to the login screen when a request answers 401. "Tu sesión venció" is shown
 * only if there was a session; the public screens (login, password recovery) stay put. */
function SessionWatcher({ client }: { client: QueryClient }) {
  const navigate = useNavigate();
  useEffect(() => {
    setUnauthorizedHandler(() => {
      // Several requests can answer 401 at once: only the first one redirects (the current path
      // is read from the browser, not from this render), so "Tu sesión venció" is not lost.
      if (PUBLIC_PATHS.includes(window.location.pathname)) return;
      if (client.getQueryData(["me"])) markSessionExpired();
      client.setQueryData(["me"], null);
      navigate("/login");
    });
    // The password was set by an administrator: the API only allows the change. Refresh "me"
    // (it carries must_change_password) and show the "Elegí tu contraseña" screen.
    setPasswordChangeRequiredHandler(() => {
      if (window.location.pathname === FORCED_CHANGE_PATH) return;
      client.invalidateQueries({ queryKey: ["me"] });
      navigate(FORCED_CHANGE_PATH, { replace: true });
    });
  }, [client, navigate]);
  return null;
}

function NotFoundPage() {
  return (
    <>
      <PageHeader title="Página no encontrada" description="La dirección no corresponde a ninguna pantalla" />
      <Notice kind="warn">
        La página no existe. Volvé al <Link to="/">inicio</Link> o elegí una pantalla en el menú.
      </Notice>
    </>
  );
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth();
  if (loading) return <Loading what="Verificando la sesión…" />;
  if (!me) return <Navigate to="/login" replace />;
  // Nothing else (no sidebar, no screens) until the user chooses their own password.
  if (me.must_change_password) return <Navigate to={FORCED_CHANGE_PATH} replace />;
  return <>{children}</>;
}

/** Screen guard: without permission, a message instead of the screen (the API also says 403). */
function Guard({ anyOf, children }: { anyOf: string[]; children: ReactNode }) {
  const { can } = useAuth();
  if (!can(...anyOf))
    return (
      <>
        <PageHeader title="Sin permiso" />
        <Notice kind="error">No tenés permiso para ver esta pantalla.</Notice>
      </>
    );
  return <>{children}</>;
}

function Home() {
  const { me } = useAuth();
  return <Navigate to={homePath(me?.permissions ?? [])} replace />;
}

export function AppRoutes({ client }: { client: QueryClient }) {
  return (
    <>
      <SessionWatcher client={client} />
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/recuperar" element={<RecoverPage />} />
        <Route path="/restablecer" element={<ResetPage />} />
        <Route path={FORCED_CHANGE_PATH} element={<ForcedChangePage />} />
        <Route
          element={
            <RequireAuth>
              <Layout />
            </RequireAuth>
          }
        >
          <Route index element={<Home />} />
          <Route path="cuenta" element={<AccountPage />} />
          <Route path="panel" element={<Guard anyOf={[P.VIEW_DASHBOARD]}><DashboardPage /></Guard>} />
          <Route path="alertas" element={<Guard anyOf={[P.VIEW_ALERTS]}><AlertsPage /></Guard>} />
          <Route path="alertas/:id" element={<Guard anyOf={[P.VIEW_ALERTS]}><AlertDetailPage /></Guard>} />
          <Route path="simulacion" element={<Guard anyOf={[P.RUN_SIMULATION]}><SimulationPage /></Guard>} />
          <Route path="clasificar" element={<Guard anyOf={[P.CLASSIFY]}><ClassifyPage /></Guard>} />
          <Route path="historial" element={<Guard anyOf={[P.VIEW_HISTORY]}><HistoryPage /></Guard>} />
          <Route path="laboratorio/conjuntos" element={<Guard anyOf={LAB_READ}><DatasetsPage /></Guard>} />
          <Route path="laboratorio/conjuntos/nuevo" element={<Guard anyOf={[P.MANAGE_DATASETS]}><NewDatasetPage /></Guard>} />
          <Route path="laboratorio/conjuntos/:id" element={<Guard anyOf={LAB_READ}><DatasetDetailPage /></Guard>} />
          <Route path="laboratorio/entrenamientos" element={<Guard anyOf={LAB_READ}><TrainingsPage /></Guard>} />
          <Route path="laboratorio/entrenamientos/:id" element={<Guard anyOf={LAB_READ}><TrainingDetailPage /></Guard>} />
          <Route path="laboratorio/comparacion" element={<Guard anyOf={LAB_READ}><ComparisonPage /></Guard>} />
          <Route path="laboratorio/comparacion/:id" element={<Guard anyOf={LAB_READ}><ComparisonDetailPage /></Guard>} />
          <Route path="admin/usuarios" element={<Guard anyOf={[P.MANAGE_USERS]}><UsersPage /></Guard>} />
          <Route path="admin/perfiles" element={<Guard anyOf={[P.MANAGE_PROFILES]}><ProfilesPage /></Guard>} />
          <Route path="admin/auditoria" element={<Guard anyOf={[P.VIEW_AUDIT]}><AuditPage /></Guard>} />
          <Route path="admin/modelos" element={<Guard anyOf={[P.EDIT_SETTINGS]}><ModelsPage /></Guard>} />
          <Route path="admin/configuracion" element={<Guard anyOf={[P.EDIT_SETTINGS]}><SettingsPage /></Guard>} />
          <Route path="admin/estado" element={<Guard anyOf={[P.VIEW_SYSTEM_STATUS]}><SystemStatusPage /></Guard>} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </>
  );
}

export function App() {
  const [client] = useState(makeQueryClient);
  return (
    <QueryClientProvider client={client}>
      <ThemeProvider>
      <BrowserRouter>
        <AuthProvider>
          <AppRoutes client={client} />
        </AuthProvider>
      </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
