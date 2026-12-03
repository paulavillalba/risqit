// Dashboard view of one lab training (replanteo 01/12): the same layout as the reference
// experiment as far as the data allows. Everything comes from GET /api/trainings/{id}/results:
// the models' manifests (CV, times, hyperparameters) and, if a labeled dataset was classified with
// the training, its metrics and confusion matrices. Nothing is computed or estimated here.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { api, call, type Schemas } from "../api/client";
import { ConfusionMatrix } from "../components/results";
import { Badge, Card, MetricLabel, ModelName, Notice, QueryState, Segmented } from "../components/ui";
import { MODEL_FULL, MODEL_SHORT } from "../lib/colors";
import { dateTime, int, num, seconds } from "../lib/format";
import { useTheme } from "../lib/theme";

type Results = Schemas["TrainingResults"];
type ModelCv = Schemas["ModelCvResult"];
type TestModel = Schemas["ModelResultSummary"];

function cv(m: ModelCv, key: string): string {
  const v = m.cv[key];
  return v ? `${num(v.mean)} ± ${num(v.std)}` : "—";
}

export function TrainingResultsView({ id, showOwner }: { id: number; showOwner: boolean }) {
  const q = useQuery({
    queryKey: ["training-results", id],
    queryFn: () => call(api.GET("/api/trainings/{training_id}/results", { params: { path: { training_id: id } } })),
  });
  return (
    <QueryState query={q}>
      {q.data && <TrainingResultsBody r={q.data} showOwner={showOwner} />}
    </QueryState>
  );
}

function TrainingResultsBody({ r, showOwner }: { r: Results; showOwner: boolean }) {
  const test = r.test ?? null;
  const testModels: TestModel[] = test ? [...test.classical, ...test.quantum] : [];
  const testOf = (type: string) => testModels.find((m) => m.model_type === type);
  return (
    <>
      <section className="card" aria-label="Datos del entrenamiento">
        <dl className="facts">
          <dt>Entrenamiento</dt>
          <dd>
            <Link to={`/laboratorio/entrenamientos/${r.id}`}>{r.name}</Link> <span className="small muted">#{r.id}</span>
          </dd>
          <dt>Conjunto</dt>
          <dd>{r.dataset_name}</dd>
          <dt>Tarea</dt>
          <dd>{r.task ?? "—"}</dd>
          {showOwner && (
            <>
              <dt>Dueño</dt>
              <dd>{r.user}</dd>
            </>
          )}
          <dt>Terminado</dt>
          <dd>{dateTime(r.finished_at)}</dd>
        </dl>
      </section>
      <Kpis models={r.models} testOf={testOf} />
      <CvTable models={r.models} testOf={testOf} />
      {test ? (
        <TestBlock test={test} models={testModels} labeled={r.labeled_classifications} />
      ) : (
        <Notice kind="info">
          No se clasificó ningún conjunto etiquetado con este entrenamiento: no hay métricas de prueba ni matriz de
          confusión. Para obtenerlas, clasificá un conjunto con etiqueta desde el{" "}
          <Link to={`/laboratorio/entrenamientos/${r.id}`}>entrenamiento</Link>.
        </Notice>
      )}
      <CvByClass models={r.models} />
      <Hyperparameters models={r.models} />
    </>
  );
}

