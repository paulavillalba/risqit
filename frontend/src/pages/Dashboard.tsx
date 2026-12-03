import { useQueries, useQuery } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as RTooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, call, type Schemas } from "../api/client";
import { withQuery } from "../api/client";
import { F1Curves, Heatmap, ImportanceChart } from "../components/charts";
import { ModelParams } from "../components/ModelParams";
import { ExportMenu } from "../components/overlays";
import { ConfusionMatrix } from "../components/results";
import {
  Badge,
  Card,
  FilterSelect,
  ModelName,
  PageHeader,
  PrintButton,
  QueryState,
  Segmented,
  MetricLabel,
} from "../components/ui";
import type { MetricKey } from "../lib/metricHelp";
import { MODEL_FULL, MODEL_SHORT } from "../lib/colors";
import { int, meanSd, num, pct, seconds, TASK_LABEL, trainTotal } from "../lib/format";
import { formatInstant } from "../lib/dates";
import { useTheme } from "../lib/theme";
import { TrainingFilters, filterTrainings, useTrainingFilters } from "../components/trainingFilters";
import { useAuth } from "../lib/auth";
import { P } from "../lib/nav";
import { TrainingResultsView } from "./DashboardTraining";

type Task = Schemas["Task"];
type Row = Schemas["SummaryRow"];
const TICKS = [0, 0.2, 0.4, 0.6, 0.8, 1];
const ACTIVE_TYPES = ["rf", "xgb", "qsvc"];

const REFERENCE = "referencia";

/** Replanteo 01/12: the dashboard shows the reference experiment (the thesis) or one of the lab
 * trainings the user can see (own; everyone's with "ver todos los experimentos"). */
export function DashboardPage() {
  const [experiment, setExperiment] = useState<string>(REFERENCE);
  const { can } = useAuth();
  const trainings = useQuery({
    queryKey: ["trainings"],
    queryFn: () => call(api.GET("/api/trainings")),
  });
  const done = (trainings.data ?? []).filter((t) => t.state === "completado");
  const showOwner = can(P.VIEW_ALL_EXPERIMENTS, P.VIEW_ALL_DATASETS);
  const filters = useTrainingFilters();
  const matching = filterTrainings(done, filters.state);
  // The chosen training stays listed even if the filters no longer match it.
  const chosen = done.find((t) => String(t.id) === experiment);
  const options = chosen && !matching.includes(chosen) ? [chosen, ...matching] : matching;
  const selector = (
    <section className="card filter-card no-print experiment-selector" aria-label="Elección del experimento" data-tour="panel-selector">
      <FilterSelect label="Experimento" value={experiment} onChange={setExperiment}>
        {/* Always first, never filtered out. */}
        <option value={REFERENCE}>Experimento de referencia (tesis)</option>
        {options.map((t) => (
          <option key={t.id} value={String(t.id)}>
            {t.name}
            {showOwner ? ` · ${t.user}` : ""}
          </option>
        ))}
      </FilterSelect>
      {done.length > 0 && <TrainingFilters rows={done} filters={filters} showOwner={showOwner} />}
      {trainings.isSuccess && done.length === 0 && (
        <span className="small muted">Todavía no hay entrenamientos terminados para elegir.</span>
      )}
      {done.length > 0 && filters.active && (
        <span className="small muted" aria-live="polite">
          {matching.length === 0
            ? "Ningún entrenamiento coincide con la búsqueda."
            : `${matching.length} de ${done.length} entrenamientos coinciden.`}
        </span>
      )}
    </section>
  );
  if (experiment !== REFERENCE)
    return (
      <>
        <PageHeader
          title="Panel del experimento"
          description="Resultados de un entrenamiento propio: validación cruzada y, si se clasificó un conjunto etiquetado, prueba"
          info="Mismo protocolo que el experimento de referencia (pipeline, pliegues y búsqueda de hiperparámetros) sobre el conjunto del entrenamiento. Sin un conjunto etiquetado clasificado no hay métricas de prueba ni matriz de confusión."
        >
          <PrintButton />
        </PageHeader>
        {selector}
        <TrainingResultsView id={Number(experiment)} showOwner={showOwner} />
      </>
    );
  return <ReferenceDashboard selector={selector} />;
}

