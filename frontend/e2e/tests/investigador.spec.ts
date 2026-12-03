// Testing round of 25/11, item 7 (updated by the replanteo of 01/12): the seeded Investigador
// profile end to end on the real stack (real active models, quantum worker and trainer): classify
// a test flow, a manual row and a batch (the committed example files, served by the app), upload
// datasets, train the 4 models, compare, and see the training in the Panel's experiment selector.
// The lab CSVs are synthetic (synthetic: true).
import { expect, test } from "@playwright/test";
import { ADMIN, RESEARCHER, login, navTo } from "./users";

function syntheticCsv(rows: number, seed: number, withLabel = true): string {
  let x = seed;
  const rnd = () => ((x = (x * 16807) % 2147483647) / 2147483647);
  const lines = [withLabel ? "a,b,c,clase" : "a,b,c"];
  for (const [k, cls] of ["normal", "anomalo"].entries()) {
    for (let i = 0; i < rows; i++) {
      const v = `${(k + rnd()).toFixed(4)},${(rnd() - k).toFixed(4)},${rnd().toFixed(4)}`;
      lines.push(withLabel ? `${v},${cls}` : v);
    }
  }
  return lines.join("\n") + "\n";
}

test("investigador: clasifica (flujo, fila y lote), sube conjuntos, entrena, compara y lo ve en el panel", async ({ page, browserName }, testInfo) => {
  test.setTimeout(420_000);
  await login(page, RESEARCHER);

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

  // 4. Experiments: a training dataset and a classification dataset (synthetic), train, classify, compare.
  const upload = async (name: string, purpose: "entrenamiento" | "clasificacion", body: string) => {
    await navTo(page, "Conjuntos de datos");
    await page.getByRole("link", { name: "Subir conjunto" }).click();
    await page.getByLabel("Nombre del conjunto").fill(name);
    await page.getByLabel("Propósito").selectOption(purpose);
    await page.getByLabel("Archivo CSV").setInputFiles({ name: "sintetico.csv", mimeType: "text/csv", buffer: Buffer.from(body) });
    await page.getByRole("button", { name: /Analizar/ }).click();
    await expect(page.getByRole("heading", { name: "Informe previo" })).toBeVisible();
    await page.getByRole("button", { name: "Confirmar y guardar" }).click();
    await expect(page.getByRole("heading", { name: `Conjunto «${name}»` })).toBeVisible();
  };
  const seed = browserName.length + 7;
  await upload(`investigador entrenamiento ${testInfo.project.name}`, "entrenamiento", syntheticCsv(20, seed));
  await page.getByRole("button", { name: "Entrenar los 4 modelos" }).click();
  // Contract 3.1.0: default name = dataset name + date.
  await expect(
    page.getByRole("heading", { name: new RegExp(`^investigador entrenamiento ${testInfo.project.name} · \\d{2}/\\d{2}/\\d{4}`) }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "Clásicos" })).toBeVisible({ timeout: 240_000 });
  const training = page.url();
  const target = `investigador clasificación ${testInfo.project.name}`;
  await upload(target, "clasificacion", syntheticCsv(10, seed + 1, false));
  await page.goto(training);
  const select = page.getByLabel("Conjunto de clasificación");
  const value = await select.locator("option", { hasText: target }).getAttribute("value");
  await select.selectOption(value!);
  await page.getByRole("button", { name: "Clasificar", exact: true }).click();
  await expect(page.getByRole("heading", { name: /^Comparación — clasificación \d+$/ })).toBeVisible();
  await expect(page.getByText("Desacuerdos entre modelos")).toBeVisible({ timeout: 120_000 });
  await navTo(page, "Comparación");
  await expect(page.getByRole("link", { name: /^Clasificación \d+$/ }).first()).toBeVisible();

  // 5. Panel: the training is one of the experiments to choose; the set classified had no label,
  // so there are CV results but no test metrics (and the screen says why).
  const trainingId = training.split("/").pop()!;
  await navTo(page, "Panel");
  const experiment = page.getByRole("combobox", { name: /^Experimento\b/ });
  await expect(experiment.locator("option").first()).toHaveText("Experimento de referencia (tesis)");
  await experiment.selectOption(trainingId);
  await expect(page.getByRole("table", { name: "Comparación de modelos del entrenamiento" })).toBeVisible();
  await expect(page.getByText(/No se clasificó ningún conjunto etiquetado/)).toBeVisible();
  await expect(page.getByText("Hiperparámetros elegidos")).toBeVisible();

  // 6. Contract 3.1.0: the owner renames the training; the name is what the Panel's search finds.
  const newName = trainingName(testInfo.project.name);
  await page.goto(training);
  await page.getByRole("button", { name: "Cambiar el nombre" }).click();
  const rename = page.getByRole("dialog", { name: "Cambiar el nombre" });
  await rename.getByLabel("Nombre del entrenamiento").fill(newName);
  await rename.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByRole("heading", { name: newName, exact: true })).toBeVisible();
  await navTo(page, "Panel");
  const options = experiment.locator("option");
  await page.getByLabel("Buscar entrenamientos por nombre").fill("no existe ningún entrenamiento así");
  await expect(options).toHaveCount(1); // the reference experiment is never filtered out
  await expect(options.first()).toHaveText("Experimento de referencia (tesis)");
  await page.getByLabel("Buscar entrenamientos por nombre").fill(newName.toUpperCase());
  await expect(options).toHaveCount(2);
  await expect(options.nth(1)).toHaveText(newName); // own trainings: no owner, no "Usuario" filter
  await expect(page.getByRole("combobox", { name: "Usuario", exact: true })).toHaveCount(0);
  await navTo(page, "Entrenamientos");
  await expect(page.getByRole("link", { name: newName })).toBeVisible();
});

