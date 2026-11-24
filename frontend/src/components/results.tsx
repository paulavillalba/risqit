import type { Schemas } from "../api/client";
import { dateTime, int, num, ORIGIN_LABEL, pct, TASK_LABEL } from "../lib/format";
import { useTheme } from "../lib/theme";
import { Badge, ClassBadge, Tooltip } from "./ui";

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
              <ClassBadge value={r.predicted_class} wrong={!!c.true_label && !!r.predicted_class && r.predicted_class !== c.true_label} />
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

/** Row-normalized confusion matrix: diagonal in green tones, errors in soft red; the count is
 * in each cell's tooltip and in the accessible label. */
export function ConfusionMatrix({ data, title = "Matriz de confusión" }: { data: { labels?: unknown; matrix?: unknown } | null | undefined; title?: string }) {
  const { theme } = useTheme();
  const labels = (data?.labels as string[] | undefined) ?? [];
  const matrix = (data?.matrix as number[][] | undefined) ?? [];
  if (!labels.length) return <p className="muted">Sin matriz de confusión.</p>;
  const dark = theme === "dark";
  return (
    <>
      <div className="table-wrap">
        <table className="table confusion" aria-label={title}>
          <thead>
            <tr>
              <th scope="col">
                <span className="sr-only">Real \ Predicha</span>
              </th>
              {labels.map((l) => (
                <th key={l} scope="col">
                  {l}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {matrix.map((row, i) => {
              const total = row.reduce((a, b) => a + b, 0) || 1;
              return (
                <tr key={labels[i]}>
                  <th scope="row">{labels[i]}</th>
                  {row.map((v, j) => {
                    const p = v / total;
                    const diag = i === j;
                    const a = diag ? 0.15 + 0.85 * p : p === 0 ? 0 : 0.12 + 0.88 * Math.min(1, p * 4);
                    const rgb = diag ? (dark ? "16, 185, 129" : "13, 148, 116") : dark ? "244, 63, 94" : "225, 29, 72";
                    const strong = diag ? a > 0.55 : a > 0.6;
                    return (
                      <td
                        key={j}
                        title={`${labels[i]} → ${labels[j]}: ${int(v)} flujos (${pct(p, 1)})`}
                        style={{
                          background: a ? `rgba(${rgb}, ${a.toFixed(3)})` : undefined,
                          color: strong ? "#fff" : undefined,
                          fontWeight: diag ? 600 : undefined,
                        }}
                      >
                        {num(p, 2)}
                        <span className="sr-only"> ({int(v)} flujos)</span>
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="small muted" style={{ textAlign: "right", margin: "8px 0 0" }}>
        Filas: clase real · Columnas: clase asignada · proporción por fila (cantidad al pasar el cursor)
      </p>
    </>
  );
}

