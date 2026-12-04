// Contracts 3.1.0 and 4.0.0 (RF-AUT-01, RF-AUT-04), in the three browsers: self-registration
// with approval (register with names, no username → pending → an administrator approves with the
// proposed username, edited → the user logs in with their email, without a forced password
// change), the closed mode chosen in Configuración, and the layout of the public screens
// (split with the Bloch sphere, wide two-column card). Synthetic users only.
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
  const username = `e2e-registro-${info.project.name}`.toLowerCase(); // what the administrator assigns
  const email = `${username}@ejemplo.test`;
  const given = "Registro";
  const surname = `Sintético${info.project.name}`; // the rule proposes "sintetico<browser>r"
  const fullName = `${given} ${surname}`;

  // 1. "Crear cuenta" from the login screen: names instead of a username, the same live checklist.
  await page.goto("/login");
  await page.getByRole("link", { name: "Crear cuenta" }).click();
  await expect(page).toHaveURL(/\/registro$/);
  await expect(page.getByLabel("Nombre de usuario")).toHaveCount(0);
  await page.getByLabel("Nombre(s)").fill(given);
  await page.getByLabel("Apellido(s)").fill(surname);
  await page.getByLabel("Correo").fill(email);
  await page.getByLabel("Contraseña", { exact: true }).fill(OWN);
  await page.getByLabel("Repetí la contraseña nueva").fill(OWN);
  await expect(requirement(page, "Las dos contraseñas coinciden")).toHaveClass("check-ok");
  await expect(requirement(page, "nombre de usuario")).toHaveCount(0); // they do not choose one
  await expect(page.locator("body")).not.toContainText("servidor");
  const send = page.getByRole("button", { name: "Enviar solicitud" });
  await expect(send).toBeDisabled(); // the reason is required
  await page.getByLabel("¿Para qué vas a usar la plataforma?").fill(REASON);
  await expect(send).toBeEnabled();
  await send.click();
  await expect(page.getByRole("heading", { name: "Solicitud enviada" })).toBeVisible();

  // 2. Pending: the right password gets its own message; a wrong one, the generic one.
  await page.getByRole("link", { name: "Volver a iniciar sesión" }).click();
  await page.getByLabel("Usuario o correo").fill(email); // the email works as the identifier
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
  const row = admin.getByRole("row", { name: new RegExp(email) });
  await expect(row).toContainText(REASON);
  const proposed = `sintetico${info.project.name}r`.toLowerCase();
  await expect(row).toContainText(proposed); // reserved at registration
  await row.getByRole("button", { name: "Aprobar" }).click();
  const panel = admin.getByRole("dialog", { name: `Aprobar a ${fullName}` });
  await expect(panel.getByLabel("Perfil").locator("option:checked")).toHaveText("Investigador");
  const field = panel.getByLabel("Nombre de usuario");
  await expect(field).toHaveValue(proposed);
  await expect(panel.getByText("Disponible.")).toBeVisible();
  // A taken name is refused live, next to the field.
  await field.fill(ADMIN.username);
  await expect(panel.getByText("Ese nombre de usuario ya está en uso.")).toBeVisible();
  await expect(panel.getByRole("button", { name: "Aprobar" })).toBeDisabled();
  await field.fill(username);
  await expect(panel.getByText("Disponible.")).toBeVisible();
  await panel.getByRole("button", { name: "Aprobar" }).click();
  await expect(
    admin.getByText(`${fullName} quedó aprobado con el usuario ${username} y el perfil Investigador`),
  ).toBeVisible();
  await expect(admin.getByRole("row", { name: new RegExp(email) })).toHaveCount(0);
  await admin.getByRole("tab", { name: "Usuarios" }).click();
  await expect(admin.getByRole("row", { name: new RegExp(username) }).getByText("Activo", { exact: true })).toBeVisible();
  await adminContext.close();

  // 4. The user logs in (with the email still typed) and the password they chose: no forced
  // change, and the welcome of the guided tour (first login).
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

