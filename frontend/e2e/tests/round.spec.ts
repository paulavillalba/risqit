// Round of 24/11 (contract 2.4.0), in the three browsers: WCAG AA (axe-core) on screens with
// notices and errors in both themes, password recovery through Mailpit (link and code), the
// classify result panel, "Modificar y reclasificar", the users panel, exports, the test email,
// tab titles, and a smoke test that visits every screen per profile. Data are synthetic.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { ADMIN, NAMES, ANALYST, AUDITOR, PASSWORD, expandNav, login, requirement, sidebar } from "./users";

const MAILPIT = process.env.MAILPIT_URL ?? "http://mailpit:8025/mailpit";
const MAILPIT_AUTH = "Basic " + Buffer.from(process.env.MAILPIT_AUTH ?? "e2e:e2e-mailpit-sintetico").toString("base64");
const THEMES = ["light", "dark"] as const;

async function setTheme(page: Page, theme: (typeof THEMES)[number]) {
  await page.addInitScript((t) => window.localStorage.setItem("risqit-theme", t), theme);
}

/** WCAG 2 A/AA rules (including color contrast) on the current screen. */
async function expectAccessible(page: Page, what: string) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const problems = result.violations.map(
    (v) => `${v.id}: ${v.help} → ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`,
  );
  expect(problems, `${what}: violaciones WCAG AA`).toEqual([]);
}

/** Messages that reached Mailpit for an address (newest first). */
async function mails(page: Page, address: string, expected: number) {
  let found: { ID: string }[] = [];
  await expect
    .poll(
      async () => {
        const r = await page.request.get(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:${address}`)}`, {
          headers: { Authorization: MAILPIT_AUTH },
        });
        found = (await r.json()).messages;
        return found.length;
      },
      { timeout: 30_000 },
    )
    .toBeGreaterThanOrEqual(expected);
  const full = [];
  for (const m of found) {
    const r = await page.request.get(`${MAILPIT}/api/v1/message/${m.ID}`, { headers: { Authorization: MAILPIT_AUTH } });
    full.push((await r.json()) as { Subject: string; Text: string; HTML: string });
  }
  return full;
}

function codeAndLink(text: string) {
  const code = /Tu código: (\d{3}) (\d{3})/.exec(text)!;
  const link = /\/restablecer\?token=([\w-]+)/.exec(text)!;
  return { code: code[1] + code[2], token: link[1] };
}

/** A synthetic user with an email, unique per browser and test (created by the admin). */
async function userWithEmail(playwright: typeof import("@playwright/test"), baseURL: string, info: TestInfo, tag: string) {
  const admin = await playwright.request.newContext({ baseURL, ignoreHTTPSErrors: true, extraHTTPHeaders: { Origin: baseURL } });
  expect((await admin.post("/api/auth/login", { data: ADMIN })).status()).toBe(200);
  const profiles = (await (await admin.get("/api/profiles")).json()) as { id: number; name: string }[];
  const username = `e2e-${tag}-${info.project.name}`.toLowerCase();
  const email = `${username}@ejemplo.test`;
  const r = await admin.post("/api/users", {
    data: { username, ...NAMES, password: PASSWORD, profile_id: profiles.find((p) => p.name === "Analista")!.id, email },
  });
  expect([201, 409]).toContain(r.status());
  await admin.dispose();
  return { username, email };
}

// --- contrast and accessibility ---------------------------------------------------------------

