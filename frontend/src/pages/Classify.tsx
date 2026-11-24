import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, call, type Schemas } from "../api/client";
import { RequestSummary, ResultsTable } from "../components/results";
import { ErrorBox, Field, Loading, Notice, PageHeader, Pager, QueryState, Tabs } from "../components/ui";
import { classesFor, int } from "../lib/format";
import { useClassification } from "../lib/useClassification";

type Task = Schemas["Task"];
type Tab = "prueba" | "manual" | "lote";

export function ClassifyPage() {
  const [tab, setTab] = useState<Tab>("prueba");
  const [task, setTask] = useState<Task>("binaria");
  const [requestId, setRequestId] = useState<number | null>(null);
  return (
    <>
      <PageHeader
        title="Clasificar flujos"
        description="Un flujo de prueba, un registro propio o un lote CSV, con los modelos activos"
        info="RF y XGBoost responden al instante; el QSVC (simulado) se calcula en el trabajador cuántico y aparece cuando termina."
      />
      <div className="filters">
        <Field label="Tarea">
          <select
            value={task}
            onChange={(e) => {
              setTask(e.target.value as Task);
              setRequestId(null);
            }}
          >
            <option value="binaria">Binaria (benigno / ataque)</option>
            <option value="multiclase">Multiclase (benigno + 6 familias)</option>
          </select>
        </Field>
      </div>
      <Tabs<Tab>
        tabs={[
          { id: "prueba", label: "Flujo del conjunto de prueba" },
          { id: "manual", label: "Registro manual" },
          { id: "lote", label: "Lote CSV" },
        ]}
        value={tab}
        onChange={(t) => {
          setTab(t);
          setRequestId(null);
        }}
      />
      {tab === "prueba" && <TestFlows task={task} onClassified={setRequestId} />}
      {tab === "manual" && <Manual task={task} onClassified={setRequestId} />}
      {tab === "lote" && <Batch task={task} />}
      {requestId !== null && tab !== "lote" && <Result requestId={requestId} />}
    </>
  );
}

function Result({ requestId }: { requestId: number }) {
  const q = useClassification(requestId);
  const pending = q.data?.results.some((r) => r.state === "pendiente" || r.state === "en_proceso");
  return (
    <section className="card" aria-live="polite">
      <h2>Resultado</h2>
      <QueryState query={q}>
        {q.data && (
          <>
            <RequestSummary c={q.data} />
            <ResultsTable c={q.data} />
            {pending && <Loading what="Esperando al QSVC (trabajador cuántico)…" />}
          </>
        )}
      </QueryState>
    </section>
  );
}