test("crear cuenta: tarjeta ancha en dos columnas que entra sin desplazarse en 1920×1080; una columna en el teléfono", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto("/registro");
  const card = page.getByRole("region", { name: "Crear cuenta" });
  await expect(page.getByLabel("Nombre(s)")).toBeVisible();
  const box = (await card.boundingBox())!;
  expect(box.width).toBeGreaterThanOrEqual(760);
  expect(box.width).toBeLessThanOrEqual(880);
  // nothing to scroll: the whole form, buttons included, is in the viewport
  const overflow = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
  expect(overflow).toBeLessThanOrEqual(0);
  await expect(page.getByRole("button", { name: /Enviar solicitud|Crear cuenta/ })).toBeInViewport();
  const [names, password] = await page.locator(".register-column").all();
  const left = (await names.boundingBox())!;
  const right = (await password.boundingBox())!;
  expect(right.x).toBeGreaterThan(left.x + left.width - 1); // side by side
  // Tab order follows the reading order: names, email, password, confirmation, reason.
  await page.getByLabel("Nombre(s)").focus();
  for (const next of ["Apellido(s)", "Correo"]) {
    await page.keyboard.press("Tab");
    await expect(page.getByLabel(next, { exact: true })).toBeFocused();
  }

  await page.setViewportSize({ width: 390, height: 844 });
  const narrowLeft = (await names.boundingBox())!;
  const narrowRight = (await password.boundingBox())!;
  expect(narrowRight.y).toBeGreaterThan(narrowLeft.y + narrowLeft.height - 1); // stacked
});

for (const [width, height] of [
  [1920, 1080],
  [1366, 768],
])
  test(`pantallas públicas en ${width}×${height}: formulario completo sin desplazarse y esfera de Bloch a la derecha`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    for (const [path, label] of [
      ["/login", "Inicio de sesión"],
      ["/registro", "Crear cuenta"],
    ]) {
      await page.goto(path);
      const card = page.getByRole("region", { name: label });
      await expect(card.getByRole("link").last()).toBeVisible();
      await expect(card).toBeInViewport({ ratio: 1 });
      const overflow = await page.evaluate(() => [
        document.documentElement.scrollHeight - window.innerHeight,
        document.documentElement.scrollWidth - window.innerWidth,
      ]);
      expect(Math.max(...overflow), path).toBeLessThanOrEqual(0);
      const form = (await card.boundingBox())!;
      const sphere = (await page.getByTestId("esfera-bloch").boundingBox())!;
      expect(sphere.x).toBeGreaterThanOrEqual(form.x + form.width); // side by side, no overlap
      expect(sphere.width).toBeGreaterThan(400);
      await expect(page.getByText("Compará clasificadores clásicos y cuánticos simulados con el mismo protocolo.")).toBeInViewport();
    }
  });

test("pantallas públicas en el teléfono: solo el formulario, sin desplazamiento horizontal", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["/login", "/registro"]) {
    await page.goto(path);
    await expect(page.locator(".login-card")).toBeVisible();
    await expect(page.getByTestId("esfera-bloch")).toBeHidden();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  }
});

test("esfera de Bloch: se mueve; quieta con «reducir movimiento»", async ({ page }) => {
  const canvas = page.getByTestId("esfera-bloch");
  const pixels = () => canvas.evaluate((el) => (el as HTMLCanvasElement).toDataURL());
  for (const path of ["/login", "/registro", "/recuperar", "/restablecer"]) {
    await page.goto(path);
    await expect(canvas).toHaveAttribute("data-animated", "true");
  }
  const moving = await pixels();
  await expect.poll(async () => (await pixels()) !== moving).toBe(true);

  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/login");
  await expect(canvas).toHaveAttribute("data-animated", "false");
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
  const still = await pixels();
  await canvas.hover(); // the pointer does not move it either
  await page.waitForTimeout(600);
  expect(await pixels()).toBe(still);
});
