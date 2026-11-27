import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { api, call, type Schemas } from "../api/client";
import { Card, ErrorBox, Field, Notice, PageHeader } from "../components/ui";
import { dateTime, int, num, STATE_LABEL, TASK_LABEL } from "../lib/format";
import { formatInstant } from "../lib/dates";

const KEEP = 100;

/** Where the feed starts: after the last id seen, else the current run, else recent flows. */
function feedStart(last: number | null, s: Schemas["SimulationStatus"] | undefined): number {
  if (last !== null) return last;
  if (s?.first_request_id) return s.first_request_id - 1;
  return Math.max(0, (s?.last_request_id ?? 0) - 50);
}

export function SimulationPage() {
  const qc = useQueryClient();
  const [task, setTask] = useState<Schemas["Task"]>("binaria");
  const [rate, setRate] = useState(5);
  const [feed, setFeed] = useState<Schemas["ClassificationOut"][]>([]);
  const lastId = useRef<number | null>(null);

  const status = useQuery({
    queryKey: ["simulation"],
    queryFn: () => call(api.GET("/api/simulation")),
    refetchInterval: 2000,
  });
  const running = status.data?.running ?? false;

  // Feed: poll new simulated requests after the last id seen.
  const feedQuery = useQuery({
    queryKey: ["simulation-feed"],
    enabled: status.data !== undefined,
    refetchInterval: running ? 1000 : false,
    queryFn: () =>
      call(
        api.GET("/api/simulation/feed", {
          params: { query: { after_id: feedStart(lastId.current, status.data), limit: 200 } },
        }),
      ),
  });
  useEffect(() => {
    const page = feedQuery.data;
    if (!page?.items.length) return;
    lastId.current = page.last_id ?? lastId.current;
    setFeed((prev) => {
      const seen = new Set(prev.map((p) => p.request_id));
      const fresh = page.items.filter((i) => !seen.has(i.request_id));
      return [...fresh.reverse(), ...prev].slice(0, KEEP);
    });
  }, [feedQuery.data]);

  const start = useMutation({
    mutationFn: () => {
      // Simulated request ids grow monotonically: everything after the previous run's last one
      // belongs to this run.
      lastId.current = status.data?.last_request_id ?? 0;
      return call(api.POST("/api/simulation/start", { body: { task, rate } }));
    },
    onSuccess: (s) => {
      setFeed([]);
      qc.setQueryData(["simulation"], s);
    },
  });
  const stop = useMutation({
    mutationFn: () => call(api.POST("/api/simulation/stop")),
    onSuccess: (s) => qc.setQueryData(["simulation"], s),
  });
  const max = status.data?.max_rate ?? 20;
  const s = status.data;
  return (
    <>
      <PageHeader
        title="Simulación en vivo"
        description="Reproduce el conjunto de prueba como tráfico en tiempo real y lo clasifica"
        info="Recorre el conjunto de prueba común en un orden mezclado fijo (semilla 42), como si llegara tráfico de red, y lo clasifica por el camino normal (origen «Simulación»). Genera alertas. Una simulación a la vez."
      />
      <Card title="Control">
        {running ? (
          <Notice kind="ok">
            En curso: {TASK_LABEL[s!.task ?? "binaria"]}, {s!.rate} flujos/s, iniciada por {s!.username} el{" "}
            {dateTime(s!.started_at)}. Flujos enviados: {int(s!.flows)}.
          </Notice>
        ) : (
          s?.stopped_at && (
            <Notice>
              Última simulación: {int(s.flows)} flujos, detenida el {dateTime(s.stopped_at)}
              {s.stop_reason ? ` (${s.stop_reason})` : ""}.
            </Notice>
          )
        )}
        {s?.error && <ErrorBox error={new Error(s.error)} />}
        <div className="filters">
          <Field label="Tarea">
            <select value={task} disabled={running} onChange={(e) => setTask(e.target.value as Schemas["Task"])}>
              <option value="binaria">Binaria</option>
              <option value="multiclase">Multiclase</option>
            </select>
          </Field>
          <Field
            label={`Tasa (flujos por segundo, 1 a ${max})`}
            hint={
              rate > max || rate < 1
                ? `Elegí un valor entre 1 y ${max}.`
                : "El máximo lo define un administrador en Configuración (simulación en vivo, de 1 a 50)."
            }
          >
            <input
              type="number"
              min={1}
              max={max}
              step={1}
              value={rate}
              disabled={running}
              onChange={(e) => setRate(Number(e.target.value))}
            />
          </Field>
        </div>
        <div className="actions">
          <button type="button" disabled={running || start.isPending || rate < 1 || rate > max} onClick={() => start.mutate()}>
            Iniciar
          </button>
          <button type="button" className="danger" disabled={!running || stop.isPending} onClick={() => stop.mutate()}>
            Detener
          </button>
        </div>
        <ErrorBox error={start.error ?? stop.error} />
      </Card>
      <Card title="Feed en vivo" subtitle={`últimos ${KEEP} flujos`}>
        <div className="terminal" role="log" aria-live="polite" aria-label="Feed de la simulación">
          {feed.length === 0 ? (
            <div className="empty-line">{running ? "$ esperando flujos…" : "$ sin flujos todavía"}</div>
          ) : (
            feed.map((c) => <FeedLine key={c.request_id} c={c} />)
          )}
        </div>
      </Card>
    </>
  );
}

const SHORT: Record<string, string> = { rf: "RF", xgb: "XGB", qsvc: "QSVC" };

/** One terminal line per classified flow: time, OK/ALERT, flow, real label, each model's class
 * and score, and the classical latency. */
function FeedLine({ c }: { c: Schemas["ClassificationOut"] }) {
  const done = c.results.filter((r) => r.state === "completado" && r.time_ms !== null && r.time_ms !== undefined);
  const latency = done.filter((r) => r.model_type !== "qsvc").reduce((m, r) => Math.max(m, r.time_ms ?? 0), 0);
  return (
    <div className="line">
      <span className="t">{formatInstant(c.requested_at, "time")}</span>
      {c.alert ? <span className="alert">ALERT</span> : <span className="ok">OK</span>}
      <span>{`TEST-${String(c.test_flow_id ?? 0).padStart(6, "0")}`}</span>
      <span>
        real={c.true_label}
        {c.alert && (
          <>
            {" "}
            <Link to={`/alertas/${c.alert.id}`} aria-label={`Alerta ${c.alert.id}, severidad ${STATE_LABEL[c.alert.severity] ?? c.alert.severity}`}>
              #{c.alert.id} {STATE_LABEL[c.alert.severity] ?? c.alert.severity}
            </Link>
          </>
        )}
      </span>
      <span>
        {c.results.map((r, i) => (
          <span key={r.model_type} className={r.state === "completado" ? undefined : "pending"}>
            {i > 0 && " │ "}
            {SHORT[r.model_type] ?? r.model_type}{" "}
            {r.state === "completado" ? `${r.predicted_class} ${num(r.score, 2)}` : STATE_LABEL[r.state].toLowerCase()}
          </span>
        ))}
      </span>
      <span className="t">{latency ? `${num(latency, 2)} ms` : "—"}</span>
    </div>
  );
}
