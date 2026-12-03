import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toApiError } from "../api/client";
import { ScoreCell } from "../components/results";
import { DashboardPage } from "../pages/Dashboard";
import { TrainingDetailPage } from "../pages/Trainings";
import { ClassifyPage } from "../pages/Classify";
import { DatasetsPage, NewDatasetPage } from "../pages/Datasets";
import { AccountPage } from "../pages/Account";
import { HistoryPage } from "../pages/History";
import { Route, Routes } from "react-router";
import { mockApi, renderWith, reply, synthMe } from "./helpers";

// --- synthetic fixtures (synthetic: true; not experiment results) ------------------------------
const result = (model_type: string, predicted_class: string | null, state = "completado") => ({
  model_type,
  display_name: model_type.toUpperCase(),
  version: `${model_type}-synthetic`,
  state,
  predicted_class,
  score: predicted_class ? 0.5 : null,
  score_label: model_type === "qsvc" ? "Margen de decisión" : "Probabilidad (no calibrada)",
  time_ms: predicted_class ? 1 : null,
  error: null,
  attempts: 1,
});
const request = {
  request_id: 7,
  task: "binaria",
  origin: "prueba",
  requested_at: "2026-11-23T10:00:00Z",
  username: "synthetic-investigador",
  test_flow_id: 123,
  true_label: "Ataque",
  results: [result("rf", "Ataque"), result("xgb", "Benigno"), result("qsvc", "Ataque")],
  disagreement: true,
  features: null,
};
const limits = {
  max_mb: 50, min_attributes: 2, min_classes: 2, max_classes: 10, min_rows_per_class: 10, max_train_rows: 2000,
  max_classify_rows: 10000, retention_days: 30, max_training_minutes: 120,
  delimiters: ["coma"], header_required: true, personal_data_policy: "Política sintética.",
};
const report = (ok: boolean) => ({
  purpose: "entrenamiento", raw_sha256: "a".repeat(64), size_bytes: 10, encoding: "UTF-8", delimiter: "coma",
  rows_raw: 30, columns_raw: 4,
  columns: [
    { name: "a", role: "atributo", reason: null, personal_data: null },
    { name: "Destination Port", role: "excluida", reason: "Atajo: identifica el servicio, no el comportamiento.", personal_data: null, port: true },
    { name: "clase", role: "etiqueta", reason: null, personal_data: null },
  ],
  label_options: [{ name: "clase", distinct_values: 2, suggested: true }], label_column: "clase", task: "binaria",
  classes: [], cleaning: [], constant_columns_removed: [], attributes: ["a"], rows_final: 30, subsample: null,
  components: 2, estimate: [], estimate_note: null, ports_kept: [] as string[],
  checklist: [
    { item: "CSV legible", ok: true, reason: null },
    { item: "Atributos suficientes", ok, reason: ok ? null : "Hay 1 atributo; el mínimo es 2." },
  ],
  ok,
});

test("el margen de decisión aclara que no es una probabilidad", async () => {
  renderWith(<ScoreCell score={-0.42} label="Margen de decisión" />);
  fireEvent.mouseEnter(screen.getByText("Margen de decisión"));
  expect((await screen.findByRole("tooltip")).textContent).toMatch(/No es una probabilidad/);
});

test("los errores de la API se traducen con el atributo que falla", () => {
  const e = toApiError(422, { detail: { message: "La fila no es válida.", errors: [{ attribute: "Flow Duration", problem: "no es numérico" }] } });
  expect(e.message).toBe("La fila no es válida.");
  expect(e.problems[0].attribute).toBe("Flow Duration");
});

const ATTRS = { task: "binaria", features: ["Flow Duration", "Total Fwd Packets", "Fwd PSH Flags"] };

