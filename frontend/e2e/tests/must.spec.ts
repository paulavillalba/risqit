// Must functions of the specification in the three browsers: authentication and session,
// operations console and models' evaluation, classification (with the QSVC from the worker), validation, history, permissions.
import { expect, test } from "@playwright/test";
import { ADMIN, ANALYST, AUDITOR, expandNav, login, logout, navTo, sidebar } from "./users";

test("inicio de sesión fallido muestra un mensaje genérico", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Usuario").fill("e2e-nadie");
  await page.getByLabel("Contraseña", { exact: true }).fill("contraseña-incorrecta");
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/login$/);
});

test("sin sesión, cualquier pantalla redirige al inicio de sesión", async ({ page }) => {
  await page.goto("/historial");
  await expect(page).toHaveURL(/\/login$/);
});

test("evaluación de modelos: tabla de modelos, matriz de confusión y métricas por clase", async ({ page }) => {
  await login(page, ANALYST);
  await expect(page).toHaveURL(/\/panel$/);
  await expect(page.getByRole("heading", { name: "Panel de operaciones" })).toBeVisible();
  await navTo(page, "Evaluación de modelos");
  await expect(page.getByRole("heading", { name: "Evaluación de modelos" })).toBeVisible();
  const table = page.locator("table").first();
  for (const name of ["Random Forest", "XGBoost", "QSVC", "SVM clásico (control)"]) {
    await expect(table.getByText(name, { exact: false }).first()).toBeVisible();
  }
  await expect(page.getByRole("table", { name: /^Matriz de confusión/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Métricas por clase" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Parámetros de entrenamiento (manifiesto)" })).toBeVisible();
  await expect(page.getByText("Hiperparámetros elegidos")).toBeVisible();
  await page.getByLabel("Tarea").selectOption("multiclase");
  await expect(page.getByRole("table", { name: /^Matriz de confusión/ })).toContainText("PortScan");
  // Item 10: version 1 of each active model is the reference experiment; the Analyst only reads.
  await page.getByRole("tab", { name: "Evolución y evaluación en vivo" }).click();
  const evolution = page.getByRole("table", { name: "Evolución de los modelos" });
  await expect(evolution.getByText("Experimento de referencia").first()).toBeVisible();
  await expect(evolution.getByRole("button")).toHaveCount(0);
  // Item 11: live prequential evaluation; the dataset label is used only there.
  await expect(page.getByRole("heading", { name: "Evaluación en vivo (simulación)" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Ventana" })).toHaveValue("1000");
});

test("evaluación: curvas de F1 macro, mapa de calor (binaria) e importancia (solo RF y XGBoost)", async ({ page }) => {
  await login(page, ANALYST);
  await page.goto("/evaluacion");
  await expect(page.getByRole("heading", { name: "Curvas de F1 macro" })).toBeVisible();
  await expect(page.getByRole("img", { name: /F1 macro vs\. tamaño/ })).toBeVisible();
  await expect(page.getByRole("img", { name: /F1 macro vs\. proporción de ataque/ })).toBeVisible();
  // Heatmap: binary only, one table per model, 5 sizes × 4 proportions.
  const rfHeat = page.getByRole("table", { name: "Mapa de calor de Random Forest" });
  await expect(rfHeat.locator("tbody tr")).toHaveCount(5);
  await expect(rfHeat.locator("thead th")).toHaveCount(5);
  await expect(page.getByRole("table", { name: /Mapa de calor de SVM clásico/ })).toBeVisible();
  // Importance: the default selection is Random Forest → top 15 with the correlation note.
  await expect(page.getByRole("img", { name: "Importancia por permutación, top 15" })).toBeVisible();
  await expect(page.getByText(/atributos correlacionados se reparten la importancia/)).toBeVisible();
  const importance = page.locator("figure", { hasText: "Importancia por permutación: top 15" });
  await importance.getByText("Ver como tabla").click();
  await expect(importance.locator("details[open] tbody tr")).toHaveCount(15);
  // QSVC: no importance.
  await page.getByRole("row", { name: /QSVC/ }).getByRole("button", { name: "Ver" }).click();
  await expect(page.getByText("La importancia por permutación se calcula solo para Random Forest y XGBoost.")).toBeVisible();
  await expect(page.getByRole("img", { name: "Importancia por permutación, top 15" })).toHaveCount(0);
  // Multiclass: curves yes, heatmap no.
  await page.getByLabel("Tarea").selectOption("multiclase");
  await expect(page.getByRole("img", { name: /F1 macro vs\. tamaño/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Mapa de calor/ })).toHaveCount(0);
});

test("clasificar un flujo de prueba: panel con la etiqueta real, RF y XGBoost al instante, QSVC del trabajador", async ({ page }) => {
  await login(page, ANALYST);
  await navTo(page, "Clasificar");
  await page.getByRole("combobox", { name: /^Etiqueta real/ }).selectOption("Ataque");
  await page.getByRole("button", { name: /^Clasificar el flujo / }).first().click();
  // The click must have a visible effect: the result panel opens at once.
  const panel = page.getByRole("dialog", { name: /^Flujo de prueba #/ });
  await expect(panel).toBeVisible();
  await expect(panel.getByText("Etiqueta real:")).toBeVisible();
  await expect(panel.getByRole("article", { name: "Resultado de Random Forest" })).toContainText("Ataque");
  await expect(panel.getByText("Probabilidad (no calibrada)").first()).toBeVisible();
  // The QSVC answers from the quantum worker (polling); then its decision margin shows.
  await expect(panel.getByText("Margen de decisión")).toBeVisible({ timeout: 60_000 });
  await expect(panel.getByText("procesando…")).toHaveCount(0);
  await panel.getByText("Margen de decisión").hover();
  await expect(page.getByRole("tooltip")).toContainText("No es una probabilidad");
  await expect(panel.getByRole("heading", { name: "Tiempos entre llegadas (IAT)" })).toBeVisible(); // attributes
});

test("registro manual: la validación indica qué atributo falla", async ({ page }) => {
  await login(page, ANALYST);
  await page.goto("/clasificar");
  await page.getByRole("tab", { name: "Registro manual" }).click();
  await page.getByRole("radio", { name: "Fila CSV" }).click();
  await page.getByRole("textbox", { name: "Fila CSV" }).fill("Flow Duration,Total Fwd Packets\nabc,5");
  await page.getByRole("button", { name: "Clasificar" }).click();
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("La fila no es válida.");
  await expect(alert.getByRole("listitem").first()).toContainText(/^.+: .+$/); // "<atributo>: <problema>"
  await expect(alert).toContainText("falta el atributo");
});

test("historial: la clasificación aparece con su detalle y exportación", async ({ page }) => {
  await login(page, ANALYST);
  await navTo(page, "Historial");
  await expect(page.getByRole("heading", { name: "Historial de clasificaciones" })).toBeVisible();
  await page.getByRole("button", { name: "Detalle" }).first().click();
  await expect(page.getByText("Clase predicha").first()).toBeVisible();
  await page.getByRole("button", { name: "Exportar", exact: true }).click();
  await expect(page.getByRole("menuitem", { name: "CSV (Excel)" })).toHaveAttribute("href", /\/api\/history\/export\.csv/);
  await expect(page.getByRole("menuitem", { name: /Retroalimentación/ })).toHaveCount(0); // retired (01/12)
  const download = page.waitForEvent("download");
  await page.getByRole("menuitem", { name: "CSV (Excel)" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.csv$/);
});

test("administrador: barra completa, configuración, modelos, usuarios, perfiles y auditoría", async ({ page }) => {
  await login(page, ADMIN);
  const nav = sidebar(page);
  await expandNav(page);
  for (const item of ["Usuarios", "Perfiles", "Auditoría", "Modelos", "Configuración", "Estado del sistema"]) {
    await expect(nav.getByRole("link", { name: item, exact: true })).toBeVisible();
  }
  await navTo(page, "Configuración");
  await expect(page.getByText("lote_tamano_maximo_mb")).toBeVisible();
  await expect(page.getByText("simulacion_tasa_maxima")).toBeVisible(); // the sensor's maximum rate
  await expect(page.getByText("notificacion_severidad_minima")).toBeVisible();
  await expect(page.getByText("alerta_retencion_dias")).toBeVisible(); // item 12
  await expect(page.getByText("alerta_retencion_accion")).toBeVisible();
  await expect(page.getByText("entrenamientos_maximos_usuario")).toHaveCount(0); // retired with the lab
  await expect(page.getByText("registro_usuarios")).toHaveCount(0); // no self-registration
  await navTo(page, "Modelos");
  await expect(page.getByRole("heading", { name: "Modelos activos" })).toBeVisible();
  // Item 9: the throwaway stack has no retraining base and fewer than 20 verdicts.
  await expect(page.getByRole("heading", { name: "Reentrenamiento con veredictos" })).toBeVisible();
  await expect(page.getByText(/Se necesitan al menos 20 veredictos/)).toBeVisible();
  await expect(page.getByText(/make retrain-base/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Reentrenar" })).toBeDisabled();
  await navTo(page, "Usuarios");
  await expect(page.getByRole("cell", { name: ANALYST.username, exact: true })).toBeVisible();
  await navTo(page, "Perfiles");
  await expect(page.getByRole("cell", { name: /^Auditor/ }).first()).toBeVisible();
  await expect(page.getByRole("cell", { name: /^Analista/ }).first()).toBeVisible();
  await navTo(page, "Auditoría");
  await expect(page.getByRole("cell", { name: "inicio sesion" }).first()).toBeVisible();
});

test("auditor: solo lectura, sin controles de modificación", async ({ page }) => {
  await login(page, AUDITOR);
  const nav = sidebar(page);
  await expandNav(page);
  await expect(nav.getByRole("link")).toHaveText([
    "Panel de operaciones", "Alertas", "Evaluación de modelos", "Historial", "Auditoría", "Estado del sistema",
  ]);
  await expect(page.getByRole("button", { name: /Iniciar/ })).toHaveCount(0); // cannot start the sensor
  for (const path of ["/admin/usuarios", "/clasificar", "/admin/configuracion", "/admin/perfiles"]) {
    await page.goto(path);
    await expect(page.getByText("No tenés permiso para ver esta pantalla.")).toBeVisible();
  }
});

test("el logo de la barra lateral la contrae al riel y la vuelve a expandir", async ({ page }) => {
  await login(page, ANALYST);
  const nav = sidebar(page);
  const toggle = nav.getByRole("button", { name: "Mostrar u ocultar navegación" });
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(page.locator(".topbar img")).toHaveCount(0); // the brand is no longer in the top bar
  await toggle.hover();
  await expect(toggle.locator(".brand-tip")).toHaveText("Contraer menú");
  await toggle.click();
  await expect(page.locator(".sidebar-rail")).toBeVisible();
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(nav.getByRole("link", { name: "Panel de operaciones" })).toBeHidden(); // icon rail
  await expect(toggle.locator(".brand-tip")).toHaveText("Expandir menú");
  await toggle.focus();
  await page.keyboard.press("Enter"); // keyboard works too
  await expect(page.locator(".sidebar-expanded")).toBeVisible();
  await expect(nav.getByRole("link", { name: "Panel de operaciones" })).toBeVisible();
});

test("historial: el filtro «Solo desacuerdos» se aplica en el servidor", async ({ page }) => {
  await login(page, ANALYST);
  await navTo(page, "Historial");
  await page.getByRole("combobox", { name: /^Mostrar/ }).selectOption("si");
  const response = page.waitForResponse((r) => r.url().includes("/api/history/summary") && r.url().includes("disagreement=true"));
  await page.getByRole("button", { name: "Aplicar filtros" }).click();
  expect((await response).status()).toBe(200);
  await expect(page.getByRole("button", { name: "Quitar filtro Solo desacuerdos" })).toBeVisible();
  const rows = page.locator("tbody tr:not(.detail-row)");
  const n = await rows.count();
  for (let i = 0; i < n; i++) await expect(rows.nth(i)).toHaveClass(/disagree/);
});

test("cerrar sesión revoca la sesión", async ({ page }) => {
  await login(page, ANALYST);
  await logout(page);
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/panel");
  await expect(page).toHaveURL(/\/login$/);
});

test("evaluación (27/11): (i) en cada métrica con mouse y teclado, «Entrenamiento (total)» y opciones legibles en tema oscuro", async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem("risqit-theme", "dark"));
  await login(page, ANALYST);
  await page.goto("/evaluacion");
  const table = page.getByRole("table", { name: "Comparación de modelos" });
  await expect(table.getByRole("columnheader", { name: /Entrenamiento \(total\)/ })).toBeVisible();
  const exactitud = table.getByRole("button", { name: "Qué significa Exactitud" });
  await exactitud.hover();
  await expect(page.getByRole("tooltip")).toHaveText("Porcentaje del total de flujos que el modelo clasificó bien.");
  await page.mouse.move(0, 0);
  await table.getByRole("button", { name: "Qué significa Inferencia / flujo" }).focus();
  await expect(page.getByRole("tooltip")).toContainText("clasificar un solo flujo nuevo");
  // Native option lists take the option's own colors: never the same as the text.
  const colors = await page.getByLabel("Tarea").locator("option").first().evaluate((o) => {
    const s = getComputedStyle(o);
    return [s.backgroundColor, s.color];
  });
  expect(colors[0]).not.toBe(colors[1]);
  expect(colors[0]).not.toBe("rgba(0, 0, 0, 0)");
});
