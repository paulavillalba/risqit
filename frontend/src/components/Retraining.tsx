import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCw } from "lucide-react";
import { useState } from "react";
import { api, call, type Schemas } from "../api/client";
import { dateTime, int, num, seconds } from "../lib/format";
import { ConfirmDialog } from "./overlays";
import { Badge, ErrorBox, Notice, QueryState } from "./ui";

type Job = Schemas["RetrainingOut"];
type Retrained = Schemas["RetrainedModel"];

function delta(a: number | null | undefined, b: number | null | undefined): string {
  if (a == null || b == null) return "—";
  const d = b - a;
  return `${d >= 0 ? "+" : "−"}${num(Math.abs(d), 3)}`;
}

/** Item 9: retraining with the analysts' verdicts (administrators). The new models are compared
 * on the common test set with the active ones and activated by hand. */
export function RetrainingCard() {
  const qc = useQueryClient();
  const [classicOnly, setClassicOnly] = useState(true);
  const [confirm, setConfirm] = useState(false);
  const [activating, setActivating] = useState<Retrained | null>(null);
  const list = useQuery({
    queryKey: ["retraining"],
    queryFn: () => call(api.GET("/api/retraining")),
    refetchInterval: (q) =>
      q.state.data?.items.some((j) => j.state === "pendiente" || j.state === "en_proceso") ? 5000 : false,
  });
  const start = useMutation({
    mutationFn: () => call(api.POST("/api/retraining", { body: { classic_only: classicOnly } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["retraining"] });
      setConfirm(false);
    },
  });
  const activate = useMutation({
    mutationFn: (m: Retrained) =>
      call(api.PUT("/api/config/active", { body: { model_type: m.model_type, task: "multiclase", version: m.new.version } })),
    onSuccess: () => {
      for (const key of ["retraining", "models", "active", "evolution"]) qc.invalidateQueries({ queryKey: [key] });
      setActivating(null);
    },
  });
  const ready = list.data?.readiness;
  const estimate = ready ? (classicOnly ? ready.estimate_classic_s : ready.estimate_qsvc_s) : null;
  return (
    <section className="card">
      <header className="card-header">
        <div className="card-titles">
          <h2 id="retraining-title">Reentrenamiento con veredictos</h2>
          <span className="card-subtitle">
            submuestra de entrenamiento de referencia + flujos con veredicto; nunca el conjunto de prueba
          </span>
        </div>
      </header>
      <QueryState query={list}>
        {ready && (
          <>
            <dl className="facts">
              <div className="facts-row">
                <dt>Veredictos</dt>
                <dd>
                  {int(ready.verdicts)} de {int(ready.min_verdicts)} necesarios ({int(ready.verdict_flows)} flujos)
                </dd>
              </div>
              <div className="facts-row">
                <dt>Base</dt>
                <dd>{ready.base_rows != null ? `${int(ready.base_rows)} flujos (${ready.condition})` : "no disponible"}</dd>
              </div>
              <div className="facts-row">
                <dt>Tiempo estimado</dt>
                <dd>{estimate != null ? `≈ ${seconds(estimate)}` : "—"}</dd>
              </div>
            </dl>
            <label className="check">
              <input type="checkbox" checked={classicOnly} onChange={(e) => setClassicOnly(e.target.checked)} /> Solo los modelos
              clásicos (Random Forest y XGBoost; el QSVC simulado tarda mucho más)
            </label>
            {ready.reasons.length > 0 && (
              <Notice kind="info">
                {ready.reasons.map((r) => (
                  <div key={r}>{r}</div>
                ))}
              </Notice>
            )}
            <div className="actions">
              <button type="button" disabled={!ready.can_start} onClick={() => setConfirm(true)}>
                <RotateCw size={16} aria-hidden="true" /> Reentrenar
              </button>
            </div>
            <p className="small muted">
              La estimación sale de los tiempos reales del experimento (1 hilo por modelo). Los modelos nuevos se evalúan una vez
              sobre el conjunto de prueba común y quedan registrados sin activar: los activa un administrador.
            </p>
          </>
        )}
        {list.data && list.data.items.length > 0 && (
          <div className="stack">
            {list.data.items.map((job) => (
              <JobBlock key={job.id} job={job} onActivate={setActivating} />
            ))}
          </div>
        )}
      </QueryState>
      <ConfirmDialog
        open={confirm}
        title="¿Lanzar el reentrenamiento?"
        confirmLabel="Reentrenar"
        busy={start.isPending}
        onConfirm={() => start.mutate()}
        onClose={() => {
          setConfirm(false);
          start.reset();
        }}
      >
        <p>
          Se entrenan {classicOnly ? "Random Forest y XGBoost" : "Random Forest, XGBoost y el QSVC (simulado)"} con la submuestra de
          referencia más los {int(ready?.verdict_flows)} flujos con veredicto. Tiempo estimado: {estimate != null ? `≈ ${seconds(estimate)}` : "—"}.
          Los modelos activos no cambian hasta que los actives.
        </p>
        <ErrorBox error={start.error} />
      </ConfirmDialog>
      <ConfirmDialog
        open={activating !== null}
        title="¿Activar el modelo reentrenado?"
        confirmLabel="Activar"
        busy={activate.isPending}
        onConfirm={() => activating && activate.mutate(activating)}
        onClose={() => {
          setActivating(null);
          activate.reset();
        }}
      >
        <p>
          <strong>{activating?.display_name}</strong> (multiclase) va a clasificar con <code>{activating?.new.version}</code>. La huella
          SHA-256 se verifica antes de cargarlo; el cambio queda auditado y se puede revertir desde «Evaluación de modelos».
        </p>
        <ErrorBox error={activate.error} />
      </ConfirmDialog>
    </section>
  );
}

