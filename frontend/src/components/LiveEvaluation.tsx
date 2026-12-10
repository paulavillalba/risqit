import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, call } from "../api/client";
import { MODEL_FULL } from "../lib/colors";
import { dateTime, int, num } from "../lib/format";
import { useTheme } from "../lib/theme";
import { FilterSelect, Notice, QueryState } from "./ui";

const ORDER = ["rf", "xgb", "qsvc"];
const WINDOWS = [500, 1000, 2000, 5000];

/** Item 11: prequential macro F1 over a sliding window (Gama et al., 2014) of the active
 * multiclass models on the simulated stream, with the model activations as markers. */
export function LiveEvaluationCard() {
  const { modelColor, chart } = useTheme();
  const [windowSize, setWindowSize] = useState(1000);
  const live = useQuery({
    queryKey: ["live-evaluation", windowSize],
    queryFn: () => call(api.GET("/api/live-evaluation", { params: { query: { window: windowSize } } })),
    refetchInterval: 10_000,
  });
  const series = [...(live.data?.series ?? [])].sort((a, b) => ORDER.indexOf(a.model_type) - ORDER.indexOf(b.model_type));
  // One row per flow index; each model answers its own flows (the QSVC can lag behind).
  const indexes = [...new Set(series.flatMap((s) => s.points.map((p) => p.index)))].sort((a, b) => a - b);
  const rows = indexes.map((index) => {
    const row: Record<string, number | null> = { index };
    for (const s of series) row[s.model_type] = s.points.find((p) => p.index === index)?.f1_macro ?? null;
    return row;
  });
  // Markers: the flow index answered right before each activation (by any model).
  const all = series.flatMap((s) => s.points);
  const markers = (live.data?.markers ?? []).map((m) => {
    const before = all.filter((p) => p.at <= m.at).map((p) => p.index);
    return { ...m, index: before.length ? Math.max(...before) : (indexes[0] ?? 0) };
  });
  const title = `F1 macro en una ventana deslizante de ${int(windowSize)} flujos`;
  return (
    <section className="card">
      <header className="card-header">
        <div className="card-titles">
          <h2 id="live-title">Evaluación en vivo (simulación)</h2>
          <span className="card-subtitle">
            evaluación precuencial (Gama et al., 2014) de los modelos multiclase activos sobre el tráfico simulado
          </span>
        </div>
        <div className="card-actions">
          <FilterSelect label="Ventana" value={String(windowSize)} onChange={(v) => setWindowSize(Number(v))}>
            {WINDOWS.map((w) => (
              <option key={w} value={w}>
                {int(w)} flujos
              </option>
            ))}
          </FilterSelect>
        </div>
      </header>
      <Notice kind="info">
        La etiqueta del conjunto de datos de cada flujo simulado se usa <strong>solo</strong> para estas métricas: nunca para las
        alertas, la severidad, los veredictos ni las notificaciones. Las líneas verticales marcan cada cambio de modelo activo.
      </Notice>
      <QueryState query={live} empty={live.data?.flows === 0}>
        {live.data && live.data.flows > 0 && (
          <figure className="figure">
            <figcaption>
              {title} · {int(live.data.flows)} flujos evaluados
            </figcaption>
            <div className="chart" role="img" aria-label={title}>
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 28, left: 4 }}>
                  <CartesianGrid stroke={chart.grid} vertical={false} />
                  <XAxis
                    dataKey="index"
                    type="number"
                    domain={["dataMin", "dataMax"]}
                    tickFormatter={(v: number) => int(v)}
                    tick={{ fill: chart.ink2, fontSize: 12 }}
                    label={{ value: "Flujos del sensor", position: "insideBottom", offset: -16, fill: chart.ink2, fontSize: 12 }}
                  />
                  <YAxis domain={[0, 1]} tickFormatter={(v: number) => num(v, 1)} tick={{ fill: chart.ink2, fontSize: 12 }} />
                  <Tooltip
                    formatter={(v, name) => [num(Number(v)), String(name)]}
                    labelFormatter={(v) => `Flujo ${int(Number(v))}`}
                    contentStyle={{ background: chart.surface, borderColor: chart.grid, color: chart.ink }}
                    itemStyle={{ color: chart.ink }}
                  />
                  <Legend verticalAlign="top" height={28} wrapperStyle={{ fontSize: 12, color: chart.ink2 }} />
                  {markers.map((m, i) => (
                    <ReferenceLine
                      key={`${m.at}-${i}`}
                      x={m.index}
                      stroke={chart.ink2}
                      strokeDasharray="4 4"
                      label={{ value: `${m.rollback ? "Reversión" : "Activación"} ${m.model_type.toUpperCase()}`, position: "top", fill: chart.ink2, fontSize: 11 }}
                    />
                  ))}
                  {series.map((s) => (
                    <Line
                      key={s.model_type}
                      dataKey={s.model_type}
                      name={MODEL_FULL[s.model_type] ?? s.model_type}
                      stroke={modelColor[s.model_type]}
                      strokeWidth={2}
                      dot={false}
                      isAnimationActive={false}
                      connectNulls
                    />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
            <details>
              <summary>Ver como tabla</summary>
              <table className="table compact" aria-label="Evaluación en vivo: última ventana">
                <thead>
                  <tr>
                    <th>Modelo</th>
                    <th>Flujos en la ventana</th>
                    <th>F1 macro</th>
                    <th>Exactitud</th>
                  </tr>
                </thead>
                <tbody>
                  {series.map((s) => {
                    const last = s.points[s.points.length - 1];
                    return (
                      <tr key={s.model_type}>
                        <td>{MODEL_FULL[s.model_type] ?? s.model_type}</td>
                        <td>{int(last?.n)}</td>
                        <td>{num(last?.f1_macro)}</td>
                        <td>{num(last?.accuracy)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {markers.length > 0 && (
                <table className="table compact" aria-label="Cambios de modelo activo">
                  <thead>
                    <tr>
                      <th>Fecha</th>
                      <th>Modelo</th>
                      <th>Versión</th>
                      <th>Tipo</th>
                    </tr>
                  </thead>
                  <tbody>
                    {markers.map((m, i) => (
                      <tr key={`${m.at}-${i}`}>
                        <td className="nowrap">{dateTime(m.at)}</td>
                        <td>{MODEL_FULL[m.model_type] ?? m.model_type}</td>
                        <td className="mono small">{m.version}</td>
                        <td>{m.rollback ? "Reversión" : "Activación"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </details>
          </figure>
        )}
      </QueryState>
    </section>
  );
}