function ReferenceDashboard({ selector }: { selector: ReactNode }) {
  const [task, setTask] = useState<Task>("binaria");
  const [condition, setCondition] = useState<string>("");
  const [avg, setAvg] = useState<"macro" | "micro">("macro");
  const [selected, setSelected] = useState<string>("rf");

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
      call(api.GET("/api/metrics/summary", { params: { query: { task, size: cond!.size, prop: cond!.attack_proportion, avg } } })),
  });
  const rows = summary.data?.rows ?? [];
  const details = useQueries({
    queries: rows.map((r) => ({
      queryKey: ["metric-detail", r.model.version],
      queryFn: () => call(api.GET("/api/metrics/{version}", { params: { path: { version: r.model.version } } })),
    })),
  });
  const detailOf = (type: string) => details[rows.findIndex((r) => r.model.model_type === type)]?.data;
  const selectedRow = rows.find((r) => r.model.model_type === selected) ?? rows[0];

  return (
    <>
      <PageHeader
        title="Panel del experimento"
        description="Experimento de referencia (tesis): los modelos sobre el conjunto de prueba común de 10.000 flujos"
        info="Resultados del protocolo experimental sobre CIC-IDS2017. Los entrenamientos propios se eligen en «Experimento». El SVM clásico (control) separa «método de kernel vs. árboles» de «cuántico vs. clásico»; no es un cuarto paradigma."
      >
        {cond && (
          <ExportMenu
            label="Exportar resumen"
            csv={withQuery("/api/metrics/summary/export.csv", { task, size: cond.size, prop: cond.attack_proportion, avg })}
            pdf={withQuery("/api/metrics/summary/export.pdf", { task, size: cond.size, prop: cond.attack_proportion, avg })}
          />
        )}
        <PrintButton />
      </PageHeader>
      {selector}

      <section className="card filter-card no-print" aria-label="Filtros del panel" data-tour="panel-filters">
        <FilterSelect label="Tarea" value={task} onChange={(v) => setTask(v as Task)}>
          <option value="binaria">Binaria (benigno / ataque)</option>
          <option value="multiclase">Multiclase (familias de ataque)</option>
        </FilterSelect>
        <FilterSelect label="Promedio" value={avg} onChange={(v) => setAvg(v as "macro" | "micro")}>
          <option value="macro">Macro</option>
          <option value="micro">Micro</option>
        </FilterSelect>
        <FilterSelect label="Condición" value={condition} onChange={setCondition} disabled={!conditions.data}>
          {conditions.data?.map((c) => (
            <option key={c.condition} value={c.condition}>
              n = {int(c.size)} · {pct(c.attack_proportion, 0)} de ataque
            </option>
          ))}
        </FilterSelect>
        {summary.dataUpdatedAt > 0 && <span className="updated">Actualizado {formatInstant(summary.dataUpdatedAt)}</span>}
      </section>

      <QueryState query={conditions} empty={conditions.data?.length === 0}>
        <QueryState query={summary.isFetching && !summary.data ? { isPending: true, error: null } : summary}>
          {summary.data && (
            <>
              <h2 className="sr-only">
                {TASK_LABEL[task]} · n = {int(cond?.size)} · {pct(cond?.attack_proportion, 0)} de ataque
              </h2>
              <Kpis rows={rows.filter((r) => ACTIVE_TYPES.includes(r.model.model_type))} avg={avg} />
              <div data-tour="panel-metrics">
              <ComparisonTable
                rows={rows}
                avg={avg}
                task={task}
                ap={(type) => (detailOf(type)?.pr_curve?.average_precision as number | undefined) ?? null}
                selected={selectedRow?.model.version ?? null}
                onSelect={setSelected}
              />
              </div>
              {/* The 7 × 7 multiclass matrix gets the full width; the binary one shares the row. */}
              <div className={task === "binaria" ? "grid-2 row-gap" : "stack row-gap"}>
                <Card
                  title="Matriz de confusión"
                  className="cm-card"
                  actions={
                    <Segmented
                      label="Modelo de la matriz"
                      value={ACTIVE_TYPES.includes(selected) ? selected : "rf"}
                      onChange={setSelected}
                      options={rows
                        .filter((r) => ACTIVE_TYPES.includes(r.model.model_type))
                        .map((r) => ({ id: r.model.model_type, label: MODEL_SHORT[r.model.model_type] }))}
                    />
                  }
                >
                  {detailOf(selectedRow?.model.model_type ?? "rf") ? (
                    <ConfusionMatrix
                      data={detailOf(selectedRow!.model.model_type)!.confusion_matrix}
                      model={MODEL_FULL[selectedRow!.model.model_type]}
                      title={`Matriz de confusión de ${selectedRow!.model.display_name}`}
                    />
                  ) : (
                    <QueryState query={{ isPending: true, error: null }}>{null}</QueryState>
                  )}
                </Card>
                <Card title="F1 por clase" subtitle="conjunto de prueba">
                  <F1ByClass rows={rows.filter((r) => ACTIVE_TYPES.includes(r.model.model_type))} details={details.map((d) => d.data)} allRows={rows} />
                </Card>
              </div>
              {selectedRow && <ModelDetail row={selectedRow} />}
            </>
          )}
        </QueryState>
        <F1Curves task={task} />
        {task === "binaria" && <Heatmap />}
      </QueryState>
    </>
  );
}

