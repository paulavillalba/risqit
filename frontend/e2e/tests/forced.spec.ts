// Contract 2.5.0, in the three browsers: forced password change on the first login and after an
// administrator resets the password; the live requirements checklist. Synthetic users only.
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { ADMIN, chooseOwnPassword, login, logout, requirement, sidebar } from "./users";

const INITIAL = "frase inicial sintetica e2e";
const OWN = "frase propia sintetica e2e";
const AFTER_RESET = "frase provisoria sintetica e2e";

test("cambio obligatorio: alta por el administrador, nada más disponible hasta cambiarla, y otra vez tras restablecerla", async ({
  page,
  browser,
  baseURL,
}, info) => {
  test.setTimeout(120_000);
  const username = `e2e-obligado-${info.project.name}`.toLowerCase();

  // The administrator creates the account: email required, checklist before "Crear usuario".
  await login(page, ADMIN);
  await page.goto("/admin/usuarios");
  await page.getByRole("button", { name: "Nuevo usuario" }).click();
  const panel = page.getByRole("dialog", { name: "Nuevo usuario" });
  await panel.getByLabel("Nombre(s)").fill("Persona");
  await panel.getByLabel("Apellido(s)").fill("Obligada");
  await panel.getByLabel("Nombre de usuario").fill(username);
  await panel.getByLabel("Perfil").selectOption({ label: "Investigador" });
  await panel.getByLabel("Contraseña inicial").fill(username);
  await expect(requirement(page, "No es igual al nombre de usuario")).toHaveClass("check-fail");
  await panel.getByLabel("Contraseña inicial").fill(INITIAL);
  await panel.getByLabel("Repetí la contraseña nueva").fill(INITIAL);
  await expect(requirement(page, "No es igual al nombre de usuario")).toHaveClass("check-ok");
  const create = panel.getByRole("button", { name: "Crear usuario" });
  await expect(create).toBeDisabled(); // no email yet
  await panel.getByLabel(/^Correo/).fill(`${username}@ejemplo.test`);
  await expect(create).toBeEnabled();
  await create.click();
  await expect(page.getByText(`Usuario ${username} creado.`)).toBeVisible();
  const row = page.getByRole("row", { name: new RegExp(username) });
  await expect(row.getByText("Debe elegir contraseña")).toBeVisible();

  // First login: only "Elegí tu contraseña", no sidebar; other screens and the API are closed.
  const context = await browser.newContext({ baseURL, ignoreHTTPSErrors: true });
  const user = await context.newPage();
  await user.goto("/login");
  await user.getByLabel("Usuario").fill(username);
  await user.getByLabel("Contraseña", { exact: true }).fill(INITIAL);
  await user.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(user).toHaveURL(/\/elegir-contrasena$/);
  await expect(user).toHaveTitle("RisQit · Elegí tu contraseña");
  await expect(sidebar(user)).toHaveCount(0);
  for (const path of ["/panel", "/historial", "/cuenta", "/admin/usuarios"]) {
    await user.goto(path);
    await expect(user).toHaveURL(/\/elegir-contrasena$/);
  }
  const blocked = await user.request.get("/api/history");
  expect(blocked.status()).toBe(403);
  expect((await blocked.json()).code).toBe("cambio_contrasena_requerido");
  const accessibility = await new AxeBuilder({ page: user }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(accessibility.violations.map((v) => v.id)).toEqual([]);

  // The same password again is not accepted (checklist and button).
  await user.getByLabel("Contraseña actual", { exact: true }).fill(INITIAL);
  await user.getByLabel("Contraseña nueva", { exact: true }).fill(INITIAL);
  await user.getByLabel("Repetí la contraseña nueva").fill(INITIAL);
  await expect(requirement(user, "Es distinta de la actual")).toHaveClass("check-fail");
  await expect(user.getByRole("button", { name: "Guardar y continuar" })).toBeDisabled();
  await expect(requirement(user, "No es igual a tu nombre de usuario")).toHaveClass("check-ok");
  await user.getByLabel("Contraseña nueva", { exact: true }).fill(username);
  await expect(requirement(user, "No es igual a tu nombre de usuario")).toHaveClass("check-fail");
  await chooseOwnPassword(user, INITIAL, OWN);
  expect((await user.request.get("/api/history")).status()).toBe(200);
  await logout(user);

  // The administrator resets it: the next login asks again.
  await page.reload();
  await page.getByRole("button", { name: `Acciones de ${username}` }).click();
  await page.getByRole("menuitem", { name: "Restablecer contraseña" }).click();
  const reset = page.getByRole("dialog", { name: `Restablecer la contraseña de ${username}` });
  await reset.getByLabel("Contraseña nueva", { exact: true }).fill(AFTER_RESET);
  await reset.getByLabel("Repetí la contraseña nueva").fill(AFTER_RESET);
  await reset.getByRole("button", { name: "Guardar contraseña" }).click();
  await expect(page.getByText(`Contraseña de ${username} restablecida`)).toBeVisible();
  await user.goto("/login");
  await user.getByLabel("Usuario").fill(username);
  await user.getByLabel("Contraseña", { exact: true }).fill(AFTER_RESET);
  await user.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(user).toHaveURL(/\/elegir-contrasena$/);
  // "Cerrar sesión" works from that screen.
  await user.getByRole("button", { name: "Cerrar sesión" }).click();
  await expect(user).toHaveURL(/\/login$/);
  await context.close();
});

test("«Mostrar contraseña» y la lista de requisitos en vivo en Mi cuenta", async ({ page }) => {
  await login(page, ADMIN);
  await page.goto("/cuenta");
  const field = page.getByLabel("Contraseña nueva", { exact: true });
  await field.fill("corta");
  await expect(requirement(page, "Al menos 12 caracteres")).toHaveClass("check-fail");
  await expect(requirement(page, "Al menos 12 caracteres")).toContainText("no cumple");
  await expect(page.getByText("Seguridad estimada: Débil")).toBeVisible();
  await field.fill("caballo bateria grapa correcta");
  await expect(requirement(page, "Al menos 12 caracteres")).toHaveClass("check-ok");
  await expect(page.getByText("Seguridad estimada: Fuerte")).toBeVisible();
  await expect(field).toHaveAttribute("type", "password");
  await page.getByRole("button", { name: "Mostrar contraseña" }).nth(1).click();
  await expect(field).toHaveAttribute("type", "text");
  await expect(page.getByRole("button", { name: "Cambiar contraseña" })).toBeDisabled();
});