for (const theme of THEMES) {
  test(`contraste WCAG AA (${theme}): inicio de sesión con «Tu sesión venció» y con un error`, async ({ page }) => {
    await setTheme(page, theme);
    await login(page, ANALYST);
    await page.waitForLoadState("networkidle");
    await page.context().clearCookies(); // the session is gone, as after 30 min idle
    await sidebar(page).getByRole("link", { name: "Alertas" }).click(); // its requests answer 401
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByText("Tu sesión venció. Volvé a iniciar sesión.")).toBeVisible();
    await expectAccessible(page, "login con aviso");
    await page.getByLabel("Usuario").fill("e2e-nadie");
    await page.getByLabel("Contraseña", { exact: true }).fill("contraseña-incorrecta");
    await page.getByRole("button", { name: "Iniciar sesión" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await expectAccessible(page, "login con error");
  });

  test(`contraste WCAG AA (${theme}): recuperación, Mi cuenta, Clasificar, Usuarios y Configuración`, async ({ page }) => {
    test.setTimeout(120_000);
    await setTheme(page, theme);
    await page.goto("/restablecer?usuario=e2e-nadie");
    await page.getByLabel("Código de 6 dígitos").fill("000000");
    await page.getByLabel("Contraseña nueva", { exact: true }).fill("frase-sintetica-larga");
    await page.getByLabel("Repetí la contraseña nueva").fill("otra-frase-distinta");
    await expect(requirement(page, "Las dos contraseñas coinciden")).toHaveClass("check-fail");
    await expectAccessible(page, "restablecer con error");

    await login(page, ADMIN);
    await page.goto("/cuenta");
    await page.getByLabel("Contraseña nueva", { exact: true }).fill("frase-sintetica-larga");
    await page.getByLabel("Repetí la contraseña nueva").fill("otra");
    await expect(requirement(page, "Las dos contraseñas coinciden")).toHaveClass("check-fail");
    await expectAccessible(page, "Mi cuenta con error");

    await page.goto("/clasificar");
    await page.getByRole("tab", { name: "Registro manual" }).click();
    await page.getByLabel("Flow Duration").fill("x");
    await page.getByRole("button", { name: "Clasificar", exact: true }).click();
    await expect(page.getByRole("alert")).toContainText("no es un número");
    await expectAccessible(page, "registro manual con errores");

    await page.goto("/admin/usuarios");
    await expect(page.getByRole("table")).toBeVisible();
    await expectAccessible(page, "Usuarios");
    await page.goto("/admin/configuracion");
    await expect(page.getByRole("heading", { name: "Correo" })).toBeVisible();
    await expectAccessible(page, "Configuración");
  });

  // Shorter tests, one per group of screens (each failure points at fewer screens).
  test(`contraste WCAG AA (${theme}): Panel de operaciones, Alertas y Evaluación`, async ({ page }) => {
    test.setTimeout(120_000);
    await setTheme(page, theme);
    await login(page, ADMIN);
    await page.goto("/panel");
    await expect(page.getByText("Alertas abiertas")).toBeVisible();
    await expectAccessible(page, "Panel de operaciones");
    await page.goto("/alertas?estado=todas");
    await expect(page.getByRole("heading", { name: "Alertas" })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expectAccessible(page, "Alertas");
    await page.goto("/evaluacion");
    await expect(page.getByRole("table", { name: /^Matriz de confusión/ })).toBeVisible();
    await expectAccessible(page, "Evaluación de modelos");
  });

  test(`contraste WCAG AA (${theme}): Evolución y evaluación en vivo`, async ({ page }) => {
    await setTheme(page, theme);
    await login(page, ADMIN);
    await page.goto("/evaluacion?vista=evolucion");
    await expect(page.getByRole("table", { name: "Evolución de los modelos" })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expectAccessible(page, "Evolución y evaluación en vivo");
  });
}

// --- password recovery by email (Mailpit) ---------------------------------------------------

test("recuperar la contraseña con el código del correo y después con el enlace", async ({ page, playwright, baseURL }, info) => {
  const { username, email } = await userWithEmail(playwright, baseURL!, info, "recupera");
  await page.goto("/login");
  await page.getByRole("link", { name: "¿Olvidaste tu contraseña?" }).click();
  await expect(page).toHaveTitle("RisQit · Recuperar contraseña");
  await page.getByLabel("Usuario o correo").fill(username);
  await page.getByRole("button", { name: "Enviar instrucciones" }).click();
  await expect(page.getByRole("status")).toContainText("Si el usuario o el correo corresponde a una cuenta activa");
  const [first] = await mails(page, email, 1);
  expect(first.Subject).toContain("restablecer tu contraseña");
  expect(first.HTML).toContain("cid:"); // inline logo
  const { code } = codeAndLink(first.Text);
  await page.getByRole("link", { name: "Ingresar el código" }).click();
  await page.getByLabel("Código de 6 dígitos").fill(`${code.slice(0, 3)} ${code.slice(3)}`);
  await page.getByLabel("Contraseña nueva", { exact: true }).fill("frase-nueva-sintetica-1");
  await page.getByLabel("Repetí la contraseña nueva").fill("frase-nueva-sintetica-1");
  await page.getByRole("button", { name: "Guardar contraseña" }).click();
  await expect(page.getByText("Contraseña restablecida.")).toBeVisible();
  await login(page, { username, password: "frase-nueva-sintetica-1" });

  // Second time, with the link (single use).
  await page.getByRole("button", { name: /^Menú de / }).click();
  await page.getByRole("menuitem", { name: "Cerrar sesión" }).click();
  await page.goto("/recuperar");
  await page.getByLabel("Usuario o correo").fill(email);
  await page.getByRole("button", { name: "Enviar instrucciones" }).click();
  const [latest] = await mails(page, email, 2);
  const { token } = codeAndLink(latest.Text);
  await page.goto(`/restablecer?token=${token}`);
  await expect(page.getByLabel("Código de 6 dígitos")).toHaveCount(0);
  await page.getByLabel("Contraseña nueva", { exact: true }).fill("frase-nueva-sintetica-2");
  await page.getByLabel("Repetí la contraseña nueva").fill("frase-nueva-sintetica-2");
  await page.getByRole("button", { name: "Guardar contraseña" }).click();
  await expect(page.getByText("Contraseña restablecida.")).toBeVisible();
  await page.goto(`/restablecer?token=${token}`);
  await page.getByLabel("Contraseña nueva", { exact: true }).fill("frase-nueva-sintetica-3");
  await page.getByLabel("Repetí la contraseña nueva").fill("frase-nueva-sintetica-3");
  await page.getByRole("button", { name: "Guardar contraseña" }).click();
  await expect(page.getByRole("alert")).toContainText("no es válido o ya venció");
});

test("usuarios: panel de alta con correo, menú ⋯ y envío del correo de recuperación", async ({ page }, info) => {
  await login(page, ADMIN);
  await page.goto("/admin/usuarios");
  await page.getByRole("button", { name: "Nuevo usuario" }).click();
  const panel = page.getByRole("dialog", { name: "Nuevo usuario" });
  const username = `e2e-alta-${info.project.name}`.toLowerCase();
  const email = `${username}@ejemplo.test`;
  await panel.getByLabel("Nombre(s)").fill("Persona");
  await panel.getByLabel("Apellido(s)").fill("Sintética");
  // the rule proposes one (surname + initial); the administrator may change it
  await expect(panel.getByLabel("Nombre de usuario")).toHaveValue(/^sinteticap\d*$/);
  await panel.getByLabel("Nombre de usuario").fill(username);
  await expect(panel.getByText("Disponible.")).toBeVisible();
  await panel.getByLabel(/^Correo/).fill(email);
  await panel.getByLabel("Perfil").selectOption({ label: "Analista" });
  await panel.getByLabel("Contraseña inicial").fill(PASSWORD);
  await expect(panel.getByRole("button", { name: "Crear usuario" })).toBeDisabled(); // not confirmed yet
  await panel.getByLabel("Repetí la contraseña nueva").fill(PASSWORD);
  await panel.getByRole("button", { name: "Crear usuario" }).click();
  await expect(page.getByText(`Usuario ${username} creado.`)).toBeVisible();
  const row = page.getByRole("row", { name: new RegExp(username) });
  await expect(row.getByRole("textbox")).toHaveCount(0); // nothing editable inline
  await row.getByRole("button", { name: `Acciones de ${username}` }).click();
  await page.getByRole("menuitem", { name: "Enviar correo de recuperación" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Enviar" }).click();
  await expect(page.getByText(`Se está enviando el correo de recuperación a ${email}`)).toBeVisible();
  await mails(page, email, 1);
});

test("configuración: «Probar envío de correo» llega a Mailpit y lo informa", async ({ page }, info) => {
  await login(page, ADMIN);
  await page.goto("/cuenta");
  await page.getByLabel(/^Correo/).fill(`e2e-admin-${info.project.name}@ejemplo.test`);
  await page.getByRole("button", { name: "Guardar datos" }).click();
  await expect(page.getByText("Datos guardados.")).toBeVisible();
  await page.goto("/admin/configuracion");
  await expect(page.getByText("Mailpit (correo local de prueba)")).toBeVisible();
  await page.getByRole("button", { name: "Probar envío de correo" }).click();
  await expect(page.getByText(/Correo de prueba enviado a/)).toBeVisible({ timeout: 30_000 });
  await mails(page, `e2e-admin-${info.project.name}@ejemplo.test`, 1);
});

// --- classify --------------------------------------------------------------------------------

test("modificar y reclasificar: copia los atributos al formulario y vuelve a clasificar", async ({ page }) => {
  await login(page, ANALYST);
  await page.goto("/clasificar");
  await page.getByRole("button", { name: /^Ver atributos del flujo / }).first().click();
  const panel = page.getByRole("dialog", { name: /^Flujo de prueba #/ });
  await expect(panel.getByRole("heading", { name: "Banderas TCP" })).toBeVisible();
  await panel.getByRole("button", { name: "Modificar y reclasificar" }).click();
  await expect(page.getByText(/Valores copiados del flujo de prueba/)).toBeVisible();
  const duration = page.getByLabel("Flow Duration");
  await expect(duration).not.toHaveValue("");
  await duration.fill("1");
  await expect(page.getByText("1 atributos modificados.")).toBeVisible();
  await page.getByRole("button", { name: "Clasificar", exact: true }).click();
  const result = page.getByRole("dialog", { name: /^Registro manual · solicitud #/ });
  await expect(result.getByRole("article", { name: "Resultado de XGBoost" })).toBeVisible();
  await expect(result.getByRole("heading", { name: "Atributos del flujo" })).toBeVisible();
});

// --- exports -------------------------------------------------------------------------------------

test("exportar el historial en PDF", async ({ page }) => {
  await login(page, ANALYST);
  await page.goto("/historial");
  await page.getByRole("button", { name: "Exportar", exact: true }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("menuitem", { name: "PDF", exact: true }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/^historial-.*\.pdf$/);
  const head = (await (await import("node:fs/promises")).readFile((await file.path())!)).subarray(0, 4).toString();
  expect(head).toBe("%PDF");
});

// --- tab titles ----------------------------------------------------------------------------------

test("título de la pestaña: «RisQit · <pantalla>» en cada ruta", async ({ page }) => {
  await page.goto("/login");
  await expect(page).toHaveTitle("RisQit · Iniciar sesión");
  await page.goto("/restablecer");
  await expect(page).toHaveTitle("RisQit · Restablecer contraseña");
  await login(page, ANALYST);
  await expect(page).toHaveTitle("RisQit · Panel de operaciones");
  await sidebar(page).getByRole("link", { name: "Alertas" }).click();
  await expect(page).toHaveTitle("RisQit · Alertas");
  await page.goto("/no-existe");
  await expect(page).toHaveTitle("RisQit · Página no encontrada");
});

// --- smoke: every screen per profile ---------------------------------------------------------

for (const [profile, user] of [
  ["Administrador", ADMIN],
  ["Analista", ANALYST],
  ["Auditor", AUDITOR],
] as const) {
  test(`recorrido: ${profile} visita cada pantalla sin errores de consola, de CSP ni de pedidos`, async ({ page }) => {
    test.setTimeout(150_000);
    await page.addInitScript(() =>
      document.addEventListener("securitypolicyviolation", (e) => console.error(`CSP: ${e.violatedDirective} ${e.blockedURI}`)),
    );
    await login(page, user); // before listening: the login screen's own 401 for /api/auth/me is expected
    const problems: string[] = [];
    // NS_BINDING_ABORTED (2152398850): Firefox logs a web font whose download a navigation aborted
    // as a console error. It is the same abort the request listener below already ignores.
    page.on("console", (m) => m.type() === "error" && !m.text().includes("status=2152398850") && problems.push(`consola: ${m.text()}`));
    page.on("pageerror", (e) => problems.push(`excepción: ${e.message}`));
    page.on("requestfailed", (r) => {
      const failure = r.failure()?.errorText ?? "";
      if (!/abort|cancel/i.test(failure)) problems.push(`pedido fallido: ${r.method()} ${r.url()} (${failure})`);
    });
    page.on("response", (r) => r.status() >= 500 && problems.push(`HTTP ${r.status()}: ${r.url()}`));
    await expandNav(page);
    const links = await sidebar(page).getByRole("link").evaluateAll((as) => as.map((a) => (a as HTMLAnchorElement).pathname));
    expect(links.length).toBeGreaterThanOrEqual(3); // the Auditor has 6 screens
    for (const path of [...links, "/cuenta"]) {
      await page.goto(path);
      await expect(page.locator("main#contenido")).toBeVisible();
      await page.waitForLoadState("networkidle");
      await expect(page.getByText("No tenés permiso para ver esta pantalla.")).toHaveCount(0);
      await expect(page).toHaveTitle(/^RisQit · /);
    }
    expect(problems).toEqual([]);
  });
}