function Kpis({ rows, avg }: { rows: Row[]; avg: string }) {
  const { modelColor } = useTheme();
  return (
    <div className="kpis">
      {rows.map((r) => (
        <article key={r.model.version} className="kpi" style={{ borderLeftColor: modelColor[r.model.model_type] }} aria-label={`Indicadores de ${r.model.display_name}`}>
          <div className="kpi-head">
            <span className="kpi-name">
              <ModelName color={modelColor[r.model.model_type]} name={r.model.display_name.replace(" (simulado)", "")} />
              {r.model.model_type === "qsvc" && <Badge value="simulado" kind="violet" />}
            </span>
            <span className="kpi-version">
              {r.model.version.split("-").pop()}
              {r.model.active && <Badge value="activo" kind="ok" />}
            </span>
          </div>
          <div className="kpi-big">
            <strong>{num(r.test.f1?.value)}</strong>
            <span>
              <MetricLabel label={`F1 ${avg}`} help="f1" />
            </span>
          </div>
          <dl className="kpi-row">
            <div>
              <dt>
                <MetricLabel label="Precisión" help="precision" />
              </dt>
              <dd>{num(r.test.precision?.value)}</dd>
            </div>
            <div>
              <dt>
                <MetricLabel label="Exhaustividad" help="recall" />
              </dt>
              <dd>{num(r.test.recall?.value)}</dd>
            </div>
            <div>
              <dt>
                <MetricLabel label="Entrenamiento (total)" help="trainTotal" />
              </dt>
              <dd>{seconds(trainTotal(r.times))}</dd>
            </div>
          </dl>
        </article>
      ))}
    </div>
  );
}

/** Index of the best row per column among the compared paradigms (the control is excluded). */
function bestIndex(rows: Row[], get: (r: Row) => number | null | undefined, lowerIsBetter = false): number {
  let best = -1;
  let bestVal = lowerIsBetter ? Infinity : -Infinity;
  rows.forEach((r, i) => {
    const v = get(r);
    if (r.model.model_type === "svm" || v === null || v === undefined) return;
    if (lowerIsBetter ? v < bestVal : v > bestVal) {
      bestVal = v;
      best = i;
    }
  });
  return best;
}