test("clasificación manual: el formulario indica qué atributo falla, sin llamar a la API", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Investigador"),
    "GET /api/test-flows": { items: [], total: 0, page: 1, page_size: 10 },
    "GET /api/classify/attributes": ATTRS,
  });
  renderWith(<ClassifyPage />);
  await userEvent.click(await screen.findByRole("tab", { name: "Registro manual" }));
  await userEvent.type(await screen.findByLabelText("Flow Duration"), "x");
  await userEvent.type(screen.getByLabelText("Total Fwd Packets"), "3,5");
  await userEvent.click(screen.getByRole("button", { name: "Clasificar" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Flow Duration");
  expect(alert.textContent).toContain("no es un número");
  expect(alert.textContent).toContain("Fwd PSH Flags");
  expect(alert.textContent).not.toContain("Total Fwd Packets"); // a decimal comma is accepted
  expect(screen.getByLabelText("Flow Duration").getAttribute("aria-invalid")).toBe("true");
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  // Groups: the attributes are shown under readable headings.
  expect(screen.getByRole("group", { name: "Banderas TCP" })).toBeTruthy();
});

test("clasificación manual: una fila CSV inválida muestra el atributo que indica la API", async () => {
  mockApi({
    "GET /api/auth/me": synthMe("Investigador"),
    "GET /api/test-flows": { items: [], total: 0, page: 1, page_size: 10 },
    "GET /api/classify/attributes": ATTRS,
    "POST /api/classify/manual": reply(422, {
      detail: { message: "La fila no es válida.", errors: [{ attribute: "Flow Duration", problem: "no es un número" }] },
    }),
  });
  renderWith(<ClassifyPage />);
  await userEvent.click(await screen.findByRole("tab", { name: "Registro manual" }));
  await userEvent.click(await screen.findByRole("radio", { name: "Fila CSV" }));
  await userEvent.type(screen.getByRole("textbox"), "x");
  await userEvent.click(screen.getByRole("button", { name: "Clasificar" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("Flow Duration");
});

test("clasificar un flujo de prueba abre el panel con la etiqueta real, los tres modelos y el QSVC procesando", async () => {
  const pending = { ...request, results: [result("rf", "Ataque"), result("xgb", "Ataque"), result("qsvc", null, "pendiente")], disagreement: false };
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Investigador"),
    "GET /api/test-flows": { items: [{ flow_id: 123, true_label: "Ataque", family: "DoS" }], total: 1, page: 1, page_size: 10 },
    "GET /api/test-flows/123": {
      flow_id: 123, true_label: "Ataque", family: "DoS", attributes_unavailable: null,
      attributes: [{ name: "Flow Duration", value: 1200 }, { name: "Fwd PSH Flags", value: 1 }],
    },
    "POST /api/classify/test-flow": pending,
    "GET /api/classifications/7": pending,
    "GET /api/classify/attributes": { task: "binaria", features: ["Flow Duration", "Fwd PSH Flags"] },
  });
  renderWith(<ClassifyPage />);
  await userEvent.click(await screen.findByRole("button", { name: "Clasificar el flujo 123" }));
  const panel = await screen.findByRole("dialog", { name: "Flujo de prueba #123" });
  expect(await within(panel).findByText("procesando…")).toBeTruthy();
  expect(within(panel).getByText("Etiqueta real:")).toBeTruthy();
  expect(within(panel).getAllByRole("article")).toHaveLength(3);
  expect(await within(panel).findByText("Flow Duration")).toBeTruthy();
  expect(calls.filter((c) => c.path === "/api/classify/test-flow")).toHaveLength(1);
  // Modify and reclassify: the attributes are copied into the manual form.
  await userEvent.click(within(panel).getByRole("button", { name: "Modificar y reclasificar" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(((await screen.findByLabelText("Flow Duration")) as HTMLInputElement).value).toBe("1200");
  expect(screen.getByText(/Valores copiados del flujo de prueba/)).toBeTruthy();
});

test.each([
  [false, true],
  [true, false],
])("confirmar un conjunto: checklist ok=%s → botón deshabilitado=%s", async (ok, disabled) => {
  mockApi({
    "GET /api/auth/me": synthMe("Investigador"),
    "GET /api/datasets/limits": limits,
    "POST /api/datasets/analyze": report(ok),
  });
  renderWith(<NewDatasetPage />);
  expect(await screen.findByText(/Tamaño máximo: 50 MB/)).toBeTruthy(); // limits visible before choosing
  await userEvent.type(screen.getByLabelText("Nombre del conjunto"), "sintético");
  const file = new File(["a,clase\n1,x\n"], "synthetic.csv", { type: "text/csv" });
  await userEvent.upload(screen.getByLabelText("Archivo CSV"), file);
  await userEvent.click(screen.getByRole("button", { name: /Analizar/ }));
  const confirm = await screen.findByRole("button", { name: "Confirmar y guardar" });
  expect((confirm as HTMLButtonElement).disabled).toBe(disabled);
  expect(screen.getByText(/Atajo: identifica el servicio/)).toBeTruthy();
});

test("confirmar reenvía el mismo archivo con la huella del análisis", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Investigador"),
    "GET /api/datasets/limits": limits,
    "POST /api/datasets/analyze": report(true),
    "POST /api/datasets": reply(201, { id: 9 }),
  });
  renderWith(<NewDatasetPage />);
  await userEvent.type(await screen.findByLabelText("Nombre del conjunto"), "sintético");
  await userEvent.upload(screen.getByLabelText("Archivo CSV"), new File(["a,clase\n1,x\n"], "s.csv", { type: "text/csv" }));
  await userEvent.click(screen.getByRole("button", { name: /Analizar/ }));
  await userEvent.click(await screen.findByRole("button", { name: "Confirmar y guardar" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/api/datasets")).toBe(true));
  const sent = calls.filter((c) => c.path.startsWith("/api/datasets") && c.method === "POST");
  // analysis (re-run with the suggested label) and confirmation: always the same file, picked once
  expect(sent.length).toBeGreaterThanOrEqual(2);
  expect(new Set(sent.map((c) => c.body))).toEqual(new Set(["a,clase\n1,x\n"]));
  expect(sent[sent.length - 1].path).toBe("/api/datasets");
  const url = (globalThis.fetch as unknown as { mock: { calls: [unknown][] } }).mock.calls
    .map((c) => (c[0] instanceof Request ? c[0].url : String(c[0])))
    .find((u) => u.includes("/api/datasets?"));
  expect(url).toContain(`raw_sha256=${"a".repeat(64)}`);
});

test("puertos: el analista puede volver a incluir una columna; se reanaliza y se ve la advertencia", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Investigador"),
    "GET /api/datasets/limits": limits,
    "POST /api/datasets/analyze": (url: URL) => {
      const kept = url.searchParams.getAll("keep_ports");
      return { body: { ...report(true), ports_kept: kept } };
    },
  });
  renderWith(<NewDatasetPage />);
  await userEvent.type(await screen.findByLabelText("Nombre del conjunto"), "sintético");
  await userEvent.upload(screen.getByLabelText("Archivo CSV"), new File(["a,clase\n1,x\n"], "s.csv", { type: "text/csv" }));
  await userEvent.click(screen.getByRole("button", { name: /Analizar/ }));
  expect(screen.queryByText(/a pedido del analista/)).toBeNull(); // excluded by default
  await userEvent.click(await screen.findByLabelText("Incluir Destination Port igualmente"));
  expect(await screen.findByText(/a pedido del analista/)).toBeTruthy();
  const last = (globalThis.fetch as unknown as { mock: { calls: [unknown][] } }).mock.calls
    .map((c) => (c[0] instanceof Request ? c[0].url : String(c[0])))
    .filter((u) => u.includes("/api/datasets/analyze"))
    .pop();
  expect(last).toContain("keep_ports=Destination+Port");
  expect(calls.length).toBeGreaterThan(0);
});

describe("replanteo 01/12: sin veredictos y Lector de solo lectura", () => {
  test("historial: sin veredicto ni exportación de retroalimentación", async () => {
    mockApi({
      "GET /api/auth/me": synthMe("Investigador"),
      "GET /api/history": { items: [request], total: 1, page: 1, page_size: 20 },
    });
    renderWith(<HistoryPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Detalle" }));
    expect(screen.getByText("Los modelos no coinciden en la clase predicha.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Guardar veredicto" })).toBeNull();
    expect(screen.queryByText(/Retroalimentación/)).toBeNull();
    expect(screen.queryByText(/veredicto/i)).toBeNull();
  });

  test("conjuntos: quien ve todos pero no gestiona no tiene botón para subir", async () => {
    const me = { ...synthMe("Lector"), permissions: ["ver_laboratorio", "ver_todos_los_conjuntos"] };
    mockApi({ "GET /api/auth/me": me, "GET /api/datasets": [] });
    renderWith(<DatasetsPage />);
    expect(await screen.findByText(/Ves los conjuntos de todos los usuarios/)).toBeTruthy();
    expect(screen.queryByText("Subir conjunto")).toBeNull();
  });

  test("entrenamiento ajeno: el Lector no tiene enlace al conjunto ni puede clasificar", async () => {
    mockApi({
      "GET /api/auth/me": synthMe("Lector"),
      "GET /api/trainings/5": { ...TRAINING, classical: [], quantum: [] },
    });
    renderWith(
      <Routes>
        <Route path="/laboratorio/entrenamientos/:id" element={<TrainingDetailPage />} />
      </Routes>,
      { path: "/laboratorio/entrenamientos/5" },
    );
    expect(await screen.findByText("conjunto sintético")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "conjunto sintético" })).toBeNull();
    expect(screen.queryByText("Clasificar un conjunto con estos modelos")).toBeNull();
  });
});

