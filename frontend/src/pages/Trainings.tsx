import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ExportMenu } from "../components/overlays";
import { api, call, type Schemas } from "../api/client";
import { Badge, ErrorBox, Field, PageHeader, QueryState } from "../components/ui";
import { Can } from "../lib/auth";
import { useTheme } from "../lib/theme";
import { dateTime, num, seconds } from "../lib/format";
import { P } from "../lib/nav";

const ACTIVE = new Set(["pendiente", "en_proceso"]);

export function TrainingsPage() {
  const list = useQuery({
    queryKey: ["trainings"],
    queryFn: () => call(api.GET("/api/trainings")),
    refetchInterval: (q) => (q.state.data?.some((t) => ACTIVE.has(t.state)) ? 5000 : false),
  });
  return (
    <>
      <PageHeader
        title="Entrenamientos"
        description="Los 4 modelos entrenados con el protocolo del experimento sobre tus conjuntos"
        info="Cada entrenamiento ajusta RF, XGBoost, QSVC (simulado) y el SVM clásico (control) con el mismo pipeline, pliegues y búsqueda de hiperparámetros del experimento. Para lanzar uno, abrí un conjunto de entrenamiento."
      />
      <QueryState query={list} empty={list.data?.length === 0}>
        <section className="card">
          <TrainingTable rows={list.data ?? []} />
        </section>
      </QueryState>
    </>
  );
}

