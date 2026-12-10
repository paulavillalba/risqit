import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { api, call, type Schemas } from "../api/client";
import { ModelParams } from "../components/ModelParams";
import { RetrainingCard } from "../components/Retraining";
import { ConfirmDialog, RowMenu, SidePanel } from "../components/overlays";
import { Badge, ErrorBox, FilterSelect, Notice, PageHeader, QueryState, UnloadedModelsNotice } from "../components/ui";
import { dateTime, int, pct, TASK_LABEL } from "../lib/format";

type ModelOut = Schemas["ModelOut"];

export function ModelsPage() {
  const qc = useQueryClient();
  const [task, setTask] = useState<Schemas["Task"]>("binaria");
  const [type, setType] = useState<string>("");
  const [params, setParams] = useState<string | null>(null);
  const [activating, setActivating] = useState<ModelOut | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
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
    mutationFn: (m: ModelOut) =>
      call(api.PUT("/api/config/active", { body: { model_type: m.model_type, task: m.task, version: m.version } })),
    onSuccess: (_, m) => {
      qc.invalidateQueries({ queryKey: ["models"] });
      qc.invalidateQueries({ queryKey: ["active"] });
      setActivating(null);
      setFlash(`${m.display_name} (${TASK_LABEL[m.task]}) ahora usa ${m.version}.`);
    },
  });
  const scan = useMutation({
    mutationFn: () => call(api.POST("/api/models/scan")),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["models"] });
      setFlash(
        `Escaneo: ${r.registered.length} nuevos, ${r.results_only.length} solo con resultados, ${r.verified.length} artefactos verificados, ${r.rejected.length} rechazados, ${r.already_registered} ya registrados.`,
      );
    },
  });
  return (
    <>
      <PageHeader
        title="Modelos"
        description="Modelos del experimento de referencia, reentrenamientos y modelo activo por algoritmo y tarea"
        info="Se leen de /artifacts (solo lectura); la huella SHA-256 se verifica antes de cargar. Sin los artefactos (clon limpio), los modelos se registran solo con sus resultados (results/referencia): el panel los muestra pero no clasifican. El SVM clásico (control) se registra para el panel pero no clasifica."
      >
        <button type="button" className="secondary" disabled={scan.isPending} onClick={() => scan.mutate()}>
          <RefreshCw size={16} aria-hidden="true" /> {scan.isPending ? "Escaneando…" : "Escanear artefactos"}
        </button>
      </PageHeader>
      {flash && <Notice kind="ok">{flash}</Notice>}
      <ErrorBox error={scan.error} />
      {active.data && (
        <UnloadedModelsNotice models={active.data.map((a) => ({ ...a, reason: a.unavailable_reason }))} />
      )}
      <section className="card flush">
        <header className="card-header">
          <div className="card-titles">
            <h2>Modelos activos</h2>
            <span className="card-subtitle">los que usa la clasificación</span>
          </div>
        </header>
        <QueryState query={active}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Modelo</th>
                  <th>Tarea</th>
                  <th>Versión</th>
                  <th>Condición</th>
                  <th>Cargado</th>
                  <th>
                    <span className="sr-only">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {active.data?.map((a) => (
                  <tr key={`${a.model_type}-${a.task}`}>
                    <td>{a.display_name ?? a.model_type}</td>
                    <td>{TASK_LABEL[a.task]}</td>
                    <td className="mono small">{a.version ?? "—"}</td>
                    <td>{a.size ? `n = ${int(a.size)} · ${pct(a.attack_proportion, 0)}` : "—"}</td>
                    <td>
                      {a.loaded ? (
                        <Badge value="cargado" kind="ok">
                          Cargado
                        </Badge>
                      ) : (
                        <>
                          <Badge value="no cargado" kind="bad">
                            No cargado
                          </Badge>
                          {a.unavailable_reason && <div className="small muted cell-reason">{a.unavailable_reason}</div>}
                        </>
                      )}
                    </td>
                    <td className="row-actions">
                      {a.version && (
                        <RowMenu label={`Acciones de ${a.version}`} actions={[{ label: "Ver parámetros", onSelect: () => setParams(a.version!) }]} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </QueryState>
      </section>
      <RetrainingCard />
      <section className="card flush">
        <header className="card-header">
          <div className="card-titles">
            <h2>Modelos registrados</h2>
            <span className="card-subtitle">{models.data ? `${int(models.data.length)} artefactos` : ""}</span>
          </div>
          <div className="card-actions">
            <FilterSelect label="Tarea" value={task} onChange={(v) => setTask(v as Schemas["Task"])}>
              <option value="binaria">Binaria</option>
              <option value="multiclase">Multiclase</option>
            </FilterSelect>
            <FilterSelect label="Algoritmo" value={type} onChange={setType}>
              <option value="">Todos</option>
              <option value="rf">Random Forest</option>
              <option value="xgb">XGBoost</option>
              <option value="qsvc">QSVC (simulado)</option>
              <option value="svm">SVM clásico (control)</option>
            </FilterSelect>
          </div>
        </header>
        <QueryState query={models} empty={models.data?.length === 0}>
          <div className="table-wrap">
            <table className="table compact">
              <thead>
                <tr>
                  <th>Versión</th>
                  <th>Modelo</th>
                  <th>Condición</th>
                  <th>Registrado</th>
                  <th>Estado</th>
                  <th>
                    <span className="sr-only">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {models.data?.map((m) => (
                  <tr key={m.version}>
                    <td className="mono small">{m.version}</td>
                    <td>{m.display_name}</td>
                    <td>
                      n = {int(m.size)} · {pct(m.attack_proportion, 0)}
                    </td>
                    <td className="nowrap">{dateTime(m.registered_at)}</td>
                    <td>
                      {m.active ? (
                        <Badge value="activo" kind="ok">
                          Activo
                        </Badge>
                      ) : m.model_type === "svm" ? (
                        <Badge value="control" kind="neutral">
                          Control (no clasifica)
                        </Badge>
                      ) : (
                        <span className="muted small">Registrado</span>
                      )}
                      {!m.artifact_verified && (
                        <Badge value="solo resultados" kind="warn">
                          Solo resultados
                        </Badge>
                      )}
                    </td>
                    <td className="row-actions">
                      <RowMenu
                        label={`Acciones de ${m.version}`}
                        actions={[
                          { label: "Ver parámetros", onSelect: () => setParams(m.version) },
                          {
                            label: "Activar",
                            disabled: m.active || m.model_type === "svm" || !m.artifact_verified,
                            hint: m.active
                              ? "Ya es el modelo activo"
                              : m.model_type === "svm"
                                ? "El SVM de control no clasifica"
                                : !m.artifact_verified
                                  ? "Falta el artefacto: solo están sus resultados"
                                  : undefined,
                            onSelect: () => setActivating(m),
                          },
                        ]}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </QueryState>
      </section>
      <SidePanel open={params !== null} title="Parámetros de entrenamiento" subtitle={params ?? undefined} onClose={() => setParams(null)} wide>
        {params && <ModelParams version={params} />}
      </SidePanel>
      <ConfirmDialog
        open={activating !== null}
        title="¿Activar este modelo?"
        confirmLabel="Activar"
        busy={activate.isPending}
        onConfirm={() => activating && activate.mutate(activating)}
        onClose={() => {
          setActivating(null);
          activate.reset();
        }}
      >
        <p>
          Desde ahora, <strong>{activating?.display_name}</strong> en la tarea {activating ? TASK_LABEL[activating.task].toLowerCase() : ""} va a
          clasificar con <code>{activating?.version}</code>. Su huella SHA-256 se verifica antes de cargarlo; el cambio
          queda auditado.
        </p>
        <ErrorBox error={activate.error} />
      </ConfirmDialog>
    </>
  );
}
