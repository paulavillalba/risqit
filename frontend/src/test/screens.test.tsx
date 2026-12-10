import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toApiError } from "../api/client";
import { ScoreCell } from "../components/results";
import { ClassifyPage } from "../pages/Classify";
import { AccountPage } from "../pages/Account";
import { HistoryPage } from "../pages/History";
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
  username: "synthetic-analista",
  test_flow_id: 123,
  true_label: "Ataque",
  results: [result("rf", "Ataque"), result("xgb", "Benigno"), result("qsvc", "Ataque")],
  disagreement: true,
  features: null,
};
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
    "GET /api/auth/me": synthMe("Analista"),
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
    "GET /api/auth/me": synthMe("Analista"),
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
    "GET /api/auth/me": synthMe("Analista"),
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
describe("historial sin veredicto (los veredictos están en las alertas)", () => {
  test("historial: sin veredicto ni exportación de retroalimentación", async () => {
    mockApi({
      "GET /api/auth/me": synthMe("Analista"),
      "GET /api/history": { items: [request], total: 1, page: 1, page_size: 20 },
    });
    renderWith(<HistoryPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Detalle" }));
    expect(screen.getByText("Los modelos no coinciden en la clase predicha.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Guardar veredicto" })).toBeNull();
    expect(screen.queryByText(/Retroalimentación/)).toBeNull();
    expect(screen.queryByText(/veredicto/i)).toBeNull();
  });

});

test("historial: las tarjetas usan los conteos exactos y «Solo desacuerdos» filtra en el servidor", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Analista"),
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
  const me = { ...synthMe("Analista"), full_name: null, email: null };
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
