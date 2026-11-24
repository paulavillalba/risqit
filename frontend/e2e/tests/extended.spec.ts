// Extended scope (increment 6B screens): alerts, live simulation, system status, laboratory
// (upload with the pre-validation report, training and split comparison) and reports.
import { expect, test } from "@playwright/test";
import { ADMIN, ANALYST, AUDITOR, login, navTo, sidebar } from "./users";

/** Synthetic CSV (synthetic: true): two classes, 3 numeric attributes, a port and an IP. */
function syntheticCsv(rows = 20, seed = 1): string {
  let x = seed;
  const rnd = () => ((x = (x * 16807) % 2147483647) / 2147483647);
  const lines = ["ip_origen,dst_port,a,b,c,clase"];
  for (const [k, cls] of ["normal", "anomalo"].entries()) {
    for (let i = 0; i < rows; i++) {
      lines.push(`10.0.${k}.${i},${80 + i},${(k + rnd()).toFixed(4)},${(rnd() - k).toFixed(4)},${rnd().toFixed(4)},${cls}`);
    }
  }
  return lines.join("\n") + "\n";
}

test("simulación en vivo: inicia, muestra el feed y se detiene", async ({ page }) => {
  await login(page, ANALYST);
  await navTo(page, "Simulación en vivo");
  await page.getByLabel(/Tasa/).fill("10");
  await page.getByRole("button", { name: "Iniciar" }).click();
  await expect(page.getByText(/En curso/)).toBeVisible();
  const feed = page.getByRole("log", { name: "Feed de la simulación" });
  await expect(feed.locator(".line").first()).toBeVisible({ timeout: 20_000 });
  await expect(feed.locator(".line .ok, .line .alert").first()).toBeVisible(); // OK / ALERT status
  await page.getByRole("button", { name: "Detener" }).click();
  await expect(page.getByText(/Última simulación/)).toBeVisible();
});

test("alertas: lista, detalle, comentario y cierre con veredicto", async ({ page }) => {
  await login(page, ANALYST);
  await navTo(page, "Alertas");
  await page.getByLabel("Estado").selectOption("nueva");
  await page.getByRole("link", { name: /^Alerta \d+$/ }).first().click();
  await expect(page.getByRole("heading", { name: "Gestionar" })).toBeVisible();
  await page.getByLabel("Nuevo comentario").fill("Revisión sintética de la prueba e2e.");
  await page.getByRole("button", { name: "Comentar" }).click();
  await expect(page.getByText("Revisión sintética de la prueba e2e.").first()).toBeVisible();
  await page.getByRole("button", { name: "Cerrar como falso positivo" }).click();
  await expect(page.getByText("Falso positivo").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Reabrir" })).toBeVisible();
});

test("auditor: ve las alertas pero no puede gestionarlas", async ({ page }) => {
  await login(page, AUDITOR);
  await navTo(page, "Alertas");
  await page.getByRole("link", { name: /^Alerta \d+$/ }).first().click();
  await expect(page.getByRole("heading", { name: /Solicitud clasificada/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Gestionar" })).toHaveCount(0);
  await expect(page.getByLabel("Nuevo comentario")).toHaveCount(0);
});

test("estado del sistema: colas, trabajadores y modelos", async ({ page }) => {
  await login(page, ADMIN);
  await navTo(page, "Estado del sistema");
  await expect(page.getByRole("heading", { name: "Colas" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "cuantico" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Modelos activos cargados" })).toBeVisible();
});

test("laboratorio: límites, informe previo con puertos excluidos, confirmación, entrenamiento y comparación", async ({
  page,
  browserName,
}, testInfo) => {
  test.setTimeout(300_000);
  await login(page, ANALYST);
  await navTo(page, "Conjuntos de datos");
  await page.getByRole("link", { name: "Subir conjunto" }).click();
  await expect(page.getByText(/Tamaño máximo: \d+ MB/)).toBeVisible(); // before choosing the file
  const name = `sintético ${testInfo.project.name}`;
  await page.getByLabel("Nombre del conjunto").fill(name);
  await page.getByLabel("Archivo CSV").setInputFiles({
    name: "sintetico.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(syntheticCsv(20, browserName.length)),
  });
  const confirm = () => page.getByRole("button", { name: "Confirmar y guardar" });
  await page.getByRole("button", { name: /Analizar/ }).click();
  await expect(page.getByRole("heading", { name: "Informe previo" })).toBeVisible();
  const portRow = page.getByRole("row", { name: /dst_port/ });
  await expect(portRow).toContainText("Atajo: identifica el servicio, no el comportamiento");
  await expect(portRow).toContainText("Excluida");
  // Opt back in: re-analyzed automatically, the port becomes an attribute with a visible warning.
  await page.getByLabel("Incluir dst_port igualmente").check();
  await expect(page.getByText(/a pedido del analista/).first()).toBeVisible();
  await expect(page.getByRole("row", { name: /dst_port/ })).toContainText("Atributo");
  await expect(page.getByRole("row", { name: /ip_origen/ })).toContainText("Ley 25.326");
  await expect(confirm()).toBeEnabled();
  await confirm().click();
  await expect(page.getByRole("heading", { name: `Conjunto «${name}»` })).toBeVisible();
  // The opt-in is part of the stored record (ficha).
  await expect(page.getByText(/Se incluyen como atributos, a pedido del analista/)).toBeVisible();

  // Training of the 4 models (trainer service), then the split view.
  await page.getByRole("button", { name: "Entrenar los 4 modelos" }).click();
  await expect(page.getByRole("heading", { name: /^Entrenamiento \d+$/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Clásicos" })).toBeVisible({ timeout: 240_000 });
  await expect(page.getByRole("heading", { name: "Cuántico" })).toBeVisible();
  await expect(page.locator("h3", { hasText: "SVM clásico (control)" })).toBeVisible();
  await page.getByRole("button", { name: "Exportar", exact: true }).click();
  await expect(page.getByRole("menuitem", { name: "CSV (Excel)" })).toHaveAttribute("href", /export\.csv$/);
  await expect(page.getByRole("menuitem", { name: "PDF" })).toHaveAttribute("href", /export\.pdf$/);
  await page.keyboard.press("Escape");
});

test("vista imprimible: el CSS de impresión oculta la navegación", async ({ page }) => {
  await login(page, ANALYST);
  await page.goto("/historial");
  await page.emulateMedia({ media: "print" });
  await expect(sidebar(page)).toBeHidden();
  await expect(page.getByRole("heading", { name: "Historial de clasificaciones" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Vista imprimible" })).toBeHidden();
});
