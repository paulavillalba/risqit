// Increment 8: F1 macro curves (8.2), permutation importance (8.3) and the size × proportion
// heatmap (8.4). Colors follow the model (fixed per entity); every chart has a table view
// because two of the series colors are below 3:1 contrast against the surface.
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ErrorBar,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, call, type Schemas } from "../api/client";
import { int, meanSd, num, pct } from "../lib/format";
import { useTheme } from "../lib/theme";
import { Card, ModelName, QueryState } from "./ui";

type Point = Schemas["GridPoint"];
const ORDER = ["rf", "xgb", "qsvc", "svm"];

/** Mean ± SD over the 5 repetitions when available (thesis figures), else the single test run. */
function value(p: Point) {
  return p.repetitions ?? p.test ?? null;
}

function seriesOf(points: Point[]) {
  const names = new Map<string, string>();
  for (const p of points) names.set(p.model_type, p.display_name);
  return ORDER.filter((t) => names.has(t)).map((t) => ({ type: t, name: names.get(t)! }));
}

// --- 8.2 curves ---------------------------------------------------------------------------------

export function F1Curves({ task }: { task: Schemas["Task"] }) {
  const size = useQuery({
    queryKey: ["curves", task, "size"],
    queryFn: () => call(api.GET("/api/metrics/curves", { params: { query: { task, axis: "size" } } })),
  });
  const imbalance = useQuery({
    queryKey: ["curves", task, "imbalance"],
    queryFn: () => call(api.GET("/api/metrics/curves", { params: { query: { task, axis: "imbalance" } } })),
  });
  return (
    <Card
      title="Curvas de F1 macro"
      subtitle="media ± desvío entre las 5 repeticiones"
      info="F1 macro en el conjunto de prueba; las barras de error son el desvío entre repeticiones. El SVM clásico (control) va en línea punteada. El eje vertical no empieza en 0, para que se vean las diferencias."
    >
      <div className="grid-2">
        <QueryState query={size} empty={size.data?.length === 0}>
          {size.data && (
            <Curve
              title="F1 macro vs. tamaño de entrenamiento (50 % de ataque)"
              points={size.data}
              xKey="size"
              xLabel="Tamaño de la submuestra (flujos)"
              xFormat={(v) => int(v)}
            />
          )}
        </QueryState>
        <QueryState query={imbalance} empty={imbalance.data?.length === 0}>
          {imbalance.data && (
            <Curve
              title="F1 macro vs. proporción de ataque (n = 2.000)"
              points={imbalance.data}
              xKey="attack_proportion"
              xLabel="Proporción de ataque (más desbalance hacia la derecha)"
              xFormat={(v) => pct(v, 0)}
              descending
            />
          )}
        </QueryState>
      </div>
    </Card>
  );
}

