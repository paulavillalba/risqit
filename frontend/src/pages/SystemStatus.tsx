import { useQuery } from "@tanstack/react-query";
import { api, call } from "../api/client";
import { Badge, PageHeader, PrintButton, QueryState, UnloadedModelsNotice } from "../components/ui";
import { dateTime, int, num, TASK_LABEL } from "../lib/format";

const QUEUE_LABEL: Record<string, string> = {
  clasificacion_qsvc: "Cola cuántica (QSVC)",
  entrenamiento: "Entrenamientos del laboratorio",
  clasificacion_conjunto: "Clasificaciones de conjuntos",
};

export function SystemStatusPage() {
  const status = useQuery({
    queryKey: ["system-status"],
    queryFn: () => call(api.GET("/api/system/status")),
    refetchInterval: 5000,
  });
  const s = status.data;
  return (
    <>
      <PageHeader title="Estado del sistema" description="Colas, trabajadores, modelos cargados y tiempos; se refresca cada 5 s">
        <PrintButton />
      </PageHeader>
      <QueryState query={status}>
        {s && (
          <>
            <p className="small muted">
              Actualizado: {dateTime(s.generated_at)} · se refresca cada 5 s. Simulación en vivo:{" "}
              {s.simulation_running ? "en curso" : "detenida"}.
            </p>
            <UnloadedModelsNotice models={s.models} />
            <section className="card">
              <h2>Colas</h2>
              <table className="table">
                <thead>
                  <tr>
                    <th>Cola</th>
                    <th>Pendientes</th>
                    <th>En proceso</th>
                    <th>Fallidas</th>
                    <th>Con reintentos</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(s.queues).map(([name, q]) => (
                    <tr key={name}>
                      <td>{QUEUE_LABEL[name] ?? name}</td>
                      <td>{int(q.pending)}</td>
                      <td>{int(q.running)}</td>
                      <td>{int(q.failed)}</td>
                      <td>{int(q.retried)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
            <section className="card">
              <h2>Trabajadores</h2>
              {s.workers.length === 0 && <p className="muted">Ningún trabajador registró latidos todavía.</p>}
              <table className="table">
                <thead>
                  <tr>
                    <th>Nombre</th>
                    <th>Estado</th>
                    <th>Arrancó</th>
                    <th>Último latido</th>
                  </tr>
                </thead>
                <tbody>
                  {s.workers.map((w) => (
                    <tr key={w.name}>
                      <td>{w.name}</td>
                      <td>{w.alive ? <Badge value="vivo" kind="ok" /> : <Badge value="caído" kind="bad" />}</td>
                      <td>{dateTime(w.started_at)}</td>
                      <td>{dateTime(w.last_heartbeat)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="small muted">Un trabajador sin latido en los últimos 30 s se considera caído.</p>
            </section>
            <section className="card">
              <h2>Modelos activos cargados</h2>
              <table className="table">
                <thead>
                  <tr>
                    <th>Modelo</th>
                    <th>Tarea</th>
                    <th>Versión</th>
                    <th>Cargado</th>
                  </tr>
                </thead>
                <tbody>
                  {s.models.map((m) => (
                    <tr key={`${m.model_type}-${m.task}`}>
                      <td>{m.model_type.toUpperCase()}</td>
                      <td>{TASK_LABEL[m.task]}</td>
                      <td className="small">{m.version ?? "—"}</td>
                      <td>
                        {m.loaded ? (
                          <Badge value="cargado" kind="ok">
                            Cargado
                          </Badge>
                        ) : (
                          <>
                            <Badge value="no cargado" kind="bad">
                              No cargado
                            </Badge>
                            {m.reason && <div className="small muted cell-reason">{m.reason}</div>}
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
            <section className="card">
              <h2>Tiempo medio de inferencia (últimas 24 h)</h2>
              <table className="table">
                <thead>
                  <tr>
                    <th>Modelo</th>
                    <th>Clasificaciones</th>
                    <th>Media por flujo</th>
                  </tr>
                </thead>
                <tbody>
                  {s.times_last_24h.map((t) => (
                    <tr key={t.model_type}>
                      <td>{t.model_type.toUpperCase()}</td>
                      <td>{int(t.classifications)}</td>
                      <td>{t.mean_ms === null || t.mean_ms === undefined ? "—" : `${num(t.mean_ms, 2)} ms`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          </>
        )}
      </QueryState>
    </>
  );
}
