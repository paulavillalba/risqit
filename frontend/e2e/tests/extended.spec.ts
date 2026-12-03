// Extended scope (increment 6B screens, updated by the replanteo of 01/12): read-only Lector,
// retired alerts and simulation, system status, experiments (upload with the pre-validation
// report, training and split comparison) and reports.
import { expect, test } from "@playwright/test";
import { ADMIN, RESEARCHER, READER, login, navTo, sidebar } from "./users";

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

test("lector: solo lectura de experimentos, sin conjuntos de datos ni acciones", async ({ page }) => {
  await login(page, READER);
  const nav = sidebar(page);
  await expect(nav.getByRole("button", { name: "Experimentos" })).toBeVisible();
  for (const hidden of ["Conjuntos de datos", "Clasificar", "Historial", "Auditoría", "Estado del sistema"]) {
    await expect(nav.getByRole("link", { name: hidden, exact: true })).toHaveCount(0);
  }
  await navTo(page, "Entrenamientos");
  await expect(page.getByRole("heading", { name: "Entrenamientos" })).toBeVisible();
  await navTo(page, "Panel");
  await expect(page.getByRole("combobox", { name: /^Experimento\b/ }).locator("option").first()).toHaveText("Experimento de referencia (tesis)");
  // the API agrees: no datasets, no training, no classification
  expect((await page.request.get("/api/datasets")).status()).toBe(200);
  expect(await (await page.request.get("/api/datasets")).json()).toEqual([]);
  const origin = new URL(page.url()).origin;
  const train = await page.request.post("/api/trainings", { data: { dataset_id: 1 }, headers: { Origin: origin } });
  expect(train.status()).toBe(403);
});

test("sin alertas ni simulación: las rutas retiradas no existen", async ({ page }) => {
  await login(page, ADMIN);
  for (const path of ["/alertas", "/simulacion"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: "Página no encontrada" })).toBeVisible();
  }
  expect((await page.request.get("/api/alerts")).status()).toBe(404);
  expect((await page.request.get("/api/simulation")).status()).toBe(404);
});

test("estado del sistema: colas, trabajadores y modelos", async ({ page }) => {
  await login(page, ADMIN);
  await navTo(page, "Estado del sistema");
  await expect(page.getByRole("heading", { name: "Colas" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "cuantico" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Modelos activos cargados" })).toBeVisible();
});

test("experimentos: límites, informe previo con puertos excluidos, confirmación, entrenamiento y comparación", async ({
  page,
  browserName,
}, testInfo) => {
  test.setTimeout(300_000);
  await login(page, RESEARCHER);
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
  // Contract 3.1.0: the training is named after its dataset and the date until its owner renames it.
  await expect(page.getByRole("heading", { name: new RegExp(`^${name} · \\d{2}/\\d{2}/\\d{4} \\d{2}:\\d{2}$`) })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Clásicos" })).toBeVisible({ timeout: 240_000 });
  await expect(page.getByRole("heading", { name: "Cuántico" })).toBeVisible();
  await expect(page.locator("h3", { hasText: "SVM clásico (control)" })).toBeVisible();
  await page.getByRole("button", { name: "Exportar", exact: true }).click();
  await expect(page.getByRole("menuitem", { name: "CSV (Excel)" })).toHaveAttribute("href", /export\.csv$/);
  await expect(page.getByRole("menuitem", { name: "PDF" })).toHaveAttribute("href", /export\.pdf$/);
  await page.keyboard.press("Escape");
});

test("vista imprimible: el CSS de impresión oculta la navegación", async ({ page }) => {
  await login(page, RESEARCHER);
  await page.goto("/historial");
  await page.emulateMedia({ media: "print" });
  await expect(sidebar(page)).toBeHidden();
  await expect(page.getByRole("heading", { name: "Historial de clasificaciones" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Vista imprimible" })).toBeHidden();
});
