// Design preview captures (not the thesis screenshots): `make preview`. Skipped unless PREVIEW=1.
// Panel, Historial, Alertas, Simulación en vivo and Comparación, light and dark, 1440 × 900.
// The lab comparison uses a SYNTHETIC dataset (synthetic: true), created here through the API.
import { expect, test, type Page } from "@playwright/test";
import { ADMIN, ANALYST, login, logout } from "./users";

test.skip(!process.env.PREVIEW, "solo con PREVIEW=1 (make preview)");
test.use({ viewport: { width: 1440, height: 900 } });

function syntheticCsv(rows: number, seed: number, label = true): string {
  let x = seed;
  const rnd = () => ((x = (x * 16807) % 2147483647) / 2147483647);
  const lines = [label ? "a,b,c,d,clase" : "a,b,c,d"];
  for (const [k, cls] of ["normal", "anomalo"].entries())
    for (let i = 0; i < rows; i++) {
      const v = [k + rnd() * 1.4, rnd() - k * 0.8, rnd(), rnd() * (k + 1)].map((n) => n.toFixed(4));
      lines.push([...v, ...(label ? [cls] : [])].join(","));
    }
  return lines.join("\n") + "\n";
}

async function upload(page: Page, csv: string, purpose: string, name: string) {
  const sha = await page.evaluate(async (text) => {
    const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
  }, csv);
  const q = new URLSearchParams({ purpose, name, raw_sha256: sha, label_column: "clase" });
  const r = await page.request.post(`/api/datasets?${q}`, {
    data: csv,
    headers: { "Content-Type": "text/csv", Origin: new URL(page.url()).origin },
  });
  expect(r.status(), await r.text()).toBe(201);
  return (await r.json()).id as number;
}

async function waitDone(page: Page, url: string) {
  await expect
    .poll(async () => (await (await page.request.get(url)).json()).state, { timeout: 240_000, intervals: [2000] })
    .toBe("completado");
}

const THEMES = [
  ["claro", "light"],
  ["oscuro", "dark"],
] as const;

/** Capture a screen in both themes. The theme is set through the stored preference and a
 * reload, so menus or flyouts opened by `setup` stay open in the capture. */
async function both(page: Page, name: string, setup: () => Promise<void> = async () => {}, fullPage = true) {
  for (const [suffix, theme] of THEMES) {
    await page.evaluate((t) => window.localStorage.setItem("risqit-theme", t), theme);
    await page.reload();
    await page.waitForLoadState("networkidle");
    await setup();
    await page.waitForTimeout(900);
    await page.screenshot({ path: `preview/${name}-${suffix}.png`, fullPage });
  }
  await page.evaluate(() => window.localStorage.setItem("risqit-theme", "light"));
}

test("capturas de vista previa del diseño", async ({ page }) => {
  test.setTimeout(420_000);
  await login(page, ANALYST);
  const origin = new URL(page.url()).origin;
  const headers = { Origin: origin };

  // Some traffic first: a short simulation fills history and alerts.
  await page.request.post("/api/simulation/start", { data: { task: "binaria", rate: 20 }, headers });
  await page.waitForTimeout(6000);

  await page.goto("/panel");
  const panelReady = () => expect(page.getByRole("table", { name: /^Matriz de confusión/ })).toBeVisible();
  await both(page, "panel", panelReady);

  await page.goto("/simulacion");
  await both(page, "simulacion", () =>
    expect(page.getByRole("log", { name: "Feed de la simulación" }).locator(".line").first()).toBeVisible({ timeout: 20_000 }),
  );
  await page.request.post("/api/simulation/stop", { headers });

  await page.goto("/historial");
  await both(page, "historial", () => expect(page.getByRole("button", { name: "Detalle" }).first()).toBeVisible());

  await page.goto("/alertas");
  await both(page, "alertas", () => expect(page.getByRole("link", { name: /^Alerta \d+$/ }).first()).toBeVisible());

  // Confusion matrix in both tasks (the card only).
  const matrix = async (task: string, name: string) => {
    for (const [suffix, theme] of THEMES) {
      await page.evaluate((t) => window.localStorage.setItem("risqit-theme", t), theme);
      await page.goto("/panel");
      await page.getByRole("combobox", { name: /^Tarea/ }).first().selectOption(task);
      await expect(page.getByRole("table", { name: /^Matriz de confusión/ })).toBeVisible();
      await page.waitForTimeout(700);
      await page.locator(".cm-card").screenshot({ path: `preview/${name}-${suffix}.png` });
    }
    await page.evaluate(() => window.localStorage.setItem("risqit-theme", "light"));
  };
  await matrix("binaria", "matriz-confusion-binaria");
  await matrix("multiclase", "matriz-confusion-multiclase");

  // Classify: the result panel with the three models (the QSVC answered) and the attributes.
  await page.goto("/clasificar");
  await both(
    page,
    "clasificar-panel",
    async () => {
      await page.getByRole("button", { name: /^Clasificar el flujo / }).nth(1).click();
      await expect(page.getByRole("dialog").getByText("Margen de decisión")).toBeVisible({ timeout: 60_000 });
    },
    false,
  );

  // Shell states: icon rail, rail with a flyout, user menu (viewport only: they are about the frame).
  await page.goto("/panel");
  const toggle = page.getByRole("button", { name: "Mostrar u ocultar navegación" });
  await panelReady();
  await toggle.click(); // collapse to the rail (remembered across reloads)
  await both(page, "barra-colapsada", panelReady, false);
  await both(
    page,
    "barra-colapsada-desplegable",
    async () => {
      await panelReady();
      await page.getByRole("button", { name: "Monitoreo", exact: true }).click();
      await expect(page.getByRole("link", { name: "Simulación en vivo" })).toBeVisible();
    },
    false,
  );
  await page.getByRole("button", { name: "Mostrar u ocultar navegación" }).click(); // expand back
  await both(
    page,
    "menu-usuario",
    async () => {
      await panelReady();
      await page.getByRole("button", { name: /^Menú de / }).click();
      await expect(page.getByRole("menuitem", { name: "Cerrar sesión" })).toBeVisible();
    },
    false,
  );

  // Lab: synthetic training set → 4 models → synthetic labeled set → split comparison.
  const train = await upload(page, syntheticCsv(60, 7), "entrenamiento", "Sintético · vista previa");
  const t = await (await page.request.post("/api/trainings", { data: { dataset_id: train }, headers })).json();
  await waitDone(page, `/api/trainings/${t.id}`);
  const cls = await upload(page, syntheticCsv(40, 11), "clasificacion", "Sintético · a clasificar");
  const j = await (
    await page.request.post("/api/dataset-classifications", { data: { training_id: t.id, dataset_id: cls }, headers })
  ).json();
  await expect
    .poll(async () => (await (await page.request.get("/api/dataset-classifications")).json()).find((x: { id: number }) => x.id === j.id)?.state, {
      timeout: 240_000,
      intervals: [2000],
    })
    .toBe("completado");
  await page.goto(`/laboratorio/comparacion/${j.id}`);
  await both(page, "comparacion", () => expect(page.getByRole("heading", { name: "Cuántico" })).toBeVisible());

  // Users (administrator): the read-only table and the "Nuevo usuario" side panel.
  await logout(page);
  await login(page, ADMIN);
  await page.goto("/admin/usuarios");
  await both(page, "usuarios", () => expect(page.getByRole("table")).toBeVisible(), false);
  await both(
    page,
    "usuarios-panel",
    async () => {
      await page.getByRole("button", { name: "Nuevo usuario" }).click();
      await expect(page.getByRole("dialog", { name: "Nuevo usuario" })).toBeVisible();
    },
    false,
  );
  await page.goto("/admin/configuracion");
  await both(page, "configuracion", () => expect(page.getByRole("heading", { name: "Correo" })).toBeVisible(), false);

  // Narrow (mobile) view with the sidebar as an open drawer.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/panel");
  await both(
    page,
    "movil-cajon-abierto",
    async () => {
      await page.getByRole("button", { name: "Abrir menú de navegación" }).click();
      await expect(page.locator(".sidebar-drawer-open")).toBeVisible();
    },
    false,
  );
});

