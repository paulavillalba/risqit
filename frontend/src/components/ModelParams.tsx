import { useQuery } from "@tanstack/react-query";
import { api, call } from "../api/client";
import { QueryState } from "./ui";

function show(v: unknown): string {
  return typeof v === "object" && v !== null ? JSON.stringify(v) : String(v);
}

function Pairs({ data }: { data: Record<string, unknown> | null | undefined }) {
  if (!data || Object.keys(data).length === 0) return <dd>—</dd>;
  return (
    <dd>
      <code className="small">
        {Object.entries(data)
          .map(([k, v]) => `${k} = ${show(v)}`)
          .join(" · ")}
      </code>
    </dd>
  );
}

/** Training parameters of a registered model, read from its manifest. */
export function ModelParams({ version }: { version: string }) {
  const q = useQuery({
    queryKey: ["model", version],
    queryFn: () => call(api.GET("/api/models/{version}", { params: { path: { version } } })),
  });
  const m = q.data;
  return (
    <QueryState query={q}>
      {m && (
        <dl className="facts">
          <dt>Hiperparámetros elegidos</dt>
          <Pairs data={m.hyperparameters} />
          <dt>Convergencia</dt>
          <Pairs data={m.convergence} />
          <dt>Indicadores</dt>
          <Pairs data={m.flags} />
          <dt>Semillas</dt>
          <Pairs data={m.seeds} />
          {m.circuit && (
            <>
              <dt>Circuito</dt>
              <Pairs data={m.circuit} />
            </>
          )}
          <dt>Atributos</dt>
          <dd className="small">{m.features.length} (en el orden de schema.json)</dd>
          <dt>SHA-256 del artefacto</dt>
          <dd className="hash">{m.sha256}</dd>
        </dl>
      )}
    </QueryState>
  );
}
