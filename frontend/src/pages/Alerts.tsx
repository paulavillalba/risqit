import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { api, call, type Schemas } from "../api/client";
import { ScoreCell } from "../components/results";
import { Badge, Card, ClassBadge, ErrorBox, Field, Notice, PageHeader, Pager, QueryState } from "../components/ui";
import { Can, useAuth } from "../lib/auth";
import { localToIso } from "../lib/dates";
import { ALERT_STATES, ATTACK_CLASSES, dateTime, int, SEVERITIES, STATE_LABEL } from "../lib/format";
import { P } from "../lib/nav";

type Alert = Schemas["AlertOut"];
type AlertState = Schemas["AlertState"];
type Severity = Schemas["Severity"];
const PAGE = 25;
const OPEN: AlertState[] = ["nueva", "en_revision"];
const MODEL_ORDER = ["rf", "xgb", "qsvc"];

export const SEVERITY_RULE =
  "Severidad según los tres modelos multiclase: Crítica si los tres detectan la misma familia de ataque; Alta si los tres detectan ataque pero difieren en la familia; Media si dos de tres; Baja si uno solo. La alerta nace con Random Forest y XGBoost y se recalcula cuando responde el QSVC.";

function name(u: { username: string; full_name?: string | null } | null | undefined) {
  return u ? (u.full_name ? `${u.full_name} (${u.username})` : u.username) : "—";
}

function sorted(results: Schemas["ModelResult"][]) {
  return [...results].sort((a, b) => MODEL_ORDER.indexOf(a.model_type) - MODEL_ORDER.indexOf(b.model_type));
}

/** One cell per model: its class, or "pendiente" while the QSVC has not answered. */
function Answers({ results }: { results: Schemas["ModelResult"][] }) {
  return (
    <span className="answers">
      {sorted(results).map((r) => (
        <span key={r.model_type} className="answer" title={r.display_name}>
          <span className="muted small">{r.model_type.toUpperCase()}</span>{" "}
          {r.state === "completado" ? (
            <ClassBadge value={r.predicted_class} />
          ) : r.state === "fallido" ? (
            <Badge value="fallido" />
          ) : (
            <Badge value="pendiente">pendiente</Badge>
          )}
        </span>
      ))}
    </span>
  );
}

