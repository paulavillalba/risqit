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