// Synthetic training results (synthetic: true; not experiment results).
const TRAINING = {
  id: 5, name: "Prueba sintética A", dataset_id: 9, dataset_name: "conjunto sintético", task: "binaria",
  state: "completado", attempts: 1, error: null, created_at: "2026-12-01T10:00:00Z",
  started_at: "2026-12-01T10:00:01Z", finished_at: "2026-12-01T10:01:00Z", user: "synthetic-otra", user_id: 7,
};
const cvModel = (model_type: string, f1: number) => ({
  model_type, display_name: model_type.toUpperCase(), role: model_type === "svm" ? "control" : "compared",
  hyperparameters: { synthetic: 1 }, cv_folds: 5,
  cv: { f1_macro: { mean: f1, std: 0.01 }, accuracy: { mean: f1, std: 0.02 } },
  cv_per_class: { normal: { f1: { mean: f1, std: 0.01 } }, anomalo: { f1: { mean: f1, std: 0.01 } } },
  cv_search_s: 2, cv_kernel_s: null, train_s: 0.5, total_train_s: 2.5, qubits: model_type === "qsvc" ? 3 : null,
  flags: {}, deleted: false,
});
const testModel = (model_type: string, f1: number) => ({
  model_type, display_name: model_type.toUpperCase(), role: model_type === "svm" ? "control" : "compared",
  counts: { normal: 10, anomalo: 10 }, time_per_flow_ms: 0.1, f1_macro: f1, precision_macro: f1, recall_macro: f1,
  per_class: { anomalo: { precision: f1, recall: f1, f1 }, normal: { precision: f1, recall: f1, f1 } },
  confusion_matrix: { labels: ["anomalo", "normal"], matrix: [[9, 1], [1, 9]] },
});

