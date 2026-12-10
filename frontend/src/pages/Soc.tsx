import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Play } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { api, call, type Schemas } from "../api/client";
import { Badge, Card, ErrorBox, Field, Notice, PageHeader, QueryState, StatTile } from "../components/ui";
import { Can } from "../lib/auth";
import { formatInstant } from "../lib/dates";
import { int, pct, SEVERITIES, STATE_LABEL } from "../lib/format";
import { P } from "../lib/nav";
import { SEVERITY_COLORS, useTheme } from "../lib/theme";

type Sim = Schemas["SimulationOut"];
const RANGES = [
  { hours: 1, label: "Última hora" },
  { hours: 24, label: "Últimas 24 h" },
  { hours: 168, label: "Últimos 7 días" },
];

/** Contract 5.0.0: the SOC dashboard (home page of the console). */
export function SocPage() {
  const [hours, setHours] = useState(24);
  const summary = useQuery({
    queryKey: ["soc", hours],
    queryFn: () => call(api.GET("/api/soc/summary", { params: { query: { hours } } })),
    refetchInterval: 5_000,
  });
  const { theme, chart } = useTheme();
  const sev = SEVERITY_COLORS[theme];
  const d = summary.data;
  const openTotal = d ? SEVERITIES.reduce((a, s) => a + (d.open_by_severity[s] ?? 0), 0) : 0;
  return (
    <>
      <PageHeader
        title="Panel de operaciones"
        description="Alertas, tráfico simulado y acuerdo entre los modelos del motor de detección"
        info="RisQit funciona como un IDS de red (NIST SP 800-94): un sensor de tráfico simulado, un motor de detección con tres modelos (Random Forest, XGBoost y QSVC simulado), una base de alertas y esta consola. El tráfico es simulado: flujos de CIC-IDS2017 que el experimento nunca usó, con IPs sintéticas."
      />
      <SimulationCard sim={d?.simulation} />
      <section className="card filter-card no-print" aria-label="Período">
        <Field label="Período">
          <select value={hours} onChange={(e) => setHours(Number(e.target.value))}>
            {RANGES.map((r) => (
              <option key={r.hours} value={r.hours}>
                {r.label}
              </option>
            ))}
          </select>
        </Field>
      </section>
      <QueryState query={summary}>
        {d && (
          <>
            <div className="tiles soc-tiles" data-tour="soc-tiles">
              <StatTile label="Alertas abiertas" value={int(openTotal)} hint="nuevas y en revisión" />
              {SEVERITIES.map((s) => (
                <StatTile
                  key={s}
                  label={`Abiertas · ${STATE_LABEL[s]}`}
                  value={<Link to={`/alertas?severidad=${s}&estado=abiertas`}>{int(d.open_by_severity[s] ?? 0)}</Link>}
                />
              ))}
              <StatTile label="Flujos en el período" value={int(d.flows)} hint={`${int(d.flows_with_alert)} con alerta`} />
              <StatTile
                label="Acuerdo entre modelos"
                value={pct(d.agreement_rate)}
                hint={`${int(d.agreement_flows)} flujos con las tres respuestas`}
              />
            </div>
            <div className="grid-2">
              <Card title="Alertas en el tiempo" subtitle={`por severidad · intervalos de ${d.bucket_minutes} min`}>
                <div className="chart-box" role="img" aria-label="Alertas nuevas por intervalo y severidad">
                  <ResponsiveContainer width="100%" height={260}>
                    <BarChart data={d.over_time.map((b) => ({ ...b, label: formatInstant(b.start, hours > 24 ? "dateTime" : "time") }))}>
                      <CartesianGrid stroke={chart.grid} vertical={false} />
                      <XAxis dataKey="label" stroke={chart.ink2} tick={{ fontSize: 11 }} minTickGap={24} />
                      <YAxis allowDecimals={false} stroke={chart.ink2} tick={{ fontSize: 11 }} width={36} />
                      <RTooltip contentStyle={{ background: chart.surface, borderColor: chart.grid, color: chart.ink }} />
                      <Legend />
                      {[...SEVERITIES].reverse().map((s) => (
                        <Bar key={s} dataKey={s} name={STATE_LABEL[s]} stackId="sev" fill={sev[s]} stroke={chart.surface} strokeWidth={1} />
                      ))}
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </Card>
              <Card title="Alertas por familia" subtitle="familia mayoritaria al nacer la alerta">
                {d.by_family.length === 0 ? (
                  <p className="empty">No hay alertas en el período.</p>
                ) : (
                  <div className="chart-box" role="img" aria-label="Alertas por familia de ataque">
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart data={d.by_family} layout="vertical" margin={{ left: 24 }}>
                        <CartesianGrid stroke={chart.grid} horizontal={false} />
                        <XAxis type="number" allowDecimals={false} stroke={chart.ink2} tick={{ fontSize: 11 }} />
                        <YAxis type="category" dataKey="key" stroke={chart.ink2} tick={{ fontSize: 12 }} width={90} />
                        <RTooltip contentStyle={{ background: chart.surface, borderColor: chart.grid, color: chart.ink }} />
                        <Bar dataKey="count" name="Alertas" fill={sev.alta} radius={[0, 4, 4, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </Card>
              <Card title="Alertas por estado" subtitle="con actividad en el período">
                <table className="table compact">
                  <tbody>
                    {Object.entries(d.by_state).map(([state, n]) => (
                      <tr key={state}>
                        <td>
                          <Badge value={state} />
                        </td>
                        <td className="num">
                          <Link to={`/alertas?estado=${state}`}>{int(n)}</Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
              <Card title="Orígenes simulados con más alertas" subtitle="IPs sintéticas (rangos de documentación)">
                {d.top_sources.length === 0 ? (
                  <p className="empty">No hay alertas en el período.</p>
                ) : (
                  <table className="table compact">
                    <thead>
                      <tr>
                        <th>Origen (simulado)</th>
                        <th className="num">Alertas</th>
                        <th className="num">Ocurrencias</th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.top_sources.map((s) => (
                        <tr key={s.source_ip}>
                          <td className="mono">
                            <Link to={`/alertas?origen=${s.source_ip}`}>{s.source_ip}</Link>
                          </td>
                          <td className="num">{int(s.alerts)}</td>
                          <td className="num">{int(s.occurrences)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Card>
            </div>
          </>
        )}
      </QueryState>
    </>
  );
}

function SimulationCard({ sim }: { sim: Sim | undefined }) {
  const qc = useQueryClient();
  const [rate, setRate] = useState("1");
  const refresh = () => qc.invalidateQueries({ queryKey: ["soc"] });
  const start = useMutation({
    mutationFn: () => call(api.POST("/api/simulation/start", { body: { rate: Number(rate) } })),
    onSuccess: refresh,
  });
  const stop = useMutation({ mutationFn: () => call(api.POST("/api/simulation/stop")), onSuccess: refresh });
  return (
    <Card
      title="Sensor (tráfico simulado)"
      subtitle={sim ? (sim.running ? `en curso · ${sim.rate} flujos/s` : "detenido") : undefined}
      info="Flujos del pool depurado de CIC-IDS2017 sin el conjunto de prueba común ni las submuestras de entrenamiento, en un orden fijo. Cada flujo lo clasifican los tres modelos activos multiclase; la etiqueta del conjunto de datos solo se usa para la evaluación, nunca para las alertas."
      className="sim-card"
    >
      {sim && (
        <div className="sim-row" data-tour="soc-sensor">
          <Badge value={sim.running ? "en_proceso" : "pendiente"}>{sim.running ? "En curso" : "Detenido"}</Badge>
          <span>
            Flujos desde el último inicio: <strong>{int(sim.flows)}</strong> ({int(sim.alerts)} con alerta)
          </span>
          <span>
            Total del sensor: <strong>{int(sim.flows_total)}</strong>
          </span>
          <span>
            QSVC pendiente: <strong>{int(sim.qsvc_pending)}</strong>
          </span>
          {sim.started_at && <span className="muted small">Inicio: {formatInstant(sim.started_at)}</span>}
          <Can anyOf={[P.CONTROL_SIMULATION]}>
            <span className="sim-actions no-print">
              {sim.running ? (
                <button type="button" className="secondary" onClick={() => stop.mutate()} disabled={stop.isPending}>
                  <Pause size={16} aria-hidden="true" /> Detener
                </button>
              ) : (
                <>
                  <label className="inline-field">
                    Flujos por segundo
                    <input
                      type="number"
                      min={0.1}
                      max={sim.max_rate}
                      step={0.1}
                      value={rate}
                      onChange={(e) => setRate(e.target.value)}
                      aria-label="Flujos por segundo"
                    />
                  </label>
                  <button type="button" onClick={() => start.mutate()} disabled={start.isPending || !(Number(rate) > 0)}>
                    <Play size={16} aria-hidden="true" /> Iniciar
                  </button>
                </>
              )}
            </span>
          </Can>
        </div>
      )}
      {sim?.synthetic && <Notice kind="warn">Tráfico SINTÉTICO de prueba: no son flujos de CIC-IDS2017.</Notice>}
      {sim?.stop_reason === "error" && sim.error && <Notice kind="error">La simulación se detuvo por un error: {sim.error}</Notice>}
      <ErrorBox error={start.error ?? stop.error} />
    </Card>
  );
}
