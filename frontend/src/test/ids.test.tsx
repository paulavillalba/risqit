// Contract 5.0.0: the IDS console (SOC dashboard, sensor, alerts, triage, notifications, login
// without self-registration). Every value here is synthetic (synthetic: true): no experiment results.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { Route, Routes } from "react-router";
import { AccountPage } from "../pages/Account";
import { AlertDetailPage, AlertsPage } from "../pages/Alerts";
import { LoginPage } from "../pages/Login";
import { SettingsPage } from "../pages/Settings";
import { SocPage } from "../pages/Soc";
import { homePath, visibleNav } from "../lib/nav";
import { SEEDED, mockApi, renderWith, reply, synthMe } from "./helpers";

const result = (model_type: string, predicted_class: string | null, state = "completado") => ({
  model_type,
  display_name: model_type.toUpperCase(),
  version: `${model_type}-synthetic`,
  state,
  predicted_class,
  score: predicted_class ? 0.5 : null,
  score_label: model_type === "qsvc" ? "Margen de decisión" : "Probabilidad (no calibrada)",
  time_ms: predicted_class ? 1 : null,
  error: null,
  attempts: 1,
});

const sim = (over: object = {}) => ({
  running: false, rate: null, max_rate: 5, started_at: null, stopped_at: null, flows: 0, alerts: 0, position: 0,
  stream_size: 500, synthetic: true, stop_reason: null, error: null, qsvc_pending: 0, flows_total: 0, ...over,
});

const SUMMARY = {
  since: "2026-12-09T00:00:00Z", bucket_minutes: 60,
  open_by_severity: { critica: 2, alta: 1, media: 0, baja: 3 },
  by_state: { nueva: 4, en_revision: 2 },
  by_family: [{ key: "DoS", count: 4 }, { key: "PortScan", count: 2 }],
  over_time: [{ start: "2026-12-09T10:00:00Z", critica: 2, alta: 1, media: 0, baja: 3 }],
  top_sources: [{ source_ip: "198.51.100.10", alerts: 3, occurrences: 9 }],
  flows: 40, flows_with_alert: 6, agreement_rate: 0.75, agreement_flows: 36, simulation: sim(),
};

const ALERT = {
  id: 3, created_at: "2026-12-09T10:00:00Z", last_seen_at: "2026-12-09T10:02:00Z", source_ip: "198.51.100.10",
  destination_ip: "192.0.2.10", stream_flow_id: 9000000001, family: "DoS", severity: "alta", state: "nueva",
  occurrences: 2, assignee: null, qsvc_pending: true,
  results: [result("rf", "DoS"), result("xgb", "DDoS"), result("qsvc", null, "pendiente")], has_verdict: false,
};

const detail = (over: object = {}) => ({
  ...ALERT,
  flows: [
    {
      request_id: 11, stream_flow_id: 9000000001, requested_at: "2026-12-09T10:00:00Z", source_ip: "198.51.100.10",
      destination_ip: "192.0.2.10", destination_port: null, protocol: null, severity: "alta", qsvc_pending: true,
      results: ALERT.results,
    },
  ],
  flows_total: 2, verdict: null, history: [], ...over,
});

describe("perfiles y menú", () => {
  test("el panel de operaciones es el inicio de los tres perfiles", () => {
    for (const p of ["Administrador", "Analista", "Auditor"]) expect(homePath(SEEDED[p])).toBe("/panel");
  });

  test("no quedan pantallas del laboratorio; el Auditor ve alertas y auditoría pero no clasifica", () => {
    const labels = (p: string) => visibleNav(SEEDED[p]).flatMap((g) => g.items.map((i) => i.label));
    expect(labels("Administrador")).toEqual(expect.arrayContaining(["Panel de operaciones", "Alertas", "Evaluación de modelos"]));
    for (const gone of ["Conjuntos de datos", "Entrenamientos", "Comparación"]) expect(labels("Administrador")).not.toContain(gone);
    expect(labels("Auditor")).toContain("Auditoría");
    expect(labels("Auditor")).not.toContain("Clasificar");
    expect(labels("Analista")).not.toContain("Usuarios");
  });
});

test("inicio de sesión: sin «Crear cuenta» ni Google; las cuentas las crea un administrador", async () => {
  mockApi({ "GET /api/auth/me": reply(401, { detail: "Tenés que iniciar sesión." }) });
  renderWith(<LoginPage />, { path: "/login" });
  expect(await screen.findByText("Las cuentas las crea un administrador.")).toBeTruthy();
  expect(screen.queryByText("Crear cuenta")).toBeNull();
  expect(screen.queryByText(/Google/)).toBeNull();
});

describe("panel de operaciones", () => {
  test("muestra las alertas abiertas por severidad, el acuerdo y el tráfico sintético rotulado", async () => {
    mockApi({ "GET /api/auth/me": synthMe("Auditor"), "GET /api/soc/summary": SUMMARY });
    renderWith(<SocPage />);
    expect(await screen.findByText("Alertas abiertas")).toBeTruthy();
    expect(screen.getByText("6")).toBeTruthy(); // 2 + 1 + 0 + 3
    expect(screen.getByText((_c, el) => el?.classList.contains("stat-value") === true && /^75,0\s%$/.test(el.textContent ?? ""))).toBeTruthy();
    expect(screen.getByText(/Tráfico SINTÉTICO de prueba/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "198.51.100.10" })).toBeTruthy();
    // the Auditor reads the sensor's state but cannot start it
    expect(screen.queryByRole("button", { name: /Iniciar/ })).toBeNull();
  });

  test("el administrador inicia el sensor con la tasa elegida", async () => {
    const calls = mockApi({
      "GET /api/auth/me": synthMe("Administrador"),
      "GET /api/soc/summary": SUMMARY,
      "POST /api/simulation/start": sim({ running: true, rate: 2 }),
    });
    renderWith(<SocPage />);
    const rate = await screen.findByLabelText("Flujos por segundo");
    await userEvent.clear(rate);
    await userEvent.type(rate, "2");
    await userEvent.click(screen.getByRole("button", { name: /Iniciar/ }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ rate: 2 }));
  });
});

