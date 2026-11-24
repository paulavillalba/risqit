import type { Schemas } from "../api/client";
import { dateTime, int, num, ORIGIN_LABEL, pct, TASK_LABEL } from "../lib/format";
import { accessibleShade, matrixBorder, matrixShade } from "../lib/colors";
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

const BINARY_NAMES: Record<string, string> = {
  "Benigno|Benigno": "Verdaderos negativos",
  "Benigno|Ataque": "Falsos positivos",
  "Ataque|Benigno": "Falsos negativos",
  "Ataque|Ataque": "Verdaderos positivos",
};

/** Class names may break between words of a CamelCase name (FuerzaBruta → Fuerza·Bruta). */
function breakable(label: string) {
  const parts = label.split(/(?<=[a-z])(?=[A-Z][a-z]{2,})/);
  return parts.flatMap((p, i) => (i ? [<wbr key={i} />, p] : [p]));
}

/** Plain-Spanish summary of a confusion matrix. */
export function confusionSummary(labels: string[], matrix: number[][], model: string): string {
  const benign = labels.indexOf("Benigno");
  const total = matrix.flat().reduce((a, b) => a + b, 0);
  if (labels.length === 2 && benign >= 0) {
    const attack = 1 - benign;
    const attacks = matrix[attack][0] + matrix[attack][1];
    const detected = matrix[attack][attack];
    const benigns = matrix[benign][0] + matrix[benign][1];
    const flagged = matrix[benign][attack];
    return `De ${int(attacks)} ataques, ${model} detectó ${int(detected)} y dejó pasar ${int(attacks - detected)}; marcó como ataque ${int(flagged)} de ${int(benigns)} flujos benignos.`;
  }
  const right = labels.reduce((a, _, i) => a + matrix[i][i], 0);
  let worst = { n: 0, from: "", to: "" };
  matrix.forEach((row, i) => row.forEach((v, j) => i !== j && v > worst.n && (worst = { n: v, from: labels[i], to: labels[j] })));
  let text = `De ${int(total)} flujos, ${model} asignó la clase correcta a ${int(right)} (${pct(total ? right / total : 0, 1)}).`;
  if (benign >= 0) {
    const attacks = matrix.reduce((a, row, i) => (i === benign ? a : a + row.reduce((x, y) => x + y, 0)), 0);
    const missed = matrix.reduce((a, row, i) => (i === benign ? a : a + row[benign]), 0);
    const benigns = matrix[benign].reduce((a, b) => a + b, 0);
    const flagged = benigns - matrix[benign][benign];
    text += ` Dejó pasar como benignos ${int(missed)} de ${int(attacks)} ataques y marcó como ataque ${int(flagged)} de ${int(benigns)} flujos benignos.`;
  }
  if (worst.n > 0) text += ` La confusión más frecuente: ${int(worst.n)} flujos de ${worst.from} asignados como ${worst.to}.`;
  return text;
}

/** Row percentages in tenths of a percent that add up to exactly 1000 (100,0 %): largest
 * remainder, ties to the leftmost cell. An empty row is all zeros. */
export function rowTenths(row: number[]): number[] {
  const total = row.reduce((a, b) => a + b, 0);
  if (!total) return row.map(() => 0);
  const raw = row.map((v) => (v * 1000) / total);
  const out = raw.map(Math.floor);
  let rest = 1000 - out.reduce((a, b) => a + b, 0);
  const order = raw.map((r, i) => ({ i, frac: r - out[i] })).sort((a, b) => b.frac - a.frac || a.i - b.i);
  for (const { i } of order) {
    if (rest <= 0) break;
    out[i] += 1;
    rest -= 1;
  }
  return out;
}

/** Confusion matrix: rows = real class, columns = assigned class. Each cell shows the share of
 * its real class (one decimal, each row adds up to 100,0 %) and the count; in the binary task
 * each cell is named (VN, FP, FN, VP). A sentence below says what it means. Colors: correct in
 * green, errors in red, stronger when larger; the text color is chosen per cell for contrast.
 * The axis titles live inside the table so they always sit next to the labels. */
