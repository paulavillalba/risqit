// Screenshots for the review of 03/12/2026, in docs/capturas/: the login, the registration form
// (1920×1080, dark and light) and one step of the guided tour, in the throwaway e2e stack with synthetic users.
// `make capturas`; skipped unless CAPTURAS=1. The "Continuar con Google" captures come from the
// real installation (configured there), not from this stack.
import { expect, test } from "@playwright/test";
import { RESEARCHER, login, logout } from "./users";

test.use({ viewport: { width: 1920, height: 1080 } });

test("capturas: inicio de sesión, crear cuenta y un paso del recorrido", async ({ page }) => {
  test.skip(!process.env.CAPTURAS, "solo con CAPTURAS=1 (make capturas)");
  test.setTimeout(120_000);
  for (const [suffix, theme] of [
    ["", "dark"],
    ["-claro", "light"],
  ]) {
    await page.goto("/login");
    await page.evaluate((t) => window.localStorage.setItem("risqit-theme", t), theme);
    await page.reload();
    await expect(page.getByRole("link", { name: "Crear cuenta" })).toBeVisible();
    await page.waitForTimeout(3000); // a longer trail of the state vector
    await page.screenshot({ path: `capturas/inicio-sesion${suffix}.png` });

    await page.goto("/registro");
    await page.getByLabel("Nombre(s)").fill("Ana Prueba");
    await page.getByLabel("Apellido(s)").fill("Sintética Ejemplo");
    await page.getByLabel("Correo").fill("ana.sintetica@ejemplo.test");
    await page.getByLabel("Contraseña", { exact: true }).fill("frase sintetica de ejemplo");
    await page.getByLabel("¿Para qué vas a usar la plataforma?").fill("Comparar clasificadores en un trabajo práctico (texto sintético).");
    await page.waitForTimeout(3000);
    await page.screenshot({ path: `capturas/crear-cuenta${suffix}.png` });
  }

  await login(page, RESEARCHER);
  // Item 7 of the review: the Panel shows the TOTAL training time (CV search + final fit, plus
  // the final kernel for the QSVC) of the active binary 4000/20 % models, and there is no bell.
  await page.goto("/panel");
  const main = page.locator("main#contenido");
  await expect(main.getByText("27,8 s").first()).toBeVisible(); // RF: 27,0 s CV + 0,8 s final
  await expect(main.getByText("47 min 43 s").first()).toBeVisible(); // QSVC: 2862,7 s
  await expect(page.getByRole("button", { name: /alerta|notificac/i })).toHaveCount(0);
  await page.waitForTimeout(800);
  await page.screenshot({ path: "capturas/panel-tiempos.png", fullPage: true });

  await page.goto("/ayuda");
  await page.getByRole("button", { name: "Ver recorrido de nuevo" }).click();
  await page.locator(".tour-tip").getByRole("button", { name: "Siguiente" }).click();
  await expect(page.getByRole("dialog", { name: "Elegí el experimento" })).toBeVisible();
  await page.waitForTimeout(1200);
  await page.screenshot({ path: "capturas/recorrido-paso.png" });
  await page.locator(".tour-tip").getByRole("button", { name: "Saltar" }).click();
  await logout(page);
});

// Against the real installation (Google configured in its .env), public screens only: no login,
// no users created. Run with --no-deps and CAPTURAS_GOOGLE=1 (see docs/decisiones-replanteo.md).
test("capturas Google: «Continuar con Google» en inicio de sesión y crear cuenta", async ({ page }) => {
  test.skip(!process.env.CAPTURAS_GOOGLE, "solo con CAPTURAS_GOOGLE=1, contra la instalación real");
  for (const [path, file] of [
    ["/login", "google-inicio-sesion.png"],
    ["/registro", "google-crear-cuenta.png"],
  ]) {
    await page.goto(path);
    const google = page.getByRole("link", { name: "Continuar con Google" });
    await expect(google).toBeVisible();
    await expect(google).toHaveAttribute("href", "/api/auth/google/start");
    // readable: dark text on the white button
    expect(await google.evaluate((el) => getComputedStyle(el).color)).toBe("rgb(31, 31, 31)");
    await page.waitForTimeout(1200);
    await page.screenshot({ path: `capturas/${file}` });
  }
});
