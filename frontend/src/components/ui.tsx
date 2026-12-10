import { CircleAlert, CircleCheck, Info, TriangleAlert, X } from "lucide-react";
import { cloneElement, isValidElement, useId, useState, type ReactElement, type ReactNode } from "react";
import { ApiError } from "../api/client";
import { STATE_LABEL } from "../lib/format";
import { InfoTip as InfoTipInline } from "./InfoTip";

export { PageHeader } from "./chrome";
export { InfoTip, MetricLabel } from "./InfoTip";

export function Loading({ what = "Cargando…" }: { what?: string }) {
  return (
    <p className="loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" /> {what}
    </p>
  );
}

export function ErrorBox({ error, title }: { error: unknown; title?: string }) {
  if (!error) return null;
  const e = error instanceof ApiError ? error : null;
  const message = e?.message ?? (error instanceof Error ? error.message : String(error));
  const heading = title && title !== message.replace(/\.$/, "") ? title : undefined;
  return (
    <div className="error" role="alert">
      {heading && <strong>{heading}: </strong>}
      {message}
      {e && e.problems.length > 0 && (
        <ul>
          {e.problems.slice(0, MAX_PROBLEMS).map((p, i) => (
            <li key={i}>
              {p.attribute ? (
                <>
                  <code>{p.attribute}</code>: {p.problem}
                </>
              ) : (
                p.problem
              )}
            </li>
          ))}
          {e.problems.length > MAX_PROBLEMS && <li>… y {e.problems.length - MAX_PROBLEMS} problemas más.</li>}
        </ul>
      )}
    </div>
  );
}

const MAX_PROBLEMS = 15;

export function Empty({ children = "No hay datos para mostrar." }: { children?: ReactNode }) {
  return <p className="empty">{children}</p>;
}

/** Loading / error / empty wrapper for a query. */
export function QueryState({
  query,
  empty,
  children,
}: {
  query: { isPending: boolean; error: unknown };
  empty?: boolean;
  children: ReactNode;
}) {
  if (query.isPending) return <Loading />;
  if (query.error) return <ErrorBox error={query.error} />;
  if (empty) return <Empty />;
  return <>{children}</>;
}

/** Tone of a state badge. Text is always present: color never carries meaning alone. */
const TONE: Record<string, string> = {
  completado: "ok",
  confirmada: "ok",
  pendiente: "info",
  nueva: "info",
  en_proceso: "warn",
  en_revision: "warn",
  media: "warn",
  fallido: "bad",
  critica: "bad",
  alta: "bad",
  baja: "info",
  falso_positivo: "neutral",
  cerrada: "neutral",
};

export function Badge({ value, kind, children }: { value: string; kind?: string; children?: ReactNode }) {
  return <span className={`badge tone-${kind ?? TONE[value] ?? "neutral"}`}>{children ?? STATE_LABEL[value] ?? value}</span>;
}

/** Predicted or real traffic class: benign in the "normal" tone, attacks in the "intrusion"
 * tone; outlined in red when it differs from the known true label. */
export function ClassBadge({ value, wrong = false }: { value: string | null | undefined; wrong?: boolean }) {
  if (!value) return <span className="muted">—</span>;
  const tone = value === "Benigno" ? "ok" : "bad";
  return (
    <span className={`badge tone-${tone}${wrong ? " wrong" : ""}`} title={wrong ? "Difiere de la etiqueta real" : undefined}>
      {value}
      {wrong && <span className="sr-only"> (difiere de la etiqueta real)</span>}
    </span>
  );
}

