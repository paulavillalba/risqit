import { useQuery } from "@tanstack/react-query";
import { NavLink, Outlet, useNavigate } from "react-router";
import { api, call } from "../api/client";
import { useAuth } from "../lib/auth";
import { visibleNav } from "../lib/nav";

export function Layout() {
  const { me, logout } = useAuth();
  const navigate = useNavigate();
  const groups = visibleNav(me?.permissions ?? []);
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => call(api.GET("/api/health")),
    refetchInterval: 60_000,
  });
  return (
    <div className="shell">
      <aside className="sidebar no-print" aria-label="Navegación principal">
        <div className="brand">
          RisQit
          <span className="brand-sub">IDS clásico-cuántico</span>
        </div>
        <nav>
          {groups.map((g) => (
            <section key={g.label} className="nav-group" aria-label={g.label}>
              <h2>{g.label}</h2>
              <ul>
                {g.items.map((i) => (
                  <li key={i.path}>
                    <NavLink to={i.path}>{i.label}</NavLink>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </nav>
        <div className="sidebar-footer">
          <span className={health.data?.status === "ok" ? "dot ok" : "dot down"} aria-hidden="true" />
          API {health.data?.status === "ok" ? "disponible" : health.isPending ? "verificando" : "no disponible"}
        </div>
      </aside>
      <div className="main">
        <header className="topbar no-print">
          <span>
            <strong>{me?.username}</strong> · {me?.profile.name}
          </span>
          <NavLink to="/cuenta">Mi cuenta</NavLink>
          <button
            type="button"
            className="secondary"
            onClick={async () => {
              await logout();
              navigate("/login");
            }}
          >
            Cerrar sesión
          </button>
        </header>
        <main id="contenido">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
