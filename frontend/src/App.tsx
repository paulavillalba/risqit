import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import { ApiError, setUnauthorizedHandler } from "./api/client";
import { Layout } from "./components/Layout";
import { Loading } from "./components/ui";
import { AuthProvider, useAuth } from "./lib/auth";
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
import { LoginPage } from "./pages/Login";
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

/** Sends the user to the login screen when a request answers 401 (expired session). */
function SessionWatcher({ client }: { client: QueryClient }) {
  const navigate = useNavigate();
  const location = useLocation();
  useEffect(() => {
    setUnauthorizedHandler(() => {
      client.setQueryData(["me"], null);
      if (location.pathname !== "/login") navigate("/login", { state: { expired: true } });
    });
  }, [client, navigate, location.pathname]);
  return null;
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth();
  if (loading) return <Loading what="Verificando la sesión…" />;
  if (!me) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

/** Screen guard: without permission, a message instead of the screen (the API also says 403). */
function Guard({ anyOf, children }: { anyOf: string[]; children: ReactNode }) {
  const { can } = useAuth();
  if (!can(...anyOf)) return <p className="error">No tenés permiso para ver esta pantalla.</p>;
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
          <Route path="*" element={<p>La página no existe.</p>} />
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