export function ConfusionMatrix({
  data,
  title = "Matriz de confusión",
  model = "el modelo",
}: {
  data: { labels?: unknown; matrix?: unknown } | null | undefined;
  title?: string;
  model?: string;
}) {
  const { theme } = useTheme();
  const labels = (data?.labels as string[] | undefined) ?? [];
  const matrix = (data?.matrix as number[][] | undefined) ?? [];
  if (!labels.length) return <p className="muted">Sin matriz de confusión.</p>;
  const dark = theme === "dark";
  const binary = labels.length === 2;
  const width = `${(100 / labels.length).toFixed(3)}%`;
  return (
    <>
      <div className="cm">
        <table className={`cm-table ${binary ? "cm-binary" : "cm-multi"}`} aria-label={title}>
          <thead>
            <tr aria-hidden="true">
              <td colSpan={2} className="cm-blank" />
              <td colSpan={labels.length} className="cm-axis-x">
                Clase asignada
              </td>
            </tr>
            <tr>
              <td className="cm-blank" aria-hidden="true" />
              <th scope="col" className="cm-corner">
                <span className="sr-only">Clase real \ clase asignada</span>
              </th>
              {labels.map((l) => (
                <th key={l} scope="col" style={{ width }}>
                  {breakable(l)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {matrix.map((row, i) => {
              const tenths = rowTenths(row);
              return (
                <tr key={labels[i]}>
                  {i === 0 && (
                    <td rowSpan={matrix.length} className="cm-axis-y" aria-hidden="true">
                      <span>Clase real</span>
                    </td>
                  )}
                  <th scope="row" title={labels[i]}>
                    {labels[i]}
                  </th>
                  {row.map((v, j) => {
                    const p = tenths[j] / 1000;
                    const diag = i === j;
                    // An empty cell is neutral (no flow, nothing to flag); otherwise green for
                    // correct and red for errors. Errors grow fast (√ of 3× the share) so that
                    // 1 % and 10 % look clearly different.
                    const kind = v === 0 ? "zero" : diag ? "good" : "bad";
                    const t = diag ? p : Math.sqrt(Math.min(1, p * 3));
                    const style =
                      kind === "zero"
                        ? undefined
                        : { ...accessibleShade(matrixShade(kind, dark), t), borderColor: matrixBorder(kind, dark) };
                    const name = binary ? BINARY_NAMES[`${labels[i]}|${labels[j]}`] : undefined;
                    return (
                      <td
                        key={j}
                        className={`cm-${kind}`}
                        title={`${labels[i]} asignado como ${labels[j]}: ${int(v)} ${v === 1 ? "flujo" : "flujos"} (${pct(p, 1)} de los flujos de ${labels[i]})`}
                        style={style}
                      >
                        <span className="cm-pct">{pct(p, 1)}</span>
                        <span className="cm-count">{int(v)} {v === 1 ? "flujo" : "flujos"}</span>
                        {name && <span className="cm-name">{name}</span>}
                        <span className="sr-only">
                          {" "}
                          (real {labels[i]}, asignada {labels[j]})
                        </span>
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="cm-summary">{confusionSummary(labels, matrix, model)}</p>
      <div className="cm-legend" aria-hidden="true">
        <span>
          <i style={{ background: matrixShade("good", dark)(0.6), borderColor: matrixBorder("good", dark) }} /> Asignación correcta
        </span>
        <span>
          <i style={{ background: matrixShade("bad", dark)(0.6), borderColor: matrixBorder("bad", dark) }} /> Error
        </span>
        {matrix.some((row) => row.includes(0)) && (
          <span>
            <i className="cm-legend-zero" /> Sin flujos
          </span>
        )}
        <span>Cada celda: porcentaje sobre el total de flujos de esa clase real, y cantidad de flujos</span>
      </div>
    </>
  );
}