describe("alertas", () => {
  test("lista: abiertas por defecto, con la severidad, las respuestas y el QSVC pendiente", async () => {
    const calls = mockApi({
      "GET /api/auth/me": synthMe("Analista"),
      "GET /api/alerts/assignees": [],
      "GET /api/alerts": { items: [ALERT], total: 1, page: 1, page_size: 25 },
    });
    renderWith(<AlertsPage />, { path: "/alertas" });
    const table = await screen.findByRole("table", { name: "Alertas" });
    const row = within(table).getAllByRole("row")[1];
    expect(within(row).getByText("Alta")).toBeTruthy();
    expect(within(row).getByText("(QSVC pendiente)")).toBeTruthy();
    expect(within(row).getByText("198.51.100.10 → 192.0.2.10")).toBeTruthy();
    const query = calls.find((c) => c.path === "/api/alerts")?.query ?? "";
    expect(query).toContain("state=nueva");
    expect(query).toContain("state=en_revision");
  });

  test("detalle: tomar la alerta y registrar el veredicto como falso positivo", async () => {
    let current = detail();
    const calls = mockApi({
      "GET /api/auth/me": synthMe("Analista"),
      "GET /api/alerts/assignees": [{ id: 1, username: "synthetic-analista", full_name: null }],
      "GET /api/alerts/3": () => ({ body: current }),
      "POST /api/alerts/3/state": () => {
        current = detail({ state: "en_revision", assignee: { id: 1, username: "synthetic-analista", full_name: null } });
        return { body: current };
      },
      "POST /api/alerts/3/verdict": () => {
        current = detail({ state: "falso_positivo" });
        return { body: current };
      },
    });
    renderWith(
      <Routes>
        <Route path="/alertas/:id" element={<AlertDetailPage />} />
      </Routes>,
      { path: "/alertas/3" },
    );
    expect(await screen.findByText(/se recalcula cuando responda el QSVC/)).toBeTruthy();
    expect(screen.getByText("no disponible")).toBeTruthy(); // port / protocol not in the source data
    await userEvent.click(screen.getByRole("button", { name: /Tomar/ }));
    await waitFor(() => expect(calls.some((c) => c.path === "/api/alerts/3/state")).toBe(true));
    expect(calls.find((c) => c.path === "/api/alerts/3/state")?.body).toEqual({ state: "en_revision" });
    await userEvent.selectOptions(await screen.findByLabelText("Clase real"), "Benigno");
    await userEvent.type(screen.getByLabelText("Comentario (opcional)"), "escaneo interno autorizado (sintético)");
    await userEvent.click(screen.getByRole("button", { name: "Registrar como falso positivo" }));
    await waitFor(() =>
      expect(calls.find((c) => c.path === "/api/alerts/3/verdict")?.body).toEqual({
        true_class: "Benigno",
        comment: "escaneo interno autorizado (sintético)",
      }),
    );
  });

  test("el Auditor ve el detalle sin triaje", async () => {
    mockApi({ "GET /api/auth/me": synthMe("Auditor"), "GET /api/alerts/3": detail() });
    renderWith(
      <Routes>
        <Route path="/alertas/:id" element={<AlertDetailPage />} />
      </Routes>,
      { path: "/alertas/3" },
    );
    expect(await screen.findByText("Flujos de la alerta")).toBeTruthy();
    expect(screen.queryByText("Triaje")).toBeNull();
    expect(screen.queryByRole("button", { name: /Tomar/ })).toBeNull();
  });
});

test("mi cuenta: el analista activa los resúmenes de alertas por correo", async () => {
  const me = { ...synthMe("Analista"), email: "analista@ejemplo.test", notifications: false };
  const calls = mockApi({
    "GET /api/auth/me": me,
    "PATCH /api/auth/me": (_u: URL, init: { body: unknown }) => ({ body: { ...me, ...(init.body as object) } }),
  });
  renderWith(<AccountPage />);
  await userEvent.click(await screen.findByLabelText("Recibir los resúmenes de alertas"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ notifications: true }));
});

test("configuración: la severidad mínima notificada se elige entre las cuatro", async () => {
  mockApi({
    "GET /api/auth/me": synthMe("Administrador"),
    "GET /api/config/mail": { mode: "smtp", configured: true, sender: "risqit@ejemplo.test", host: "mailpit" },
    "GET /api/config/settings": [
      { key: "notificacion_severidad_minima", value: "alta", description: "Severidad mínima notificada (sintético)", updated_at: null, updated_by: null },
      { key: "simulacion_tasa_maxima", value: 5, description: "Tasa máxima del sensor (sintético)", updated_at: null, updated_by: null },
    ],
  });
  renderWith(<SettingsPage />);
  const row = (await screen.findByText("Severidad mínima notificada (sintético)")).closest("tr")!;
  expect(within(row).getByText("Alta")).toBeTruthy();
  await userEvent.click(within(row).getByRole("button", { name: /Acciones/ }));
  await userEvent.click(await screen.findByRole("menuitem", { name: "Editar" }));
  for (const label of ["Crítica", "Alta", "Media", "Baja"]) expect(screen.getByText(label, { selector: "strong" })).toBeTruthy();
});
