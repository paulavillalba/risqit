import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, call, type Schemas } from "../api/client";
import { P } from "../lib/nav";
import { useAuth } from "../lib/auth";
import { dateTime, int, num } from "../lib/format";
import { ConfirmDialog } from "./overlays";
import { Badge, ErrorBox, QueryState } from "./ui";

type Evolution = Schemas["Evolution"];
type Version = Schemas["EvolutionVersion"];

/** Item 10: versions of each active multiclass model (v1 = the reference experiment), macro F1 on
 * the common test set; an administrator rolls back (audited as "reversión"). */
export function EvolutionCard() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const admin = can(P.EDIT_SETTINGS);
  const [target, setTarget] = useState<{ model: Evolution; version: Version } | null>(null);
  const evolution = useQuery({ queryKey: ["evolution"], queryFn: () => call(api.GET("/api/models/evolution")) });
  const activate = useMutation({
    mutationFn: (t: { model: Evolution; version: Version }) =>
      call(api.PUT("/api/config/active", { body: { model_type: t.model.model_type, task: "multiclase", version: t.version.version } })),
    onSuccess: () => {
      for (const key of ["evolution", "active", "models", "retraining"]) qc.invalidateQueries({ queryKey: [key] });
      setTarget(null);
    },
  });
  const rollback = target?.version.activated_at != null;
  return (
    <section className="card flush">
      <header className="card-header">
        <div className="card-titles">
          <h2 id="evolution-title">Evolución de los modelos</h2>
          <span className="card-subtitle">
            tarea multiclase · la versión 1 es el experimento de referencia; las siguientes, reentrenamientos con veredictos
          </span>
        </div>
      </header>
      <QueryState query={evolution} empty={evolution.data?.length === 0}>
        <div className="table-wrap">
          <table className="table compact" aria-label="Evolución de los modelos">
            <thead>
              <tr>
                <th>Modelo</th>
                <th>Versión</th>
                <th>Origen</th>
                <th>F1 macro (prueba)</th>
                <th>Activada por primera vez</th>
                <th>Estado</th>
                {admin && (
                  <th>
                    <span className="sr-only">Acciones</span>
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {evolution.data?.flatMap((m) =>
                m.versions.map((v) => (
                  <tr key={v.version}>
                    <td>{m.display_name}</td>
                    <td>
                      v{v.number}
                      <div className="mono small muted">{v.version}</div>
                    </td>
                    <td>
                      {v.retraining_id == null
                        ? "Experimento de referencia"
                        : `Reentrenamiento ${v.retraining_id} (${int(v.verdicts)} veredictos)`}
                    </td>
                    <td>{num(v.f1_macro)}</td>
                    <td className="nowrap">{v.activated_at ? dateTime(v.activated_at) : "—"}</td>
                    <td>
                      {v.active ? (
                        <Badge value="activo" kind="ok">
                          Activa
                        </Badge>
                      ) : v.activated_at ? (
                        <span className="small muted">Inactiva</span>
                      ) : (
                        <Badge value="no activada" kind="neutral">
                          No activada
                        </Badge>
                      )}
                    </td>
                    {admin && (
                      <td className="row-actions">
                        {!v.active && v.artifact_verified && (
                          <button type="button" className="secondary small" onClick={() => setTarget({ model: m, version: v })}>
                            {v.activated_at ? "Volver a esta versión" : "Activar"}
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </QueryState>
      <ConfirmDialog
        open={target !== null}
        title={rollback ? "¿Volver a esta versión?" : "¿Activar esta versión?"}
        confirmLabel={rollback ? "Volver a esta versión" : "Activar"}
        busy={activate.isPending}
        onConfirm={() => target && activate.mutate(target)}
        onClose={() => {
          setTarget(null);
          activate.reset();
        }}
      >
        <p>
          {target?.model.display_name} (multiclase) va a clasificar con la versión {target?.version.number} (
          <code>{target?.version.version}</code>). La huella SHA-256 se verifica antes de cargarla y el cambio queda en la
          auditoría{rollback ? " como reversión" : ""}.
        </p>
        <ErrorBox error={activate.error} />
      </ConfirmDialog>
    </section>
  );
}