describe("panel: selector de experimento (replanteo 01/12)", () => {
  const base = {
    "GET /api/metrics/conditions": [],
    "GET /api/config/active": [],
    "GET /api/trainings": [TRAINING, { ...TRAINING, id: 6, state: "en_proceso" }],
  };

  test("el Lector elige un entrenamiento ajeno y ve CV, prueba y matriz de confusión", async () => {
    mockApi({
      ...base,
      "GET /api/auth/me": synthMe("Lector"),
      "GET /api/trainings/5/results": {
        ...TRAINING,
        models: [cvModel("rf", 0.91), cvModel("xgb", 0.9), cvModel("qsvc", 0.8), cvModel("svm", 0.85)],
        test: {
          id: 11, training_id: 5, dataset_id: 12, dataset_name: "prueba sintética", state: "completado", attempts: 1,
          error: null, created_at: "2026-12-01T11:00:00Z", finished_at: "2026-12-01T11:00:05Z", deleted: false,
          user: "synthetic-otra", rows: 20, labeled: true, rows_with_unknown_label: 0, disagreements: 2,
          classical: [testModel("rf", 0.95), testModel("xgb", 0.9), testModel("svm", 0.85)],
          quantum: [testModel("qsvc", 0.75)],
        },
        labeled_classifications: 1,
      },
    });
    renderWith(<DashboardPage />);
    const select = await screen.findByLabelText("Experimento");
    await within(select).findByRole("option", { name: /Prueba sintética A/ });
    const options = within(select).getAllByRole("option").map((o) => o.textContent);
    // only finished trainings, by name, with their owner (the Lector sees everyone's)
    expect(options).toEqual(["Experimento de referencia (tesis)", "Prueba sintética A · synthetic-otra"]);
    await userEvent.selectOptions(select, "5");
    const table = await screen.findByRole("table", { name: "Comparación de modelos del entrenamiento" });
    const rf = within(table).getAllByRole("row")[1];
    expect(within(rf).getAllByText("0,910 ± 0,010").length).toBeGreaterThan(0); // RF F1 macro (CV)
    expect(within(rf).getByText("0,950")).toBeTruthy(); // RF F1 macro (prueba)
    expect(screen.getByRole("table", { name: "Matriz de confusión de RF" })).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Datos del entrenamiento" })).getByText("synthetic-otra")).toBeTruthy();
    expect(screen.getByText("Hiperparámetros elegidos")).toBeTruthy();
  });

  test("sin conjunto etiquetado clasificado no hay métricas de prueba y se explica", async () => {
    mockApi({
      ...base,
      "GET /api/auth/me": synthMe("Investigador"),
      "GET /api/trainings/5/results": {
        ...TRAINING,
        models: [cvModel("rf", 0.91), cvModel("xgb", 0.9), cvModel("qsvc", 0.8), cvModel("svm", 0.85)],
        test: null,
        labeled_classifications: 0,
      },
    });
    renderWith(<DashboardPage />);
    const select = await screen.findByLabelText("Experimento");
    await within(select).findByRole("option", { name: /Prueba sintética A/ });
    // an Investigador sees only their own trainings: no owner in the option, no "Usuario" filter
    expect(within(select).getAllByRole("option").map((o) => o.textContent)).toContain("Prueba sintética A");
    expect(screen.queryByLabelText("Usuario")).toBeNull();
    await userEvent.selectOptions(select, "5");
    expect(await screen.findByText(/No se clasificó ningún conjunto etiquetado/)).toBeTruthy();
    expect(screen.queryByRole("table", { name: /Matriz de confusión/ })).toBeNull();
    expect(screen.getByText("F1 por clase (CV)")).toBeTruthy();
  });
});

