import { useQuery } from "@tanstack/react-query";
import { Bell, LogOut, Menu, Moon, Sun, UserRound } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router";
import { api, call } from "../api/client";
import { useAuth } from "../lib/auth";
import { int } from "../lib/format";
import { P, locate, visibleNav } from "../lib/nav";
import { store, useTheme } from "../lib/theme";
import { ChromeContext, pageTitle, type HeaderInfo } from "./chrome";
import { InfoTip } from "./InfoTip";
import { SIDEBAR_KEY, Sidebar, readCollapsed, type SidebarMode } from "./Sidebar";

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
              <AlertBell />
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

function AlertBell() {
  const { can } = useAuth();
  const visible = can(P.VIEW_ALERTS);
  const q = useQuery({
    queryKey: ["alerts-new-count"],
    enabled: visible,
    queryFn: () => call(api.GET("/api/alerts", { params: { query: { state: "nueva", page_size: 1 } } })),
    refetchInterval: 30_000,
  });
  if (!visible) return null;
  const n = q.data?.total ?? 0;
  return (
    <Link to="/alertas?estado=nueva" className="icon-button bell" aria-label={`Alertas nuevas: ${n}`} title="Alertas nuevas">
      <Bell size={20} aria-hidden="true" />
      {n > 0 && (
        <span className="bell-count" aria-hidden="true">
          {n > 99 ? "99+" : int(n)}
        </span>
      )}
    </Link>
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