test("captura de vista previa del inicio de sesión y de la recuperación", async ({ page, playwright, baseURL }) => {
  // An account created by the administrator, for the "Elegí tu contraseña" screen.
  const admin = await playwright.request.newContext({ baseURL, ignoreHTTPSErrors: true, extraHTTPHeaders: { Origin: baseURL! } });
  expect((await admin.post("/api/auth/login", { data: ADMIN })).status()).toBe(200);
  const profiles = (await (await admin.get("/api/profiles")).json()) as { id: number; name: string }[];
  const initial = "frase inicial sintetica vista";
  await admin.post("/api/users", {
    data: { username: "e2e-vista-nueva", password: initial, email: "e2e-vista-nueva@ejemplo.test", profile_id: profiles.find((p) => p.name === "Analista")!.id },
  });
  await admin.dispose();
  for (const [suffix, theme] of THEMES) {
    await page.goto("/login");
    await page.evaluate((t) => window.localStorage.setItem("risqit-theme", t), theme);
    await page.reload();
    await expect(page.getByRole("button", { name: "Iniciar sesión" })).toBeVisible();
    await page.waitForTimeout(500);
    await page.screenshot({ path: `preview/inicio-sesion-${suffix}.png` });
    await page.goto("/recuperar");
    await page.getByLabel("Usuario o correo").fill("analista@ejemplo.test");
    await page.waitForTimeout(300);
    await page.screenshot({ path: `preview/recuperar-${suffix}.png` });
    await page.goto("/restablecer?usuario=analista%40ejemplo.test");
    await page.getByLabel("Código de 6 dígitos").fill("482 913");
    await page.waitForTimeout(300);
    await page.getByLabel("Contraseña nueva", { exact: true }).fill("una frase sintetica");
    await page.getByLabel("Repetí la contraseña nueva").fill("una frase sintetica");
    await page.waitForTimeout(300);
    await page.screenshot({ path: `preview/restablecer-${suffix}.png`, fullPage: true });
    await page.goto("/login");
    await page.getByLabel("Usuario").fill("e2e-vista-nueva");
    await page.getByLabel("Contraseña", { exact: true }).fill(initial);
    await page.getByRole("button", { name: "Iniciar sesión" }).click();
    await expect(page).toHaveURL(/\/elegir-contrasena$/);
    await page.getByLabel("Contraseña actual", { exact: true }).fill(initial);
    await page.getByLabel("Contraseña nueva", { exact: true }).fill("mi frase propia sintetica");
    await page.waitForTimeout(300);
    await page.screenshot({ path: `preview/elegir-contrasena-${suffix}.png`, fullPage: true });
    await page.getByRole("button", { name: "Cerrar sesión" }).click();
    await expect(page).toHaveURL(/\/login$/);
  }
});
