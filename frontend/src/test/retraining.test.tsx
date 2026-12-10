// Item 9: retraining with the analysts' verdicts. Every value here is synthetic (synthetic: true):
// no experiment results.
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import { RetrainingCard } from "../components/Retraining";
import { mockApi, renderWith, synthMe } from "./helpers";

const readiness = (over: object = {}) => ({
  min_verdicts: 20, verdicts: 7, verdict_flows: 9, condition: "multiclass_n2000_p50", base_rows: 2000,
  estimate_classic_s: 90, estimate_qsvc_s: 5400, can_start: false,
  reasons: ["Se necesitan al menos 20 veredictos (hay 7)."], ...over,
});

const scores = (version: string, f1: number) => ({ version, f1_macro: f1, accuracy: 0.9, recall_macro: 0.8 });

const JOB = {
  id: 4, state: "completado", classic_only: true, verdicts: 21, verdict_flows: 30, base_rows: 2000,
  condition: "multiclass_n2000_p50", estimate_s: 90, error: null, username: "synthetic-admin",
  created_at: "2026-12-09T10:00:00Z", started_at: "2026-12-09T10:00:01Z", finished_at: "2026-12-09T10:01:00Z",
  models: [
    {
      model_type: "rf", display_name: "Random Forest", new: scores("rf-multiclass_n2000_p50-reentrenamiento4", 0.81),
      active: scores("rf-multiclass_n2000_p50-synthetic", 0.8), is_active: false, activated_at: null,
    },
  ],
};

test("sin 20 veredictos no se puede reentrenar y se dice por qué", async () => {
  mockApi({ "GET /api/auth/me": synthMe("Administrador"), "GET /api/retraining": { readiness: readiness(), items: [] } });
  renderWith(<RetrainingCard />);
  expect(await screen.findByText("Se necesitan al menos 20 veredictos (hay 7).")).toBeTruthy();
  expect((screen.getByRole("button", { name: /Reentrenar/ }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText("≈ 1 min 30 s")).toBeTruthy(); // classical only by default
});

test("lanza solo los clásicos y compara con el activo; el modelo nuevo se activa a mano", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Administrador"),
    "GET /api/retraining": { readiness: readiness({ verdicts: 21, can_start: true, reasons: [] }), items: [JOB] },
    "POST /api/retraining": JOB,
    "PUT /api/config/active": [],
  });
  renderWith(<RetrainingCard />);
  await userEvent.click(await screen.findByLabelText(/Solo los modelos/));
  expect(screen.getByText("≈ 90 min 0 s")).toBeTruthy(); // with the QSVC
  await userEvent.click(screen.getByLabelText(/Solo los modelos/));
  await userEvent.click(screen.getByRole("button", { name: /Reentrenar/ }));
  await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Reentrenar" }));
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ classic_only: true });

  const table = screen.getByRole("table", { name: "Comparación del reentrenamiento 4" });
  expect(within(table).getByText("+0,010")).toBeTruthy();
  expect(within(table).getByText("No activada")).toBeTruthy();
  await userEvent.click(within(table).getByRole("button", { name: "Activar" }));
  await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Activar" }));
  expect(calls.find((c) => c.method === "PUT")?.body).toEqual({
    model_type: "rf", task: "multiclase", version: "rf-multiclass_n2000_p50-reentrenamiento4",
  });
});

// Item 10: evolution of the models (synthetic values).
const EVOLUTION = [
  {
    model_type: "rf", display_name: "Random Forest", condition: "multiclass_n2000_p50",
    versions: [
      {
        number: 1, version: "rf-multiclass_n2000_p50-synthetic", retraining_id: null, verdicts: null, f1_macro: 0.8,
        accuracy: 0.9, registered_at: "2026-12-01T10:00:00Z", activated_at: "2026-12-01T10:00:00Z", active: false,
        artifact_verified: true,
      },
      {
        number: 2, version: "rf-multiclass_n2000_p50-reentrenamiento4", retraining_id: 4, verdicts: 21, f1_macro: 0.81,
        accuracy: 0.9, registered_at: "2026-12-09T10:00:00Z", activated_at: "2026-12-09T11:00:00Z", active: true,
        artifact_verified: true,
      },
      {
        number: 3, version: "rf-multiclass_n2000_p50-reentrenamiento5", retraining_id: 5, verdicts: 30, f1_macro: 0.79,
        accuracy: 0.88, registered_at: "2026-12-09T12:00:00Z", activated_at: null, active: false, artifact_verified: true,
      },
    ],
  },
];

test("evolución: el Auditor ve las versiones con su F1 macro y las no activadas, sin acciones", async () => {
  const { EvolutionCard } = await import("../components/Evolution");
  mockApi({ "GET /api/auth/me": synthMe("Auditor"), "GET /api/models/evolution": EVOLUTION });
  renderWith(<EvolutionCard />);
  const table = await screen.findByRole("table", { name: "Evolución de los modelos" });
  expect(within(table).getByText("Experimento de referencia")).toBeTruthy();
  expect(within(table).getByText("Reentrenamiento 5 (30 veredictos)")).toBeTruthy();
  expect(within(table).getByText("No activada")).toBeTruthy();
  expect(within(table).getByText("0,790")).toBeTruthy();
  expect(within(table).queryByRole("button")).toBeNull();
});

test("evolución: el administrador vuelve a la versión 1 (reversión)", async () => {
  const { EvolutionCard } = await import("../components/Evolution");
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Administrador"),
    "GET /api/models/evolution": EVOLUTION,
    "PUT /api/config/active": [],
  });
  renderWith(<EvolutionCard />);
  await userEvent.click(await screen.findByRole("button", { name: "Volver a esta versión" }));
  const dialog = screen.getByRole("alertdialog");
  expect(within(dialog).getByText(/como reversión/)).toBeTruthy();
  await userEvent.click(within(dialog).getByRole("button", { name: "Volver a esta versión" }));
  expect(calls.find((c) => c.method === "PUT")?.body).toEqual({
    model_type: "rf", task: "multiclase", version: "rf-multiclass_n2000_p50-synthetic",
  });
  expect(screen.getByRole("button", { name: "Activar" })).toBeTruthy(); // v3, never activated
});
