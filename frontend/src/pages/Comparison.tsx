import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { ExportMenu } from "../components/overlays";
import { api, call, type Schemas } from "../api/client";
import { ConfusionMatrix } from "../components/results";
import { Badge, ErrorBox, MetricLabel, PageHeader, Pager, QueryState } from "../components/ui";
import { useTheme } from "../lib/theme";
import { dateTime, int, num } from "../lib/format";

const ACTIVE = new Set(["pendiente", "en_proceso"]);

export function ComparisonPage() {
  const list = useQuery({
    queryKey: ["dataset-classifications"],
    queryFn: () => call(api.GET("/api/dataset-classifications")),
    refetchInterval: (q) => (q.state.data?.some((j) => ACTIVE.has(j.state)) ? 3000 : false),
  });
  return (
    <>
      <PageHeader
        title="Comparación"
        description="Clásicos frente al cuántico sobre un conjunto clasificado"
        info="Clasificaciones de conjuntos con los 4 modelos de un entrenamiento, en pantalla partida: clásicos (RF, XGBoost y el SVM clásico de control) frente al cuántico (QSVC simulado). Para lanzar una, abrí un entrenamiento completado."
      />
      <QueryState query={list} empty={list.data?.length === 0}>
        <section className="card">
          <table className="table">
            <thead>
              <tr>
                <th>#</th>
                <th>Conjunto</th>
                <th>Entrenamiento</th>
                <th>Estado</th>
                <th>Pedido por</th>
                <th>Creada</th>
              </tr>
            </thead>
            <tbody>
              {list.data?.map((j) => (
                <tr key={j.id}>
                  <td>
                    <Link to={`/laboratorio/comparacion/${j.id}`}>Clasificación {j.id}</Link>
                  </td>
                  <td>{j.dataset_name}</td>
                  <td>
                    <Link to={`/laboratorio/entrenamientos/${j.training_id}`}>Entrenamiento {j.training_id}</Link>
                  </td>
                  <td>
                    <Badge value={j.state} /> {j.deleted && <span className="small muted">(resultado eliminado)</span>}
                  </td>
                  <td>{j.user}</td>
                  <td>{dateTime(j.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </QueryState>
    </>
  );
}

export function ComparisonDetailPage() {
  const id = Number(useParams().id);
  // The list entry tells the state; the detail only exists once the job is done.
  const job = useQuery({
    queryKey: ["dataset-classifications"],
    queryFn: () => call(api.GET("/api/dataset-classifications")),
    refetchInterval: (q) => (q.state.data?.some((j) => j.id === id && ACTIVE.has(j.state)) ? 3000 : false),
    select: (rows) => rows.find((j) => j.id === id) ?? null,
  });
  const done = job.data?.state === "completado" && !job.data.deleted;
  const detail = useQuery({
    queryKey: ["dataset-classification", id],
    enabled: done,
    queryFn: () => call(api.GET("/api/dataset-classifications/{job_id}", { params: { path: { job_id: id } } })),
  });
  return (
    <>
      <PageHeader title={`Comparación — clasificación ${id}`} description="Clásicos a la izquierda, el cuántico (QSVC) a la derecha">
        {done && (
          <ExportMenu csv={`/api/dataset-classifications/${id}/export.csv`} pdf={`/api/dataset-classifications/${id}/export.pdf`} />
        )}
      </PageHeader>
      <QueryState query={job}>
        {job.data === null && <p className="error">La clasificación no existe.</p>}
        {job.data && !done && (
          <section className="card">
            <p>
              Estado: <Badge value={job.data.state} /> {job.data.deleted && "— el resultado se eliminó con su conjunto."}
            </p>
            {job.data.error && <ErrorBox error={new Error(job.data.error)} />}
          </section>
        )}
        {done && (
          <QueryState query={detail}>
            {detail.data && <Split d={detail.data} />}
          </QueryState>
        )}
      </QueryState>
    </>
  );
}

function Split({ d }: { d: Schemas["DatasetClassificationDetail"] }) {
  return (
    <>
      <section className="card">
        <dl className="facts">
          <dt>Conjunto</dt>
          <dd>
            <Link to={`/laboratorio/conjuntos/${d.dataset_id}`}>{d.dataset_name}</Link>
          </dd>
          <dt>Entrenamiento</dt>
          <dd>
            <Link to={`/laboratorio/entrenamientos/${d.training_id}`}>Entrenamiento {d.training_id}</Link>
          </dd>
          <dt>Filas clasificadas</dt>
          <dd>{int(d.rows)}</dd>
          <dt>Con etiqueta</dt>
          <dd>
            {d.labeled ? "sí" : "no"}
            {d.rows_with_unknown_label > 0 &&
              ` (${int(d.rows_with_unknown_label)} filas con etiquetas que el entrenamiento no tenía: fuera de las métricas)`}
          </dd>
          <dt>Desacuerdos entre modelos</dt>
          <dd>{int(d.disagreements)}</dd>
        </dl>
      </section>
      <div className="split">
        <section className="card split-classic" aria-label="Modelos clásicos">
          <header className="card-header">
            <div className="card-titles">
              <h2>Clásicos</h2>
              <span className="card-subtitle">Random Forest · XGBoost · SVM clásico (control)</span>
            </div>
          </header>
          {d.classical.map((m) => (
            <ResultCard key={m.model_type} m={m} />
          ))}
        </section>
        <section className="card split-quantum" aria-label="Modelo cuántico">
          <header className="card-header">
            <div className="card-titles">
              <h2>Cuántico</h2>
              <span className="card-subtitle">QSVC (simulado)</span>
            </div>
          </header>
          {d.quantum.map((m) => (
            <ResultCard key={m.model_type} m={m} />
          ))}
        </section>
      </div>
      {d.disagreements > 0 && <Disagreements id={d.id} />}
    </>
  );
}

function ResultCard({ m }: { m: Schemas["ModelResultSummary"] }) {
  const { modelColor } = useTheme();
  return (
    <article className="model-card">
      <h3>
        <span className={m.model_type === "svm" ? "swatch dashed" : "swatch"} style={{ background: m.model_type === "svm" ? undefined : modelColor[m.model_type], borderColor: modelColor[m.model_type] }} aria-hidden="true" />
        {m.display_name}
      </h3>
      <dl className="facts">
        <dt>
          <MetricLabel label="Inferencia / flujo" help="inference" />
        </dt>
        <dd>{num(m.time_per_flow_ms, 3)} ms</dd>
        {m.f1_macro !== null && m.f1_macro !== undefined && (
          <>
            <dt>
              <MetricLabel label="F1 macro" help="f1Lab" />
            </dt>
            <dd>
              <strong>{num(m.f1_macro)}</strong>
            </dd>
            <dt>
              <MetricLabel label="Precisión macro" help="precision" />
            </dt>
            <dd>{num(m.precision_macro)}</dd>
            <dt>
              <MetricLabel label="Exhaustividad macro" help="recall" />
            </dt>
            <dd>{num(m.recall_macro)}</dd>
          </>
        )}
        <dt>Conteo por clase predicha</dt>
        <dd>
          {Object.entries(m.counts)
            .map(([k, v]) => `${k}: ${int(v as number)}`)
            .join(" · ")}
        </dd>
      </dl>
      {m.per_class && (
        <table className="table compact">
          <thead>
            <tr>
              <th>Clase</th>
              <th>
                <MetricLabel label="Precisión" help="precision" />
              </th>
              <th>
                <MetricLabel label="Exhaustividad" help="recall" />
              </th>
              <th>
                <MetricLabel label="F1" help="f1Lab" />
              </th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(m.per_class as Record<string, { precision: number; recall: number; f1: number }>).map(([c, v]) => (
              <tr key={c}>
                <td>{c}</td>
                <td>{num(v.precision)}</td>
                <td>{num(v.recall)}</td>
                <td>{num(v.f1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {m.confusion_matrix && <ConfusionMatrix data={m.confusion_matrix} title={`Matriz de confusión de ${m.display_name}`} model={m.display_name} />}
    </article>
  );
}

function Disagreements({ id }: { id: number }) {
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["disagreements", id, page],
    queryFn: () =>
      call(
        api.GET("/api/dataset-classifications/{job_id}/disagreements", {
          params: { path: { job_id: id }, query: { page, page_size: 20 } },
        }),
      ),
  });
  const models = ["rf", "xgb", "svm", "qsvc"];
  return (
    <section className="card">
      <h2>Filas con desacuerdo</h2>
      <QueryState query={q}>
        <table className="table compact">
          <thead>
            <tr>
              <th>Fila</th>
              <th>Etiqueta real</th>
              {models.map((m) => (
                <th key={m}>{m.toUpperCase()}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {q.data?.items.map((r) => (
              <tr key={r.row}>
                <td>{r.row}</td>
                <td>{r.true_label ?? "—"}</td>
                {models.map((m) => (
                  <td key={m}>{r.predictions[m]}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {q.data && <Pager page={page} pageSize={20} total={q.data.total} onPage={setPage} />}
      </QueryState>
    </section>
  );
}
