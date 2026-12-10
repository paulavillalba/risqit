// Testing round of 25/11: the active models were not loaded (empty mount after a Docker/WSL
// restart). The reason must be visible in Modelos and Estado del sistema, and the test-flow list
// must end in an error, never in "Cargando…". All data are synthetic.
import { screen, within } from "@testing-library/react";
import { makeQueryClient } from "../App";
import { ClassifyPage } from "../pages/Classify";
import { ModelsPage } from "../pages/Models";
import { SystemStatusPage } from "../pages/SystemStatus";
import { mockApi, renderWith, reply, synthMe } from "./helpers";

const REASON = "El directorio de artefactos /artifacts está vacío (sintético): el montaje de ./artifacts no está disponible.";
const pairs = ["binaria", "multiclase"].flatMap((task) => ["rf", "xgb", "qsvc"].map((model_type) => ({ model_type, task })));

test("Modelos: aviso con el motivo, una sola vez para los seis modelos, y el motivo en cada fila", async () => {
  mockApi({
    "GET /api/auth/me": synthMe("Administrador"),
    "GET /api/config/active": pairs.map((p) => ({
      ...p, version: `${p.model_type}-synthetic`, display_name: p.model_type, size: 4000, attack_proportion: 0.2,
      loaded: false, unavailable_reason: REASON,
    })),
    "GET /api/models": [],
    "GET /api/retraining": {
      readiness: {
        min_verdicts: 20, verdicts: 0, verdict_flows: 0, condition: null, base_rows: null, estimate_classic_s: null,
        estimate_qsvc_s: null, can_start: false, reasons: ["Se necesitan al menos 20 veredictos (hay 0)."],
      },
      items: [],
    },
  });
  renderWith(<ModelsPage />);
  const alert = await screen.findByRole("alert");
  expect(within(alert).getByText("Ningún modelo activo está cargado")).toBeTruthy();
  expect(within(alert).getAllByText(REASON, { exact: false })).toHaveLength(1);
  expect(within(alert).getByText("RF binaria, XGBoost binaria, QSVC binaria, RF multiclase, XGBoost multiclase, QSVC multiclase")).toBeTruthy();
  expect(screen.getAllByText("No cargado")).toHaveLength(6);
});

test("Estado del sistema: aviso con el modelo que falta y su motivo; sin aviso si están todos", async () => {
  const models = pairs.map((p) => ({ ...p, version: "v-synthetic", loaded: true, reason: null as string | null }));
  models[1] = { ...models[1], loaded: false, reason: "xgb-binary-synthetic/model.joblib: el archivo no existe" };
  mockApi({
    "GET /api/auth/me": synthMe("Administrador"),
    "GET /api/system/status": {
      generated_at: "2026-11-25T10:00:00Z", queues: {}, workers: [], models, times_last_24h: [],
    },
  });
  renderWith(<SystemStatusPage />);
  const alert = await screen.findByRole("alert");
  expect(within(alert).getByText("1 de 6 modelos activos no están cargados")).toBeTruthy();
  expect(within(alert).getByText("XGBoost binaria")).toBeTruthy();
  expect(screen.getAllByText(/el archivo no existe/)).toHaveLength(2); // notice + row
});

test("analista: sin modelos activos, la lista de flujos de prueba termina en el error (no queda «Cargando…»)", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Analista"),
    "GET /api/test-flows": reply(503, { detail: "No hay modelo activo disponible para: rf, xgb, qsvc (binaria)." }),
  });
  renderWith(<ClassifyPage />, { client: makeQueryClient() }); // the app's real retry policy
  expect(await screen.findByText(/No hay modelo activo disponible/, {}, { timeout: 8000 })).toBeTruthy();
  expect(screen.queryByText("Cargando…")).toBeNull();
  expect(calls.filter((c) => c.path === "/api/test-flows")).toHaveLength(3); // 1 + 2 retries
}, 15000);
