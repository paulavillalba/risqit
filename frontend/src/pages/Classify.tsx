import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2, Download, Loader2, XCircle } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import { api, call, type Schemas } from "../api/client";
import { SidePanel } from "../components/overlays";
import { ScoreCell } from "../components/results";
import {
  Badge,
  ClassBadge,
  ErrorBox,
  Field,
  FilterSelect,
  Loading,
  Notice,
  PageHeader,
  Pager,
  QueryState,
  Segmented,
  Tabs,
} from "../components/ui";
import { attributeValue, groupAttributes, inputValue, parseField, toCsvRow } from "../lib/attributes";
import { classesFor, int, num } from "../lib/format";
import { useTheme } from "../lib/theme";
import { useClassification } from "../lib/useClassification";

type Task = Schemas["Task"];
type Tab = "prueba" | "manual" | "lote";
/** What the result panel shows: a test flow (with or without a classification) or a request. */
type Panel = { flowId: number | null; requestId: number | null; busy?: boolean; error?: unknown } | null;
interface Prefill {
  values: Record<string, number>;
  fromFlow: number;
  trueLabel: string;
}

export function ClassifyPage() {
  const [tab, setTab] = useState<Tab>("prueba");
  const [task, setTask] = useState<Task>("binaria");
  const [panel, setPanel] = useState<Panel>(null);
  const [prefill, setPrefill] = useState<Prefill | null>(null);
  const classifyFlow = useMutation({
    mutationFn: (flow_id: number) => call(api.POST("/api/classify/test-flow", { body: { flow_id, task } })),
  });
  function classify(flowId: number) {
    setPanel({ flowId, requestId: null, busy: true });
    classifyFlow.mutate(flowId, {
      onSuccess: (c) => setPanel({ flowId, requestId: c.request_id }),
      onError: (error) => setPanel({ flowId, requestId: null, error }),
    });
  }
  return (
    <>
      <PageHeader
        title="Clasificar flujos"
        description="Un flujo de prueba, un registro propio o un lote CSV, con los modelos activos"
        info="RF y XGBoost responden al instante; el QSVC (simulado) se calcula en el trabajador cuántico y aparece cuando termina."
      />
      <section className="filters">
        <FilterSelect
          label="Tarea"
          value={task}
          onChange={(v) => {
            setTask(v as Task);
            setPanel(null);
          }}
        >
          <option value="binaria">Binaria (benigno / ataque)</option>
          <option value="multiclase">Multiclase (benigno + 6 familias)</option>
        </FilterSelect>
      </section>
      <Tabs<Tab>
        tabs={[
          { id: "prueba", label: "Flujo del conjunto de prueba" },
          { id: "manual", label: "Registro manual" },
          { id: "lote", label: "Lote CSV" },
        ]}
        value={tab}
        onChange={(t) => {
          setTab(t);
          setPanel(null);
        }}
      />
      {tab === "prueba" && (
        <TestFlows
          task={task}
          busyFlow={panel?.busy ? panel.flowId : null}
          onClassify={classify}
          onShow={(flowId) => setPanel({ flowId, requestId: null })}
        />
      )}
      {tab === "manual" && (
        <Manual
          task={task}
          prefill={prefill}
          onClearPrefill={() => setPrefill(null)}
          onClassified={(requestId) => setPanel({ flowId: null, requestId })}
        />
      )}
      {tab === "lote" && <Batch task={task} />}
      <ResultPanel
        task={task}
        panel={panel}
        onClose={() => setPanel(null)}
        onClassify={classify}
        onModify={(values, flowId, trueLabel) => {
          setPrefill({ values, fromFlow: flowId, trueLabel });
          setPanel(null);
          setTab("manual");
        }}
      />
    </>
  );
}