export function Card({
  title,
  subtitle,
  info,
  actions,
  children,
  className,
  accent,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  info?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  accent?: string;
}) {
  return (
    <section className={`card${className ? ` ${className}` : ""}`} style={accent ? { borderLeftColor: accent } : undefined}>
      {(title || actions) && (
        <header className="card-header">
          <div className="card-titles">
            {title && <h2>{title}</h2>}
            {subtitle && <span className="card-subtitle">{subtitle}</span>}
            {info && <InfoTipInline text={info} />}
          </div>
          {actions && <div className="card-actions">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}


export function StatTile({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: string }) {
  return (
    <div className="stat-tile">
      <span className="stat-label">{label}</span>
      <span className={`stat-value${tone ? ` text-${tone}` : ""}`}>{value}</span>
      {hint && <span className="stat-hint">{hint}</span>}
    </div>
  );
}

/** Numbered pagination: first, last, current ± 1 and ellipses. */
export function Pager({
  page,
  pageSize,
  total,
  onPage,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPage: (p: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const shown = [...new Set([1, page - 1, page, page + 1, pages])].filter((p) => p >= 1 && p <= pages).sort((a, b) => a - b);
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  return (
    <nav className="pager no-print" aria-label="Paginación">
      <span className="pager-info">
        Mostrando {from}–{to} de {total}
      </span>
      <div className="pager-buttons">
        <button type="button" className="ghost" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          Anterior
        </button>
        {shown.map((p, i) => (
          <span key={p} className="pager-group">
            {i > 0 && p - shown[i - 1] > 1 && <span className="pager-gap" aria-hidden="true">…</span>}
            <button
              type="button"
              className={p === page ? "page current" : "page"}
              aria-current={p === page ? "page" : undefined}
              aria-label={`Página ${p}`}
              onClick={() => onPage(p)}
            >
              {p}
            </button>
          </span>
        ))}
        <button type="button" className="ghost" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Siguiente
        </button>
      </div>
    </nav>
  );
}

/** CSV export: a plain link, so the browser sends the session cookie and saves the file. */
export function ExportLink({ href, label = "Exportar CSV" }: { href: string; label?: string }) {
  return (
    <a className="button secondary" href={href} download>
      {label}
    </a>
  );
}

export function PrintButton() {
  return (
    <button type="button" className="secondary" onClick={() => window.print()}>
      Vista imprimible
    </button>
  );
}

export function Tooltip({ text, children }: { text: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <span
      className="tooltip"
      tabIndex={0}
      aria-label={text}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
    >
      {children}
      {open && (
        <span role="tooltip" className="tooltip-text">
          {text}
        </span>
      )}
    </span>
  );
}

/** Labelled field: the label names the control; the hint is linked with aria-describedby
 * (outside the label, so it is not read as part of the name). */
export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  const generated = useId();
  if (!isValidElement(children)) {
    return (
      <label className="field">
        <span className="field-label">{label}</span>
        {children}
        {hint && <span className="hint">{hint}</span>}
      </label>
    );
  }
  const props = children.props as { id?: string };
  const id = props.id ?? generated;
  const control = cloneElement(children as ReactElement<Record<string, unknown>>, {
    id,
    "aria-describedby": hint ? `${id}-hint` : undefined,
  });
  return (
    <div className="field">
      <label className="field-label" htmlFor={id}>
        {label}
      </label>
      {control}
      {hint && (
        <span id={`${id}-hint`} className="hint">
          {hint}
        </span>
      )}
    </div>
  );
}

/** Compact filter select as in the mockups: "Label  Value ▾" inside one bordered box. */
export function FilterSelect({
  label,
  value,
  onChange,
  children,
  disabled,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  children: ReactNode;
  disabled?: boolean;
}) {
  return (
    <label className="filter-select">
      <span className="filter-label">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
        {children}
      </select>
    </label>
  );
}

export function Chip({ children, onRemove, label }: { children: ReactNode; onRemove?: () => void; label?: string }) {
  return (
    <span className="chip">
      {children}
      {onRemove && (
        <button type="button" className="chip-remove" aria-label={label ?? "Quitar filtro"} onClick={onRemove}>
          <X size={14} aria-hidden="true" />
        </button>
      )}
    </span>
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
  label,
}: {
  options: { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
  label: string;
}) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="radio"
          aria-checked={value === o.id}
          className={value === o.id ? "seg active" : "seg"}
          onClick={() => onChange(o.id)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
}: {
  tabs: { id: T; label: ReactNode }[];
  value: T;
  onChange: (id: T) => void;
}) {
  return (
    <div className="tabs no-print" role="tablist">
      {tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          data-tour={`tab:${t.id}`}
          aria-selected={value === t.id}
          className={value === t.id ? "tab active" : "tab"}
          onClick={() => onChange(t.id)}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

const NOTICE_ICON = { info: Info, ok: CircleCheck, warn: TriangleAlert, error: CircleAlert };

/** Notice in one of four tones; each theme has its own background, border and text colors. */
export function Notice({ children, kind = "info" }: { children: ReactNode; kind?: "info" | "ok" | "warn" | "error" }) {
  const Icon = NOTICE_ICON[kind];
  return (
    <div className={`notice notice-${kind}`} role={kind === "error" ? "alert" : kind === "info" ? undefined : "status"}>
      <Icon className="notice-icon" size={18} aria-hidden="true" />
      <div className="notice-body">{children}</div>
    </div>
  );
}

const MODEL_SHORT: Record<string, string> = { rf: "RF", xgb: "XGBoost", qsvc: "QSVC" };

/** Prominent notice when an active model is not loaded (Modelos, Estado del sistema): the
 * classification, manual entry, batches and the simulation need all of them. Reasons that repeat
 * (an empty mount affects every model) are shown once with the models they apply to. */
export function UnloadedModelsNotice({
  models,
}: {
  models: { model_type: string; task: string; loaded: boolean; reason?: string | null }[];
}) {
  const missing = models.filter((m) => !m.loaded);
  if (missing.length === 0) return null;
  const byReason = new Map<string, string[]>();
  for (const m of missing) {
    const reason = m.reason || "No hay modelo activo para este algoritmo y tarea.";
    byReason.set(reason, [...(byReason.get(reason) ?? []), `${MODEL_SHORT[m.model_type] ?? m.model_type} ${m.task}`]);
  }
  return (
    <Notice kind="error">
      <strong>
        {missing.length === models.length ? "Ningún modelo activo está cargado" : `${missing.length} de ${models.length} modelos activos no están cargados`}
      </strong>
      : la clasificación, el registro manual y los lotes no van a funcionar hasta resolverlo.
      <ul className="notice-list">
        {[...byReason].map(([reason, names]) => (
          <li key={reason}>
            <span className="mono small">{names.join(", ")}</span>: {reason}
          </li>
        ))}
      </ul>
    </Notice>
  );
}

/** Model name with its color swatch (the swatch is decorative; the name carries identity). */
export function ModelName({ color, name, dashed }: { color: string; name: ReactNode; dashed?: boolean }) {
  return (
    <span className="model-name">
      <span className={dashed ? "swatch dashed" : "swatch"} style={{ background: dashed ? undefined : color, borderColor: color }} aria-hidden="true" />
      {name}
    </span>
  );
}
