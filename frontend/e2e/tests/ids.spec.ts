// Contract 5.0.0, in the three browsers, end to end on the throwaway stack: the administrator
// starts the sensor (a SYNTHETIC stream written by scripts/e2e.sh, never CIC-IDS2017), the three
// active multiclass models classify each flow (QSVC through the quantum worker), alerts are born
// and grouped, the Analista triages one (take → verdict → close) and receives the digest in
// Mailpit, and the Auditor reads it all without any control. Users and texts are synthetic.
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { ADMIN, ANALYST, AUDITOR, login, logout, navTo } from "./users";

const MAILPIT = process.env.MAILPIT_URL ?? "http://mailpit:8025/mailpit";
const MAILPIT_AUTH = "Basic " + Buffer.from(process.env.MAILPIT_AUTH ?? "e2e:e2e-mailpit-sintetico").toString("base64");

type AlertPage = { items: { id: number; state: string }[]; total: number };

async function apiAs(playwright: typeof import("@playwright/test"), baseURL: string, user: { username: string; password: string }) {
  const ctx = await playwright.request.newContext({ baseURL, ignoreHTTPSErrors: true, extraHTTPHeaders: { Origin: baseURL } });
  expect((await ctx.post("/api/auth/login", { data: user })).status()).toBe(200);
  return ctx;
}

async function openAlerts(api: APIRequestContext): Promise<AlertPage> {
  return (await (await api.get("/api/alerts?state=nueva&page_size=50")).json()) as AlertPage;
}

async function stopSensor(page: Page) {
  const origin = new URL(page.url()).origin;
  await page.request.post("/api/simulation/stop", { headers: { Origin: origin } });
}

