import { expect, type Page } from "@playwright/test";

// Synthetic users created by global.setup.ts (throwaway database).
export const PASSWORD = "E2e-sintetica-2026!";
export const ADMIN = { username: process.env.E2E_ADMIN_USER ?? "e2e-admin", password: process.env.E2E_ADMIN_PASSWORD ?? "" };
export const ANALYST = { username: "e2e-analista", password: PASSWORD };
export const AUDITOR = { username: "e2e-auditor", password: PASSWORD };

export async function login(page: Page, user: { username: string; password: string }) {
  await page.goto("/login");
  await page.getByLabel("Usuario").fill(user.username);
  await page.getByLabel("Contraseña").fill(user.password);
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByRole("complementary", { name: "Navegación principal" })).toBeVisible();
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
