import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, call, rawRequest, type Schemas } from "../api/client";
import { DatasetReportView } from "../components/DatasetReport";
import { Badge, ErrorBox, Field, Notice, PageHeader, PrintButton, QueryState } from "../components/ui";
import { Can, useAuth } from "../lib/auth";
import { dateTime, int } from "../lib/format";
import { P } from "../lib/nav";

const PURPOSE_LABEL: Record<string, string> = { entrenamiento: "Entrenamiento", clasificacion: "Clasificación" };

export function DatasetsPage() {
  const { can } = useAuth();
  const [purpose, setPurpose] = useState("");
  const [deleted, setDeleted] = useState(false);
  const list = useQuery({
    queryKey: ["datasets", purpose, deleted],
    queryFn: () =>
      call(
        api.GET("/api/datasets", {
          params: {
            query: { purpose: (purpose || undefined) as Schemas["DatasetPurpose"] | undefined, include_deleted: deleted },
          },
        }),
      ),
  });
  return (
    <>
      <PageHeader
        title="Conjuntos de datos"
        description={
          can(P.VIEW_ALL_DATASETS)
            ? "Ves los conjuntos de todos los usuarios, con su ficha y su linaje"
            : "Ves solo los conjuntos que subiste, con sus entrenamientos y clasificaciones"
        }
        info="Los modelos de tus experimentos nunca se mezclan con los del experimento de referencia."
      >
        <Can anyOf={[P.MANAGE_DATASETS]}>
          <Link className="button" to="/laboratorio/conjuntos/nuevo" data-tour="datasets-new">
            Subir conjunto
          </Link>
        </Can>
      </PageHeader>
      <div className="filters">
        <Field label="Propósito">
          <select value={purpose} onChange={(e) => setPurpose(e.target.value)}>
            <option value="">Todos</option>
            <option value="entrenamiento">Entrenamiento</option>
            <option value="clasificacion">Clasificación</option>
          </select>
        </Field>
        <label className="check">
          <input type="checkbox" checked={deleted} onChange={(e) => setDeleted(e.target.checked)} /> Incluir eliminados
        </label>
      </div>
      <QueryState query={list} empty={list.data?.length === 0}>
        <section className="card">
          <table className="table">
            <thead>
              <tr>
                <th>Nombre</th>
                <th>Propósito</th>
                <th>Dueño</th>
                <th>Filas</th>
                <th>Atributos</th>
                <th>Clases</th>
                <th>Cargado</th>
                <th>Vence</th>
              </tr>
            </thead>
            <tbody>
              {list.data?.map((d) => (
                <tr key={d.id} className={d.deleted_at ? "muted-row" : undefined}>
                  <td>
                    <Link to={`/laboratorio/conjuntos/${d.id}`}>{d.name}</Link>
                    {d.deleted_at && <span className="badge tone-bad">eliminado</span>}
                  </td>
                  <td>{PURPOSE_LABEL[d.purpose]}</td>
                  <td>{d.owner}</td>
                  <td>{int(d.rows)}</td>
                  <td>{int(d.attributes)}</td>
                  <td>{d.classes.length || "—"}</td>
                  <td>{dateTime(d.uploaded_at)}</td>
                  <td>{d.deleted_at ? "—" : dateTime(d.expires_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </QueryState>
    </>
  );
}

export function NewDatasetPage() {
  const navigate = useNavigate();
  const limits = useQuery({ queryKey: ["dataset-limits"], queryFn: () => call(api.GET("/api/datasets/limits")) });
  const [purpose, setPurpose] = useState<Schemas["DatasetPurpose"]>("entrenamiento");
  const [name, setName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [label, setLabel] = useState("");
  const [pseudo, setPseudo] = useState<Set<string>>(new Set());
  const [keepPorts, setKeepPorts] = useState<Set<string>>(new Set());
  const [report, setReport] = useState<Schemas["DatasetReport"] | null>(null);

  const query = (extra: Record<string, string | undefined> = {}, labelColumn = label) => {
    const q = new URLSearchParams();
    q.set("purpose", purpose);
    if (labelColumn) q.set("label_column", labelColumn);
    for (const c of pseudo) q.append("pseudonymize", c);
    for (const c of keepPorts) q.append("keep_ports", c);
    for (const [k, v] of Object.entries(extra)) if (v) q.set(k, v);
    return q.toString();
  };
  const analyze = useMutation({
    mutationFn: async (labelColumn: string) => {
      const run = (l: string) =>
        rawRequest<Schemas["DatasetReport"]>("POST", `/api/datasets/analyze?${query({}, l)}`, file!, {
          "Content-Type": "text/csv",
        });
      const first = await run(labelColumn);
      // Training needs a label: without one chosen yet, use the suggested column (changeable).
      const suggested = first.label_options.find((o) => o.suggested)?.name;
      if (!labelColumn && purpose === "entrenamiento" && suggested) {
        setLabel(suggested);
        return run(suggested);
      }
      return first;
    },
    onSuccess: (r) => setReport(r),
  });
  // Confirm: the browser sends the SAME file again; its SHA-256 must match the analysis.
  const confirm = useMutation({
    mutationFn: () =>
      rawRequest<Schemas["DatasetDetail"]>(
        "POST",
        `/api/datasets?${query({ name, raw_sha256: report!.raw_sha256 })}`,
        file!,
        { "Content-Type": "text/csv" },
      ),
    onSuccess: (d) => navigate(`/laboratorio/conjuntos/${d.id}`),
  });
  // Changing an option inside the report (label, pseudonymize, keep a port) re-runs the analysis.
  const [rerun, setRerun] = useState(false);
  useEffect(() => {
    if (rerun && file) {
      setRerun(false);
      analyze.mutate(label);
    }
  }, [rerun, file, label, analyze]);
  const allOk = !!report && report.checklist.every((c) => c.ok) && report.ok;
  const stale = () => setReport(null);
  const lim = limits.data;
  return (
    <>
      <PageHeader title="Subir un conjunto de datos" description="Análisis previo sin guardar nada, y confirmación solo si el checklist pasa entero" />
      <QueryState query={limits}>
        {lim && (
          <section className="card" aria-label="Límites">
            <h2>Antes de elegir el archivo</h2>
            <ul>
              <li>CSV con encabezado; separador: {lim.delimiters.join(", ")}.</li>
              <li>Tamaño máximo: {lim.max_mb} MB.</li>
              <li>Al menos {lim.min_attributes} atributos numéricos después de la limpieza.</li>
              <li>
                Entrenamiento: de {lim.min_classes} a {lim.max_classes} clases, al menos {lim.min_rows_per_class} filas por
                clase; si hay más de {int(lim.max_train_rows)} filas se usa una submuestra estratificada (semilla 42).
              </li>
              <li>Clasificación: hasta {int(lim.max_classify_rows)} filas.</li>
              <li>
                Retención: {lim.retention_days} días; después se borra automáticamente. Tiempo máximo de un entrenamiento:{" "}
                {lim.max_training_minutes} min.
              </li>
            </ul>
            <Notice>{lim.personal_data_policy}</Notice>
          </section>
        )}
      </QueryState>
      <section className="card">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            analyze.mutate(label);
          }}
        >
          <div className="filters">
            <Field label="Propósito">
              <select
                value={purpose}
                onChange={(e) => {
                  setPurpose(e.target.value as Schemas["DatasetPurpose"]);
                  stale();
                }}
              >
                <option value="entrenamiento">Entrenamiento (con etiqueta)</option>
                <option value="clasificacion">Clasificación (etiqueta opcional)</option>
              </select>
            </Field>
            <Field label="Nombre del conjunto">
              <input value={name} maxLength={100} onChange={(e) => setName(e.target.value)} required />
            </Field>
            <Field label="Archivo CSV">
              <input
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => {
                  setFile(e.target.files?.[0] ?? null);
                  setLabel("");
                  setPseudo(new Set());
                  setKeepPorts(new Set());
                  stale();
                }}
              />
            </Field>
          </div>
          {file && lim && file.size > lim.max_mb * 1024 * 1024 && (
            <p className="error-text">El archivo supera {lim.max_mb} MB.</p>
          )}
          <button type="submit" disabled={!file || analyze.isPending}>
            {analyze.isPending ? "Analizando…" : report ? "Volver a analizar" : "Analizar (no guarda nada)"}
          </button>
        </form>
        <ErrorBox error={analyze.error} />
      </section>
      {report && (
        <section className="card">
          <h2>Informe previo</h2>
          <p className="small muted">Todavía no se guardó nada. Revisá el informe y confirmá.</p>
          {report.label_options.length > 0 && (
            <Field label={`Columna de etiqueta${purpose === "clasificacion" ? " (opcional)" : ""}`}>
              <select
                value={label}
                onChange={(e) => {
                  setLabel(e.target.value);
                  setRerun(true);
                }}
              >
                <option value="">{purpose === "clasificacion" ? "Sin etiqueta" : "Elegí…"}</option>
                {report.label_options.map((o) => (
                  <option key={o.name} value={o.name}>
                    {o.name} ({o.distinct_values} valores){o.suggested ? " — sugerida" : ""}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <DatasetReportView
            report={report}
            pseudonymize={pseudo}
            onTogglePseudo={(c) => {
              const next = new Set(pseudo);
              if (next.has(c)) next.delete(c);
              else next.add(c);
              setPseudo(next);
              setRerun(true);
            }}
            keepPorts={keepPorts}
            onToggleKeepPort={(c) => {
              const next = new Set(keepPorts);
              if (next.has(c)) next.delete(c);
              else next.add(c);
              setKeepPorts(next);
              setRerun(true);
            }}
          />
          <div className="actions">
            <button type="button" disabled={!allOk || !name.trim() || confirm.isPending} onClick={() => confirm.mutate()}>
              {confirm.isPending ? "Guardando…" : "Confirmar y guardar"}
            </button>
            {!allOk && <span className="small error-text">El checklist tiene que pasar entero para confirmar.</span>}
            {allOk && !name.trim() && <span className="small">Poné un nombre al conjunto.</span>}
          </div>
          <ErrorBox error={confirm.error} />
        </section>
      )}
      {!report && file && (analyze.isSuccess || label || pseudo.size > 0 || keepPorts.size > 0) && (
        <Notice kind="warn">Cambiaste una opción: volvé a analizar el archivo.</Notice>
      )}
    </>
  );
}

export function DatasetDetailPage() {
  const id = Number(useParams().id);
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const d = useQuery({
    queryKey: ["dataset", id],
    queryFn: () => call(api.GET("/api/datasets/{dataset_id}", { params: { path: { dataset_id: id } } })),
  });
  const del = useMutation({
    mutationFn: () => call(api.DELETE("/api/datasets/{dataset_id}", { params: { path: { dataset_id: id } } })),
    onSuccess: (data) => {
      qc.setQueryData(["dataset", id], data);
      qc.invalidateQueries({ queryKey: ["datasets"] });
    },
  });
  const train = useMutation({
    mutationFn: () => call(api.POST("/api/trainings", { body: { dataset_id: id } })),
    onSuccess: (t) => navigate(`/laboratorio/entrenamientos/${t.id}`),
  });
  const ds = d.data;
  const canDelete = !!ds && !ds.deleted_at && can(P.MANAGE_DATASETS) && (ds.owner === me?.username || can(P.EDIT_SETTINGS));
  return (
    <>
      <PageHeader title={ds ? `Conjunto «${ds.name}»` : "Conjunto"} description="Ficha, linaje e informe aprobado">
        <Link className="button secondary" to="/laboratorio/conjuntos">
          Volver
        </Link>
        <PrintButton />
      </PageHeader>
      <QueryState query={d}>
        {ds && (
          <>
            <section className="card">
              <h2>Ficha</h2>
              {ds.deleted_at && (
                <Notice kind="warn">
                  Eliminado el {dateTime(ds.deleted_at)} ({ds.deletion_reason === "retencion" ? "por retención" : "a pedido"}).
                  Se conservan la ficha, el linaje y las métricas; los archivos (y los modelos derivados) se borraron.
                </Notice>
              )}
              <dl className="facts">
                <dt>Propósito</dt>
                <dd>{PURPOSE_LABEL[ds.purpose]}</dd>
                <dt>Dueño</dt>
                <dd>{ds.owner}</dd>
                <dt>Etiqueta</dt>
                <dd>{ds.label_column ?? "—"}</dd>
                <dt>Tarea</dt>
                <dd>{ds.task ?? "—"}</dd>
                <dt>Filas / atributos</dt>
                <dd>
                  {int(ds.rows)} / {int(ds.attributes)} (archivo: {int(ds.rows_raw)} × {int(ds.columns_raw)})
                </dd>
                <dt>Cargado</dt>
                <dd>{dateTime(ds.uploaded_at)}</dd>
                <dt>Vence</dt>
                <dd>{dateTime(ds.expires_at)}</dd>
                <dt>SHA-256 del archivo subido</dt>
                <dd className="hash">{ds.raw_sha256}</dd>
                <dt>SHA-256 de la versión procesada</dt>
                <dd className="hash">{ds.sha256}</dd>
              </dl>
              <div className="actions no-print">
                {ds.purpose === "entrenamiento" && !ds.deleted_at && can(P.TRAIN_MODELS) && (
                  <button type="button" disabled={train.isPending} onClick={() => train.mutate()}>
                    Entrenar los 4 modelos
                  </button>
                )}
                {canDelete && (
                  <button
                    type="button"
                    className="danger"
                    disabled={del.isPending}
                    onClick={() => {
                      if (window.confirm("¿Eliminar el conjunto y los modelos y resultados derivados? La ficha se conserva."))
                        del.mutate();
                    }}
                  >
                    Eliminar
                  </button>
                )}
              </div>
              <ErrorBox error={train.error ?? del.error} />
            </section>
            <section className="card">
              <h2>Linaje</h2>
              {ds.trainings.length === 0 && ds.classifications.length === 0 && <p className="muted">Sin usos todavía.</p>}
              <ul>
                {ds.trainings.map((t) => (
                  <li key={t.id}>
                    <Link to={`/laboratorio/entrenamientos/${t.id}`}>Entrenamiento {t.id}</Link> <Badge value={t.state} /> —
                    modelos: {t.models.map((m) => `${m.model_type}${m.deleted ? " (eliminado)" : ""}`).join(", ") || "—"}
                  </li>
                ))}
                {ds.classifications.map((c) => (
                  <li key={c.id}>
                    <Link to={`/laboratorio/comparacion/${c.id}`}>Clasificación {c.id}</Link> (entrenamiento {c.training_id}){" "}
                    <Badge value={c.state} /> {c.deleted && "(resultado eliminado)"}
                  </li>
                ))}
              </ul>
            </section>
            <section className="card">
              <h2>Informe aprobado</h2>
              <DatasetReportView report={ds.report} />
            </section>
          </>
        )}
      </QueryState>
    </>
  );
}
