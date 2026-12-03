// Contract 3.1.0 (RF-AUT-04), in the three browsers: self-registration with approval
// (register → pending → an administrator approves → the user logs in, without a forced password
// change) and the closed mode chosen in Configuración. Synthetic users only.
import { expect, test, type APIRequestContext } from "@playwright/test";
import { ADMIN, dismissWelcome, login, logout, requirement, sidebar } from "./users";

const OWN = "frase propia sintetica registro e2e";
const REASON = "Comparar clasificadores para un trabajo práctico (texto sintético).";

async function adminApi(playwright: { request: { newContext: (o: object) => Promise<APIRequestContext> } }, baseURL: string) {
  const api = await playwright.request.newContext({ baseURL, ignoreHTTPSErrors: true, extraHTTPHeaders: { Origin: baseURL } });
  expect((await api.post("/api/auth/login", { data: ADMIN })).status()).toBe(200);
  return api;
}

async function setMode(api: APIRequestContext, mode: string) {
  const r = await api.put("/api/config/settings", { data: { key: "registro_usuarios", value: mode } });
  expect(r.status()).toBe(200);
}

test("registro con aprobación: crear cuenta → pendiente → el administrador aprueba → inicia sesión", async ({
  page,
  browser,
  playwright,
  baseURL,
}, info) => {
  test.setTimeout(120_000);
  const api = await adminApi(playwright, baseURL!);
  await setMode(api, "con_aprobacion");
  const username = `e2e-registro-${info.project.name}`.toLowerCase();

  // 1. "Crear cuenta" from the login screen: the same live checklist as every new password.
  await page.goto("/login");
  await page.getByRole("link", { name: "Crear cuenta" }).click();
  await expect(page).toHaveURL(/\/registro$/);
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Correo").fill(`${username}@ejemplo.test`);
  await page.getByLabel("Nombre completo (opcional)").fill("Registro Sintético");
  await page.getByLabel("Contraseña", { exact: true }).fill(username);
  await expect(requirement(page, "No es igual al nombre de usuario")).toHaveClass("check-fail");
  await page.getByLabel("Contraseña", { exact: true }).fill(OWN);
  await page.getByLabel("Repetí la contraseña nueva").fill(OWN);
  await expect(requirement(page, "No es igual al nombre de usuario")).toHaveClass("check-ok");
  const send = page.getByRole("button", { name: "Enviar solicitud" });
  await expect(send).toBeDisabled(); // the reason is required
  await page.getByLabel("¿Para qué vas a usar la plataforma?").fill(REASON);
  await expect(send).toBeEnabled();
  await send.click();
  await expect(page.getByRole("heading", { name: "Solicitud enviada" })).toBeVisible();

  // 2. Pending: the right password gets its own message; a wrong one, the generic one.
  await page.getByRole("link", { name: "Volver a iniciar sesión" }).click();
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña", { exact: true }).fill("otra frase cualquiera e2e");
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByText("Usuario o contraseña incorrectos.")).toBeVisible();
  await page.getByLabel("Contraseña", { exact: true }).fill(OWN);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByText(/Tu cuenta está pendiente de aprobación\./)).toBeVisible();
  await expect(sidebar(page)).toHaveCount(0);

  // 3. The administrator approves it from Usuarios › Solicitudes (Investigador by default).
  const adminContext = await browser.newContext({ ignoreHTTPSErrors: true });
  const admin = await adminContext.newPage();
  await login(admin, ADMIN);
  await admin.goto("/admin/usuarios");
  const tab = admin.getByRole("tab", { name: /Solicitudes/ });
  await expect(tab.locator(".tab-count")).toBeVisible();
  await tab.click();
  const row = admin.getByRole("row", { name: new RegExp(username) });
  await expect(row).toContainText(REASON);
  await row.getByRole("button", { name: "Aprobar" }).click();
  const panel = admin.getByRole("dialog", { name: `Aprobar a ${username}` });
  await expect(panel.getByLabel("Perfil").locator("option:checked")).toHaveText("Investigador");
  await panel.getByRole("button", { name: "Aprobar" }).click();
  await expect(admin.getByText(`${username} quedó aprobado con el perfil Investigador`)).toBeVisible();
  await expect(admin.getByRole("row", { name: new RegExp(username) })).toHaveCount(0);
  await admin.getByRole("tab", { name: "Usuarios" }).click();
  await expect(admin.getByRole("row", { name: new RegExp(username) }).getByText("Activo", { exact: true })).toBeVisible();
  await adminContext.close();

  // 4. The user logs in with the password they chose: no forced change, and the welcome of the
  // guided tour (first login).
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(sidebar(page)).toBeVisible();
  await expect(page).not.toHaveURL(/elegir-contrasena/);
  await dismissWelcome(page);
  await logout(page);
  await api.dispose();
});

test("registro cerrado desde Configuración: sin «Crear cuenta»", async ({ page, browser, playwright, baseURL }) => {
  const api = await adminApi(playwright, baseURL!);
  try {
    await login(page, ADMIN);
    await page.goto("/admin/configuracion");
    await page.getByRole("button", { name: /^Acciones de «Registro de usuarios/ }).click();
    await page.getByRole("menuitem", { name: "Editar" }).click();
    await page.getByRole("radio", { name: /Cerrado/ }).check();
    await page.getByRole("button", { name: "Guardar" }).click();
    await expect(page.getByText("El registro de usuarios quedó «Cerrado».")).toBeVisible();
    const anonymous = await browser.newContext({ ignoreHTTPSErrors: true });
    const visitor = await anonymous.newPage();
    await visitor.goto("/login");
    await expect(visitor.getByRole("button", { name: "Iniciar sesión" })).toBeVisible();
    await expect(visitor.getByRole("link", { name: "Crear cuenta" })).toHaveCount(0);
    await visitor.goto("/registro");
    await expect(visitor.getByText(/El registro de cuentas está cerrado/)).toBeVisible();
    await anonymous.close();
  } finally {
    await setMode(api, "con_aprobacion");
    await api.dispose();
  }
});
