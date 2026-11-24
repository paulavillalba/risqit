// Must functions of the specification in the three browsers: authentication and session,
// dashboard, classification (with the QSVC from the worker), validation, history, permissions.
import { expect, test } from "@playwright/test";
import { ADMIN, ANALYST, AUDITOR, login, sidebar } from "./users";

test("inicio de sesión fallido muestra un mensaje genérico", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Usuario").fill("e2e-nadie");
  await page.getByLabel("Contraseña").fill("contraseña-incorrecta");
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/login$/);
});

test("sin sesión, cualquier pantalla redirige al inicio de sesión", async ({ page }) => {
  await page.goto("/historial");
  await expect(page).toHaveURL(/\/login$/);
});

test("panel: tabla de modelos, matriz de confusión y métricas por clase", async ({ page }) => {
  await login(page, ANALYST);
  await expect(page).toHaveURL(/\/panel$/);
  await expect(page.getByRole("heading", { name: "Panel del experimento" })).toBeVisible();
  const table = page.locator("table").first();
  for (const name of ["Random Forest", "XGBoost", "QSVC", "SVM clásico (control)"]) {
    await expect(table.getByText(name, { exact: false }).first()).toBeVisible();
  }
  await expect(page.getByRole("table", { name: "Matriz de confusión" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Métricas por clase" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Parámetros de entrenamiento (manifiesto)" })).toBeVisible();
  await expect(page.getByText("Hiperparámetros elegidos")).toBeVisible();
  await page.getByLabel("Tarea").selectOption("multiclase");
  await expect(page.getByRole("heading", { name: /Multiclase/ })).toBeVisible();
});

test("clasificar un flujo de prueba: etiqueta real, RF y XGBoost al instante, QSVC del trabajador", async ({ page }) => {
  await login(page, ANALYST);
  await sidebar(page).getByRole("link", { name: "Clasificar" }).click();
  await page.getByLabel("Etiqueta real").selectOption("Ataque");
  await page.getByRole("button", { name: "Clasificar" }).first().click();
  const result = page.locator("section", { has: page.getByRole("heading", { name: "Resultado" }) });
  await expect(result.getByText("Ataque", { exact: true }).first()).toBeVisible();
  await expect(result.getByText("Probabilidad (no calibrada)").first()).toBeVisible();
  // The QSVC answers from the quantum worker (polling); then its decision margin shows.
  await expect(result.getByText("Margen de decisión")).toBeVisible({ timeout: 60_000 });
  await expect(result.getByText("Pendiente")).toHaveCount(0);
  await result.getByText("Margen de decisión").hover();
  await expect(page.getByRole("tooltip")).toContainText("No es una probabilidad");
});

test("registro manual: la validación indica qué atributo falla", async ({ page }) => {
  await login(page, ANALYST);
  await page.goto("/clasificar");
  await page.getByRole("tab", { name: "Registro manual" }).click();
  await page.getByLabel("Fila CSV").fill("Flow Duration,Total Fwd Packets\nabc,5");
  await page.getByRole("button", { name: "Clasificar" }).click();
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("La fila no es válida.");
  await expect(alert.getByRole("listitem").first()).toContainText(/^.+: .+$/); // "<atributo>: <problema>"
  await expect(alert).toContainText("falta el atributo");
});

test("historial: la clasificación aparece con su detalle y exportación", async ({ page }) => {
  await login(page, ANALYST);
  await sidebar(page).getByRole("link", { name: "Historial" }).click();
  await expect(page.getByRole("heading", { name: "Historial de clasificaciones" })).toBeVisible();
  await page.getByRole("button", { name: "Detalle" }).first().click();
  await expect(page.getByText("Clase predicha").first()).toBeVisible();
  await expect(page.getByRole("link", { name: "Exportar CSV" })).toHaveAttribute("href", /\/api\/history\/export\.csv/);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Exportar CSV" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.csv$/);
});

test("administrador: barra completa, configuración, modelos, usuarios, perfiles y auditoría", async ({ page }) => {
  await login(page, ADMIN);
  const nav = sidebar(page);
  for (const item of ["Usuarios", "Perfiles", "Auditoría", "Modelos", "Configuración", "Estado del sistema"]) {
    await expect(nav.getByRole("link", { name: item })).toBeVisible();
  }
  await nav.getByRole("link", { name: "Configuración" }).click();
  await expect(page.getByText("lote_tamano_maximo_mb")).toBeVisible();
  await nav.getByRole("link", { name: "Modelos" }).click();
  await expect(page.getByRole("heading", { name: "Modelos activos" })).toBeVisible();
  await nav.getByRole("link", { name: "Usuarios" }).click();
  await expect(page.getByRole("cell", { name: ANALYST.username })).toBeVisible();
  await nav.getByRole("link", { name: "Perfiles" }).click();
  await expect(page.getByRole("cell", { name: /Auditor/ })).toBeVisible();
  await nav.getByRole("link", { name: "Auditoría" }).click();
  await expect(page.getByRole("cell", { name: "inicio sesion" }).first()).toBeVisible();
});

test("auditor: solo lectura, sin controles de modificación", async ({ page }) => {
  await login(page, AUDITOR);
  const nav = sidebar(page);
  await expect(nav.getByRole("link")).toHaveText([
    "Panel",
    "Alertas",
    "Historial",
    "Conjuntos de datos",
    "Entrenamientos",
    "Comparación",
    "Auditoría",
    "Estado del sistema",
  ]);
  await nav.getByRole("link", { name: "Historial" }).click();
  await page.getByRole("button", { name: "Detalle" }).first().click();
  await expect(page.getByRole("button", { name: "Guardar veredicto" })).toHaveCount(0);
  await nav.getByRole("link", { name: "Conjuntos de datos" }).click();
  await expect(page.getByText("Subir conjunto")).toHaveCount(0);
  await page.goto("/admin/usuarios");
  await expect(page.getByText("No tenés permiso para ver esta pantalla.")).toBeVisible();
});

test("cerrar sesión revoca la sesión", async ({ page }) => {
  await login(page, ANALYST);
  await page.getByRole("button", { name: "Cerrar sesión" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/panel");
  await expect(page).toHaveURL(/\/login$/);
});
