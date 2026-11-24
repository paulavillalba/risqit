import type { Schemas } from "../api/client";
import { dateTime, int, num, ORIGIN_LABEL, TASK_LABEL } from "../lib/format";
import { Badge, Tooltip } from "./ui";

const MARGIN_TIP =
  "Margen de decisión del SVM: distancia con signo a la frontera de la clase predicha. No es una probabilidad.";
const PROBA_TIP = "Probabilidad de la clase predicha según el modelo, sin calibrar.";

/** Score with its label: probability (RF/XGB) or decision margin (QSVC/SVM) with a tooltip. */
export function ScoreCell({ score, label }: { score: number | null | undefined; label: string }) {
  const isMargin = label.toLowerCase().includes("margen");
  return (
    <span className="score">
      {num(score, 3)}{" "}
      <Tooltip text={isMargin ? MARGIN_TIP : PROBA_TIP}>
        <span className="score-label">{label}</span>
      </Tooltip>
    </span>
  );
}

/** Per-model results of one request; disagreement between models is highlighted. */
export function ResultsTable({ c }: { c: Schemas["ClassificationOut"] }) {
  const done = c.results.filter((r) => r.state === "completado");
  const classes = new Set(done.map((r) => r.predicted_class));
  return (
    <table className="table">
      <thead>
        <tr>
          <th>Modelo</th>
          <th>Estado</th>
          <th>Clase predicha</th>
          <th>Puntaje</th>
          <th>Tiempo de inferencia</th>
        </tr>
      </thead>
      <tbody>
        {c.results.map((r) => (
          <tr key={r.model_type} className={c.disagreement && r.state === "completado" ? "disagree" : undefined}>
            <td>
              {r.display_name}
              <div className="muted small">{r.version}</div>
            </td>
            <td>
              <Badge value={r.state} />
              {r.state === "fallido" && r.error && <div className="small error-text">{r.error}</div>}
              {r.attempts > 1 && <div className="small muted">intentos: {r.attempts}</div>}
            </td>
            <td>
              {r.predicted_class ? (
                <strong className={r.predicted_class === "Benigno" ? "benign" : "attack"}>{r.predicted_class}</strong>
              ) : (
                "—"
              )}
            </td>
            <td>{r.state === "completado" ? <ScoreCell score={r.score} label={r.score_label} /> : "—"}</td>
            <td>{r.time_ms === null || r.time_ms === undefined ? "—" : `${num(r.time_ms, 2)} ms`}</td>
          </tr>
        ))}
      </tbody>
      {c.disagreement && classes.size > 1 && (
        <caption className="caption-warn">Los modelos no coinciden en la clase predicha.</caption>
      )}
    </table>
  );
}

export function RequestSummary({ c }: { c: Schemas["ClassificationOut"] }) {
  return (
    <dl className="facts">
      <dt>Solicitud</dt>
      <dd>#{c.request_id}</dd>
      <dt>Tarea</dt>
      <dd>{TASK_LABEL[c.task]}</dd>
      <dt>Origen</dt>
      <dd>{ORIGIN_LABEL[c.origin]}</dd>
      <dt>Fecha</dt>
      <dd>{dateTime(c.requested_at)}</dd>
      <dt>Usuario</dt>
      <dd>{c.username}</dd>
      {c.test_flow_id !== null && c.test_flow_id !== undefined && (
        <>
          <dt>Flujo de prueba</dt>
          <dd>{c.test_flow_id}</dd>
        </>
      )}
      {c.true_label && (
        <>
          <dt>Etiqueta real</dt>
          <dd>
            <strong>{c.true_label}</strong>
          </dd>
        </>
      )}
      {c.verdict && (
        <>
          <dt>Veredicto del analista</dt>
          <dd>
            {c.verdict.true_class} ({c.verdict.username}, {dateTime(c.verdict.recorded_at)})
          </dd>
        </>
      )}
    </dl>
  );
}

/** Confusion matrix {labels, matrix}: rows = real class, columns = predicted. */
export function ConfusionMatrix({ data, title }: { data: { labels?: unknown; matrix?: unknown } | null | undefined; title?: string }) {
  const labels = (data?.labels as string[] | undefined) ?? [];
  const matrix = (data?.matrix as number[][] | undefined) ?? [];
  if (!labels.length) return <p className="muted">Sin matriz de confusión.</p>;
  const max = Math.max(1, ...matrix.flat());
  return (
    <table className="table confusion" aria-label={title ?? "Matriz de confusión"}>
      {title && <caption>{title}</caption>}
      <thead>
        <tr>
          <th scope="col">Real \ Predicha</th>
          {labels.map((l) => (
            <th key={l} scope="col">
              {l}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {matrix.map((row, i) => (
          <tr key={labels[i]}>
            <th scope="row">{labels[i]}</th>
            {row.map((v, j) => (
              <td
                key={j}
                className={i === j ? "diag" : undefined}
                style={{ background: `rgba(37, 99, 235, ${(0.08 + 0.6 * (v / max)).toFixed(3)})` }}
              >
                {int(v)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
