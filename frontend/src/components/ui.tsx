import { useState, type ReactNode } from "react";
import { ApiError } from "../api/client";
import { STATE_LABEL } from "../lib/format";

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
  if (empty) return <p className="muted">No hay datos para mostrar.</p>;
  return <>{children}</>;
}

export function Badge({ value, kind }: { value: string; kind?: string }) {
  return <span className={`badge badge-${kind ?? value}`}>{STATE_LABEL[value] ?? value}</span>;
}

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
  return (
    <nav className="pager no-print" aria-label="Paginación">
      <button type="button" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        Anterior
      </button>
      <span>
        Página {page} de {pages} ({total} en total)
      </span>
      <button type="button" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        Siguiente
      </button>
    </nav>
  );
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="page-header">
      <h1>{title}</h1>
      <div className="page-actions no-print">{children}</div>
    </header>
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

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="hint">{hint}</span>}
    </label>
  );
}

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
}: {
  tabs: { id: T; label: string }[];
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

export function Notice({ children, kind = "info" }: { children: ReactNode; kind?: "info" | "ok" | "warn" }) {
  return (
    <div className={`notice notice-${kind}`} role={kind === "ok" ? "status" : undefined}>
      {children}
    </div>
  );
}
