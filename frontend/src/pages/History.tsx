import { useQuery } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import { api, call, withQuery, type Schemas } from "../api/client";
import { RequestSummary, ResultsTable } from "../components/results";
import { VerdictForm } from "../components/VerdictForm";
import {
  Badge,
  Chip,
  ClassBadge,
  ExportLink,
  FilterSelect,
  InfoTip,
  PageHeader,
  Pager,
  PrintButton,
  QueryState,
  StatTile,
} from "../components/ui";
import { Can } from "../lib/auth";
import { localToIso } from "../lib/dates";
import { dateTime, int, MULTICLASS_CLASSES, ORIGIN_LABEL, pct } from "../lib/format";
import { P } from "../lib/nav";

const PAGE = 20;
const STATS_MAX = 1000;
type C = Schemas["ClassificationOut"];

interface Filters {
  from: string;
  to: string;
  model: string;
  origin: string;
  label: string;
}
const EMPTY: Filters = { from: "", to: "", model: "", origin: "", label: "" };
const MODEL_LABEL: Record<string, string> = { rf: "Random Forest", xgb: "XGBoost", qsvc: "QSVC (simulado)" };

function toQuery(f: Filters) {
  return {
    from: localToIso(f.from),
    to: localToIso(f.to),
    model: (f.model || undefined) as Schemas["ModelType"] | undefined,
    origin: (f.origin || undefined) as Schemas["FlowOrigin"] | undefined,
    label: (f.label || undefined) as Schemas["TrafficClass"] | undefined,
  };
}

/** The true label when known: from the test set, or the analyst's verdict. */
function knownLabel(c: C): string | null {
  return c.true_label ?? c.verdict?.true_class ?? null;
}

function flowId(c: C): string {
  if (c.test_flow_id !== null && c.test_flow_id !== undefined) return `TEST-${String(c.test_flow_id).padStart(6, "0")}`;
  return `${c.origin === "lote" ? "LOTE" : "REG"}-${String(c.request_id).padStart(6, "0")}`;
}

function isWrong(c: C, predicted: string | null | undefined): boolean {
  const real = knownLabel(c);
  return !!real && !!predicted && real !== predicted;
}

/** Summary tiles from the most recent classifications that match the filters (up to 1,000:
 * the history API has no aggregate endpoint). */
async function collect(query: ReturnType<typeof toQuery>) {
  const items: C[] = [];
  let total = 0;
  for (let page = 1; page <= STATS_MAX / 100; page++) {
    const r = await call(api.GET("/api/history", { params: { query: { ...query, page, page_size: 100 } } }));
    items.push(...r.items);
    total = r.total;
    if (items.length >= total) break;
  }
  return { items, total };
}