function TestFlows({ task, onClassified }: { task: Task; onClassified: (id: number) => void }) {
  const [label, setLabel] = useState("");
  const [page, setPage] = useState(1);
  const flows = useQuery({
    queryKey: ["test-flows", task, label, page],
    queryFn: () =>
      call(
        api.GET("/api/test-flows", {
          params: { query: { task, label: (label || undefined) as Schemas["TrafficClass"] | undefined, page, page_size: 10 } },
        }),
      ),
  });
  const classify = useMutation({
    mutationFn: (flow_id: number) => call(api.POST("/api/classify/test-flow", { body: { flow_id, task } })),
    onSuccess: (c) => onClassified(c.request_id),
  });
  return (
    <section className="card">
      <div className="filters">
        <Field label="Etiqueta real">
          <select
            value={label}
            onChange={(e) => {
              setLabel(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Todas</option>
            {classesFor(task).map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </Field>
      </div>
      <QueryState query={flows} empty={flows.data?.items.length === 0}>
        <table className="table">
          <thead>
            <tr>
              <th>Flujo (flow_id)</th>
              <th>Etiqueta real</th>
              <th>Familia</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {flows.data?.items.map((f) => (
              <tr key={f.flow_id}>
                <td>{f.flow_id}</td>
                <td>{f.true_label}</td>
                <td>{f.family}</td>
                <td>
                  <button type="button" disabled={classify.isPending} onClick={() => classify.mutate(f.flow_id)}>
                    Clasificar
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {flows.data && <Pager page={page} pageSize={10} total={flows.data.total} onPage={setPage} />}
      </QueryState>
      <ErrorBox error={classify.error} />
    </section>
  );
}

function Manual({ task, onClassified }: { task: Task; onClassified: (id: number) => void }) {
  const [row, setRow] = useState("");
  const classify = useMutation({
    mutationFn: () => call(api.POST("/api/classify/manual", { body: { task, csv_row: row } })),
    onSuccess: (c) => onClassified(c.request_id),
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    classify.mutate();
  }
  return (
    <section className="card">
      <form onSubmit={submit}>
        <Field
          label="Fila CSV"
          hint="Pegá una fila con los atributos del esquema, con su línea de encabezado (recomendado) o sin ella en el orden del esquema."
        >
          <textarea
            rows={6}
            value={row}
            onChange={(e) => setRow(e.target.value)}
            placeholder={"Flow Duration,Total Fwd Packets,…\n1234,5,…"}
            spellCheck={false}
            required
          />
        </Field>
        <ErrorBox error={classify.error} />
        <button type="submit" disabled={classify.isPending || !row.trim()}>
          {classify.isPending ? "Clasificando…" : "Clasificar"}
        </button>
      </form>
    </section>
  );
}

function Batch({ task }: { task: Task }) {
  const [file, setFile] = useState<File | null>(null);
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => call(api.GET("/api/config/settings")) });
  const value = (k: string) => settings.data?.find((s) => s.key === k)?.value as number | undefined;
  const send = useMutation({
    mutationFn: () => {
      const form = new FormData();
      form.append("task", task);
      form.append("file", file!);
      return call(
        api.POST("/api/classify/batch", {
          body: form as unknown as { task: Task; file: string },
          bodySerializer: (b) => b as unknown as FormData,
        }),
      );
    },
  });
  return (
    <section className="card">
      <Notice>
        Límites: archivo de hasta <strong>{int(value("lote_tamano_maximo_mb"))} MB</strong>; el QSVC clasifica como
        máximo las primeras <strong>{int(value("lote_filas_maximas_qsvc"))}</strong> filas (el resto, solo RF y
        XGBoost). El CSV debe tener encabezado con los nombres de los atributos.
      </Notice>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        <Field label="Archivo CSV">
          <input type="file" accept=".csv,text/csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </Field>
        <ErrorBox error={send.error} />
        <button type="submit" disabled={!file || send.isPending}>
          {send.isPending ? "Enviando…" : "Clasificar lote"}
        </button>
      </form>
      {send.data && <BatchResult b={send.data} />}
    </section>
  );
}

function BatchResult({ b }: { b: Schemas["BatchOut"] }) {
  const models = Object.keys(b.summary);
  const classes = [...new Set(models.flatMap((m) => Object.keys(b.summary[m])))];
  return (
    <div aria-live="polite">
      <h3>Lote «{b.file_name}»</h3>
      <dl className="facts">
        <dt>Filas</dt>
        <dd>{int(b.total_rows)}</dd>
        <dt>Válidas</dt>
        <dd>{int(b.valid_rows)}</dd>
        <dt>Inválidas</dt>
        <dd>{int(b.invalid_rows.length)}</dd>
        <dt>QSVC encolado</dt>
        <dd>
          {int(b.qsvc_enqueued)} filas ({int(b.qsvc_skipped)} fuera del tope)
        </dd>
      </dl>
      <h4>Resumen por modelo y clase predicha</h4>
      <table className="table compact">
        <thead>
          <tr>
            <th>Modelo</th>
            {classes.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {models.map((m) => (
            <tr key={m}>
              <td>{m}</td>
              {classes.map((c) => (
                <td key={c}>{int(b.summary[m][c] ?? 0)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {b.invalid_rows.length > 0 && (
        <>
          <h4>Filas inválidas (no se clasificaron)</h4>
          <ul className="small">
            {b.invalid_rows.slice(0, 50).map((r) => (
              <li key={r.row}>
                Fila {r.row}:{" "}
                {r.errors.map((e) => (e.attribute ? `${e.attribute}: ${e.problem}` : e.problem)).join("; ")}
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="small muted">Los resultados de cada fila quedan en el Historial (origen «Lote CSV»).</p>
    </div>
  );
}
