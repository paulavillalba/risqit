// Overlays shared by every screen: side panel (forms and details), confirmation dialog, row
// actions menu ("⋯") and the export menu (CSV / PDF). Keyboard: Escape closes, focus moves into
// the overlay when it opens and back to the trigger when it closes.
import { ChevronDown, Download, FileSpreadsheet, FileText, MoreHorizontal, X } from "lucide-react";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";

function useEscape(open: boolean, onClose: () => void) {
  useEffect(() => {
    if (!open) return;
    const esc = (e: globalThis.KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open, onClose]);
}

/** Keeps Tab inside the overlay. */
export function trapTab(e: KeyboardEvent<HTMLElement>) {
  if (e.key !== "Tab") return;
  const items = [
    ...e.currentTarget.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    ),
  ].filter((el) => el.offsetParent !== null || el === document.activeElement);
  if (!items.length) return;
  const first = items[0];
  const last = items[items.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
}

function useRestoreFocus(open: boolean) {
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    return () => previous?.focus?.();
  }, [open]);
}

/** Side panel (drawer) from the right: forms, details and results. */
export function SidePanel({
  open,
  title,
  subtitle,
  onClose,
  children,
  footer,
  wide,
}: {
  open: boolean;
  title: ReactNode;
  subtitle?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  const id = useId();
  const ref = useRef<HTMLDivElement>(null);
  useEscape(open, onClose);
  useRestoreFocus(open);
  useEffect(() => {
    if (open) ref.current?.focus();
  }, [open]);
  if (!open) return null;
  return createPortal(
    <>
      <div className="overlay-scrim" aria-hidden="true" onClick={onClose} />
      <div
        ref={ref}
        className={`side-panel${wide ? " wide" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={id}
        tabIndex={-1}
        onKeyDown={trapTab}
      >
        <header className="side-panel-header">
          <div>
            <h2 id={id}>{title}</h2>
            {subtitle && <p className="muted small">{subtitle}</p>}
          </div>
          <button type="button" className="icon-button" aria-label="Cerrar" onClick={onClose}>
            <X size={20} aria-hidden="true" />
          </button>
        </header>
        <div className="side-panel-body">{children}</div>
        {footer && <footer className="side-panel-footer">{footer}</footer>}
      </div>
    </>,
    document.body,
  );
}

/** Confirmation for actions with consequences (deactivate, delete…). */
export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  danger,
  busy,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const id = useId();
  const confirm = useRef<HTMLButtonElement>(null);
  useEscape(open, onClose);
  useRestoreFocus(open);
  useEffect(() => {
    if (open) confirm.current?.focus();
  }, [open]);
  if (!open) return null;
  return createPortal(
    <>
      <div className="overlay-scrim" aria-hidden="true" onClick={onClose} />
      <div className="dialog" role="alertdialog" aria-modal="true" aria-labelledby={id} onKeyDown={trapTab}>
        <h2 id={id}>{title}</h2>
        <div className="dialog-body">{children}</div>
        <div className="dialog-actions">
          <button type="button" className="secondary" onClick={onClose}>
            Cancelar
          </button>
          <button ref={confirm} type="button" className={danger ? "danger" : undefined} disabled={busy} onClick={onConfirm}>
            {confirmLabel}
          </button>
        </div>
      </div>
    </>,
    document.body,
  );
}

export interface MenuAction {
  label: string;
  onSelect: () => void;
  danger?: boolean;
  disabled?: boolean;
  hint?: string;
}

const MENU_GAP = 6;

/** Where the floating menu goes: under the trigger, or above it when there is no room below;
 * aligned to the trigger's right (or left) edge and always inside the viewport. */
export function placeMenu(
  trigger: { top: number; bottom: number; left: number; right: number },
  menu: { width: number; height: number },
  viewport: { width: number; height: number },
  align: "left" | "right",
): { top: number; left: number; placement: "below" | "above" } {
  const below = viewport.height - trigger.bottom - MENU_GAP;
  const above = trigger.top - MENU_GAP;
  const placement = menu.height > below && above > below ? "above" : "below";
  const top =
    placement === "below" ? trigger.bottom + MENU_GAP : Math.max(MENU_GAP, trigger.top - MENU_GAP - menu.height);
  const rawLeft = align === "right" ? trigger.right - menu.width : trigger.left;
  const left = Math.min(Math.max(MENU_GAP, rawLeft), Math.max(MENU_GAP, viewport.width - menu.width - MENU_GAP));
  return { top, left, placement };
}

/** Dropdown menu anchored to a trigger. The menu is a popover rendered in a portal above
 * everything (it never grows or scrolls a table container), flips upward when there is no room
 * below, and follows the trigger on scroll and resize. Keyboard: arrows, Home/End, Escape (back
 * to the trigger), Tab closes it; an outside click closes it too. */
function Dropdown({
  trigger,
  label,
  children,
  align = "right",
}: {
  trigger: (props: { open: boolean; toggle: () => void; ref: React.RefObject<HTMLButtonElement | null> }) => ReactNode;
  label: string;
  children: (close: () => void) => ReactNode;
  align?: "left" | "right";
}) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number; placement: string } | null>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => {
    setOpen(false);
    setPos(null);
  }, []);
  const place = useCallback(() => {
    if (!button.current || !menu.current) return;
    const r = button.current.getBoundingClientRect();
    setPos(
      placeMenu(
        r,
        { width: menu.current.offsetWidth, height: menu.current.offsetHeight },
        { width: window.innerWidth, height: window.innerHeight },
        align,
      ),
    );
  }, [align]);
  useLayoutEffect(() => {
    if (open) place();
  }, [open, place]);
  useEffect(() => {
    if (!open) return;
    menu.current?.querySelector<HTMLElement>('[role="menuitem"]:not([aria-disabled="true"])')?.focus({ preventScroll: true });
    const outside = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!wrap.current?.contains(t) && !menu.current?.contains(t)) close();
    };
    document.addEventListener("mousedown", outside);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true); // any scrolling container
    return () => {
      document.removeEventListener("mousedown", outside);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open, place, close]);
  // React events bubble through the portal to this wrapper, so one handler serves both.
  const onKey = (e: KeyboardEvent) => {
    if (!open) return;
    const items = [...(menu.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])];
    const i = items.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape") {
      e.preventDefault();
      close();
      button.current?.focus();
    } else if (e.key === "Tab") {
      e.preventDefault();
      close();
      button.current?.focus();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      items[(i + 1) % items.length]?.focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      items[(i - 1 + items.length) % items.length]?.focus();
    } else if (e.key === "Home") {
      e.preventDefault();
      items[0]?.focus();
    } else if (e.key === "End") {
      e.preventDefault();
      items[items.length - 1]?.focus();
    }
  };
  return (
    <div className="dropdown" ref={wrap} onKeyDown={onKey}>
      {trigger({ open, toggle: () => (open ? close() : setOpen(true)), ref: button })}
      {open &&
        createPortal(
          <div
            ref={menu}
            className="menu menu-floating"
            role="menu"
            aria-label={label}
            data-placement={pos?.placement ?? "below"}
            style={pos ? { top: pos.top, left: pos.left } : { top: 0, left: 0, visibility: "hidden" }}
          >
            {children(close)}
          </div>,
          document.body,
        )}
    </div>
  );
}

/** "⋯" button with the row's actions (nothing is edited inline in the tables). */
export function RowMenu({ label, actions }: { label: string; actions: MenuAction[] }) {
  return (
    <Dropdown
      label={label}
      trigger={({ open, toggle, ref }) => (
        <button
          ref={ref}
          type="button"
          className="icon-button row-menu-button"
          aria-label={label}
          aria-haspopup="menu"
          aria-expanded={open}
          title={label}
          onClick={toggle}
        >
          <MoreHorizontal size={18} aria-hidden="true" />
        </button>
      )}
    >
      {(close) =>
        actions.map((a) => (
          <button
            key={a.label}
            type="button"
            role="menuitem"
            className={a.danger ? "menu-danger" : undefined}
            aria-disabled={a.disabled || undefined}
            title={a.hint}
            onClick={() => {
              if (a.disabled) return;
              close();
              a.onSelect();
            }}
          >
            {a.label}
          </button>
        ))
      }
    </Dropdown>
  );
}

export interface ExportGroup {
  title?: string;
  csv?: string;
  pdf?: string;
}

/** "Exportar ▾" with CSV (Excel) and PDF, optionally in several groups (e.g. history and
 * feedback). Plain links, so the browser sends the session cookie and saves the file; the
 * server audits every export. */
export function ExportMenu({
  csv,
  pdf,
  groups,
  label = "Exportar",
}: {
  csv?: string;
  pdf?: string;
  groups?: ExportGroup[];
  label?: string;
}) {
  const all = groups ?? [{ csv, pdf }];
  return (
    <Dropdown
      label={label}
      trigger={({ open, toggle, ref }) => (
        <button ref={ref} type="button" className="secondary" aria-haspopup="menu" aria-expanded={open} onClick={toggle}>
          <Download size={16} aria-hidden="true" /> {label}
          <ChevronDown size={14} aria-hidden="true" />
        </button>
      )}
    >
      {(close) =>
        all.map((g, i) => (
          <div key={i} role="group" aria-label={g.title}>
            {g.title && <div className="menu-title" aria-hidden="true">{g.title}</div>}
            {g.csv && (
              <a role="menuitem" href={g.csv} download onClick={close}>
                <FileSpreadsheet size={16} aria-hidden="true" /> CSV (Excel){g.title ? <span className="sr-only"> de {g.title}</span> : null}
              </a>
            )}
            {g.pdf && (
              <a role="menuitem" href={g.pdf} download onClick={close}>
                <FileText size={16} aria-hidden="true" /> PDF{g.title ? <span className="sr-only"> de {g.title}</span> : null}
              </a>
            )}
          </div>
        ))
      }
    </Dropdown>
  );
}
