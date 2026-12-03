import { expect, type Page } from "@playwright/test";

// Synthetic users created by global.setup.ts (throwaway database).
export const PASSWORD = "E2e-sintetica-2026!";
/** Initial password set by the administrator; the user changes it on the first login. */
export const INITIAL_PASSWORD = "E2e-inicial-sintetica-2026";
export const ADMIN = { username: process.env.E2E_ADMIN_USER ?? "e2e-admin", password: process.env.E2E_ADMIN_PASSWORD ?? "" };
export const RESEARCHER = { username: "e2e-investigador", password: PASSWORD };
/** Given names and surnames are required for every account (contract 4.0.0): synthetic ones. */
export const NAMES = { given_names: "Persona", surnames: "Sintética E2E" };
export const READER = { username: "e2e-lector", password: PASSWORD };

export async function login(page: Page, user: { username: string; password: string }) {
  await page.goto("/login");
  await page.getByLabel("Usuario").fill(user.username);
  await page.getByLabel("Contraseña", { exact: true }).fill(user.password);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByRole("complementary", { name: "Navegación principal" })).toBeVisible();
  await dismissWelcome(page);
}

/** The welcome of the guided tour (contract 3.2.0) appears on the first login of an account
 * that has not done it; tests that are not about the tour answer «Más tarde». It is rendered in
 * the same commit as the sidebar, so checking right after the sidebar is visible is enough. */
export async function dismissWelcome(page: Page) {
  const welcome = page.getByRole("dialog", { name: "Te damos la bienvenida a RisQit" });
  if (await welcome.isVisible()) {
    await welcome.getByRole("button", { name: "Más tarde" }).click();
    await expect(welcome).toHaveCount(0);
  }
}

export function sidebar(page: Page) {
  return page.getByRole("complementary", { name: "Navegación principal" });
}

/** Opens every collapsed sidebar group (accordions), so all allowed links are visible. */
export async function expandNav(page: Page) {
  const nav = sidebar(page);
  const closed = nav.locator('button.nav-group-toggle[aria-expanded="false"]');
  while ((await closed.count()) > 0) await closed.first().click();
}

/** Click a sidebar item, opening its group first if needed. */
export async function navTo(page: Page, item: string) {
  const link = sidebar(page).getByRole("link", { name: item, exact: true });
  if (!(await link.isVisible())) await expandNav(page);
  await link.click();
}

export async function logout(page: Page) {
  await page.getByRole("button", { name: /^Menú de / }).click();
  await page.getByRole("menuitem", { name: "Cerrar sesión" }).click();
}

/** Requirement item of the live password checklist ("Las dos contraseñas coinciden", …). */
export function requirement(page: Page, text: string) {
  return page.getByRole("list", { name: "Requisitos de la contraseña" }).getByRole("listitem").filter({ hasText: text });
}

/** First login of an account whose password was set by an administrator. */
export async function chooseOwnPassword(page: Page, current: string, next: string) {
  await expect(page).toHaveURL(/\/elegir-contrasena$/);
  await page.getByLabel("Contraseña actual", { exact: true }).fill(current);
  await page.getByLabel("Contraseña nueva", { exact: true }).fill(next);
  await page.getByLabel("Repetí la contraseña nueva", { exact: true }).fill(next);
  await page.getByRole("button", { name: "Guardar y continuar" }).click();
  await expect(page.getByRole("complementary", { name: "Navegación principal" })).toBeVisible();
  await dismissWelcome(page);
}
