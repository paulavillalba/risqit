import { useQuery } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import { api, call, withQuery, type Schemas } from "../api/client";
import { RequestSummary, ResultsTable } from "../components/results";
import { VerdictForm } from "../components/VerdictForm";
import { ExportLink, Field, PageHeader, Pager, PrintButton, QueryState } from "../components/ui";
import { Can } from "../lib/auth";
import { localToIso } from "../lib/dates";
import { dateTime, MULTICLASS_CLASSES, ORIGIN_LABEL, TASK_LABEL } from "../lib/format";
import { P } from "../lib/nav";

const PAGE = 20;

export function HistoryPage() {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [model, setModel] = useState("");
  const [origin, setOrigin] = useState("");
  const [label, setLabel] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const filters = {
    from: localToIso(from),
    to: localToIso(to),
    model: (model || undefined) as Schemas["ModelType"] | undefined,
    origin: (origin || undefined) as Schemas["FlowOrigin"] | undefined,
    label: (label || undefined) as Schemas["TrafficClass"] | undefined,
  };
  const history = useQuery({
    queryKey: ["history", filters, page],
    queryFn: () => call(api.GET("/api/history", { params: { query: { ...filters, page, page_size: PAGE } } })),
  });
  const reset = (fn: (v: string) => void) => (v: string) => {
    fn(v);
    setPage(1);
  };
  return (
    <>
      <PageHeader title="Historial de clasificaciones">
        <ExportLink href={withQuery("/api/history/export.csv", filters)} />
        <Can anyOf={[P.RECORD_FEEDBACK]}>
          <ExportLink href="/api/feedback/export.csv" label="Exportar retroalimentación" />
        </Can>
        <PrintButton />
      </PageHeader>
      <div className="filters no-print">
        <Field label="Desde">
          <input type="datetime-local" value={from} onChange={(e) => reset(setFrom)(e.target.value)} />
        </Field>
        <Field label="Hasta">
          <input type="datetime-local" value={to} onChange={(e) => reset(setTo)(e.target.value)} />
        </Field>
        <Field label="Modelo">
          <select value={model} onChange={(e) => reset(setModel)(e.target.value)}>
            <option value="">Todos</option>
            <option value="rf">Random Forest</option>
            <option value="xgb">XGBoost</option>
            <option value="qsvc">QSVC (simulado)</option>
          </select>
        </Field>
        <Field label="Origen">
          <select value={origin} onChange={(e) => reset(setOrigin)(e.target.value)}>
            <option value="">Todos</option>
            {Object.entries(ORIGIN_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Clase predicha">
          <select value={label} onChange={(e) => reset(setLabel)(e.target.value)}>
            <option value="">Todas</option>
            {["Ataque", ...MULTICLASS_CLASSES].map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </Field>
      </div>
      <QueryState query={history} empty={history.data?.items.length === 0}>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>#</th>
                <th>Fecha</th>
                <th>Origen</th>
                <th>Tarea</th>
                <th>Etiqueta real</th>
                <th>RF</th>
                <th>XGBoost</th>
                <th>QSVC</th>
                <th>Veredicto</th>
                <th className="no-print" />
              </tr>
            </thead>
            <tbody>
              {history.data?.items.map((c) => {
                const pred = (t: string) => {
                  const r = c.results.find((x) => x.model_type === t);
                  return r?.predicted_class ?? (r ? r.state.replace("_", " ") : "—");
                };
                return (
                  <Fragment key={c.request_id}>
                    <tr className={c.disagreement ? "disagree" : undefined}>
                      <td>{c.request_id}</td>
                      <td>{dateTime(c.requested_at)}</td>
                      <td>{ORIGIN_LABEL[c.origin]}</td>
                      <td>{TASK_LABEL[c.task]}</td>
                      <td>{c.true_label ?? "—"}</td>
                      <td>{pred("rf")}</td>
                      <td>{pred("xgb")}</td>
                      <td>{pred("qsvc")}</td>
                      <td>{c.verdict?.true_class ?? "—"}</td>
                      <td className="no-print">
                        <button
                          type="button"
                          className="link"
                          aria-expanded={open === c.request_id}
                          onClick={() => setOpen(open === c.request_id ? null : c.request_id)}
                        >
                          {open === c.request_id ? "Ocultar" : "Detalle"}
                        </button>
                      </td>
                    </tr>
                    {open === c.request_id && (
                      <tr className="detail-row">
                        <td colSpan={10}>
                          <RequestSummary c={c} />
                          <ResultsTable c={c} />
                          <Can anyOf={[P.RECORD_FEEDBACK]}>
                            <VerdictForm c={c} />
                          </Can>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="small muted">Las filas resaltadas son desacuerdos: los modelos predijeron clases distintas.</p>
        {history.data && <Pager page={page} pageSize={PAGE} total={history.data.total} onPage={setPage} />}
      </QueryState>
    </>
  );
}
