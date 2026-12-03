import { useQuery } from "@tanstack/react-query";
import { BookOpen, CircleHelp, LogOut, Menu, Moon, PlayCircle, Sun, UserRound } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router";
import { api, call } from "../api/client";
import { useAuth } from "../lib/auth";
import { P, locate, visibleNav } from "../lib/nav";
import { store, useTheme } from "../lib/theme";
import { ChromeContext, pageTitle, type HeaderInfo } from "./chrome";
import { InfoTip } from "./InfoTip";
import { SIDEBAR_KEY, Sidebar, readCollapsed, type SidebarMode } from "./Sidebar";
import { TourProvider, useTour } from "../tour/Tour";
import { sectionsFor } from "../tour/steps";

const NARROW = "(max-width: 960px)";

function useNarrow() {
  const [narrow, setNarrow] = useState(() => window.matchMedia?.(NARROW).matches ?? false);
  useEffect(() => {
    const mq = window.matchMedia?.(NARROW);
    if (!mq) return;
    const on = () => setNarrow(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return narrow;
}

export function Layout() {
  const { me } = useAuth();
  const groups = visibleNav(me?.permissions ?? []);
  const location = useLocation();
  const narrow = useNarrow();
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [drawer, setDrawer] = useState(false);
  const [header, setHeader] = useState<HeaderInfo | null>(null);
  const [actionsEl, setActionsEl] = useState<HTMLElement | null>(null);
  const chrome = useCallback(
    (h: HeaderInfo | null) =>
      setHeader((prev) =>
        prev?.title === h?.title && prev?.description === h?.description && prev?.info === h?.info ? prev : h,
      ),
    [],
  );
  const chromeValue = useMemo(() => ({ setHeader: chrome, actionsEl }), [chrome, actionsEl]);

  useEffect(() => store(SIDEBAR_KEY, collapsed), [collapsed]);
  useEffect(() => setDrawer(false), [location.pathname]);
  useEffect(() => {
    if (!drawer) return;
    const esc = (e: globalThis.KeyboardEvent) => e.key === "Escape" && setDrawer(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [drawer]);

  const mode: SidebarMode = narrow ? (drawer ? "drawer-open" : "drawer-closed") : collapsed;
  const fallback = locate(location.pathname)?.item;
  const title = header?.title ?? fallback?.label ?? "RisQit";
  const description = header?.description ?? fallback?.description;
  // "RisQit · <page>" on every route change (the screens' PageHeader sets it too).
  useEffect(() => {
    document.title = title === "RisQit" ? "RisQit" : pageTitle(title);
  }, [title, location.pathname]);

  return (
    <TourProvider>
    <ChromeContext.Provider value={chromeValue}>
      <a className="skip-link" href="#contenido">
        Saltar al contenido
      </a>
      <div className={`shell shell-${narrow ? "narrow" : collapsed}`}>
        <Sidebar
          groups={groups}
          mode={mode}
          onNavigate={() => setDrawer(false)}
          onToggle={() => (narrow ? setDrawer(false) : setCollapsed((c) => (c === "expanded" ? "rail" : "expanded")))}
        />
        {narrow && drawer && <div className="scrim" aria-hidden="true" onClick={() => setDrawer(false)} />}
        <div className="main">
          <header className="topbar">
            {narrow && (
              // On narrow screens the sidebar is a drawer: this opens it (its logo closes it).
              <button
                type="button"
                className="icon-button no-print"
                aria-label="Abrir menú de navegación"
                aria-expanded={drawer}
                onClick={() => setDrawer(true)}
              >
                <Menu size={22} aria-hidden="true" />
              </button>
            )}
            <div className="topbar-title">
              <h1>{title}</h1>
              {description && (
                <p className="page-desc">
                  {description}
                  {header?.info && <InfoTip text={header.info} />}
                </p>
              )}
            </div>
            <div className="topbar-actions no-print">
              <div className="page-actions" ref={setActionsEl} />
              <StatusPill />
              <HelpMenu />
              <ThemeToggle />
              <UserMenu />
            </div>
          </header>
          <main id="contenido" tabIndex={-1}>
            <Outlet />
          </main>
        </div>
      </div>
    </ChromeContext.Provider>
    </TourProvider>
  );
}

function StatusPill() {
  const { can } = useAuth();
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => call(api.GET("/api/health")),
    refetchInterval: 30_000,
    retry: false,
  });
  const status = useQuery({
    queryKey: ["system-status-pill"],
    enabled: can(P.VIEW_SYSTEM_STATUS),
    queryFn: () => call(api.GET("/api/system/status")),
    refetchInterval: 30_000,
    retry: false,
  });
  const apiOk = health.data?.status === "ok";
  const deadWorker = status.data?.workers.some((w) => !w.alive);
  let tone = "ok";
  let text = "Servicio operativo";
  if (health.isPending) [tone, text] = ["neutral", "Verificando servicio"];
  else if (!apiOk) [tone, text] = ["bad", "Servicio no disponible"];
  else if (deadWorker) [tone, text] = ["warn", "Servicio degradado"];
  const detail = deadWorker
    ? `Trabajadores sin latido: ${status.data!.workers.filter((w) => !w.alive).map((w) => w.name).join(", ")}`
    : apiOk
      ? "API y base de datos disponibles"
      : "La API o la base de datos no responde";
  return (
    <span className={`status-pill tone-${tone}`} role="status" title={detail}>
      <span className="dot" aria-hidden="true" />
      {text}
    </span>
  );
}

/** "Ayuda": replay the whole tour (marking it as not done) or one section, or open the guide. */
function HelpMenu() {
  const { me } = useAuth();
  const { start } = useTour();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const items = useRef<(HTMLElement | null)[]>([]);
  useEffect(() => {
    if (!open) return;
    items.current[0]?.focus();
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const onKey = (e: KeyboardEvent) => {
    if (!open) return;
    const list = items.current.filter(Boolean) as HTMLElement[];
    const i = list.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape") {
      setOpen(false);
      button.current?.focus();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      list[(i + 1) % list.length]?.focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      list[(i - 1 + list.length) % list.length]?.focus();
    }
  };
  const sections = sectionsFor(me?.permissions ?? []).filter((s) => s.id !== "ayuda" && s.id !== "inicio");
  const choose = (fn: () => void) => () => {
    setOpen(false);
    fn();
  };
  items.current = [];
  return (
    <div className="user-menu help-menu" ref={ref} onKeyDown={onKey}>
      <button
        ref={button}
        type="button"
        className="secondary help-button"
        data-tour="help-button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <CircleHelp size={18} aria-hidden="true" /> Ayuda
      </button>
      {open && (
        <div className="menu" role="menu" aria-label="Ayuda">
          <button
            role="menuitem"
            type="button"
            ref={(el) => {
              items.current[0] = el;
            }}
            onClick={choose(() => start(undefined, { reset: true }))}
          >
            <PlayCircle size={16} aria-hidden="true" /> Ver recorrido de nuevo
          </button>
          <div role="group" aria-label="Recorrer una sección">
            <div className="menu-title" aria-hidden="true">
              Recorrer una sección
            </div>
            {sections.map((sec, i) => (
              <button
                key={sec.id}
                role="menuitem"
                type="button"
                ref={(el) => {
                  items.current[i + 1] = el;
                }}
                onClick={choose(() => start(sec.id))}
              >
                {sec.title}
              </button>
            ))}
          </div>
          <button
            role="menuitem"
            type="button"
            ref={(el) => {
              items.current[sections.length + 1] = el;
            }}
            onClick={choose(() => navigate("/ayuda"))}
          >
            <BookOpen size={16} aria-hidden="true" /> Abrir la guía
          </button>
        </div>
      )}
    </div>
  );
}

function ThemeToggle() {
  const { theme, toggle } = useTheme();
  const dark = theme === "dark";
  return (
    <button
      type="button"
      className="icon-button"
      aria-label={dark ? "Cambiar a tema claro" : "Cambiar a tema oscuro"}
      aria-pressed={dark}
      title={dark ? "Tema claro" : "Tema oscuro"}
      onClick={toggle}
    >
      {dark ? <Sun size={20} aria-hidden="true" /> : <Moon size={20} aria-hidden="true" />}
    </button>
  );
}

function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length > 1) return (words[0][0] + words[words.length - 1][0]).toUpperCase();
  const parts = name.split(/[._\-\s]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? parts[0]?.[1] ?? "")).toUpperCase();
}

function UserMenu() {
  const { me, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const items = useRef<(HTMLElement | null)[]>([]);
  useEffect(() => {
    if (!open) return;
    items.current[0]?.focus();
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const onKey = (e: KeyboardEvent) => {
    if (!open) return;
    const list = items.current.filter(Boolean) as HTMLElement[];
    const i = list.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape") {
      setOpen(false);
      button.current?.focus();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      list[(i + 1) % list.length]?.focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      list[(i - 1 + list.length) % list.length]?.focus();
    }
  };
  if (!me) return null;
  return (
    <div className="user-menu" ref={ref} onKeyDown={onKey}>
      <button
        ref={button}
        type="button"
        className="user-button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="sr-only">Menú de</span>{" "}
        <span className="avatar" aria-hidden="true">
          {initials(me.full_name || me.username)}
        </span>
        <span className="user-text">
          <span className="user-name">{me.full_name || me.username}</span>
          <span className="badge tone-violet">{me.profile.name}</span>
        </span>
      </button>
      {open && (
        <div className="menu" role="menu" aria-label="Cuenta">
          <Link
            role="menuitem"
            to="/cuenta"
            ref={(el) => {
              items.current[0] = el;
            }}
            onClick={() => setOpen(false)}
          >
            <UserRound size={16} aria-hidden="true" /> Mi cuenta
          </Link>
          <button
            role="menuitem"
            type="button"
            ref={(el) => {
              items.current[1] = el;
            }}
            onClick={async () => {
              setOpen(false);
              await logout();
              navigate("/login");
            }}
          >
            <LogOut size={16} aria-hidden="true" /> Cerrar sesión
          </button>
        </div>
      )}
    </div>
  );
}
