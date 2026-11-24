import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { ExportMenu } from "../components/overlays";
import { api, call, withQuery, type Schemas } from "../api/client";
import { RequestSummary, ResultsTable } from "../components/results";
import { Badge, ErrorBox, Field, PageHeader, Pager, PrintButton, QueryState } from "../components/ui";
import { Can, useAuth } from "../lib/auth";
import { localToIso } from "../lib/dates";
import { ATTACK_CLASSES, dateTime, ORIGIN_LABEL, STATE_LABEL, TASK_LABEL } from "../lib/format";
import { P } from "../lib/nav";

const PAGE = 20;
const STATES: Schemas["AlertState"][] = ["nueva", "en_revision", "confirmada", "falso_positivo"];

export function AlertsPage() {
  // The top bar's bell links here with ?estado=nueva.
  const [params] = useSearchParams();
  const [state, setState] = useState(params.get("estado") ?? "");
  useEffect(() => {
    const fromUrl = params.get("estado");
    if (fromUrl !== null) setState(fromUrl);
  }, [params]);
  const [severity, setSeverity] = useState("");
  const [assignee, setAssignee] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const { can } = useAuth();
  const assignees = useQuery({
    queryKey: ["assignees"],
    enabled: can(P.MANAGE_ALERTS),
    queryFn: () => call(api.GET("/api/alerts/assignees")),
  });
  const filters = {
    state: (state || undefined) as Schemas["AlertState"] | undefined,
    severity: (severity || undefined) as Schemas["Severity"] | undefined,
    assignee_id: assignee ? Number(assignee) : undefined,
    from: localToIso(from),
    to: localToIso(to),
  };
  const alerts = useQuery({
    queryKey: ["alerts", filters, page],
    queryFn: () => call(api.GET("/api/alerts", { params: { query: { ...filters, page, page_size: PAGE } } })),
    refetchInterval: 10_000,
  });
  const reset = (fn: (v: string) => void) => (v: string) => {
    fn(v);
    setPage(1);
  };
  return (
    <>
      <PageHeader
        title="Alertas"
        description="Flujos que algún modelo clasificó como ataque, con su severidad y seguimiento"
        info="Severidad, sobre los modelos que ya respondieron: alta si todos predicen ataque, media si la mayoría, baja si uno solo."
      >
        <ExportMenu csv={withQuery("/api/alerts/export.csv", filters)} pdf={withQuery("/api/alerts/export.pdf", filters)} />
      </PageHeader>
      <div className="filters no-print">
        <Field label="Estado">
          <select value={state} onChange={(e) => reset(setState)(e.target.value)}>
            <option value="">Todos</option>
            {STATES.map((s) => (
              <option key={s} value={s}>
                {STATE_LABEL[s]}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Severidad">
          <select value={severity} onChange={(e) => reset(setSeverity)(e.target.value)}>
            <option value="">Todas</option>
            <option value="alta">Alta</option>
            <option value="media">Media</option>
            <option value="baja">Baja</option>
          </select>
        </Field>
        {assignees.data && (
          <Field label="Asignada a">
            <select value={assignee} onChange={(e) => reset(setAssignee)(e.target.value)}>
              <option value="">Cualquiera</option>
              {assignees.data.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.username}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field label="Desde">
          <input type="datetime-local" value={from} onChange={(e) => reset(setFrom)(e.target.value)} />
        </Field>
        <Field label="Hasta">
          <input type="datetime-local" value={to} onChange={(e) => reset(setTo)(e.target.value)} />
        </Field>
      </div>
      <QueryState query={alerts} empty={alerts.data?.items.length === 0}>
        <table className="table">
          <thead>
            <tr>
              <th>#</th>
              <th>Fecha</th>
              <th>Severidad</th>
              <th>Estado</th>
              <th>Origen</th>
              <th>Predicciones</th>
              <th>Asignada a</th>
              <th>Comentarios</th>
            </tr>
          </thead>
          <tbody>
            {alerts.data?.items.map((a) => (
              <tr key={a.id}>
                <td className="nowrap">
                  <Link to={`/alertas/${a.id}`}>Alerta {a.id}</Link>
                </td>
                <td className="nowrap">{dateTime(a.created_at)}</td>
                <td>
                  <Badge value={a.severity} />
                </td>
                <td>
                  <Badge value={a.state} />
                </td>
                <td>{ORIGIN_LABEL[a.request.origin]}</td>
                <td className="small">
                  {a.request.results
                    .map((r) => `${r.model_type.toUpperCase()}: ${r.predicted_class ?? STATE_LABEL[r.state]}`)
                    .join(" · ")}
                </td>
                <td>{a.assignee?.username ?? "—"}</td>
                <td>{a.comments}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {alerts.data && <Pager page={page} pageSize={PAGE} total={alerts.data.total} onPage={setPage} />}
      </QueryState>
    </>
  );
}

export function AlertDetailPage() {
  const id = Number(useParams().id);
  const qc = useQueryClient();
  const alert = useQuery({
    queryKey: ["alert", id],
    queryFn: () => call(api.GET("/api/alerts/{alert_id}", { params: { path: { alert_id: id } } })),
    refetchInterval: (q) =>
      q.state.data?.request.results.some((r) => r.state === "pendiente" || r.state === "en_proceso") ? 2000 : false,
  });
  const onDone = (data: Schemas["AlertDetail"]) => {
    qc.setQueryData(["alert", id], data);
    qc.invalidateQueries({ queryKey: ["alerts"] });
  };
  return (
    <>
      <PageHeader title={`Alerta ${id}`} description="Detalle, seguimiento y veredicto">
        <Link className="button secondary" to="/alertas">
          Volver a la lista
        </Link>
        <PrintButton />
      </PageHeader>
      <QueryState query={alert}>
        {alert.data && (
          <>
            <section className="card">
              <dl className="facts">
                <dt>Severidad</dt>
                <dd>
                  <Badge value={alert.data.severity} />
                </dd>
                <dt>Estado</dt>
                <dd>
                  <Badge value={alert.data.state} />
                </dd>
                <dt>Creada</dt>
                <dd>{dateTime(alert.data.created_at)}</dd>
                <dt>Cerrada</dt>
                <dd>{dateTime(alert.data.closed_at)}</dd>
                <dt>Asignada a</dt>
                <dd>{alert.data.assignee?.username ?? "sin asignar"}</dd>
              </dl>
            </section>
            <Can anyOf={[P.MANAGE_ALERTS]}>
              <ManageAlert a={alert.data} onDone={onDone} />
            </Can>
            <section className="card">
              <h2>Solicitud clasificada ({TASK_LABEL[alert.data.request.task]})</h2>
              <RequestSummary c={alert.data.request} />
              <ResultsTable c={alert.data.request} />
            </section>
            <section className="card">
              <h2>Comentarios</h2>
              {alert.data.comment_history.length === 0 && <p className="muted">Sin comentarios.</p>}
              <ul className="comments">
                {alert.data.comment_history.map((c) => (
                  <li key={c.id}>
                    <div className="small muted">
                      {c.username} · {dateTime(c.created_at)}
                    </div>
                    <p>{c.text}</p>
                  </li>
                ))}
              </ul>
              <Can anyOf={[P.MANAGE_ALERTS]}>
                <CommentForm id={id} onDone={onDone} />
              </Can>
            </section>
          </>
        )}
      </QueryState>
    </>
  );
}

function ManageAlert({ a, onDone }: { a: Schemas["AlertDetail"]; onDone: (d: Schemas["AlertDetail"]) => void }) {
  const assignees = useQuery({ queryKey: ["assignees"], queryFn: () => call(api.GET("/api/alerts/assignees")) });
  const [verdict, setVerdict] = useState<string>(a.request.task === "binaria" ? "Ataque" : "");
  const update = useMutation({
    mutationFn: (body: Schemas["AlertUpdate"]) =>
      call(api.PATCH("/api/alerts/{alert_id}", { params: { path: { alert_id: a.id } }, body })),
    onSuccess: onDone,
  });
  const closed = a.state === "confirmada" || a.state === "falso_positivo";
  const attackOptions = a.request.task === "binaria" ? ["Ataque"] : ATTACK_CLASSES;
  return (
    <section className="card no-print">
      <h2>Gestionar</h2>
      <div className="filters">
        <Field label="Asignar a">
          <select
            value={a.assignee?.id ?? ""}
            onChange={(e) => update.mutate({ assignee_id: e.target.value ? Number(e.target.value) : null })}
            disabled={update.isPending}
          >
            <option value="">Sin asignar</option>
            {assignees.data?.map((u) => (
              <option key={u.id} value={u.id}>
                {u.username}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <div className="actions">
        {a.state === "nueva" && (
          <button type="button" onClick={() => update.mutate({ state: "en_revision" })} disabled={update.isPending}>
            Pasar a revisión
          </button>
        )}
        {a.state === "en_revision" && (
          <button type="button" className="secondary" onClick={() => update.mutate({ state: "nueva" })} disabled={update.isPending}>
            Volver a nueva
          </button>
        )}
        {!closed && (
          <>
            <span className="inline-form">
              <select value={verdict} onChange={(e) => setVerdict(e.target.value)} aria-label="Clase real del ataque">
                {a.request.task !== "binaria" && <option value="">Familia del ataque…</option>}
                {attackOptions.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
              <button
                type="button"
                disabled={!verdict || update.isPending}
                onClick={() =>
                  update.mutate({ state: "confirmada", verdict_class: verdict as Schemas["TrafficClass"] })
                }
              >
                Confirmar ataque
              </button>
            </span>
            <button
              type="button"
              className="secondary"
              disabled={update.isPending}
              onClick={() => update.mutate({ state: "falso_positivo" })}
            >
              Cerrar como falso positivo
            </button>
          </>
        )}
        {closed && (
          <button type="button" className="secondary" onClick={() => update.mutate({ state: "en_revision" })} disabled={update.isPending}>
            Reabrir
          </button>
        )}
      </div>
      <p className="small muted">
        Cerrar la alerta registra el veredicto del analista: falso positivo ⇒ Benigno; confirmada ⇒ la clase elegida.
      </p>
      <ErrorBox error={update.error} />
    </section>
  );
}

function CommentForm({ id, onDone }: { id: number; onDone: (d: Schemas["AlertDetail"]) => void }) {
  const [text, setText] = useState("");
  const send = useMutation({
    mutationFn: () =>
      call(api.POST("/api/alerts/{alert_id}/comments", { params: { path: { alert_id: id } }, body: { text } })),
    onSuccess: (d) => {
      setText("");
      onDone(d);
    },
  });
  return (
    <form
      className="no-print"
      onSubmit={(e) => {
        e.preventDefault();
        send.mutate();
      }}
    >
      <Field label="Nuevo comentario">
        <textarea rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} required />
      </Field>
      <ErrorBox error={send.error} />
      <button type="submit" disabled={!text.trim() || send.isPending}>
        Comentar
      </button>
    </form>
  );
}
