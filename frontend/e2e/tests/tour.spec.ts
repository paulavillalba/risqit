// Contract 3.2.0, in the three browsers: the guided tour (RF-AYU-01) from the first login to
// completion, not shown again, and replayed from "Ayuda"; and the "Continuar con Google"
// button's visibility (RF-AUT-05; the e2e stack has no Google client, so it is hidden, and shown
// when the registration info says it is configured). Synthetic users only.
import { expect, test } from "@playwright/test";
import { ADMIN, NAMES, logout, sidebar } from "./users";

const INITIAL = "inicial sintetica recorrido e2e";
const OWN = "propia sintetica recorrido e2e";

test("primer ingreso → bienvenida → recorrido completo → no vuelve a aparecer → «Ver recorrido de nuevo»", async ({
  page,
  playwright,
  baseURL,
}, info) => {
  test.setTimeout(150_000);
  // A fresh Lector, created by the administrator through the API.
  const admin = await playwright.request.newContext({ baseURL, ignoreHTTPSErrors: true, extraHTTPHeaders: { Origin: baseURL! } });
  expect((await admin.post("/api/auth/login", { data: ADMIN })).status()).toBe(200);
  const profiles = (await (await admin.get("/api/profiles")).json()) as { id: number; name: string }[];
  const username = `e2e-recorrido-${info.project.name}`.toLowerCase();
  const created = await admin.post("/api/users", {
    data: { username, ...NAMES, password: INITIAL, profile_id: profiles.find((p) => p.name === "Lector")!.id, email: `${username}@ejemplo.test` },
  });
  expect(created.status()).toBe(201);
  await admin.dispose();

  // 1. First login: the forced password change first, then the welcome.
  await page.goto("/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña", { exact: true }).fill(INITIAL);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page).toHaveURL(/\/elegir-contrasena$/);
  await expect(page.getByRole("dialog", { name: "Te damos la bienvenida a RisQit" })).toHaveCount(0);
  await page.getByLabel("Contraseña actual", { exact: true }).fill(INITIAL);
  await page.getByLabel("Contraseña nueva", { exact: true }).fill(OWN);
  await page.getByLabel("Repetí la contraseña nueva", { exact: true }).fill(OWN);
  await page.getByRole("button", { name: "Guardar y continuar" }).click();
  const welcome = page.getByRole("dialog", { name: "Te damos la bienvenida a RisQit" });
  await expect(welcome).toBeVisible();
  await expect(welcome).toContainText("plataforma de experimentación");
  await expect(welcome).toContainText("No es un sistema de detección de intrusiones para producción");
  // The guide's own identity: «Guía» badge and the turning violet → cyan border.
  await expect(welcome.locator(".guide-badge")).toHaveText(/Guía/);
  expect(await welcome.evaluate((el) => getComputedStyle(el).animationName)).toContain("guide-spin");

  // 2. The tour: a spotlight on real elements, step by step, to the end.
  await welcome.getByRole("button", { name: "Hacer el recorrido" }).click();
  const tip = page.locator(".tour-tip");
  await expect(tip).toBeVisible();
  await expect(tip).toContainText(/Paso 1 de \d+/);
  await expect(tip.locator(".guide-badge")).toBeVisible();
  await expect(tip.locator("svg.tour-art")).toBeVisible(); // a small illustration per step
  expect(await tip.evaluate((el) => getComputedStyle(el).animationName)).toContain("guide-spin");
  expect(await tip.evaluate((el) => el.getBoundingClientRect().width)).toBeGreaterThanOrEqual(370);
  // the current step's progress mark uses the guide's cyan, not the app's violet accent
  expect(await tip.locator(".dot.current").evaluate((el) => getComputedStyle(el).backgroundColor)).toBe(
    "rgb(34, 211, 238)",
  );
  const total = Number((await tip.locator(".tour-count").innerText()).match(/de (\d+)/)![1]);
  expect(total).toBeGreaterThanOrEqual(5);
  await tip.getByRole("button", { name: "Siguiente" }).click();
  await expect(page.getByRole("dialog", { name: "Elegí el experimento" })).toBeVisible();
  await expect(page).toHaveURL(/\/panel$/);
  await expect(page.locator(".tour-spotlight")).toBeVisible(); // the experiment selector is highlighted
  await page.getByRole("button", { name: "Anterior" }).click();
  await expect(page.getByRole("dialog", { name: "El menú" })).toBeVisible();
  for (let i = 1; i < total; i++) {
    await page.locator(".tour-tip").getByRole("button", { name: "Siguiente" }).click();
    await expect(page.locator(".tour-tip")).toContainText(`Paso ${i + 1} de ${total}`);
  }
  await page.locator(".tour-tip").getByRole("button", { name: "Terminar" }).click();
  await expect(page.locator(".tour-layer")).toHaveCount(0);
  expect((await (await page.request.get("/api/auth/me")).json()).tour_completed).toBe(true);

  // 3. Next login: not shown again.
  await logout(page);
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña", { exact: true }).fill(OWN);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(sidebar(page)).toBeVisible();
  await expect(page.getByRole("dialog", { name: "Te damos la bienvenida a RisQit" })).toHaveCount(0);

  // 4. "Ayuda": the guide as text, and the tour again (it resets the mark until finished).
  await page.getByRole("button", { name: "Ayuda" }).click();
  await page.getByRole("menuitem", { name: "Abrir la guía" }).click();
  await expect(page).toHaveURL(/\/ayuda$/);
  await expect(page.locator(".guide-hero .guide-badge")).toBeVisible(); // the same identity in Ayuda
  await expect(page.getByRole("heading", { name: "Cómo leer las métricas" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Administración" })).toHaveCount(0);
  await page.getByRole("button", { name: "Ver recorrido de nuevo" }).click();
  await expect(page.getByRole("dialog", { name: "El menú" })).toBeVisible();
  await expect.poll(async () => (await (await page.request.get("/api/auth/me")).json()).tour_completed).toBe(false);
  await page.locator(".tour-tip").getByRole("button", { name: "Saltar" }).click();
  await expect(page.locator(".tour-layer")).toHaveCount(0);
  await expect.poll(async () => (await (await page.request.get("/api/auth/me")).json()).tour_completed).toBe(true);

  // 5. One section from the header menu.
  await page.getByRole("button", { name: "Ayuda" }).click();
  await page.getByRole("menuitem", { name: "Panel" }).click();
  await expect(page.getByRole("dialog", { name: "Elegí el experimento" })).toContainText("Paso 1 de 3");
  await page.keyboard.press("Escape");
  await expect(page.locator(".tour-layer")).toHaveCount(0);
  await logout(page);
});

test("«Continuar con Google» oculto sin GOOGLE_CLIENT_ID/SECRET; visible cuando la instalación lo configura", async ({
  page,
}) => {
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "Iniciar sesión" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Crear cuenta" })).toBeVisible(); // registration info loaded
  await expect(page.getByRole("link", { name: "Continuar con Google" })).toHaveCount(0);
  expect((await page.request.get("/api/auth/google/start", { maxRedirects: 0 })).status()).toBe(404);

  // With a configured client the same screen offers it (the answer is simulated in the browser).
  await page.route("**/api/auth/registration", (route) =>
    route.fulfill({ json: { mode: "con_aprobacion", google: true } }),
  );
  await page.reload();
  const google = page.getByRole("link", { name: "Continuar con Google" });
  await expect(google).toBeVisible();
  await expect(google).toHaveAttribute("href", "/api/auth/google/start");
  // dark text on the white button (a later `.login-card a.button` rule used to paint it white)
  expect(await google.evaluate((el) => getComputedStyle(el).color)).toBe("rgb(31, 31, 31)");
  await page.goto("/login?google=pendiente");
  await expect(page.getByText(/Tu cuenta está pendiente de aprobación/)).toBeVisible();
});
