// The seeded Analista profile classifies on demand on the real stack (real active models and
// quantum worker): a test flow, a manual row and a batch (the committed example files, served by
// the app). Contract 5.0.0: the lab (datasets, trainings, comparison) is gone.
import { expect, test } from "@playwright/test";
import { ANALYST, login, navTo } from "./users";

test("analista: clasifica un flujo de prueba, una fila manual y un lote", async ({ page }) => {
  test.setTimeout(240_000);
  await login(page, ANALYST);

  // 1. Test flow: the three active models answer (the stack loaded them at startup).
  await navTo(page, "Clasificar");
  await page.getByRole("button", { name: /^Clasificar el flujo / }).first().click();
  let panel = page.getByRole("dialog", { name: /^Flujo de prueba #/ });
  for (const model of ["Random Forest", "XGBoost"]) {
    await expect(panel.getByRole("article", { name: `Resultado de ${model}` })).toBeVisible();
  }
  await expect(panel.getByText("Margen de decisión")).toBeVisible({ timeout: 60_000 }); // QSVC
  await page.keyboard.press("Escape");

  // 2. Manual row: the real attack flow of docs/ejemplos/fila_manual.csv, pasted as is.
  const row = await (await page.request.get("/ejemplos/fila_manual.csv")).text();
  expect(row.split("\n")[0].split(",")).toHaveLength(68);
  await page.getByRole("tab", { name: "Registro manual" }).click();
  await page.getByRole("radio", { name: "Fila CSV" }).click();
  await page.getByRole("textbox", { name: "Fila CSV" }).fill(row.trim());
  await page.getByRole("button", { name: "Clasificar" }).click();
  panel = page.getByRole("dialog").filter({ has: page.getByRole("article", { name: "Resultado de Random Forest" }) });
  await expect(panel.getByRole("article", { name: "Resultado de Random Forest" })).toBeVisible();
  await expect(panel.getByText("Margen de decisión")).toBeVisible({ timeout: 60_000 });
  await page.keyboard.press("Escape");

  // 3. Batch: the example file the "Descargar ejemplo" link serves (20 real test flows).
  await page.getByRole("tab", { name: "Lote CSV" }).click();
  const example = page.getByRole("link", { name: "Descargar ejemplo" });
  const csv = await (await page.request.get((await example.getAttribute("href"))!)).body();
  await page.getByLabel("Archivo CSV").setInputFiles({ name: "lote_binario_valido.csv", mimeType: "text/csv", buffer: csv });
  await page.getByRole("button", { name: "Clasificar lote" }).click();
  await expect(page.getByRole("heading", { name: "Lote «lote_binario_valido.csv»" })).toBeVisible();
  const facts = page.locator("dl.facts");
  await expect(facts).toContainText("Válidas20");
  await expect(facts).toContainText("Inválidas0");
});
