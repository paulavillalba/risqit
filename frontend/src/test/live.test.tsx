// Item 11: live prequential evaluation. Every value here is synthetic (synthetic: true).
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import { LiveEvaluationCard } from "../components/LiveEvaluation";
import { mockApi, renderWith, synthMe } from "./helpers";

const point = (index: number, f1: number) => ({ index, at: `2026-12-09T10:00:0${index}Z`, f1_macro: f1, accuracy: f1, n: index });
const LIVE = {
  window: 1000,
  flows: 3,
  series: [
    { model_type: "xgb", points: [point(1, 1), point(2, 0.5), point(3, 0.667)] },
    { model_type: "rf", points: [point(1, 0), point(2, 0.5), point(3, 0.8)] },
  ],
  markers: [{ at: "2026-12-09T10:00:02Z", model_type: "rf", version: "rf-multiclass_n2000_p50-reentrenamiento4", rollback: false }],
};

test("evaluación en vivo: ventana elegible, última ventana como tabla, cambios de modelo y el aviso de la etiqueta", async () => {
  const calls = mockApi({ "GET /api/auth/me": synthMe("Auditor"), "GET /api/live-evaluation": LIVE });
  renderWith(<LiveEvaluationCard />);
  expect(await screen.findByRole("heading", { name: "Evaluación en vivo (simulación)" })).toBeTruthy();
  expect(screen.getByText(/se usa/).textContent).toMatch(/solo/);
  const last = await screen.findByRole("table", { name: "Evaluación en vivo: última ventana", hidden: true });
  const rows = within(last).getAllByRole("row", { hidden: true });
  expect(rows[1].textContent).toContain("Random Forest"); // fixed order: RF, XGBoost, QSVC
  expect(rows[1].textContent).toContain("0,800");
  const changes = screen.getByRole("table", { name: "Cambios de modelo activo", hidden: true });
  expect(within(changes).getByText("Activación")).toBeTruthy();
  await userEvent.selectOptions(screen.getByLabelText("Ventana"), "500");
  expect(calls.some((c) => c.path === "/api/live-evaluation" && c.query?.includes("window=500"))).toBe(true);
});

test("sin flujos evaluados todavía", async () => {
  mockApi({ "GET /api/auth/me": synthMe("Auditor"), "GET /api/live-evaluation": { window: 1000, flows: 0, series: [], markers: [] } });
  renderWith(<LiveEvaluationCard />);
  expect(await screen.findByText("No hay datos para mostrar.")).toBeTruthy();
});
