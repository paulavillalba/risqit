import { ChevronDown, ChevronsLeft, ChevronsRight } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { NavLink, useLocation } from "react-router";
import iconUrl from "../assets/brand/risqit-icono.svg";
import logoUrl from "../assets/brand/risqit-logo-transparente-para-fondos-oscuros.svg";
import { locate, type NavGroup } from "../lib/nav";
import { readStored, store } from "../lib/theme";

const OPEN_KEY = "risqit-nav-open";

function readOpen(): Set<string> {
  try {
    return new Set(JSON.parse(window.localStorage.getItem(OPEN_KEY) ?? "[]") as string[]);
  } catch {
    return new Set();
  }
}

export type SidebarMode = "expanded" | "rail" | "drawer-open" | "drawer-closed";

export function Sidebar({
  groups,
  mode,
  onNavigate,
  onToggle,
}: {
  groups: NavGroup[];
  mode: SidebarMode;
  onNavigate: () => void;
  /** The logo is the toggle: collapses to the rail, expands back, or closes the drawer. */
  onToggle: () => void;
}) {
  const location = useLocation();
  const current = locate(location.pathname)?.group.label;
  const [open, setOpen] = useState<Set<string>>(readOpen);
  // The current page's group opens automatically.
  useEffect(() => {
    if (current && !open.has(current)) setOpen((prev) => new Set(prev).add(current));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current]);
  useEffect(() => store(OPEN_KEY, JSON.stringify([...open])), [open]);
  const toggle = (label: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(label)) next.delete(label);
      else next.add(label);
      return next;
    });
  const rail = mode === "rail";
  return (
    <aside
      className={`sidebar sidebar-${mode} no-print`}
      data-tour="sidebar"
      aria-label="Navegación principal"
      hidden={mode === "drawer-closed" || undefined}
    >
      <div className="brand">
        <button
          type="button"
          className="brand-toggle"
          aria-label="Mostrar u ocultar navegación"
          aria-expanded={!rail}
          onClick={onToggle}
        >
          {rail ? (
            <img src={iconUrl} alt="" className="brand-icon" />
          ) : (
            <img src={logoUrl} alt="" className="brand-logo" />
          )}
          <span className="brand-chevron" aria-hidden="true">
            {rail ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />}
          </span>
          <span className="brand-tip" aria-hidden="true">
            {rail ? "Expandir menú" : mode === "drawer-open" ? "Cerrar menú" : "Contraer menú"}
          </span>
        </button>
      </div>
      <nav className="nav">
        {groups.map((g) =>
          rail ? (
            <RailGroup key={g.label} group={g} current={g.label === current} onNavigate={onNavigate} />
          ) : (
            <AccordionGroup
              key={g.label}
              group={g}
              open={open.has(g.label)}
              onToggle={() => toggle(g.label)}
              onNavigate={onNavigate}
            />
          ),
        )}
      </nav>
    </aside>
  );
}

function AccordionGroup({
  group,
  open,
  onToggle,
  onNavigate,
}: {
  group: NavGroup;
  open: boolean;
  onToggle: () => void;
  onNavigate: () => void;
}) {
  const id = useId();
  return (
    <section className="nav-group" aria-label={group.label}>
      <h2>
        <button type="button" className="nav-group-toggle" aria-expanded={open} aria-controls={id} onClick={onToggle}>
          {group.label}
          <ChevronDown className={open ? "chevron open" : "chevron"} aria-hidden="true" size={16} />
        </button>
      </h2>
      <ul id={id} hidden={!open}>
        {group.items.map((i) => (
          <li key={i.path}>
            <NavLink to={i.path} onClick={onNavigate} data-tour={`nav:${i.path}`}>
              <i.icon aria-hidden="true" size={18} />
              <span>{i.label}</span>
            </NavLink>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Icon-only rail: one button per group with a flyout of its items. */
function RailGroup({ group, current, onNavigate }: { group: NavGroup; current: boolean; onNavigate: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Escape" && open) {
      setOpen(false);
      button.current?.focus();
    }
  };
  return (
    <section className="nav-group rail" aria-label={group.label} ref={ref} onKeyDown={onKey}>
      <button
        ref={button}
        type="button"
        className={current ? "rail-button current" : "rail-button"}
        data-tour={`nav-group:${group.label}`}
        aria-label={group.label}
        title={group.label}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
      >
        <group.icon aria-hidden="true" size={20} />
      </button>
      <ul id={id} className="flyout" hidden={!open}>
        <li className="flyout-title" aria-hidden="true">
          {group.label}
        </li>
        {group.items.map((i) => (
          <li key={i.path}>
            <NavLink
              to={i.path}
              onClick={() => {
                setOpen(false);
                onNavigate();
              }}
            >
              <i.icon aria-hidden="true" size={18} />
              <span>{i.label}</span>
            </NavLink>
          </li>
        ))}
      </ul>
    </section>
  );
}

export const SIDEBAR_KEY = "risqit-sidebar";
export const readCollapsed = () => readStored(SIDEBAR_KEY, ["expanded", "rail"] as const, "expanded");