export function AlertsPage() {
  const [params, setParams] = useSearchParams();
  const stateParam = params.get("estado") ?? "abiertas";
  const severity = params.get("severidad") ?? "";
  const family = params.get("familia") ?? "";
  const source = params.get("origen") ?? "";
  const who = params.get("asignada") ?? "";
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const { can } = useAuth();
  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
    setPage(1);
  };
  const assignees = useQuery({
    queryKey: ["assignees"],
    enabled: can(P.MANAGE_ALERTS),
    queryFn: () => call(api.GET("/api/alerts/assignees")),
  });
  const query = {
    state: stateParam === "abiertas" ? OPEN : stateParam === "todas" ? undefined : [stateParam as AlertState],
    severity: severity ? [severity as Severity] : undefined,
    family: (family || undefined) as Schemas["TrafficClass"] | undefined,
    source_ip: source || undefined,
    mine: who === "mias" ? true : undefined,
    unassigned: who === "sin" ? true : undefined,
    assignee_id: who && !["mias", "sin"].includes(who) ? Number(who) : undefined,
    from: localToIso(from),
    to: localToIso(to),
  };
  const alerts = useQuery({
    queryKey: ["alerts", query, page],
    queryFn: () => call(api.GET("/api/alerts", { params: { query: { ...query, page, page_size: PAGE } } })),
    refetchInterval: 5_000,
  });
  return (
    <>
      <PageHeader
        title="Alertas"
        description="Flujos del tráfico simulado que algún modelo detectó como ataque, agrupados por origen y familia"
        info={`${SEVERITY_RULE} Las ocurrencias del mismo origen y la misma familia mayoritaria dentro de la ventana de agrupación se suman a una sola alerta abierta.`}
      />
      <div className="filters no-print" aria-label="Filtros de alertas">
        <Field label="Estado">
          <select value={stateParam} onChange={(e) => set("estado", e.target.value)}>
            <option value="abiertas">Abiertas (nuevas y en revisión)</option>
            <option value="todas">Todas</option>
            {ALERT_STATES.map((s) => (
              <option key={s} value={s}>
                {STATE_LABEL[s]}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Severidad">
          <select value={severity} onChange={(e) => set("severidad", e.target.value)}>
            <option value="">Todas</option>
            {SEVERITIES.map((s) => (
              <option key={s} value={s}>
                {STATE_LABEL[s]}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Familia">
          <select value={family} onChange={(e) => set("familia", e.target.value)}>
            <option value="">Todas</option>
            {ATTACK_CLASSES.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
        </Field>
        {can(P.MANAGE_ALERTS) && (
          <Field label="Asignada a">
            <select value={who} onChange={(e) => set("asignada", e.target.value)}>
              <option value="">Cualquiera</option>
              <option value="mias">A mí</option>
              <option value="sin">Sin asignar</option>
              {assignees.data?.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.username}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field label="Origen (IP)">
          <input value={source} onChange={(e) => set("origen", e.target.value.trim())} placeholder="198.51.100.10" />
        </Field>
        <Field label="Desde">
          <input type="datetime-local" value={from} onChange={(e) => (setFrom(e.target.value), setPage(1))} />
        </Field>
        <Field label="Hasta">
          <input type="datetime-local" value={to} onChange={(e) => (setTo(e.target.value), setPage(1))} />
        </Field>
      </div>
      <QueryState query={alerts} empty={alerts.data?.items.length === 0}>
        <section className="card flush">
          <div className="table-wrap">
            <table className="table" aria-label="Alertas">
              <thead>
                <tr>
                  <th>Alerta</th>
                  <th>Última ocurrencia</th>
                  <th>Severidad</th>
                  <th>Estado</th>
                  <th>Familia</th>
                  <th>Origen → destino (simulados)</th>
                  <th className="num">Ocurrencias</th>
                  <th>Modelos</th>
                  <th>Asignada a</th>
                </tr>
              </thead>
              <tbody>
                {alerts.data?.items.map((a: Alert) => (
                  <tr key={a.id}>
                    <td className="nowrap">
                      <Link to={`/alertas/${a.id}`}>Alerta {a.id}</Link>
                    </td>
                    <td className="nowrap">{dateTime(a.last_seen_at)}</td>
                    <td>
                      <Badge value={a.severity} />
                      {a.qsvc_pending && <span className="small muted"> (QSVC pendiente)</span>}
                    </td>
                    <td>
                      <Badge value={a.state} />
                    </td>
                    <td>{a.family}</td>
                    <td className="mono small nowrap">
                      {a.source_ip} → {a.destination_ip ?? "—"}
                    </td>
                    <td className="num">{int(a.occurrences)}</td>
                    <td>
                      <Answers results={a.results} />
                    </td>
                    <td>{name(a.assignee)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {alerts.data && <Pager page={page} pageSize={PAGE} total={alerts.data.total} onPage={setPage} />}
        </section>
      </QueryState>
    </>
  );
}

const EVENT_TEXT: Record<string, string> = {
  cambio_estado_alerta: "Cambio de estado",
  asignacion_alerta: "Asignación",
  retroalimentacion: "Veredicto",
};

function historyText(e: Schemas["HistoryEntry"]): string {
  const d = (e.detail ?? {}) as Record<string, unknown>;
  if (e.event_type === "cambio_estado_alerta")
    return `${STATE_LABEL[String(d.antes)] ?? d.antes} → ${STATE_LABEL[String(d.despues)] ?? d.despues}${d.comentario ? ` · «${d.comentario}»` : ""}`;
  if (e.event_type === "asignacion_alerta") return d.nombreUsuario ? `a ${d.nombreUsuario}` : "sin asignar";
  if (e.event_type === "retroalimentacion") {
    const after = d.despues as { clase?: string } | undefined;
    return `clase real: ${after?.clase ?? "—"}${d.comentario ? ` · «${d.comentario}»` : ""}`;
  }
  return "";
}

export function AlertDetailPage() {
  const id = Number(useParams().id);
  const qc = useQueryClient();
  const { me } = useAuth();
  const alert = useQuery({
    queryKey: ["alert", id],
    queryFn: () => call(api.GET("/api/alerts/{alert_id}", { params: { path: { alert_id: id } } })),
    refetchInterval: (q) => (q.state.data?.qsvc_pending ? 3_000 : 15_000),
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["alert", id] });
    qc.invalidateQueries({ queryKey: ["alerts"] });
    qc.invalidateQueries({ queryKey: ["soc"] });
  };
  const changeState = useMutation({
    mutationFn: (body: Schemas["StateChange"]) =>
      call(api.POST("/api/alerts/{alert_id}/state", { params: { path: { alert_id: id } }, body })),
    onSuccess: refresh,
  });
  const assign = useMutation({
    mutationFn: (user_id: number | null) =>
      call(api.POST("/api/alerts/{alert_id}/assign", { params: { path: { alert_id: id } }, body: { user_id } })),
    onSuccess: refresh,
  });
  const a = alert.data;
  return (
    <>
      <PageHeader
        title={`Alerta ${id}`}
        description="Detalle, respuestas de los modelos, triaje y veredicto"
        info={SEVERITY_RULE}
      >
        <Link to="/alertas" className="button secondary">
          Volver a las alertas
        </Link>
      </PageHeader>
      <QueryState query={alert}>
        {a && (
          <>
            <Card title="Resumen">
              <dl className="facts">
                <dt>Severidad</dt>
                <dd>
                  <Badge value={a.severity} />
                  {a.qsvc_pending && <span className="muted small"> · se recalcula cuando responda el QSVC (pendiente)</span>}
                </dd>
                <dt>Estado</dt>
                <dd>
                  <Badge value={a.state} />
                </dd>
                <dt>Familia mayoritaria</dt>
                <dd>{a.family}</dd>
                <dt>Origen → destino</dt>
                <dd className="mono">
                  {a.source_ip} → {a.destination_ip ?? "—"} <Badge value="simulada" kind="neutral">simulada</Badge>
                </dd>
                <dt>Ocurrencias</dt>
                <dd>{int(a.occurrences)}</dd>
                <dt>Primera / última</dt>
                <dd>
                  {dateTime(a.created_at)} / {dateTime(a.last_seen_at)}
                </dd>
                <dt>Asignada a</dt>
                <dd>{name(a.assignee)}</dd>
                <dt>Flujo que la originó</dt>
                <dd className="mono">{a.stream_flow_id ?? "—"}</dd>
              </dl>
            </Card>
            <Can anyOf={[P.MANAGE_ALERTS]}>
              <Card title="Triaje" info="Nueva → En revisión → Confirmada o Falso positivo (con el veredicto) → Cerrada. Tomar una alerta la asigna a quien la toma. Todo queda auditado.">
                <div className="triage-actions no-print">
                  {a.state === "nueva" && (
                    <button type="button" onClick={() => changeState.mutate({ state: "en_revision" })} disabled={changeState.isPending}>
                      Tomar (pasar a En revisión)
                    </button>
                  )}
                  {a.state === "en_revision" && (
                    <button type="button" className="secondary" onClick={() => changeState.mutate({ state: "nueva" })} disabled={changeState.isPending}>
                      Devolver a Nueva
                    </button>
                  )}
                  {(a.state === "confirmada" || a.state === "falso_positivo") && (
                    <>
                      <button type="button" onClick={() => changeState.mutate({ state: "cerrada" })} disabled={changeState.isPending}>
                        Cerrar
                      </button>
                      <button type="button" className="secondary" onClick={() => changeState.mutate({ state: "en_revision" })} disabled={changeState.isPending}>
                        Reabrir (En revisión)
                      </button>
                    </>
                  )}
                  {a.state !== "cerrada" && <AssignControl current={a.assignee?.id ?? null} me={me?.id} onAssign={(u) => assign.mutate(u)} pending={assign.isPending} />}
                </div>
                <ErrorBox error={changeState.error ?? assign.error} />
                {a.state === "en_revision" && <VerdictForm alert={a} onDone={refresh} />}
                {a.state === "cerrada" && <Notice kind="info">La alerta está cerrada.</Notice>}
              </Card>
            </Can>
            {a.verdict && (
              <Card title="Veredicto" subtitle="se guarda como ejemplo etiquetado">
                <dl className="facts">
                  <dt>Clase real</dt>
                  <dd>
                    <ClassBadge value={a.verdict.true_class} />
                  </dd>
                  <dt>Comentario</dt>
                  <dd>{a.verdict.comment ?? <span className="muted">sin comentario</span>}</dd>
                  <dt>Registrado por</dt>
                  <dd>
                    {name(a.verdict.user)} · {dateTime(a.verdict.recorded_at)}
                  </dd>
                </dl>
              </Card>
            )}
            <Card title="Flujos de la alerta" subtitle={`${int(a.flows_total)} en total${a.flows_total > a.flows.length ? ` · los ${a.flows.length} más recientes` : ""}`}>
              <div className="table-wrap">
                <table className="table compact">
                  <thead>
                    <tr>
                      <th>Hora</th>
                      <th>Flujo</th>
                      <th>Origen → destino (simulados)</th>
                      <th>Puerto / protocolo</th>
                      <th>Severidad</th>
                      {MODEL_ORDER.map((m) => (
                        <th key={m}>{m.toUpperCase()}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {a.flows.map((f) => {
                      const byModel = Object.fromEntries(f.results.map((r) => [r.model_type, r]));
                      return (
                        <tr key={f.request_id}>
                          <td className="nowrap">{dateTime(f.requested_at)}</td>
                          <td className="mono">{f.stream_flow_id ?? "—"}</td>
                          <td className="mono small nowrap">
                            {f.source_ip ?? "—"} → {f.destination_ip ?? "—"}
                          </td>
                          <td className="small">
                            {f.destination_port ?? f.protocol ? `${f.destination_port ?? "—"} / ${f.protocol ?? "—"}` : <span className="muted">no disponible</span>}
                          </td>
                          <td>
                            <Badge value={f.severity} />
                          </td>
                          {MODEL_ORDER.map((m) => {
                            const r = byModel[m];
                            if (!r) return <td key={m}>—</td>;
                            if (r.state !== "completado")
                              return (
                                <td key={m}>
                                  <Badge value={r.state === "fallido" ? "fallido" : "pendiente"}>{r.state === "fallido" ? "Fallido" : "pendiente"}</Badge>
                                </td>
                              );
                            return (
                              <td key={m} className="nowrap">
                                <ClassBadge value={r.predicted_class} /> <ScoreCell score={r.score} label={r.score_label} />
                              </td>
                            );
                          })}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <p className="small muted">
                Las IPs son sintéticas (rangos de documentación) y se derivan solo del identificador del flujo. El puerto y el
                protocolo no están en los datos depurados: se muestran solo si la fuente los trae, y nunca son atributos del modelo.
              </p>
            </Card>
            <Card title="Historial">
              {a.history.length === 0 ? (
                <p className="empty">Sin cambios todavía.</p>
              ) : (
                <ol className="timeline">
                  {a.history.map((e, i) => (
                    <li key={i}>
                      <span className="nowrap">{dateTime(e.at)}</span> · <strong>{EVENT_TEXT[e.event_type] ?? e.event_type}</strong> ·{" "}
                      {historyText(e)} <span className="muted">({e.user?.username ?? "sistema"})</span>
                    </li>
                  ))}
                </ol>
              )}
            </Card>
          </>
        )}
      </QueryState>
    </>
  );
}

function AssignControl({ current, me, onAssign, pending }: { current: number | null; me?: number; onAssign: (u: number | null) => void; pending: boolean }) {
  const assignees = useQuery({ queryKey: ["assignees"], queryFn: () => call(api.GET("/api/alerts/assignees")) });
  return (
    <label className="inline-field">
      Asignar a
      <select value={current ?? ""} disabled={pending} onChange={(e) => onAssign(e.target.value ? Number(e.target.value) : null)}>
        <option value="">Sin asignar</option>
        {assignees.data?.map((u) => (
          <option key={u.id} value={u.id}>
            {u.username}
            {u.id === me ? " (yo)" : ""}
          </option>
        ))}
      </select>
    </label>
  );
}

function VerdictForm({ alert, onDone }: { alert: Schemas["AlertDetail"]; onDone: () => void }) {
  const [cls, setCls] = useState<string>(alert.family);
  const [comment, setComment] = useState("");
  const save = useMutation({
    mutationFn: () =>
      call(
        api.POST("/api/alerts/{alert_id}/verdict", {
          params: { path: { alert_id: alert.id } },
          body: { true_class: cls as Schemas["TrafficClass"], comment: comment.trim() || null },
        }),
      ),
    onSuccess: onDone,
  });
  return (
    <form
      className="form-narrow verdict-form"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <h3>Veredicto</h3>
      <p className="small muted">
        Benigno marca la alerta como Falso positivo; una familia de ataque la confirma. La clase real y el comentario se
        guardan como ejemplo etiquetado (lo usa el reentrenamiento).
      </p>
      <Field label="Clase real">
        <select value={cls} onChange={(e) => setCls(e.target.value)}>
          <option value="Benigno">Benigno (falso positivo)</option>
          {ATTACK_CLASSES.map((f) => (
            <option key={f} value={f}>
              {f}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Comentario (opcional)">
        <textarea maxLength={2000} rows={3} value={comment} onChange={(e) => setComment(e.target.value)} />
      </Field>
      <ErrorBox error={save.error} />
      <button type="submit" disabled={save.isPending}>
        {cls === "Benigno" ? "Registrar como falso positivo" : `Confirmar como ${cls}`}
      </button>
    </form>
  );
}