function JobBlock({ job, onActivate }: { job: Job; onActivate: (m: Retrained) => void }) {
  return (
    <div className="subcard">
      <div className="row-between">
        <strong>Reentrenamiento {job.id}</strong>
        <Badge value={job.state} />
      </div>
      <div className="small muted">
        {dateTime(job.created_at)} · {job.username} · {job.classic_only ? "solo clásicos" : "con QSVC"} · {int(job.verdicts)} veredictos (
        {int(job.verdict_flows)} flujos) + {int(job.base_rows)} de la base · estimado {seconds(job.estimate_s)}
      </div>
      {job.error && <Notice kind="error">{job.error}</Notice>}
      {job.models.length > 0 && (
        <div className="table-wrap">
          <table className="table compact" aria-label={`Comparación del reentrenamiento ${job.id}`}>
            <thead>
              <tr>
                <th>Modelo</th>
                <th>F1 macro activo</th>
                <th>F1 macro nuevo</th>
                <th>Diferencia</th>
                <th>Exactitud nueva</th>
                <th>Estado</th>
                <th>
                  <span className="sr-only">Acciones</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {job.models.map((m) => (
                <tr key={m.new.version}>
                  <td>
                    {m.display_name}
                    <div className="mono small muted">{m.new.version}</div>
                  </td>
                  <td>{num(m.active?.f1_macro)}</td>
                  <td>{num(m.new.f1_macro)}</td>
                  <td>{delta(m.active?.f1_macro, m.new.f1_macro)}</td>
                  <td>{num(m.new.accuracy)}</td>
                  <td>
                    {m.is_active ? (
                      <Badge value="activo" kind="ok">
                        Activo
                      </Badge>
                    ) : m.activated_at ? (
                      <span className="small muted">Activado antes</span>
                    ) : (
                      <Badge value="no activada" kind="neutral">
                        No activada
                      </Badge>
                    )}
                  </td>
                  <td className="row-actions">
                    <button type="button" className="secondary small" disabled={m.is_active} onClick={() => onActivate(m)}>
                      Activar
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
