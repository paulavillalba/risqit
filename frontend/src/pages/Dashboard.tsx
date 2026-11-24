import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { api, call, type Schemas } from "../api/client";
import { F1Curves, Heatmap, ImportanceChart } from "../components/charts";
import { ModelParams } from "../components/ModelParams";
import { ConfusionMatrix } from "../components/results";
import { Field, PageHeader, PrintButton, QueryState } from "../components/ui";
import { MODEL_COLOR } from "../lib/colors";
import { int, meanSd, num, pct, seconds, TASK_LABEL } from "../lib/format";

type Task = Schemas["Task"];
const TICKS = [0, 0.2, 0.4, 0.6, 0.8, 1];

export function DashboardPage() {
  const [task, setTask] = useState<Task>("binaria");
  const [condition, setCondition] = useState<string>("");
  const [avg, setAvg] = useState<"macro" | "micro">("macro");
  const [selected, setSelected] = useState<string | null>(null);

  const conditions = useQuery({
    queryKey: ["conditions", task],
    queryFn: () => call(api.GET("/api/metrics/conditions", { params: { query: { task } } })),
  });
  const active = useQuery({ queryKey: ["active"], queryFn: () => call(api.GET("/api/config/active")) });

  // Default condition: the active models' condition for this task, else the first one.
  useEffect(() => {
    if (!conditions.data?.length || active.isPending) return;
    if (conditions.data.some((c) => c.condition === condition)) return;
    const act = active.data?.find((a) => a.task === task && a.size);
    const match = act && conditions.data.find((c) => c.size === act.size && c.attack_proportion === act.attack_proportion);
    setCondition((match ?? conditions.data[0]).condition);
  }, [conditions.data, active.data, active.isPending, task, condition]);

  const cond = conditions.data?.find((c) => c.condition === condition);
  const summary = useQuery({
    queryKey: ["summary", task, cond?.size, cond?.attack_proportion, avg],
    enabled: !!cond,
    queryFn: () =>
      call(
        api.GET("/api/metrics/summary", {
          params: { query: { task, size: cond!.size, prop: cond!.attack_proportion, avg } },
        }),
      ),
  });
  useEffect(() => {
    const rows = summary.data?.rows;
    if (rows?.length && !rows.some((r) => r.model.version === selected)) setSelected(rows[0].model.version);
  }, [summary.data, selected]);

  return (
    <>
      <PageHeader title="Panel del experimento">
        <PrintButton />
      </PageHeader>
      <p className="muted">
        Resultados del protocolo experimental sobre CIC-IDS2017 (conjunto de prueba común de 10.000 flujos). Los modelos
        entrenados en el laboratorio no aparecen acá.
      </p>
      <div className="filters no-print">
        <Field label="Tarea">
          <select value={task} onChange={(e) => setTask(e.target.value as Task)}>
            <option value="binaria">Binaria</option>
            <option value="multiclase">Multiclase</option>
          </select>
        </Field>
        <Field label="Condición (tamaño · proporción de ataque)">
          <select value={condition} onChange={(e) => setCondition(e.target.value)} disabled={!conditions.data}>
            {conditions.data?.map((c) => (
              <option key={c.condition} value={c.condition}>
                n = {int(c.size)} · {pct(c.attack_proportion, 0)}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Promedio">
          <select value={avg} onChange={(e) => setAvg(e.target.value as "macro" | "micro")}>
            <option value="macro">Macro</option>
            <option value="micro">Micro</option>
          </select>
        </Field>
      </div>
      <QueryState query={conditions} empty={conditions.data?.length === 0}>
        <QueryState query={summary.isFetching && !summary.data ? { isPending: true, error: null } : summary}>
          {summary.data && (
            <section className="card">
              <h2>
                {TASK_LABEL[task]} · n = {int(cond?.size)} · {pct(cond?.attack_proportion, 0)} de ataque
              </h2>
              <SummaryTable rows={summary.data.rows} avg={avg} selected={selected} onSelect={setSelected} />
              <p className="small muted">
                Prueba: modelo de la repetición 0 evaluado una vez en el conjunto de prueba. Repeticiones: media ± desvío
                del F1 macro de prueba entre las 5 repeticiones. CV: media ± desvío entre los 5 pliegues. El SVM clásico
                (control) separa "método de kernel vs. árboles" de "cuántico vs. clásico"; no es un cuarto paradigma.
              </p>
            </section>
          )}
        </QueryState>
        {selected && <ModelDetail version={selected} />}
        <F1Curves task={task} />
        {task === "binaria" && <Heatmap />}
      </QueryState>
    </>
  );
}

function SummaryTable({
  rows,
  avg,
  selected,
  onSelect,
}: {
  rows: Schemas["SummaryRow"][];
  avg: string;
  selected: string | null;
  onSelect: (v: string) => void;
}) {
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>Modelo</th>
            <th>Accuracy (prueba)</th>
            <th>Precisión {avg}</th>
            <th>Recall {avg}</th>
            <th>F1 {avg} (prueba)</th>
            <th>F1 macro (5 repeticiones)</th>
            <th>F1 {avg} (CV)</th>
            <th>Búsqueda CV</th>
            <th>Entrenamiento</th>
            <th>Inferencia por flujo</th>
            <th className="no-print">Detalle</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.model.version} className={r.model.version === selected ? "selected" : undefined}>
              <td>
                <span className="swatch" style={{ background: MODEL_COLOR[r.model.model_type] }} aria-hidden="true" />
                {r.model.display_name}
                {r.model.active && <span className="badge badge-ok">activo</span>}
              </td>
              <td>{meanSd(r.test.accuracy)}</td>
              <td>{meanSd(r.test.precision)}</td>
              <td>{meanSd(r.test.recall)}</td>
              <td>
                <strong>{meanSd(r.test.f1)}</strong>
              </td>
              <td>{meanSd(r.test_repetitions_f1_macro)}</td>
              <td>{meanSd(r.cv.f1)}</td>
              <td>{seconds(r.times.cv_search_s?.value)}</td>
              <td>{seconds(r.times.train_s?.value)}</td>
              <td>{r.times.inference_ms ? `${num(r.times.inference_ms.value, 3)} ms` : "—"}</td>
              <td className="no-print">
                <button type="button" className="link" onClick={() => onSelect(r.model.version)}>
                  Ver
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ModelDetail({ version }: { version: string }) {
  const detail = useQuery({
    queryKey: ["metric-detail", version],
    queryFn: () => call(api.GET("/api/metrics/{version}", { params: { path: { version } } })),
  });
  return (
    <QueryState query={detail}>
      {detail.data && (
        <section className="card">
          <h2>
            {detail.data.model.display_name} <span className="muted small">{version}</span>
          </h2>
          <div className="grid-2">
            <div>
              <h3>Matriz de confusión (prueba)</h3>
              <ConfusionMatrix data={detail.data.confusion_matrix} />
            </div>
            <div>
              <h3>Métricas por clase</h3>
              <table className="table">
                <thead>
                  <tr>
                    <th>Clase</th>
                    <th>Precisión</th>
                    <th>Recall</th>
                    <th>F1</th>
                    <th>Soporte</th>
                    <th>F1 (CV)</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.data.per_class.map((c) => (
                    <tr key={c.traffic_class}>
                      <td>{c.traffic_class}</td>
                      <td>{num(c.test.precision?.value)}</td>
                      <td>{num(c.test.recall?.value)}</td>
                      <td>{num(c.test.f1?.value)}</td>
                      <td>{int(c.test.soporte?.value)}</td>
                      <td>{meanSd(c.cv.f1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          {detail.data.recall_by_family && <RecallByFamily data={detail.data.recall_by_family} />}
          {(detail.data.model.model_type === "rf" || detail.data.model.model_type === "xgb") && (
            <>
              <h3>Importancia de atributos</h3>
              <ImportanceChart version={version} color={MODEL_COLOR[detail.data.model.model_type]} />
            </>
          )}
          {(detail.data.model.model_type === "qsvc" || detail.data.model.model_type === "svm") && (
            <p className="small muted">La importancia por permutación se calcula solo para Random Forest y XGBoost.</p>
          )}
          <h3>Parámetros de entrenamiento (manifiesto)</h3>
          <ModelParams version={version} />
          {detail.data.pr_curve && (
            <PrCurve curve={detail.data.pr_curve} color={MODEL_COLOR[detail.data.model.model_type]} label={detail.data.model.score_label} />
          )}
        </section>
      )}
    </QueryState>
  );
}

function RecallByFamily({ data }: { data: Record<string, unknown> }) {
  const rows = Object.entries(data as Record<string, { n: number; recall?: number; specificity?: number }>);
  return (
    <>
      <h3>Recall de ataque por familia (tarea binaria, prueba)</h3>
      <table className="table compact">
        <thead>
          <tr>
            <th>Familia</th>
            <th>Flujos</th>
            <th>Recall</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([fam, v]) => (
            <tr key={fam}>
              <td>{fam}</td>
              <td>{int(v.n)}</td>
              <td>{v.recall !== undefined ? num(v.recall) : `especificidad ${num(v.specificity)}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function PrCurve({ curve, color, label }: { curve: Record<string, unknown>; color: string; label: string }) {
  const precision = (curve.precision as number[] | undefined) ?? [];
  const recall = (curve.recall as number[] | undefined) ?? [];
  // Thin the points for drawing (the tooltip still reads real values).
  const step = Math.max(1, Math.floor(precision.length / 300));
  const points = precision
    .map((p, i) => ({ recall: recall[i], precision: p }))
    .filter((_, i) => i % step === 0 || i === precision.length - 1)
    .sort((a, b) => a.recall - b.recall);
  return (
    <>
      <h3>
        Curva precisión-recall (clase {String(curve.positive_class ?? "Ataque")}; AP ={" "}
        {num(curve.average_precision as number | undefined)})
      </h3>
      <p className="small muted">Construida con el puntaje del modelo ({label}).</p>
      <div className="chart" role="img" aria-label="Curva precisión-recall">
        <ResponsiveContainer width="100%" height={280}>
          <LineChart data={points} margin={{ top: 8, right: 16, bottom: 24, left: 8 }}>
            <CartesianGrid stroke="#e7e6e2" vertical={false} />
            <XAxis
              dataKey="recall"
              type="number"
              domain={[0, 1]}
              ticks={TICKS}
              tickFormatter={(v: number) => num(v, 1)}
              label={{ value: "Recall", position: "insideBottom", offset: -12 }}
            />
            <YAxis domain={[0, 1]} ticks={TICKS} tickFormatter={(v: number) => num(v, 1)} label={{ value: "Precisión", angle: -90, position: "insideLeft" }} />
            <RTooltip
              formatter={(v) => num(Number(v))}
              labelFormatter={(v) => `Recall ${num(Number(v))}`}
            />
            <Line type="stepAfter" dataKey="precision" name="Precisión" stroke={color} strokeWidth={2} dot={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}