test("sensor → alertas → triaje con veredicto → resumen por correo; el Auditor solo lee", async ({ page, playwright, baseURL }) => {
  test.setTimeout(300_000);
  // Setup through the API: every severity is notified (the synthetic flows may not reach Alta)
  // and the Analista opts in BEFORE the alerts are born (otherwise they are marked as notified).
  const admin = await apiAs(playwright, baseURL!, ADMIN);
  expect((await admin.put("/api/config/settings", { data: { key: "notificacion_severidad_minima", value: "baja" } })).status()).toBe(200);
  await admin.post("/api/simulation/stop");
  const analyst = await apiAs(playwright, baseURL!, ANALYST);
  const optIn = await analyst.patch("/api/auth/me", { data: { notifications: true } });
  expect(optIn.status()).toBe(200);
  expect((await optIn.json()).notifications).toBe(true);
  // The Auditor cannot opt in (no "gestionar alertas") nor start the sensor.
  const auditor = await apiAs(playwright, baseURL!, AUDITOR);
  expect((await auditor.patch("/api/auth/me", { data: { notifications: true } })).status()).toBe(422);
  expect((await auditor.post("/api/simulation/start", { data: { rate: 1 } })).status()).toBe(403);

  // 1. The administrator starts the sensor from the operations dashboard.
  await login(page, ADMIN);
  await expect(page.getByRole("heading", { name: "Panel de operaciones" })).toBeVisible();
  const sensor = page.locator("section.sim-card");
  await expect(sensor).toContainText("Tráfico SINTÉTICO de prueba");
  await page.getByLabel("Flujos por segundo").fill("5");
  await page.getByRole("button", { name: /Iniciar/ }).click();
  await expect(sensor).toContainText("En curso");
  try {
    // RF and XGBoost answer at once; an alert is born as soon as one model says attack.
    await expect.poll(async () => (await openAlerts(admin)).total, { timeout: 120_000, intervals: [2_000] }).toBeGreaterThan(0);
    await expect(page.getByText("Alertas abiertas")).toBeVisible();
  } finally {
    await page.getByRole("button", { name: /Detener/ }).click();
    await expect(sensor).toContainText("Detenido");
  }
  const sim = (await (await admin.get("/api/simulation")).json()) as { flows: number; synthetic: boolean; stop_reason: string };
  expect(sim.synthetic).toBe(true);
  expect(sim.flows).toBeGreaterThan(0);
  await logout(page);

  // 2. The Analista takes an alert, records the verdict (false positive) and closes it.
  const target = (await openAlerts(analyst)).items[0];
  await login(page, ANALYST);
  await navTo(page, "Alertas");
  await expect(page.getByRole("table", { name: "Alertas" })).toBeVisible();
  await page.goto(`/alertas/${target.id}`);
  await expect(page.getByRole("heading", { name: `Alerta ${target.id}` })).toBeVisible();
  await expect(page.getByText("simulada", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Tomar/ }).click();
  await expect(page.locator(".badge", { hasText: "En revisión" }).first()).toBeVisible();
  await page.getByLabel("Clase real").selectOption("Benigno");
  await page.getByLabel("Comentario (opcional)").fill("Prueba e2e: tráfico sintético (comentario sintético).");
  await page.getByRole("button", { name: "Registrar como falso positivo" }).click();
  await expect(page.getByRole("heading", { name: "Veredicto" }).first()).toBeVisible();
  await page.getByRole("button", { name: "Cerrar", exact: true }).click();
  await expect(page.getByText("La alerta está cerrada.")).toBeVisible();
  const history = page.locator("ol.timeline");
  await expect(history).toContainText("Veredicto");
  await expect(history).toContainText("Falso positivo → Cerrada");
  // Each flow shows its three models' classes; QSVC "pendiente" until the worker answers.
  await expect(page.getByRole("heading", { name: "Flujos de la alerta" })).toBeVisible();
  await logout(page);

  // 3. The digest reached the Analista's inbox: severity, family, count and link; no flow data.
  await expect
    .poll(
      async () => {
        const r = await page.request.get(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:${ANALYST.username}@ejemplo.test subject:RisQit`)}`, {
          headers: { Authorization: MAILPIT_AUTH },
        });
        return ((await r.json()).messages as unknown[]).length;
      },
      { timeout: 90_000, intervals: [3_000] },
    )
    .toBeGreaterThan(0);
  const found = (await (await page.request.get(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:${ANALYST.username}@ejemplo.test subject:RisQit`)}`, {
    headers: { Authorization: MAILPIT_AUTH },
  })).json()).messages as { ID: string }[];
  const mail = (await (await page.request.get(`${MAILPIT}/api/v1/message/${found[0].ID}`, { headers: { Authorization: MAILPIT_AUTH } })).json()) as {
    Subject: string;
    Text: string;
  };
  expect(mail.Subject).toMatch(/^RisQit: \d+ alertas? nuevas? \(severidad máxima: /);
  expect(mail.Text).toMatch(/\/alertas\/\d+/);
  expect(mail.Text).not.toMatch(/\b(198\.51\.100|203\.0\.113|192\.0\.2)\.\d+/); // no IPs, no flow data

  // 4. The Auditor reads the closed alert and the audit trail, with no triage controls.
  await login(page, AUDITOR);
  await page.goto(`/alertas/${target.id}`);
  await expect(page.getByRole("heading", { name: "Flujos de la alerta" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Triaje", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Tomar|Cerrar/ })).toHaveCount(0);
  await navTo(page, "Auditoría");
  await expect(page.getByRole("cell", { name: "retroalimentacion" }).first()).toBeVisible();
  await logout(page);

  for (const ctx of [admin, analyst, auditor]) await ctx.dispose();
});

test("el administrador no puede superar la tasa máxima del sensor", async ({ page }) => {
  await login(page, ADMIN);
  const origin = new URL(page.url()).origin;
  const r = await page.request.post("/api/simulation/start", { data: { rate: 999 }, headers: { Origin: origin } });
  expect(r.status()).toBe(422);
  await stopSensor(page);
});
