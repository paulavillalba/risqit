import type { Schemas } from "../api/client";
import { int, seconds } from "../lib/format";

const ROLE_LABEL: Record<string, string> = {
  atributo: "Atributo",
  etiqueta: "Etiqueta",
  excluida: "Excluida",
  seudonimizada: "Seudonimizada",
};

/** Pre-validation report (also the stored "ficha" of a confirmed dataset). */
export function DatasetReportView({
  report,
  pseudonymize,
  onTogglePseudo,
}: {
  report: Schemas["DatasetReport"];
  pseudonymize?: Set<string>;
  onTogglePseudo?: (column: string) => void;
}) {
  return (
    <div className="report">
      <h3>Checklist</h3>
      <ul className="checklist" aria-label="Checklist de validación">
        {report.checklist.map((c) => (
          <li key={c.item} className={c.ok ? "ok" : "fail"}>
            <span aria-hidden="true">{c.ok ? "✔" : "✘"}</span> {c.item}
            <span className="sr-only">{c.ok ? " (cumple)" : " (no cumple)"}</span>
            {c.reason && <div className="small">{c.reason}</div>}
          </li>
        ))}
      </ul>
      <dl className="facts">
        <dt>Codificación</dt>
        <dd>{report.encoding ?? "—"}</dd>
        <dt>Separador</dt>
        <dd>{report.delimiter ?? "—"}</dd>
        <dt>Filas / columnas del archivo</dt>
        <dd>
          {int(report.rows_raw)} / {int(report.columns_raw)}
        </dd>
        <dt>Filas finales</dt>
        <dd>{int(report.rows_final)}</dd>
        {report.task && (
          <>
            <dt>Tarea inferida</dt>
            <dd>{report.task}</dd>
          </>
        )}
        {report.components !== null && report.components !== undefined && (
          <>
            <dt>Componentes PCA / qubits</dt>
            <dd>{report.components}</dd>
          </>
        )}
        {report.subsample?.applied && (
          <>
            <dt>Submuestreo</dt>
            <dd>
              {int(report.subsample.rows_before)} → {int(report.subsample.rows_after)} ({report.subsample.method})
            </dd>
          </>
        )}
      </dl>
      <h3>Columnas</h3>
      <table className="table compact">
        <thead>
          <tr>
            <th>Columna</th>
            <th>Uso</th>
            <th>Motivo</th>
            {onTogglePseudo && <th>Seudonimizar</th>}
          </tr>
        </thead>
        <tbody>
          {report.columns.map((c) => (
            <tr key={c.name} className={c.role === "excluida" || c.role === "seudonimizada" ? "muted-row" : undefined}>
              <td>
                <code>{c.name}</code>
              </td>
              <td>{ROLE_LABEL[c.role] ?? c.role}</td>
              <td className="small">{c.reason ?? ""}</td>
              {onTogglePseudo && (
                <td>
                  {c.personal_data && (
                    <input
                      type="checkbox"
                      aria-label={`Seudonimizar ${c.name}`}
                      checked={pseudonymize?.has(c.name) ?? false}
                      onChange={() => onTogglePseudo(c.name)}
                    />
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      {report.cleaning.length > 0 && (
        <>
          <h3>Limpieza (reglas del experimento)</h3>
          <table className="table compact">
            <thead>
              <tr>
                <th>Regla</th>
                <th>Filas eliminadas</th>
                <th>Por clase</th>
              </tr>
            </thead>
            <tbody>
              {report.cleaning.map((r) => (
                <tr key={r.rule}>
                  <td>{r.description}</td>
                  <td>{int(r.rows_removed)}</td>
                  <td className="small">
                    {Object.entries(r.by_class)
                      .map(([k, v]) => `${k}: ${v}`)
                      .join(", ") || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {report.classes.length > 0 && (
        <>
          <h3>Clases</h3>
          <table className="table compact">
            <thead>
              <tr>
                <th>Clase</th>
                <th>Antes de limpiar</th>
                <th>Después</th>
              </tr>
            </thead>
            <tbody>
              {report.classes.map((c) => (
                <tr key={c.name}>
                  <td>{c.name}</td>
                  <td>{int(c.rows_before)}</td>
                  <td>{int(c.rows_after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {report.estimate.length > 0 && (
        <>
          <h3>Tiempo estimado de entrenamiento</h3>
          <ul>
            {report.estimate.map((e) => (
              <li key={e.model_type}>
                {e.model_type.toUpperCase()}: {seconds(e.seconds)}
              </li>
            ))}
          </ul>
          {report.estimate_note && <p className="small muted">{report.estimate_note}</p>}
        </>
      )}
    </div>
  );
}
