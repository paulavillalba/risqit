// Design preview captures (not the thesis screenshots): `make preview`. Skipped unless PREVIEW=1.
// Panel, Historial, Alertas, Simulación en vivo and Comparación, light and dark, 1440 × 900.
// The lab comparison uses a SYNTHETIC dataset (synthetic: true), created here through the API.
import { expect, test, type Page } from "@playwright/test";
import { ANALYST, login } from "./users";

test.skip(!process.env.PREVIEW, "solo con PREVIEW=1 (make preview)");
test.use({ viewport: { width: 1440, height: 900 } });

function syntheticCsv(rows: number, seed: number, label = true): string {
  let x = seed;
  const rnd = () => ((x = (x * 16807) % 2147483647) / 2147483647);
  const lines = [label ? "a,b,c,d,clase" : "a,b,c,d"];
  for (const [k, cls] of ["normal", "anomalo"].entries())
    for (let i = 0; i < rows; i++) {
      const v = [k + rnd() * 1.4, rnd() - k * 0.8, rnd(), rnd() * (k + 1)].map((n) => n.toFixed(4));
      lines.push([...v, ...(label ? [cls] : [])].join(","));
    }
  return lines.join("\n") + "\n";
}

async function upload(page: Page, csv: string, purpose: string, name: string) {
  const sha = await page.evaluate(async (text) => {
    const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
  }, csv);
  const q = new URLSearchParams({ purpose, name, raw_sha256: sha, label_column: "clase" });
  const r = await page.request.post(`/api/datasets?${q}`, {
    data: csv,
    headers: { "Content-Type": "text/csv", Origin: new URL(page.url()).origin },
  });
  expect(r.status(), await r.text()).toBe(201);
  return (await r.json()).id as number;
}

async function waitDone(page: Page, url: string) {
  await expect
    .poll(async () => (await (await page.request.get(url)).json()).state, { timeout: 240_000, intervals: [2000] })
    .toBe("completado");
}

async function both(page: Page, name: string) {
  await page.waitForTimeout(1200);
  await page.screenshot({ path: `preview/${name}-claro.png`, fullPage: true });
  await page.getByRole("button", { name: "Cambiar a tema oscuro" }).click();
  await page.waitForTimeout(600);
  await page.screenshot({ path: `preview/${name}-oscuro.png`, fullPage: true });
  await page.getByRole("button", { name: "Cambiar a tema claro" }).click();
}

test("capturas de vista previa del diseño", async ({ page }) => {
  test.setTimeout(420_000);
  await login(page, ANALYST);
  const origin = new URL(page.url()).origin;
  const headers = { Origin: origin };

  // Some traffic first: a short simulation fills history and alerts.
  await page.request.post("/api/simulation/start", { data: { task: "binaria", rate: 20 }, headers });
  await page.waitForTimeout(6000);

  await page.goto("/panel");
  await expect(page.getByRole("table", { name: "Matriz de confusión" })).toBeVisible();
  await both(page, "panel");

  await page.goto("/simulacion");
  await expect(page.getByRole("log", { name: "Feed de la simulación" }).locator(".line").first()).toBeVisible();
  await both(page, "simulacion");
  await page.request.post("/api/simulation/stop", { headers });

  await page.goto("/historial");
  await expect(page.getByRole("button", { name: "Detalle" }).first()).toBeVisible();
  await both(page, "historial");

  await page.goto("/alertas");
  await expect(page.getByRole("link", { name: /^Alerta \d+$/ }).first()).toBeVisible();
  await both(page, "alertas");

  // Lab: synthetic training set → 4 models → synthetic labeled set → split comparison.
  const train = await upload(page, syntheticCsv(60, 7), "entrenamiento", "Sintético · vista previa");
  const t = await (await page.request.post("/api/trainings", { data: { dataset_id: train }, headers })).json();
  await waitDone(page, `/api/trainings/${t.id}`);
  const cls = await upload(page, syntheticCsv(40, 11), "clasificacion", "Sintético · a clasificar");
  const j = await (
    await page.request.post("/api/dataset-classifications", { data: { training_id: t.id, dataset_id: cls }, headers })
  ).json();
  await expect
    .poll(async () => (await (await page.request.get("/api/dataset-classifications")).json()).find((x: { id: number }) => x.id === j.id)?.state, {
      timeout: 240_000,
      intervals: [2000],
    })
    .toBe("completado");
  await page.goto(`/laboratorio/comparacion/${j.id}`);
  await expect(page.getByRole("heading", { name: "Cuántico" })).toBeVisible();
  await both(page, "comparacion");
});
