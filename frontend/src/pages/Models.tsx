import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, call, type Schemas } from "../api/client";
import { ModelParams } from "../components/ModelParams";
import { ErrorBox, Field, Notice, PageHeader, QueryState } from "../components/ui";
import { dateTime, int, pct, TASK_LABEL } from "../lib/format";

export function ModelsPage() {
  const qc = useQueryClient();
  const [task, setTask] = useState<Schemas["Task"]>("binaria");
  const [type, setType] = useState<string>("");
  const [params, setParams] = useState<string | null>(null);
  const models = useQuery({
    queryKey: ["models", task, type],
    queryFn: () =>
      call(
        api.GET("/api/models", {
          params: { query: { task, model_type: (type || undefined) as Schemas["ModelType"] | undefined } },
        }),
      ),
  });
  const active = useQuery({ queryKey: ["active"], queryFn: () => call(api.GET("/api/config/active")) });
  const activate = useMutation({
    mutationFn: (m: Schemas["ModelOut"]) =>
      call(api.PUT("/api/config/active", { body: { model_type: m.model_type, task: m.task, version: m.version } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["models"] });
      qc.invalidateQueries({ queryKey: ["active"] });
    },
  });
  const scan = useMutation({
    mutationFn: () => call(api.POST("/api/models/scan")),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["models"] }),
  });
  return (
    <>
      <PageHeader
        title="Modelos"
        description="Artefactos registrados y modelo activo por algoritmo y tarea"
        info="Se leen de /artifacts (solo lectura); la huella SHA-256 se verifica antes de cargar. El SVM clásico (control) se registra para el panel pero no clasifica."
      >
        <button type="button" className="secondary" disabled={scan.isPending} onClick={() => scan.mutate()}>
          {scan.isPending ? "Escaneando…" : "Escanear artefactos"}
        </button>
      </PageHeader>
      {scan.data && (
        <Notice kind="ok">
          Escaneo: {scan.data.registered.length} nuevos, {scan.data.rejected.length} rechazados,{" "}
          {scan.data.already_registered} ya registrados.
        </Notice>
      )}
      <ErrorBox error={scan.error ?? activate.error} />
      <section className="card">
        <h2>Modelos activos</h2>
        <QueryState query={active}>
          <table className="table compact">
            <thead>
              <tr>
                <th>Modelo</th>
                <th>Tarea</th>
                <th>Versión</th>
                <th>Condición</th>
                <th>Cargado</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {active.data?.map((a) => (
                <tr key={`${a.model_type}-${a.task}`}>
                  <td>{a.display_name ?? a.model_type}</td>
                  <td>{TASK_LABEL[a.task]}</td>
                  <td className="small">{a.version ?? "—"}</td>
                  <td>{a.size ? `n = ${int(a.size)} · ${pct(a.attack_proportion, 0)}` : "—"}</td>
                  <td>{a.loaded ? "sí" : `no${a.unavailable_reason ? ` (${a.unavailable_reason})` : ""}`}</td>
                  <td>
                    {a.version && (
                      <button type="button" className="link" onClick={() => setParams(params === a.version ? null : a.version!)}>
                        {params === a.version ? "Ocultar parámetros" : "Parámetros"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </QueryState>
        {params && (
          <>
            <h3>Parámetros de entrenamiento de {params}</h3>
            <ModelParams version={params} />
          </>
        )}
      </section>
      <div className="filters">
        <Field label="Tarea">
          <select value={task} onChange={(e) => setTask(e.target.value as Schemas["Task"])}>
            <option value="binaria">Binaria</option>
            <option value="multiclase">Multiclase</option>
          </select>
        </Field>
        <Field label="Algoritmo">
          <select value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">Todos</option>
            <option value="rf">Random Forest</option>
            <option value="xgb">XGBoost</option>
            <option value="qsvc">QSVC (simulado)</option>
            <option value="svm">SVM clásico (control)</option>
          </select>
        </Field>
      </div>
      <section className="card">
        <QueryState query={models} empty={models.data?.length === 0}>
          <table className="table compact">
            <thead>
              <tr>
                <th>Versión</th>
                <th>Modelo</th>
                <th>Condición</th>
                <th>Registrado</th>
                <th>Estado</th>
              </tr>
            </thead>
            <tbody>
              {models.data?.map((m) => (
                <tr key={m.version}>
                  <td className="small">{m.version}</td>
                  <td>{m.display_name}</td>
                  <td>
                    n = {int(m.size)} · {pct(m.attack_proportion, 0)}
                  </td>
                  <td>{dateTime(m.registered_at)}</td>
                  <td>
                    {m.active ? (
                      <span className="badge tone-ok">activo</span>
                    ) : m.model_type === "svm" ? (
                      <span className="muted small">control (no clasifica)</span>
                    ) : (
                      <button type="button" className="small-button" disabled={activate.isPending} onClick={() => activate.mutate(m)}>
                        Activar
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </QueryState>
      </section>
    </>
  );
}
