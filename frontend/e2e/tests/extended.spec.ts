// Extended scope (contract 5.0.0): the retired lab, self-registration and Google are gone (screens
// and API), system status and the printable view.
import { expect, test } from "@playwright/test";
import { ADMIN, ANALYST, login, navTo, sidebar } from "./users";

test("sin laboratorio ni autorregistro: las pantallas y las rutas de la API retiradas no existen", async ({ page }) => {
  await login(page, ADMIN);
  for (const path of ["/laboratorio/conjuntos", "/laboratorio/entrenamientos", "/laboratorio/comparacion"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: "Página no encontrada" })).toBeVisible();
  }
  for (const path of ["/api/datasets", "/api/trainings", "/api/auth/registration", "/api/auth/google/start"])
    expect((await page.request.get(path, { maxRedirects: 0 })).status()).toBe(404);
  const origin = new URL(page.url()).origin;
  const register = await page.request.post("/api/auth/register", { data: {}, headers: { Origin: origin } });
  expect(register.status()).toBe(404);
});

test("estado del sistema: colas, trabajadores y modelos", async ({ page }) => {
  await login(page, ADMIN);
  await navTo(page, "Estado del sistema");
  await expect(page.getByRole("heading", { name: "Colas" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "cuantico" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Modelos activos cargados" })).toBeVisible();
});

test("vista imprimible: el CSS de impresión oculta la navegación", async ({ page }) => {
  await login(page, ANALYST);
  await page.goto("/historial");
  await page.emulateMedia({ media: "print" });
  await expect(sidebar(page)).toBeHidden();
  await expect(page.getByRole("heading", { name: "Historial de clasificaciones" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Vista imprimible" })).toBeHidden();
});