function Kpis({ models, testOf }: { models: ModelCv[]; testOf: (t: string) => TestModel | undefined }) {
  const { modelColor } = useTheme();
  return (
    <div className="kpis">
      {models
        .filter((m) => m.model_type !== "svm")
        .map((m) => {
          const t = testOf(m.model_type);
          return (
            <article key={m.model_type} className="kpi" style={{ borderLeftColor: modelColor[m.model_type] }} aria-label={`Indicadores de ${m.display_name}`}>
              <div className="kpi-head">
                <span className="kpi-name">
                  <ModelName color={modelColor[m.model_type]} name={m.display_name.replace(" (simulado)", "")} />
                  {m.model_type === "qsvc" && <Badge value="simulado" kind="violet" />}
                </span>
              </div>
              <div className="kpi-big">
                <strong>{num(t?.f1_macro ?? m.cv.f1_macro?.mean)}</strong>
                <span>
                  <MetricLabel label={t?.f1_macro != null ? "F1 macro (prueba)" : "F1 macro (CV)"} help={t?.f1_macro != null ? "f1" : "f1Cv"} />
                </span>
              </div>
              <dl className="kpi-row">
                <div>
                  <dt>
                    <MetricLabel label="F1 (CV)" help="f1Cv" />
                  </dt>
                  <dd>{cv(m, "f1_macro")}</dd>
                </div>
                <div>
                  <dt>
                    <MetricLabel label="Entrenamiento (total)" help="trainTotal" />
                  </dt>
                  <dd>{seconds(m.total_train_s)}</dd>
                </div>
              </dl>
            </article>
          );
        })}
    </div>
  );
}