function ComparisonTable({
  rows,
  avg,
  task,
  ap,
  selected,
  onSelect,
}: {
  rows: Row[];
  avg: string;
  task: Task;
  ap: (type: string) => number | null;
  selected: string | null;
  onSelect: (type: string) => void;
}) {
  const { modelColor } = useTheme();
  const cols: { head: string; help: MetricKey; get: (r: Row) => number | null | undefined; show: (r: Row) => string; low?: boolean }[] = [
    { head: "Exactitud", help: "accuracy", get: (r) => r.test.accuracy?.value, show: (r) => meanSd(r.test.accuracy) },
    { head: `Precisión ${avg}`, help: "precision", get: (r) => r.test.precision?.value, show: (r) => meanSd(r.test.precision) },
    { head: `Exhaustividad ${avg}`, help: "recall", get: (r) => r.test.recall?.value, show: (r) => meanSd(r.test.recall) },
    { head: `F1 ${avg}`, help: "f1", get: (r) => r.test.f1?.value, show: (r) => meanSd(r.test.f1) },
    { head: "F1 macro (5 rep.)", help: "f1Repetitions", get: (r) => r.test_repetitions_f1_macro?.value, show: (r) => meanSd(r.test_repetitions_f1_macro) },
    { head: `F1 ${avg} (CV)`, help: "f1Cv", get: (r) => r.cv.f1?.value, show: (r) => meanSd(r.cv.f1) },
    ...(task === "binaria"
      ? [{ head: "AUC-PR", help: "aucPr" as const, get: (r: Row) => ap(r.model.model_type), show: (r: Row) => num(ap(r.model.model_type)) }]
      : []),
    { head: "Entrenamiento (total)", help: "trainTotal", get: (r) => trainTotal(r.times), show: (r) => seconds(trainTotal(r.times)), low: true },
    {
      head: "Inferencia / flujo",
      help: "inference",
      get: (r) => r.times.inference_ms?.value,
      show: (r) => (r.times.inference_ms ? `${num(r.times.inference_ms.value, 3)} ms` : "—"),
      low: true,
    },
  ];
  const bests = cols.map((c) => bestIndex(rows, c.get, c.low));
  return (
    <Card
      className="flush"
      title="Comparación de modelos"
      subtitle="Prueba: valor único · CV: media ± desvío entre pliegues · 5 rep.: media ± desvío entre repeticiones"
      info="● marca el mejor valor de cada columna entre RF, XGBoost y QSVC (el SVM de control no compite). La prueba usa el modelo de la repetición 0, evaluado una sola vez."
    >
      <div className="table-wrap">
        <table className="table" aria-label="Comparación de modelos">
          <thead>
            <tr>
              <th>Modelo</th>
              {cols.map((c) => (
                <th key={c.head} className="num">
                  <MetricLabel label={c.head} help={c.help} />
                </th>
              ))}
              <th className="no-print">
                <span className="sr-only">Detalle</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr
                key={r.model.version}
                className={[r.model.version === selected ? "selected" : "", r.model.model_type === "svm" ? "control-row" : ""].join(" ").trim() || undefined}
              >
                <td>
                  <ModelName color={modelColor[r.model.model_type]} dashed={r.model.model_type === "svm"} name={r.model.display_name} />
                  {r.model.model_type === "svm" && <Badge value="control" kind="neutral">Control</Badge>}
                </td>
                {cols.map((c, j) => (
                  <td key={c.head} className="num">
                    <span className={bests[j] === i ? "best" : undefined}>{c.show(r)}</span>
                    {bests[j] === i && <span className="sr-only"> (mejor)</span>}
                  </td>
                ))}
                <td className="no-print">
                  <button type="button" className="link" onClick={() => onSelect(r.model.model_type)}>
                    Ver
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function F1ByClass({
  rows,
  details,
  allRows,
}: {
  rows: Row[];
  details: (Schemas["MetricDetail"] | undefined)[];
  allRows: Row[];
}) {
  const { modelColor, chart } = useTheme();
  const byType = (t: string) => details[allRows.findIndex((r) => r.model.model_type === t)];
  const types = rows.map((r) => r.model.model_type);
  const first = types.map(byType).find(Boolean);
  if (!first) return <QueryState query={{ isPending: true, error: null }}>{null}</QueryState>;
  const data = first.per_class.map((c) => {
    const row: Record<string, string | number | null> = { cls: c.traffic_class };
    for (const t of types) row[t] = byType(t)?.per_class.find((x) => x.traffic_class === c.traffic_class)?.test.f1?.value ?? null;
    return row;
  });
  return (
    <figure className="figure">
      <div className="chart" role="img" aria-label="F1 por clase de cada modelo">
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={data} margin={{ top: 4, right: 8, bottom: 4, left: -8 }} barGap={2} barCategoryGap="22%">
            <CartesianGrid stroke={chart.grid} vertical={false} />
            <XAxis dataKey="cls" tick={{ fill: chart.ink2, fontSize: 12 }} interval={0} />
            <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={(v: number) => num(v, 2)} tick={{ fill: chart.ink2, fontSize: 12 }} />
            <RTooltip
              formatter={(v, name) => [num(Number(v)), String(name)]}
              contentStyle={{ background: chart.surface, borderColor: chart.grid, color: chart.ink }}
              itemStyle={{ color: chart.ink }}
              cursor={{ fill: chart.grid, opacity: 0.35 }}
            />
            <Legend
              verticalAlign="top"
              align="right"
              height={28}
              wrapperStyle={{ fontSize: 12, color: chart.ink2 }}
              itemSorter={(item) => (types as string[]).indexOf(String(item.dataKey))}
            />
            {types.map((t) => (
              <Bar key={t} dataKey={t} name={MODEL_SHORT[t]} fill={modelColor[t]} radius={[4, 4, 0, 0]} isAnimationActive={false} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details>
        <summary>Ver como tabla</summary>
        <table className="table compact">
          <thead>
            <tr>
              <th>Clase</th>
              {types.map((t) => (
                <th key={t} className="num">
                  {MODEL_SHORT[t]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.map((d) => (
              <tr key={String(d.cls)}>
                <td>{d.cls}</td>
                {types.map((t) => (
                  <td key={t} className="num">
                    {num(d[t] as number | null)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

function ModelDetail({ row }: { row: Row }) {
  const { modelColor } = useTheme();
  const version = row.model.version;
  const type = row.model.model_type;
  const detail = useQuery({
    queryKey: ["metric-detail", version],
    queryFn: () => call(api.GET("/api/metrics/{version}", { params: { path: { version } } })),
  });
  return (
    <Card
      title={<ModelName color={modelColor[type]} dashed={type === "svm"} name={`Detalle de ${row.model.display_name}`} />}
      subtitle={<span className="mono">{version}</span>}
      accent={modelColor[type]}
    >
      <QueryState query={detail}>
        {detail.data && (
          <>
            <div className="grid-2">
              <div>
                <h3>Métricas por clase</h3>
                <table className="table compact">
                  <thead>
                    <tr>
                      <th>Clase</th>
                      <th className="num">
                        <MetricLabel label="Precisión" help="precision" />
                      </th>
                      <th className="num">
                        <MetricLabel label="Exhaustividad" help="recall" />
                      </th>
                      <th className="num">
                        <MetricLabel label="F1" help="f1" />
                      </th>
                      <th className="num">Soporte</th>
                      <th className="num">
                        <MetricLabel label="F1 (CV)" help="f1Cv" />
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.data.per_class.map((c) => (
                      <tr key={c.traffic_class}>
                        <td>{c.traffic_class}</td>
                        <td className="num">{num(c.test.precision?.value)}</td>
                        <td className="num">{num(c.test.recall?.value)}</td>
                        <td className="num">{num(c.test.f1?.value)}</td>
                        <td className="num">{int(c.test.soporte?.value)}</td>
                        <td className="num">{meanSd(c.cv.f1)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {detail.data.recall_by_family && <RecallByFamily data={detail.data.recall_by_family} />}
            </div>
            {detail.data.pr_curve && <PrCurve curve={detail.data.pr_curve} color={modelColor[type]} label={detail.data.model.score_label} />}
            {(type === "rf" || type === "xgb") && (
              <>
                <h3>Importancia de atributos</h3>
                <ImportanceChart version={version} color={modelColor[type]} />
              </>
            )}
            {(type === "qsvc" || type === "svm") && (
              <p className="small muted">La importancia por permutación se calcula solo para Random Forest y XGBoost.</p>
            )}
            <h3>Parámetros de entrenamiento (manifiesto)</h3>
            <ModelParams version={version} />
          </>
        )}
      </QueryState>
    </Card>
  );
}

function RecallByFamily({ data }: { data: Record<string, unknown> }) {
  const rows = Object.entries(data as Record<string, { n: number; recall?: number; specificity?: number }>);
  return (
    <div>
      <h3>Exhaustividad de ataque por familia</h3>
      <table className="table compact">
        <thead>
          <tr>
            <th>Familia</th>
            <th className="num">Flujos</th>
            <th className="num">
              <MetricLabel label="Exhaustividad" help="recall" />
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([fam, v]) => (
            <tr key={fam}>
              <td>{fam}</td>
              <td className="num">{int(v.n)}</td>
              <td className="num">{v.recall !== undefined ? num(v.recall) : `especificidad ${num(v.specificity)}`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PrCurve({ curve, color, label }: { curve: Record<string, unknown>; color: string; label: string }) {
  const { chart } = useTheme();
  const precision = (curve.precision as number[] | undefined) ?? [];
  const recall = (curve.recall as number[] | undefined) ?? [];
  const step = Math.max(1, Math.floor(precision.length / 300));
  const points = precision
    .map((p, i) => ({ recall: recall[i], precision: p }))
    .filter((_, i) => i % step === 0 || i === precision.length - 1)
    .sort((a, b) => a.recall - b.recall);
  return (
    <>
      <h3>
        Curva precisión-exhaustividad (clase {String(curve.positive_class ?? "Ataque")}; AP = {num(curve.average_precision as number | undefined)})
      </h3>
      <p className="small muted">Construida con el puntaje del modelo ({label}).</p>
      <div className="chart" role="img" aria-label="Curva precisión-recall">
        <ResponsiveContainer width="100%" height={260}>
          <LineChart data={points} margin={{ top: 8, right: 16, bottom: 24, left: 8 }}>
            <CartesianGrid stroke={chart.grid} vertical={false} />
            <XAxis
              dataKey="recall"
              type="number"
              domain={[0, 1]}
              ticks={TICKS}
              tickFormatter={(v: number) => num(v, 1)}
              tick={{ fill: chart.ink2, fontSize: 12 }}
              label={{ value: "Exhaustividad (recall)", position: "insideBottom", offset: -12, fill: chart.ink2, fontSize: 12 }}
            />
            <YAxis
              domain={[0, 1]}
              ticks={TICKS}
              tickFormatter={(v: number) => num(v, 1)}
              tick={{ fill: chart.ink2, fontSize: 12 }}
              label={{ value: "Precisión", angle: -90, position: "insideLeft", fill: chart.ink2, fontSize: 12 }}
            />
            <RTooltip
              formatter={(v) => num(Number(v))}
              labelFormatter={(v) => `Exhaustividad ${num(Number(v))}`}
              contentStyle={{ background: chart.surface, borderColor: chart.grid, color: chart.ink }}
              itemStyle={{ color: chart.ink }}
            />
            <Line type="stepAfter" dataKey="precision" name="Precisión" stroke={color} strokeWidth={2} dot={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}