test("historial: las tarjetas usan los conteos exactos y «Solo desacuerdos» filtra en el servidor", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Investigador"),
    "GET /api/history": { items: [request], total: 1, page: 1, page_size: 20 },
    "GET /api/history/summary": { total: 1248, known_label: 1102, disagreements: 74, pending_qsvc: 2 },
  });
  renderWith(<HistoryPage />);
  expect(await screen.findByText("1.248")).toBeTruthy();
  expect(screen.getByText("1.102")).toBeTruthy();
  expect(screen.getByText("74")).toBeTruthy();
  expect(screen.getByText("5,9 % del total")).toBeTruthy();
  await userEvent.selectOptions(screen.getByLabelText("Mostrar"), "si");
  await userEvent.click(screen.getByRole("button", { name: "Aplicar filtros" }));
  await waitFor(() =>
    expect(calls.some((c) => c.path === "/api/history/summary" && c.query?.includes("disagreement=true"))).toBe(true),
  );
  expect(calls.some((c) => c.path === "/api/history" && c.query?.includes("disagreement=true"))).toBe(true);
  expect(screen.getByRole("button", { name: "Quitar filtro Solo desacuerdos" })).toBeTruthy();
});

test("mi cuenta: guardar el nombre y el correo los manda a la API y actualiza el usuario", async () => {
  const me = { ...synthMe("Investigador"), full_name: null, email: null };
  const calls = mockApi({
    "GET /api/auth/me": me,
    "PATCH /api/auth/me": (_u: URL, init: { body: unknown }) => ({ body: { ...me, ...(init.body as object) } }),
  });
  renderWith(<AccountPage />);
  await userEvent.type(await screen.findByLabelText("Nombre(s)"), "Ana");
  await userEvent.type(screen.getByLabelText("Apellido(s)"), "Sintética");
  await userEvent.type(screen.getByLabelText(/^Correo/), "ana@ejemplo.test");
  await userEvent.click(screen.getByRole("button", { name: "Guardar datos" }));
  expect(await screen.findByText("Datos guardados.")).toBeTruthy();
  expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ given_names: "Ana", surnames: "Sintética", email: "ana@ejemplo.test" });
});