function Curve({
  title,
  points,
  xKey,
  xLabel,
  xFormat,
  descending = false,
}: {
  title: string;
  points: Point[];
  xKey: "size" | "attack_proportion";
  xLabel: string;
  xFormat: (v: number) => string;
  descending?: boolean;
}) {
  const { modelColor, chart } = useTheme();
  const series = seriesOf(points);
  const xs = [...new Set(points.map((p) => p[xKey]))].sort((a, b) => (descending ? b - a : a - b));
  // One row per x; columns <type> (mean) and <type>_sd (error bar). Categorical x: the sizes
  // double at each step, so evenly spaced categories read like a log axis.
  const rows = xs.map((x) => {
    const row: Record<string, number | string | null> = { x: xFormat(x) };
    for (const s of series) {
      const v = value(points.find((p) => p.model_type === s.type && p[xKey] === x)!);
      row[s.type] = v?.value ?? null;
      row[`${s.type}_sd`] = v?.std ?? 0;
    }
    return row;
  });
  // Zoomed y axis (the values sit near the top): from the lowest mean − SD, floored to 0,05.
  const lows = points.map((p) => (value(p) ? value(p)!.value - (value(p)!.std ?? 0) : 1));
  const yMin = Math.max(0, Math.floor((Math.min(...lows) - 0.02) * 20) / 20);
  const ticks = Array.from({ length: Math.round((1 - yMin) / 0.05) + 1 }, (_, i) => +(yMin + i * 0.05).toFixed(2));
  return (
    <figure className="figure">
      <figcaption>{title}</figcaption>
      <div className="chart" role="img" aria-label={title}>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 28, left: 4 }}>
            <CartesianGrid stroke={chart.grid} vertical={false} />
            <XAxis dataKey="x" tick={{ fill: chart.ink2, fontSize: 12 }} label={{ value: xLabel, position: "insideBottom", offset: -16, fill: chart.ink2, fontSize: 12 }} />
            <YAxis domain={[yMin, 1]} ticks={ticks} tickFormatter={(v: number) => num(v, 2)} tick={{ fill: chart.ink2, fontSize: 12 }} />
            <Tooltip
              formatter={(v, name) => [num(Number(v)), String(name)]}
              contentStyle={{ background: chart.surface, borderColor: chart.grid, color: chart.ink }}
              itemStyle={{ color: chart.ink }}
              itemSorter={(item) => ORDER.indexOf(String(item.dataKey))}
            />
            <Legend
              verticalAlign="top"
              height={28}
              wrapperStyle={{ fontSize: 12, color: chart.ink2 }}
              itemSorter={(item) => ORDER.indexOf(String(item.dataKey))}
            />
            {series.map((s) => (
              <Line
                key={s.type}
                dataKey={s.type}
                name={s.name}
                stroke={modelColor[s.type]}
                strokeWidth={2}
                strokeDasharray={s.type === "svm" ? "5 4" : undefined}
                dot={{ r: 4, strokeWidth: 2, fill: chart.surface }}
                isAnimationActive={false}
                connectNulls
              >
                <ErrorBar dataKey={`${s.type}_sd`} width={4} stroke={modelColor[s.type]} />
              </Line>
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <details>
        <summary>Ver como tabla</summary>
        <table className="table compact">
          <thead>
            <tr>
              <th>{xLabel}</th>
              {series.map((s) => (
                <th key={s.type}>{s.name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {xs.map((x) => (
              <tr key={x}>
                <td>{xFormat(x)}</td>
                {series.map((s) => (
                  <td key={s.type}>{meanSd(value(points.find((p) => p.model_type === s.type && p[xKey] === x)!))}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

// --- 8.4 heatmap ----------------------------------------------------------------------------------

/** Sequential single-hue scale (brand violet) on a shared domain for every model: light → dark
 * on the light theme, dim → bright on the dark one. */
function cellColor(v: number, lo: number, hi: number, dark: boolean) {
  const t = hi > lo ? (v - lo) / (hi - lo) : 1;
  if (dark) {
    const l = 20 + t * 52; // 20 % → 72 %
    return { background: `hsl(258 70% ${l}%)`, color: l > 55 ? "#0b1024" : "#eef0fa" };
  }
  const l = 96 - t * 58; // 96 % → 38 %
  return { background: `hsl(258 75% ${l}%)`, color: l < 62 ? "#fff" : "#0b1024" };
}

export function Heatmap() {
  const { modelColor, theme } = useTheme();
  const grid = useQuery({
    queryKey: ["grid", "binaria"],
    queryFn: () => call(api.GET("/api/metrics/grid", { params: { query: { task: "binaria", metric: "f1_macro" } } })),
  });
  const points = grid.data ?? [];
  const sizes = [...new Set(points.map((p) => p.size))].sort((a, b) => a - b);
  const props = [...new Set(points.map((p) => p.attack_proportion))].sort((a, b) => b - a);
  const vals = points.map((p) => value(p)?.value).filter((v): v is number => v !== undefined);
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  return (
    <Card
      title="Mapa de calor: F1 macro por tamaño × proporción de ataque"
      subtitle={`tarea binaria · escala común de ${num(lo)} a ${num(hi)}`}
      info="Media de las 5 repeticiones en el conjunto de prueba (el desvío, al pasar el cursor). Misma escala de color para los cuatro modelos. Solo la binaria, que es un diseño factorial."
    >
      <QueryState query={grid} empty={points.length === 0}>
        <div className="heatmaps">
          {seriesOf(points).map((s) => (
            <table key={s.type} className="table heatmap" aria-label={`Mapa de calor de ${s.name}`}>
              <caption>
                <ModelName color={modelColor[s.type]} dashed={s.type === "svm"} name={s.name} />
              </caption>
              <thead>
                <tr>
                  <th scope="col">n \ ataque</th>
                  {props.map((p) => (
                    <th key={p} scope="col">
                      {pct(p, 0)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sizes.map((n) => (
                  <tr key={n}>
                    <th scope="row">{int(n)}</th>
                    {props.map((p) => {
                      const v = value(points.find((x) => x.model_type === s.type && x.size === n && x.attack_proportion === p) ?? ({} as Point));
                      return v ? (
                        <td key={p} style={cellColor(v.value, lo, hi, theme === "dark")} title={`F1 macro ${meanSd(v)}`}>
                          {num(v.value, 2)}
                        </td>
                      ) : (
                        <td key={p} className="muted">—</td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          ))}
        </div>
      </QueryState>
    </Card>
  );
}

// --- 8.3 permutation importance -------------------------------------------------------------------

export function ImportanceChart({ version, color }: { version: string; color: string }) {
  const { chart } = useTheme();
  const q = useQuery({
    queryKey: ["importance", version],
    queryFn: () =>
      call(api.GET("/api/metrics/{version}/importance", { params: { path: { version }, query: { top: 15 } } })),
  });
  const rows = (q.data?.features ?? []).map((f) => ({ name: f.name, mean: f.mean, sd: f.std }));
  return (
    <QueryState query={q} empty={rows.length === 0}>
      {q.data && (
        <figure className="figure">
          <figcaption>Importancia por permutación: top 15 (caída media del F1 macro ± desvío)</figcaption>
          <p className="small muted">
            {q.data.note} {q.data.n_repeats ? `${q.data.n_repeats} repeticiones` : ""}
            {q.data.sample_size ? ` sobre ${int(q.data.sample_size)} flujos de prueba.` : ""}
          </p>
          <div className="chart" role="img" aria-label="Importancia por permutación, top 15">
            <ResponsiveContainer width="100%" height={Math.max(220, rows.length * 26 + 40)}>
              <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 24, bottom: 4, left: 8 }} barCategoryGap={4}>
                <CartesianGrid stroke={chart.grid} horizontal={false} />
                <XAxis type="number" tickFormatter={(v: number) => num(v, 3)} tick={{ fill: chart.ink2, fontSize: 12 }} />
                <YAxis type="category" dataKey="name" width={190} tick={{ fill: chart.ink2, fontSize: 12 }} interval={0} />
                <Tooltip
                  formatter={(v) => num(Number(v), 4)}
                  contentStyle={{ background: chart.surface, borderColor: chart.grid, color: chart.ink }}
                  itemStyle={{ color: chart.ink }}
                  cursor={{ fill: chart.grid, opacity: 0.35 }}
                />
                <Bar dataKey="mean" name="Caída del F1 macro" fill={color} radius={[0, 4, 4, 0]} isAnimationActive={false}>
                  <ErrorBar dataKey="sd" width={4} stroke={chart.ink2} direction="x" />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <details>
            <summary>Ver como tabla</summary>
            <table className="table compact">
              <thead>
                <tr>
                  <th>Atributo</th>
                  <th>Media</th>
                  <th>Desvío</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.name}>
                    <td>{r.name}</td>
                    <td>{num(r.mean, 4)}</td>
                    <td>{num(r.sd, 4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </figure>
      )}
    </QueryState>
  );
}
