import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ExportMenu, SidePanel } from "../components/overlays";
import { TrainingFilters, filterTrainings, useTrainingFilters } from "../components/trainingFilters";
import { api, call, type Schemas } from "../api/client";
import { Badge, ErrorBox, Field, MetricLabel, PageHeader, QueryState } from "../components/ui";
import { Can, useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";
import { dateTime, num, seconds } from "../lib/format";
import { parseUtc } from "../lib/dates";
import { P } from "../lib/nav";

const ACTIVE = new Set(["pendiente", "en_proceso"]);

export function TrainingsPage() {
  const { can } = useAuth();
  const list = useQuery({
    queryKey: ["trainings"],
    queryFn: () => call(api.GET("/api/trainings")),
    refetchInterval: (q) => (q.state.data?.some((t) => ACTIVE.has(t.state)) ? 5000 : false),
  });
  const filters = useTrainingFilters();
  const all = list.data ?? [];
  const rows = filterTrainings(all, filters.state);
  return (
    <>
      <PageHeader
        title="Entrenamientos"
        description="Experimentos: los 4 modelos entrenados con el protocolo de referencia sobre un conjunto"
        info="Cada entrenamiento ajusta RF, XGBoost, QSVC (simulado) y el SVM clásico (control) con el mismo pipeline, pliegues y búsqueda de hiperparámetros del experimento de referencia. Para lanzar uno, abrí un conjunto de entrenamiento. Cada usuario puede tener a la vez un número limitado de entrenamientos en cola o en curso (lo fija un administrador). Los resultados también se ven en el Panel, eligiendo el experimento."
      />
      <section className="card filter-card no-print" aria-label="Filtros de entrenamientos">
        <TrainingFilters rows={all} filters={filters} showOwner={can(P.VIEW_ALL_EXPERIMENTS, P.VIEW_ALL_DATASETS)} />
        {filters.active && list.isSuccess && (
          <span className="small muted" aria-live="polite">
            {rows.length} de {all.length} entrenamientos coinciden.
          </span>
        )}
      </section>
      <QueryState query={list}>
        <section className="card">
          <TrainingTable rows={rows} />
          {all.length === 0 && <p className="small muted">Todavía no hay entrenamientos: abrí un conjunto de entrenamiento para lanzar uno.</p>}
          {all.length > 0 && rows.length === 0 && <p className="small muted">Ningún entrenamiento coincide con la búsqueda.</p>}
        </section>
      </QueryState>
    </>
  );
}

/** A Lector sees everyone's trainings but never the datasets: no link to them. */
function useCanOpenDataset() {
  const { me, can } = useAuth();
  return (owner: string) => can(P.VIEW_ALL_DATASETS) || (owner === me?.username && can(P.MANAGE_DATASETS));
}

function TrainingTable({ rows }: { rows: Schemas["TrainingOut"][] }) {
  const canOpenDataset = useCanOpenDataset();
  const { can } = useAuth();
  return (
    <table className="table">
      <thead>
        <tr>
          <th>Nombre</th>
          <th>Conjunto</th>
          <th>Tarea</th>
          <th>Estado</th>
          <th>Pedido por</th>
          <th>Creado</th>
          <th>Duración</th>
        </tr>
      </thead>
      <tbody>
        {/* The reference experiment: always first, never filtered out (it is not a training). */}
        <tr className="reference-row">
          <td>
            {can(P.VIEW_DASHBOARD) ? <Link to="/panel">Experimento de referencia (tesis)</Link> : "Experimento de referencia (tesis)"}
          </td>
          <td>CIC-IDS2017</td>
          <td>binaria y multiclase</td>
          <td>
            <Badge value="referencia" kind="violet">
              Referencia
            </Badge>
          </td>
          <td>—</td>
          <td>—</td>
          <td>—</td>
        </tr>
        {rows.map((t) => (
          <tr key={t.id}>
            <td>
              <Link to={`/laboratorio/entrenamientos/${t.id}`}>{t.name}</Link> <span className="small muted">#{t.id}</span>
            </td>
            <td>{canOpenDataset(t.user) ? <Link to={`/laboratorio/conjuntos/${t.dataset_id}`}>{t.dataset_name}</Link> : t.dataset_name}</td>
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
  const s = ((end ? parseUtc(end).getTime() : Date.now()) - parseUtc(start).getTime()) / 1000;
  return seconds(s) + (end ? "" : " (en curso)");
}

/** Rename a training (only its owner; contract 3.1.0). */
function RenameTraining({ training, onClose }: { training: Schemas["TrainingDetail"]; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(training.name);
  const save = useMutation({
    mutationFn: () =>
      call(api.PATCH("/api/trainings/{training_id}", { params: { path: { training_id: training.id } }, body: { name: name.trim() } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["trainings"] });
      qc.invalidateQueries({ queryKey: ["training", training.id] });
      onClose();
    },
  });
  const trimmed = name.trim();
  return (
    <SidePanel
      open
      title="Cambiar el nombre"
      subtitle="Solo vos podés cambiarlo; queda en el registro de eventos."
      onClose={onClose}
      footer={
        <>
          <button type="button" className="secondary" onClick={onClose}>
            Cancelar
          </button>
          <button type="submit" form="rename-form" disabled={save.isPending || !trimmed || trimmed === training.name}>
            Guardar
          </button>
        </>
      }
    >
      <form
        id="rename-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (trimmed) save.mutate();
        }}
      >
        <Field label="Nombre del entrenamiento" hint="Hasta 120 caracteres. Sirve para encontrarlo en el Panel y en esta lista.">
          <input value={name} maxLength={120} onChange={(e) => setName(e.target.value)} required autoFocus />
        </Field>
        <ErrorBox error={save.error} />
      </form>
    </SidePanel>
  );
}

export function TrainingDetailPage() {
  const id = Number(useParams().id);
  const canOpenDataset = useCanOpenDataset();
  const { me } = useAuth();
  const [renaming, setRenaming] = useState(false);
  const t = useQuery({
    queryKey: ["training", id],
    queryFn: () => call(api.GET("/api/trainings/{training_id}", { params: { path: { training_id: id } } })),
    refetchInterval: (q) => (q.state.data && ACTIVE.has(q.state.data.state) ? 3000 : false),
  });
  const d = t.data;
  return (
    <>
      <PageHeader title={d?.name ?? `Entrenamiento ${id}`} description={`Entrenamiento #${id} · clásicos frente al cuántico: F1 de CV, tiempos e hiperparámetros elegidos`}>
        {d && me?.id === d.user_id && (
          <button type="button" className="secondary" onClick={() => setRenaming(true)}>
            Cambiar el nombre
          </button>
        )}
        <ExportMenu csv={`/api/trainings/${id}/export.csv`} pdf={`/api/trainings/${id}/export.pdf`} />
      </PageHeader>
      {renaming && d && <RenameTraining training={d} onClose={() => setRenaming(false)} />}
      <QueryState query={t}>
        {d && (
          <>
            <section className="card">
              <dl className="facts">
                <dt>Conjunto</dt>
                <dd>
                  {canOpenDataset(d.user) ? <Link to={`/laboratorio/conjuntos/${d.dataset_id}`}>{d.dataset_name}</Link> : d.dataset_name}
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
            <dt>
              <MetricLabel label="F1 macro (CV)" help="f1Cv" />
            </dt>
            <dd>
              <strong>
                {num(m.cv_f1_macro)} ± {num(m.cv_f1_macro_std)}
              </strong>{" "}
              <span className="small muted">({m.cv_folds ?? "—"} pliegues)</span>
            </dd>
            <dt>
              <MetricLabel label="Entrenamiento (total)" help="trainTotal" />
            </dt>
            <dd>
              <strong>{seconds(m.cv_search_s === null || m.train_s === null ? null : m.cv_search_s + m.train_s)}</strong>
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
  const [missing, setMissing] = useState(false);
  return (
    <section className="card no-print classify-block" aria-labelledby="classify-dataset-title">
      <h2 id="classify-dataset-title">Clasificar un conjunto con estos modelos</h2>
      <div className="classify-row">
        <label className="sr-only" htmlFor="classify-dataset">
          Conjunto de clasificación
        </label>
        <select
          id="classify-dataset"
          value={dataset}
          aria-describedby="classify-dataset-hint"
          aria-invalid={missing || undefined}
          onChange={(e) => {
            setDataset(e.target.value);
            setMissing(false);
          }}
        >
          <option value="">Elegí un conjunto de clasificación…</option>
          {sets.data?.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name} ({d.rows} filas)
            </option>
          ))}
        </select>
        <button type="button" disabled={run.isPending} onClick={() => (dataset ? run.mutate() : setMissing(true))}>
          {run.isPending ? "Clasificando…" : "Clasificar"}
        </button>
      </div>
      <p id="classify-dataset-hint" className={missing ? "hint error-text" : "hint"} role={missing ? "alert" : undefined}>
        {missing
          ? "Elegí un conjunto de clasificación."
          : "El conjunto tiene que tener todos los atributos del entrenamiento. Se clasifica con los 4 modelos y el resultado se abre en Comparación."}
      </p>
      <ErrorBox error={run.error} />
    </section>
  );
}