function TestFlows({
  task,
  busyFlow,
  onClassify,
  onShow,
}: {
  task: Task;
  busyFlow: number | null;
  onClassify: (flowId: number) => void;
  onShow: (flowId: number) => void;
}) {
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
  return (
    <section className="card flush">
      <header className="card-header">
        <div className="card-titles">
          <h2>Conjunto de prueba común</h2>
          <span className="card-subtitle">10.000 flujos con su etiqueta real, nunca usados para entrenar</span>
        </div>
        <div className="card-actions">
          <FilterSelect
            label="Etiqueta real"
            value={label}
            onChange={(v) => {
              setLabel(v);
              setPage(1);
            }}
          >
            <option value="">Todas</option>
            {classesFor(task).map((c) => (
              <option key={c}>{c}</option>
            ))}
          </FilterSelect>
        </div>
      </header>
      <QueryState query={flows} empty={flows.data?.items.length === 0}>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Flujo</th>
                <th>Etiqueta real</th>
                <th>Familia</th>
                <th className="num">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {flows.data?.items.map((f) => (
                <tr key={f.flow_id}>
                  <td className="mono">#{f.flow_id}</td>
                  <td>
                    <ClassBadge value={f.true_label} />
                  </td>
                  <td>{f.family}</td>
                  <td className="num">
                    <span className="inline-actions" style={{ justifyContent: "flex-end" }}>
                      <button type="button" className="secondary small-button" onClick={() => onShow(f.flow_id)} aria-label={`Ver atributos del flujo ${f.flow_id}`}>
                        Ver atributos
                      </button>
                      <button
                        type="button"
                        className="small-button"
                        disabled={busyFlow === f.flow_id}
                        aria-label={`Clasificar el flujo ${f.flow_id}`}
                        onClick={() => onClassify(f.flow_id)}
                      >
                        {busyFlow === f.flow_id ? "Clasificando…" : "Clasificar"}
                      </button>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="table-footer">
          {flows.data && <Pager page={page} pageSize={10} total={flows.data.total} onPage={setPage} />}
        </div>
      </QueryState>
    </section>
  );
}

/** Side panel with the result of the 3 models (the QSVC shows "procesando…" until it answers),
 * the true label and the flow's 68 attributes. */
function ResultPanel({
  task,
  panel,
  onClose,
  onClassify,
  onModify,
}: {
  task: Task;
  panel: Panel;
  onClose: () => void;
  onClassify: (flowId: number) => void;
  onModify: (values: Record<string, number>, flowId: number, trueLabel: string) => void;
}) {
  const flowId = panel?.flowId ?? null;
  const detail = useQuery({
    queryKey: ["test-flow", task, flowId],
    enabled: flowId !== null,
    queryFn: () => call(api.GET("/api/test-flows/{flow_id}", { params: { path: { flow_id: flowId! }, query: { task } } })),
    staleTime: Infinity,
  });
  const result = useClassification(panel?.requestId ?? null);
  const c = result.data;
  const attributes = detail.data?.attributes ?? null;
  const manualFeatures = c?.features as Record<string, number> | null | undefined;
  const title = flowId !== null ? `Flujo de prueba #${flowId}` : c ? `Registro manual · solicitud #${c.request_id}` : "Resultado";
  const trueLabel = detail.data?.true_label ?? c?.true_label ?? null;
  return (
    <SidePanel
      open={panel !== null}
      title={title}
      subtitle={task === "binaria" ? "Tarea binaria (benigno / ataque)" : "Tarea multiclase (benigno + 6 familias)"}
      onClose={onClose}
      wide
      footer={
        <>
          {flowId !== null && attributes && (
            <button
              type="button"
              className="secondary"
              onClick={() => onModify(Object.fromEntries(attributes.map((a) => [a.name, a.value])), flowId, trueLabel ?? "")}
            >
              Modificar y reclasificar
            </button>
          )}
          {flowId !== null && !panel?.requestId && !panel?.busy && (
            <button type="button" onClick={() => onClassify(flowId)}>
              Clasificar este flujo
            </button>
          )}
          <button type="button" className="secondary" onClick={onClose}>
            Cerrar
          </button>
        </>
      }
    >
      {trueLabel && (
        <div className="truth">
          <span className="muted">Etiqueta real:</span> <ClassBadge value={trueLabel} />
          {detail.data && detail.data.family !== trueLabel && <span className="muted small">familia {detail.data.family}</span>}
        </div>
      )}
      <section aria-live="polite">
        <h3>Resultado de los modelos</h3>
        {panel?.busy && <Loading what="Clasificando con RF y XGBoost…" />}
        <ErrorBox error={panel?.error} title="No se pudo clasificar" />
        {panel?.requestId && (
          <QueryState query={result}>{c && <ModelResults c={c} />}</QueryState>
        )}
        {!panel?.busy && !panel?.requestId && !panel?.error && (
          <p className="muted small">Todavía no se clasificó. Usá «Clasificar este flujo».</p>
        )}
      </section>
      <section>
        <h3>Atributos del flujo</h3>
        {flowId !== null ? (
          <QueryState query={detail}>
            {attributes ? (
              <AttributeTables values={Object.fromEntries(attributes.map((a) => [a.name, a.value]))} />
            ) : (
              <Notice kind="warn">{detail.data?.attributes_unavailable ?? "Atributos no disponibles."}</Notice>
            )}
          </QueryState>
        ) : manualFeatures ? (
          <AttributeTables values={manualFeatures} />
        ) : (
          <p className="muted">—</p>
        )}
      </section>
    </SidePanel>
  );
}

function ModelResults({ c }: { c: Schemas["ClassificationOut"] }) {
  const { modelColor } = useTheme();
  return (
    <>
      <div className="model-results">
        {c.results.map((r) => {
          const pending = r.state === "pendiente" || r.state === "en_proceso";
          const right = c.true_label && r.predicted_class ? r.predicted_class === c.true_label : null;
          return (
            <article key={r.model_type} className="model-result" style={{ borderLeftColor: modelColor[r.model_type] }} aria-label={`Resultado de ${r.display_name}`}>
              <strong>{r.display_name}</strong>
              <span>
                {pending ? (
                  <span className="inline-actions muted">
                    <Loader2 size={16} className="spin" aria-hidden="true" /> procesando…
                  </span>
                ) : r.state === "fallido" ? (
                  <Badge value="fallido" />
                ) : (
                  <span className="inline-actions">
                    <ClassBadge value={r.predicted_class} wrong={right === false} />
                    {right === true && <CheckCircle2 size={18} className="text-ok" aria-label="coincide con la etiqueta real" />}
                    {right === false && <XCircle size={18} className="text-bad" aria-label="difiere de la etiqueta real" />}
                  </span>
                )}
              </span>
              <span className="meta">
                {r.state === "completado" ? (
                  <>
                    <ScoreCell score={r.score} label={r.score_label} /> · {r.time_ms == null ? "—" : `${num(r.time_ms, 2)} ms`}
                  </>
                ) : r.state === "fallido" ? (
                  r.error ?? "El trabajador cuántico no pudo clasificar."
                ) : (
                  "El QSVC se calcula en el trabajador cuántico (simulación de vector de estado)."
                )}
              </span>
            </article>
          );
        })}
      </div>
      {c.disagreement && <Notice kind="warn">Los modelos no coinciden en la clase asignada.</Notice>}
      <p className="muted small">
        Solicitud #{c.request_id} · queda en el Historial{c.alert ? " y generó una alerta" : ""}.
      </p>
    </>
  );
}

function AttributeTables({ values }: { values: Record<string, number> }) {
  const groups = useMemo(() => groupAttributes(Object.keys(values)), [values]);
  return (
    <div className="attr-groups">
      {groups.map((g) => (
        <div key={g.title} className="attr-group">
          <h3>{g.title}</h3>
          <table className="attr-table">
            <tbody>
              {g.names.map((n) => (
                <tr key={n}>
                  <th scope="row">{n}</th>
                  <td>{attributeValue(values[n])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  );
}

/** Manual entry: a form with every attribute (grouped, validated per field) or a raw CSV row. */
function Manual({
  task,
  prefill,
  onClearPrefill,
  onClassified,
}: {
  task: Task;
  prefill: Prefill | null;
  onClearPrefill: () => void;
  onClassified: (requestId: number) => void;
}) {
  const [mode, setMode] = useState<"form" | "csv">("form");
  const names = useQuery({
    queryKey: ["classify-attributes", task],
    queryFn: () => call(api.GET("/api/classify/attributes", { params: { query: { task } } })),
    staleTime: Infinity,
  });
  return (
    <section className="card">
      <header className="card-header">
        <div className="card-titles">
          <h2>Registro manual</h2>
          <span className="card-subtitle">RF y XGBoost responden al instante; el QSVC, cuando termina</span>
        </div>
        <Segmented
          label="Forma de carga"
          value={mode}
          onChange={setMode}
          options={[
            { id: "form", label: "Formulario" },
            { id: "csv", label: "Fila CSV" },
          ]}
        />
      </header>
      {prefill && (
        <Notice kind="info">
          Valores copiados del flujo de prueba <strong>#{prefill.fromFlow}</strong> (etiqueta real:{" "}
          <strong>{prefill.trueLabel}</strong>). Cambiá los que quieras y clasificá de nuevo para ver si cambia el
          resultado.{" "}
          <button type="button" className="link" onClick={onClearPrefill}>
            Empezar en blanco
          </button>
        </Notice>
      )}
      {mode === "form" ? (
        <QueryState query={names}>
          {names.data && (
            <AttributeForm
              key={`${task}-${prefill?.fromFlow ?? "blank"}`}
              task={task}
              names={names.data.features}
              initial={prefill?.values}
              onClassified={onClassified}
            />
          )}
        </QueryState>
      ) : (
        <CsvRow task={task} onClassified={onClassified} />
      )}
    </section>
  );
}

function AttributeForm({
  task,
  names,
  initial,
  onClassified,
}: {
  task: Task;
  names: string[];
  initial?: Record<string, number>;
  onClassified: (id: number) => void;
}) {
  const [text, setText] = useState<Record<string, string>>(() =>
    Object.fromEntries(names.map((n) => [n, initial?.[n] !== undefined ? inputValue(initial[n]) : ""])),
  );
  const [touched, setTouched] = useState(false);
  const parsed = useMemo(() => Object.fromEntries(names.map((n) => [n, parseField(text[n] ?? "")])), [names, text]);
  const problems = names.filter((n) => parsed[n].problem);
  const changed = initial ? names.filter((n) => parsed[n].value !== undefined && Math.abs((parsed[n].value as number) - initial[n]) > 1e-6 * Math.max(1, Math.abs(initial[n]))) : [];
  const classify = useMutation({
    mutationFn: () => {
      const values = Object.fromEntries(names.map((n) => [n, parsed[n].value as number]));
      return call(api.POST("/api/classify/manual", { body: { task, csv_row: toCsvRow(values, names) } }));
    },
    onSuccess: (c) => onClassified(c.request_id),
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (problems.length === 0) classify.mutate();
  }
  const groups = groupAttributes(names);
  return (
    <form onSubmit={submit} className="attr-form" noValidate aria-label="Atributos del flujo">
      {groups.map((g) => (
        <fieldset key={g.title} className="form-section">
          <legend>{g.title}</legend>
          <div className="attr-groups">
            {g.names.map((n) => {
              const bad = touched && parsed[n].problem;
              const id = `attr-${n.replace(/\W+/g, "-")}`;
              return (
                <div key={n} className="field">
                  <label className="field-label" htmlFor={id}>
                    {n}
                  </label>
                  <input
                    id={id}
                    inputMode="decimal"
                    value={text[n]}
                    aria-invalid={bad ? true : undefined}
                    aria-describedby={bad ? `${id}-err` : undefined}
                    onChange={(e) => setText((t) => ({ ...t, [n]: e.target.value }))}
                  />
                  {bad && (
                    <span id={`${id}-err`} className="field-error">
                      {parsed[n].problem}
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </fieldset>
      ))}
      {touched && problems.length > 0 && (
        <Notice kind="error">
          {problems.length === 1 ? "Un atributo tiene un problema" : `${problems.length} atributos tienen problemas`}:{" "}
          {problems.slice(0, 8).map((n, i) => (
            <span key={n}>
              {i > 0 && ", "}
              <code>{n}</code> ({parsed[n].problem})
            </span>
          ))}
          {problems.length > 8 && " …"}
        </Notice>
      )}
      <ErrorBox error={classify.error} />
      <div className="inline-actions">
        <button type="submit" disabled={classify.isPending}>
          {classify.isPending ? "Clasificando…" : "Clasificar"}
        </button>
        {initial && <span className="muted small">{changed.length === 0 ? "Sin cambios respecto del flujo original." : `${int(changed.length)} atributos modificados.`}</span>}
      </div>
    </form>
  );
}

function CsvRow({ task, onClassified }: { task: Task; onClassified: (id: number) => void }) {
  const [row, setRow] = useState("");
  const classify = useMutation({
    mutationFn: () => call(api.POST("/api/classify/manual", { body: { task, csv_row: row } })),
    onSuccess: (c) => onClassified(c.request_id),
  });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        classify.mutate();
      }}
    >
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
  );
}

function Batch({ task }: { task: Task }) {
  const [file, setFile] = useState<File | null>(null);
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => call(api.GET("/api/config/settings")) });
  const value = (k: string) => settings.data?.find((s) => s.key === k)?.value as number | undefined;
  // The template's header comes from the active models, so it always matches what the API expects.
  const names = useQuery({
    queryKey: ["attributes", task],
    queryFn: () => call(api.GET("/api/classify/attributes", { params: { query: { task } } })),
  });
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
      <h2>Lote CSV</h2>
      <Notice>
        Límites: archivo de hasta <strong>{int(value("lote_tamano_maximo_mb"))} MB</strong>; el QSVC clasifica como
        máximo las primeras <strong>{int(value("lote_filas_maximas_qsvc"))}</strong> filas (el resto, solo RF y
        XGBoost). El CSV debe tener encabezado con los nombres de los atributos.
      </Notice>
      <div className="inline-actions batch-samples">
        <button
          type="button"
          className="secondary"
          disabled={!names.data}
          title={names.error ? "No se pudieron leer los atributos de los modelos activos" : undefined}
          onClick={() => downloadText("plantilla_lote.csv", `${names.data!.features.map(csvCell).join(",")}\n`)}
        >
          <Download size={16} aria-hidden="true" /> Descargar plantilla
        </button>
        <a className="button secondary" href="/ejemplos/lote_binario_valido.csv" download="lote_binario_valido.csv">
          <Download size={16} aria-hidden="true" /> Descargar ejemplo
        </a>
        <span className="small muted">
          La plantilla trae solo el encabezado (los 68 atributos en el orden del esquema); el ejemplo, 20 flujos reales del
          conjunto de prueba sin la etiqueta.
        </span>
      </div>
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
      <h4>Resumen por modelo y clase asignada</h4>
      <table className="table compact">
        <thead>
          <tr>
            <th>Modelo</th>
            {classes.map((c) => (
              <th key={c} className="num">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {models.map((m) => (
            <tr key={m}>
              <td>{m}</td>
              {classes.map((c) => (
                <td key={c} className="num">
                  {int(b.summary[m][c] ?? 0)}
                </td>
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

/** A header cell, quoted only when it needs it (RFC 4180). */
function csvCell(name: string): string {
  return /[",\n]/.test(name) ? `"${name.replace(/"/g, '""')}"` : name;
}

function downloadText(fileName: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = fileName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
