// Screenshots of the IDS console (contract 5.0.0) for the thesis annex, in docs/capturas/: every
// screen in both themes at 1920×1080, on the throwaway e2e stack with synthetic users and the
// SYNTHETIC stream (each capture shows the "Tráfico SINTÉTICO de prueba" notice where it applies).
// `make capturas`; skipped unless CAPTURAS=1.
import { expect, test, type Page } from "@playwright/test";
import { ADMIN, ANALYST, AUDITOR, login, logout } from "./users";

test.use({ viewport: { width: 1920, height: 1080 } });

const THEMES = [
  ["", "dark"],
  ["-claro", "light"],
] as const;

async function shoot(page: Page, name: string, path: string, ready: () => Promise<void>) {
  for (const [suffix, theme] of THEMES) {
    await page.goto(path);
    await page.evaluate((t) => window.localStorage.setItem("risqit-theme", t), theme);
    await page.reload();
    await ready();
    await page.waitForTimeout(1200);
    await page.screenshot({ path: `capturas/${name}${suffix}.png`, fullPage: true });
  }
}

test("capturas de las pantallas del IDS", async ({ page, playwright, baseURL }) => {
  test.skip(!process.env.CAPTURAS, "solo con CAPTURAS=1 (make capturas)");
  test.setTimeout(420_000);
  await shoot(page, "01-inicio-sesion", "/login", async () => {
    await expect(page.getByText("Las cuentas las crea un administrador.")).toBeVisible();
  });

  // Some synthetic traffic first, so that the screens have alerts.
  const admin = await playwright.request.newContext({ baseURL, ignoreHTTPSErrors: true, extraHTTPHeaders: { Origin: baseURL! } });
  expect((await admin.post("/api/auth/login", { data: ADMIN })).status()).toBe(200);
  await admin.post("/api/simulation/stop");
  expect((await admin.post("/api/simulation/start", { data: { rate: 5 } })).status()).toBe(200);
  await page.waitForTimeout(45_000);

  await login(page, ADMIN);
  await shoot(page, "02-panel-operaciones", "/panel", async () => {
    await expect(page.getByText("Alertas abiertas")).toBeVisible();
  });
  await admin.post("/api/simulation/stop");
  await shoot(page, "03-alertas", "/alertas?estado=todas", async () => {
    await expect(page.getByRole("table", { name: "Alertas" })).toBeVisible();
  });
  const alerts = (await (await admin.get("/api/alerts?page_size=1")).json()) as { items: { id: number }[] };
  const id = alerts.items[0]?.id;
  await shoot(page, "05-evaluacion-modelos", "/evaluacion", async () => {
    await expect(page.getByRole("table", { name: /^Matriz de confusión/ })).toBeVisible();
  });
  await shoot(page, "06-configuracion", "/admin/configuracion", async () => {
    await expect(page.getByText("notificacion_severidad_minima")).toBeVisible();
  });
  await shoot(page, "07-usuarios", "/admin/usuarios", async () => {
    await expect(page.getByRole("table")).toBeVisible();
  });
  await shoot(page, "08-perfiles", "/admin/perfiles", async () => {
    await expect(page.getByRole("table")).toBeVisible();
  });
  await shoot(page, "09-auditoria", "/admin/auditoria", async () => {
    await expect(page.getByRole("table")).toBeVisible();
  });
  await shoot(page, "10-estado-sistema", "/admin/estado", async () => {
    await expect(page.getByRole("heading", { name: "Colas" })).toBeVisible();
  });
  await logout(page);

  await login(page, ANALYST);
  if (id !== undefined) {
    await shoot(page, "04-alerta-detalle", `/alertas/${id}`, async () => {
      await expect(page.getByRole("heading", { name: "Flujos de la alerta" })).toBeVisible();
    });
  }
  await shoot(page, "11-mi-cuenta-notificaciones", "/cuenta", async () => {
    await expect(page.getByRole("heading", { name: "Notificaciones por correo" })).toBeVisible();
  });
  await shoot(page, "12-ayuda-analista", "/ayuda", async () => {
    await expect(page.getByRole("heading", { name: "Alertas y triaje" })).toBeVisible();
  });
  await logout(page);

  await login(page, AUDITOR);
  await shoot(page, "13-panel-auditor", "/panel", async () => {
    await expect(page.getByText("Alertas abiertas")).toBeVisible();
  });
  await logout(page);
  await admin.dispose();
});