function CvTable({ models, testOf }: { models: ModelCv[]; testOf: (t: string) => TestModel | undefined }) {
  const { modelColor } = useTheme();
  const anyTest = models.some((m) => testOf(m.model_type)?.f1_macro != null);
  return (
    <Card
      className="flush"
      title="Comparación de modelos"
      subtitle="CV: media ± desvío entre pliegues · Prueba: el conjunto etiquetado clasificado"
      info="Métricas de la validación cruzada estratificada leídas de los manifiestos del entrenamiento. El SVM clásico (control) no compite: separa «método de kernel vs. árboles» de «cuántico vs. clásico»."
    >
      <div className="table-wrap">
        <table className="table" aria-label="Comparación de modelos del entrenamiento">
          <thead>
            <tr>
              <th>Modelo</th>
              <th className="num">
                <MetricLabel label="Exactitud (CV)" help="accuracy" />
              </th>
              <th className="num">
                <MetricLabel label="Precisión macro (CV)" help="precision" />
              </th>
              <th className="num">
                <MetricLabel label="Exhaustividad macro (CV)" help="recall" />
              </th>
              <th className="num">
                <MetricLabel label="F1 macro (CV)" help="f1Cv" />
              </th>
              {anyTest && (
                <th className="num">
                  <MetricLabel label="F1 macro (prueba)" help="f1" />
                </th>
              )}
              <th className="num">
                <MetricLabel label="Entrenamiento (total)" help="trainTotal" />
              </th>
              <th className="num">Búsqueda CV</th>
              <th className="num">Ajuste final</th>
            </tr>
          </thead>
          <tbody>
            {models.map((m) => (
              <tr key={m.model_type} className={m.model_type === "svm" ? "control-row" : undefined}>
                <td>
                  <ModelName color={modelColor[m.model_type]} dashed={m.model_type === "svm"} name={m.display_name} />
                  {m.model_type === "svm" && <Badge value="control" kind="neutral">Control</Badge>}
                  {m.deleted && <Badge value="eliminado" kind="bad">archivo eliminado</Badge>}
                </td>
                <td className="num">{cv(m, "accuracy")}</td>
                <td className="num">{cv(m, "precision_macro")}</td>
                <td className="num">{cv(m, "recall_macro")}</td>
                <td className="num">{cv(m, "f1_macro")}</td>
                {anyTest && <td className="num">{num(testOf(m.model_type)?.f1_macro)}</td>}
                <td className="num">{seconds(m.total_train_s)}</td>
                <td className="num">{seconds(m.cv_search_s)}</td>
                <td className="num">{seconds(m.train_s)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function TestBlock({
  test,
  models,
  labeled,
}: {
  test: Schemas["DatasetClassificationDetail"];
  models: TestModel[];
  labeled: number;
}) {
  const [selected, setSelected] = useState("rf");
  const current = models.find((m) => m.model_type === selected) ?? models[0];
  const classes = Object.keys(current?.per_class ?? {});
  return (
    <>
      <p className="small muted">
        Prueba: clasificación {test.id} del conjunto «{test.dataset_name}» ({int(test.rows)} filas
        {test.rows_with_unknown_label ? `; ${int(test.rows_with_unknown_label)} con una etiqueta que el entrenamiento no conoce, fuera de las métricas` : ""}).{" "}
        {labeled > 1 && `Es la más reciente de ${int(labeled)} clasificaciones etiquetadas. `}
        <Link to={`/laboratorio/comparacion/${test.id}`}>Ver la comparación completa</Link>.
      </p>
      <div className={classes.length > 2 ? "stack row-gap" : "grid-2 row-gap"}>
        <Card
          title="Matriz de confusión"
          className="cm-card"
          actions={
            <Segmented
              label="Modelo de la matriz"
              value={current?.model_type ?? "rf"}
              onChange={setSelected}
              options={models.map((m) => ({ id: m.model_type, label: MODEL_SHORT[m.model_type] ?? m.model_type }))}
            />
          }
        >
          {current && (
            <ConfusionMatrix
              data={current.confusion_matrix}
              model={MODEL_FULL[current.model_type]}
              title={`Matriz de confusión de ${current.display_name}`}
            />
          )}
        </Card>
        <Card title="Métricas por clase" subtitle={`prueba · ${current?.display_name ?? ""}`}>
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
              </tr>
            </thead>
            <tbody>
              {classes.map((c) => (
                <tr key={c}>
                  <td>{c}</td>
                  <td className="num">{num(current!.per_class![c].precision)}</td>
                  <td className="num">{num(current!.per_class![c].recall)}</td>
                  <td className="num">{num(current!.per_class![c].f1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small muted">
            Inferencia: {num(current?.time_per_flow_ms, 3)} ms por flujo.
          </p>
        </Card>
      </div>
    </>
  );
}

function CvByClass({ models }: { models: ModelCv[] }) {
  const classes = Object.keys(models[0]?.cv_per_class ?? {});
  if (!classes.length) return null;
  return (
    <Card title="F1 por clase (CV)" subtitle="media ± desvío entre pliegues">
      <div className="table-wrap">
        <table className="table compact" aria-label="F1 por clase en la validación cruzada">
          <thead>
            <tr>
              <th>Clase</th>
              {models.map((m) => (
                <th key={m.model_type} className="num">
                  {MODEL_SHORT[m.model_type] ?? m.model_type}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {classes.map((c) => (
              <tr key={c}>
                <td>{c}</td>
                {models.map((m) => {
                  const v = m.cv_per_class[c]?.f1;
                  return (
                    <td key={m.model_type} className="num">
                      {v ? `${num(v.mean)} ± ${num(v.std)}` : "—"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function Hyperparameters({ models }: { models: ModelCv[] }) {
  const { modelColor } = useTheme();
  return (
    <Card title="Hiperparámetros elegidos" subtitle="los de mejor F1 macro medio en la CV (manifiesto)">
      <dl className="facts">
        {models.map((m) => (
          <div key={m.model_type} className="facts-row">
            <dt>
              <ModelName color={modelColor[m.model_type]} dashed={m.model_type === "svm"} name={m.display_name} />
            </dt>
            <dd>
              <code className="small">
                {Object.entries(m.hyperparameters)
                  .map(([k, v]) => `${k}=${JSON.stringify(v)}`)
                  .join(", ")}
              </code>
              {m.qubits != null && <span className="small muted"> · {m.qubits} qubits</span>}
              {Object.keys(m.flags).length > 0 && (
                <div className="small muted">
                  {Object.entries(m.flags)
                    .map(([k, v]) => `${k}: ${JSON.stringify(v)}`)
                    .join(", ")}
                </div>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}