function TrainingTable({ rows }: { rows: Schemas["TrainingOut"][] }) {
  return (
    <table className="table">
      <thead>
        <tr>
          <th>#</th>
          <th>Conjunto</th>
          <th>Tarea</th>
          <th>Estado</th>
          <th>Pedido por</th>
          <th>Creado</th>
          <th>Duración</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((t) => (
          <tr key={t.id}>
            <td>
              <Link to={`/laboratorio/entrenamientos/${t.id}`}>Entrenamiento {t.id}</Link>
            </td>
            <td>
              <Link to={`/laboratorio/conjuntos/${t.dataset_id}`}>{t.dataset_name}</Link>
            </td>
            <td>{t.task ?? "—"}</td>
            <td>
              <Badge value={t.state} />
              {t.attempts > 1 && <span className="small muted"> intento {t.attempts}</span>}
            </td>
            <td>{t.user}</td>
            <td>{dateTime(t.created_at)}</td>
            <td>{duration(t.started_at, t.finished_at)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function duration(start?: string | null, end?: string | null): string {
  if (!start) return "—";
  const s = (new Date(end ?? Date.now()).getTime() - new Date(start).getTime()) / 1000;
  return seconds(s) + (end ? "" : " (en curso)");
}

export function TrainingDetailPage() {
  const id = Number(useParams().id);
  const t = useQuery({
    queryKey: ["training", id],
    queryFn: () => call(api.GET("/api/trainings/{training_id}", { params: { path: { training_id: id } } })),
    refetchInterval: (q) => (q.state.data && ACTIVE.has(q.state.data.state) ? 3000 : false),
  });
  const d = t.data;
  return (
    <>
      <PageHeader title={`Entrenamiento ${id}`} description="Clásicos frente al cuántico: F1 de CV, tiempos e hiperparámetros elegidos">
        <ExportMenu csv={`/api/trainings/${id}/export.csv`} pdf={`/api/trainings/${id}/export.pdf`} />
      </PageHeader>
      <QueryState query={t}>
        {d && (
          <>
            <section className="card">
              <dl className="facts">
                <dt>Conjunto</dt>
                <dd>
                  <Link to={`/laboratorio/conjuntos/${d.dataset_id}`}>{d.dataset_name}</Link>
                </dd>
                <dt>Tarea</dt>
                <dd>{d.task ?? "—"}</dd>
                <dt>Estado</dt>
                <dd>
                  <Badge value={d.state} /> {d.attempts > 0 && <span className="small muted">intentos: {d.attempts}</span>}
                </dd>
                <dt>Pedido por</dt>
                <dd>{d.user}</dd>
                <dt>Duración</dt>
                <dd>{duration(d.started_at, d.finished_at)}</dd>
              </dl>
              {d.error && <ErrorBox error={new Error(d.error)} title="Error" />}
              {ACTIVE.has(d.state) && (
                <div className="progress" role="progressbar" aria-label="Entrenamiento en curso" aria-busy="true">
                  <div className="progress-bar indeterminate" />
                </div>
              )}
            </section>
            {d.state === "completado" && (
              <>
                <div className="split">
                  <section className="card split-classic" aria-label="Modelos clásicos">
                    <header className="card-header">
                      <div className="card-titles">
                        <h2>Clásicos</h2>
                        <span className="card-subtitle">Random Forest · XGBoost · SVM clásico (control)</span>
                      </div>
                    </header>
                    <ModelCards models={d.classical} />
                  </section>
                  <section className="card split-quantum" aria-label="Modelo cuántico">
                    <header className="card-header">
                      <div className="card-titles">
                        <h2>Cuántico</h2>
                        <span className="card-subtitle">QSVC (simulado)</span>
                      </div>
                    </header>
                    <ModelCards models={d.quantum} />
                  </section>
                </div>
                <Can anyOf={[P.TRAIN_MODELS]}>
                  <ClassifyDataset trainingId={id} />
                </Can>
              </>
            )}
          </>
        )}
      </QueryState>
    </>
  );
}

function ModelCards({ models }: { models: Schemas["ModelSummary"][] }) {
  const { modelColor } = useTheme();
  return (
    <>
      {models.map((m) => (
        <article key={m.id} className="model-card">
          <h3>
            <span className={m.model_type === "svm" ? "swatch dashed" : "swatch"} style={{ background: m.model_type === "svm" ? undefined : modelColor[m.model_type], borderColor: modelColor[m.model_type] }} aria-hidden="true" />
            {m.display_name}
            {m.deleted && <span className="badge tone-bad">archivo eliminado</span>}
          </h3>
          <dl className="facts">
            <dt>F1 macro (CV)</dt>
            <dd>
              <strong>
                {num(m.cv_f1_macro)} ± {num(m.cv_f1_macro_std)}
              </strong>{" "}
              <span className="small muted">({m.cv_folds ?? "—"} pliegues)</span>
            </dd>
            <dt>Búsqueda en CV</dt>
            <dd>{seconds(m.cv_search_s)}</dd>
            <dt>Entrenamiento final</dt>
            <dd>{seconds(m.train_s)}</dd>
            {m.qubits !== null && m.qubits !== undefined && (
              <>
                <dt>Qubits</dt>
                <dd>{m.qubits}</dd>
              </>
            )}
            <dt>Hiperparámetros</dt>
            <dd>
              <code className="small">
                {Object.entries(m.hyperparameters)
                  .map(([k, v]) => `${k}=${JSON.stringify(v)}`)
                  .join(", ")}
              </code>
            </dd>
            {Object.keys(m.flags).length > 0 && (
              <>
                <dt>Indicadores</dt>
                <dd className="small">
                  {Object.entries(m.flags)
                    .map(([k, v]) => `${k}: ${JSON.stringify(v)}`)
                    .join(", ")}
                </dd>
              </>
            )}
          </dl>
        </article>
      ))}
    </>
  );
}

function ClassifyDataset({ trainingId }: { trainingId: number }) {
  const navigate = useNavigate();
  const [dataset, setDataset] = useState("");
  const sets = useQuery({
    queryKey: ["datasets", "clasificacion", false],
    queryFn: () => call(api.GET("/api/datasets", { params: { query: { purpose: "clasificacion" } } })),
  });
  const run = useMutation({
    mutationFn: () =>
      call(api.POST("/api/dataset-classifications", { body: { training_id: trainingId, dataset_id: Number(dataset) } })),
    onSuccess: (j) => navigate(`/laboratorio/comparacion/${j.id}`),
  });
  return (
    <section className="card no-print">
      <h2>Clasificar un conjunto con estos modelos</h2>
      <div className="filters">
        <Field label="Conjunto de clasificación" hint="Tiene que tener todos los atributos del entrenamiento.">
          <select value={dataset} onChange={(e) => setDataset(e.target.value)}>
            <option value="">Elegí…</option>
            {sets.data?.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name} ({d.rows} filas)
              </option>
            ))}
          </select>
        </Field>
        <div className="field">
          <button type="button" disabled={!dataset || run.isPending} onClick={() => run.mutate()}>
            Clasificar
          </button>
        </div>
      </div>
      <ErrorBox error={run.error} />
    </section>
  );
}