export function HistoryPage() {
  const [draft, setDraft] = useState<Filters>(EMPTY);
  const [applied, setApplied] = useState<Filters>(EMPTY);
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const query = toQuery(applied);
  const history = useQuery({
    queryKey: ["history", query, page],
    queryFn: () => call(api.GET("/api/history", { params: { query: { ...query, page, page_size: PAGE } } })),
  });
  const stats = useQuery({ queryKey: ["history-stats", query], queryFn: () => collect(query) });
  const apply = (f: Filters) => {
    setApplied(f);
    setDraft(f);
    setPage(1);
  };
  const set = (k: keyof Filters) => (v: string) => setDraft({ ...draft, [k]: v });
  const chips: { key: keyof Filters; text: string }[] = [];
  if (applied.from) chips.push({ key: "from", text: `Desde ${dateTime(localToIso(applied.from))}` });
  if (applied.to) chips.push({ key: "to", text: `Hasta ${dateTime(localToIso(applied.to))}` });
  if (applied.model) chips.push({ key: "model", text: `Modelo: ${MODEL_LABEL[applied.model]}` });
  if (applied.origin) chips.push({ key: "origin", text: `Origen: ${ORIGIN_LABEL[applied.origin]}` });
  if (applied.label) chips.push({ key: "label", text: `Clase predicha: ${applied.label}` });

  const s = stats.data;
  const sample = s?.items ?? [];
  const partial = !!s && s.total > sample.length;
  const known = sample.filter((c) => knownLabel(c)).length;
  const disagreements = sample.filter((c) => c.disagreement).length;
  const pendingQsvc = sample.filter((c) =>
    c.results.some((r) => r.model_type === "qsvc" && (r.state === "pendiente" || r.state === "en_proceso")),
  ).length;
  const share = (n: number) => (sample.length ? `${pct(n / sample.length, 1)} del total${partial ? " analizado" : ""}` : "—");

  return (
    <>
      <PageHeader
        title="Historial de clasificaciones"
        description="Registro de cada clasificación con la versión exacta de modelo que la respaldó"
      >
        <ExportLink href={withQuery("/api/history/export.csv", query)} />
        <Can anyOf={[P.RECORD_FEEDBACK]}>
          <ExportLink href="/api/feedback/export.csv" label="Exportar retroalimentación" />
        </Can>
        <PrintButton />
      </PageHeader>

      <div className="tiles" aria-busy={stats.isPending}>
        <StatTile label="Clasificaciones en el período" value={int(s?.total ?? history.data?.total)} hint={applied.from || applied.to ? "según el período elegido" : "todo el historial"} />
        <StatTile
          label="Con etiqueta real conocida"
          value={s ? int(known) : "…"}
          hint={
            <>
              {share(known)}{" "}
              <InfoTip text={`Flujos del conjunto de prueba o de la simulación, más los que tienen el veredicto de un analista.${partial ? ` Calculado sobre las ${int(sample.length)} clasificaciones más recientes que cumplen los filtros.` : ""}`} />
            </>
          }
        />
        <StatTile label="Desacuerdos entre modelos" value={s ? int(disagreements) : "…"} hint={share(disagreements)} tone="warn" />
        <StatTile
          label="QSVC pendientes"
          value={s ? int(pendingQsvc) : "…"}
          hint={<>en la cola del trabajador cuántico{partial ? ` (últimas ${int(sample.length)})` : ""}</>}
          tone="violet"
        />
      </div>

      <section className="card flush" aria-label="Clasificaciones">
        <form
          className="filter-card no-print"
          style={{ padding: "20px 24px 0" }}
          onSubmit={(e) => {
            e.preventDefault();
            apply(draft);
          }}
        >
          <label className="filter-select">
            <span className="filter-label">Desde</span>
            <input type="datetime-local" value={draft.from} onChange={(e) => set("from")(e.target.value)} />
          </label>
          <label className="filter-select">
            <span className="filter-label">Hasta</span>
            <input type="datetime-local" value={draft.to} onChange={(e) => set("to")(e.target.value)} />
          </label>
          <FilterSelect label="Modelo" value={draft.model} onChange={set("model")}>
            <option value="">Todos</option>
            {Object.entries(MODEL_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </FilterSelect>
          <FilterSelect label="Origen" value={draft.origin} onChange={set("origin")}>
            <option value="">Todos</option>
            {Object.entries(ORIGIN_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </FilterSelect>
          <FilterSelect label="Clase predicha" value={draft.label} onChange={set("label")}>
            <option value="">Todas</option>
            {["Ataque", ...MULTICLASS_CLASSES].map((c) => (
              <option key={c}>{c}</option>
            ))}
          </FilterSelect>
          <span className="spacer" />
          <button type="submit">Aplicar filtros</button>
        </form>
        <div className="chips no-print" style={{ padding: "0 24px", marginBottom: 12 }}>
          {chips.map((c) => (
            <Chip key={c.key} label={`Quitar filtro ${c.text}`} onRemove={() => apply({ ...applied, [c.key]: "" })}>
              {c.text}
            </Chip>
          ))}
          {history.data && <span className="result-count">{int(history.data.total)} resultados</span>}
        </div>
        <QueryState query={history} empty={history.data?.items.length === 0}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>N.º</th>
                  <th>Fecha y hora</th>
                  <th>Flujo</th>
                  <th>Origen</th>
                  <th>Etiqueta real</th>
                  <th>Random Forest</th>
                  <th>XGBoost</th>
                  <th>QSVC</th>
                  <th>Usuario</th>
                  <th className="no-print">
                    <span className="sr-only">Detalle</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {history.data?.items.map((c) => {
                  const cell = (t: string) => {
                    const r = c.results.find((x) => x.model_type === t);
                    if (!r) return <span className="muted">—</span>;
                    if (r.state !== "completado") return <Badge value={r.state} />;
                    return <ClassBadge value={r.predicted_class} wrong={isWrong(c, r.predicted_class)} />;
                  };
                  const real = knownLabel(c);
                  return (
                    <Fragment key={c.request_id}>
                      <tr className={c.disagreement ? "disagree" : undefined}>
                        <td className="mono">{int(c.request_id)}</td>
                        <td className="nowrap">{dateTime(c.requested_at)}</td>
                        <td className="mono">{flowId(c)}</td>
                        <td>{ORIGIN_LABEL[c.origin]}</td>
                        <td>
                          {real ? <ClassBadge value={real} /> : <span className="muted">Desconocida</span>}
                          {!c.true_label && c.verdict && <span className="small muted"> (veredicto)</span>}
                        </td>
                        <td>{cell("rf")}</td>
                        <td>{cell("xgb")}</td>
                        <td>
                          {cell("qsvc")}
                          {c.disagreement && (
                            <Badge value="desacuerdo" kind="warn">
                              Desacuerdo
                            </Badge>
                          )}
                        </td>
                        <td className="nowrap">{c.username}</td>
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
          <div className="table-footer">
            <span className="small muted legend-inline">
              <ClassBadge value="Clase" wrong /> difiere de la etiqueta real
            </span>
            {history.data && <Pager page={page} pageSize={PAGE} total={history.data.total} onPage={setPage} />}
          </div>
        </QueryState>
      </section>
    </>
  );
}