function trainingName(project: string) {
  return `Experimento e2e ${project}`;
}

test("administrador: busca entrenamientos por nombre y filtra por usuario; la referencia va siempre primero", async ({ page }, testInfo) => {
  await login(page, ADMIN);
  await navTo(page, "Entrenamientos");
  const table = page.getByRole("table");
  const rows = table.getByRole("row");
  await expect(rows.nth(1)).toContainText("Experimento de referencia (tesis)");
  await page.getByRole("combobox", { name: "Usuario", exact: true }).selectOption({ label: RESEARCHER.username });
  await expect(table.getByRole("link", { name: trainingName(testInfo.project.name) })).toBeVisible();
  await page.getByLabel("Buscar entrenamientos por nombre").fill("no existe ningún entrenamiento así");
  await expect(page.getByText("Ningún entrenamiento coincide con la búsqueda.")).toBeVisible();
  await expect(rows).toHaveCount(2); // header + the reference experiment
  await expect(rows.nth(1)).toContainText("Experimento de referencia (tesis)");
  await page.getByLabel("Buscar entrenamientos por nombre").fill(trainingName(testInfo.project.name).toLowerCase());
  await expect(table.getByRole("link", { name: trainingName(testInfo.project.name) })).toBeVisible();
  // The administrator sees it with its owner, but only the owner can rename it.
  await table.getByRole("link", { name: trainingName(testInfo.project.name) }).click();
  await expect(page.getByRole("heading", { name: trainingName(testInfo.project.name), exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Cambiar el nombre" })).toHaveCount(0);
  // The Panel's selector has the same filters, with "Usuario" for whoever sees everyone's.
  await navTo(page, "Panel");
  await page.getByRole("combobox", { name: "Usuario", exact: true }).selectOption({ label: RESEARCHER.username });
  const experiment = page.getByRole("combobox", { name: /^Experimento\b/ });
  await expect(experiment.locator("option").first()).toHaveText("Experimento de referencia (tesis)");
  await expect(experiment.locator("option", { hasText: trainingName(testInfo.project.name) })).toHaveCount(1);
});
