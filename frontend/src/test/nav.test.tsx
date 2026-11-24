import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { AuthProvider } from "../lib/auth";
import { ThemeProvider } from "../lib/theme";
import { Layout } from "../components/Layout";
import { NAV, visibleNav } from "../lib/nav";
import { mockApi, renderWith, reply, SEEDED, synthMe } from "./helpers";

const EXPECTED: Record<string, Record<string, string[]>> = {
  Administrador: {
    Monitoreo: ["Panel", "Alertas", "Simulación en vivo"],
    Análisis: ["Clasificar", "Historial"],
    Laboratorio: ["Conjuntos de datos", "Entrenamientos", "Comparación"],
    Administración: ["Usuarios", "Perfiles", "Auditoría", "Modelos", "Configuración", "Estado del sistema"],
  },
  Analista: {
    Monitoreo: ["Panel", "Alertas", "Simulación en vivo"],
    Análisis: ["Clasificar", "Historial"],
    Laboratorio: ["Conjuntos de datos", "Entrenamientos", "Comparación"],
  },
  Auditor: {
    Monitoreo: ["Panel", "Alertas"],
    Análisis: ["Historial"],
    Laboratorio: ["Conjuntos de datos", "Entrenamientos", "Comparación"],
    Administración: ["Auditoría", "Estado del sistema"],
  },
};

describe.each(Object.keys(EXPECTED))("barra lateral del perfil %s", (profile) => {
  test("visibleNav devuelve exactamente sus grupos e ítems", () => {
    const got = Object.fromEntries(visibleNav(SEEDED[profile]).map((g) => [g.label, g.items.map((i) => i.label)]));
    expect(got).toEqual(EXPECTED[profile]);
  });

  test("la barra renderizada muestra exactamente esos ítems, agrupados en acordeones", async () => {
    mockApi({ "GET /api/auth/me": synthMe(profile), "GET /api/health": { status: "ok", database: "ok" } });
    renderWith(
      <Routes>
        <Route path="*" element={<Layout />} />
      </Routes>,
      { path: "/panel" },
    );
    const nav = await screen.findByRole("complementary", { name: "Navegación principal" });
    await within(nav).findByRole("button", { name: Object.keys(EXPECTED[profile])[0] });
    const groups = within(nav).getAllByRole("region");
    const rendered = Object.fromEntries(
      groups.map((g) => [
        g.getAttribute("aria-label"),
        within(g).getAllByRole("link", { hidden: true }).map((a) => a.textContent),
      ]),
    );
    expect(rendered).toEqual(EXPECTED[profile]);
  });
});

describe("barra lateral: acordeones y riel", () => {
  beforeEach(() => window.localStorage.clear());

  test("se abre sola la sección de la pantalla actual; las demás se abren con su botón", async () => {
    mockApi({ "GET /api/auth/me": synthMe("Analista"), "GET /api/health": { status: "ok", database: "ok" } });
    renderWith(
      <Routes>
        <Route path="*" element={<Layout />} />
      </Routes>,
      { path: "/historial" },
    );
    const analysis = await screen.findByRole("button", { name: "Análisis" });
    await waitFor(() => expect(analysis.getAttribute("aria-expanded")).toBe("true"));
    expect(screen.getByRole("link", { name: "Historial" })).toBeTruthy();
    const lab = screen.getByRole("button", { name: "Laboratorio" });
    expect(lab.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("link", { name: "Comparación" })).toBeNull();
    await userEvent.click(lab);
    expect(screen.getByRole("link", { name: "Comparación" })).toBeTruthy();
  });

  test("el logo de la barra la contrae al riel y el ícono del riel la vuelve a expandir", async () => {
    mockApi({ "GET /api/auth/me": synthMe("Analista"), "GET /api/health": { status: "ok", database: "ok" } });
    renderWith(
      <Routes>
        <Route path="*" element={<Layout />} />
      </Routes>,
      { path: "/panel" },
    );
    const toggle = await screen.findByRole("button", { name: "Mostrar u ocultar navegación" });
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(toggle.textContent).toContain("Contraer menú");
    await userEvent.click(toggle);
    const rail = screen.getByRole("button", { name: "Mostrar u ocultar navegación" });
    expect(rail.getAttribute("aria-expanded")).toBe("false");
    expect(rail.textContent).toContain("Expandir menú");
    expect(document.querySelector(".sidebar-rail")).toBeTruthy();
    await userEvent.click(rail);
    expect(document.querySelector(".sidebar-expanded")).toBeTruthy();
    expect(window.localStorage.getItem("risqit-sidebar")).toBe("expanded");
  });

  test("el ícono colapsa la barra a un riel con menús desplegables, y lo recuerda", async () => {
    mockApi({ "GET /api/auth/me": synthMe("Analista"), "GET /api/health": { status: "ok", database: "ok" } });
    renderWith(
      <Routes>
        <Route path="*" element={<Layout />} />
      </Routes>,
      { path: "/panel" },
    );
    await userEvent.click(await screen.findByRole("button", { name: "Mostrar u ocultar navegación" }));
    expect(window.localStorage.getItem("risqit-sidebar")).toBe("rail");
    const lab = screen.getByRole("button", { name: "Laboratorio" });
    expect(screen.queryByRole("link", { name: "Entrenamientos" })).toBeNull();
    await userEvent.click(lab);
    expect(screen.getByRole("link", { name: "Entrenamientos" })).toBeTruthy();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("link", { name: "Entrenamientos" })).toBeNull();
  });
});

describe("barra superior", () => {
  beforeEach(() => window.localStorage.clear());

  test("campana con las alertas nuevas (solo con permiso), menú de usuario y tema", async () => {
    mockApi({
      "GET /api/auth/me": synthMe("Analista"),
      "GET /api/health": { status: "ok", database: "ok" },
      "GET /api/alerts": { items: [], total: 7, page: 1, page_size: 1 },
    });
    renderWith(
      <Routes>
        <Route path="*" element={<Layout />} />
      </Routes>,
      { path: "/panel" },
    );
    const bell = await screen.findByRole("link", { name: "Alertas nuevas: 7" });
    expect(bell.getAttribute("href")).toBe("/alertas?estado=nueva");
    expect(await screen.findByText("Servicio operativo")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /^Menú de synthetic-analista/ }));
    expect(screen.getByText("synthetic-analista", { selector: ".user-name" })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: "Mi cuenta" })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: "Cerrar sesión" })).toBeTruthy();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).toBeNull();
  });

  test("sin permiso de alertas no hay campana; la API caída se informa con texto", async () => {
    const me = synthMe("Analista");
    me.permissions = me.permissions.filter((p) => p !== "ver_alertas");
    mockApi({ "GET /api/auth/me": me, "GET /api/health": reply(503, { status: "degraded", database: "unreachable" }) });
    renderWith(
      <Routes>
        <Route path="*" element={<Layout />} />
      </Routes>,
      { path: "/panel" },
    );
    expect(await screen.findByText("Servicio no disponible")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Alertas nuevas/ })).toBeNull();
  });
});

test("el tema oscuro se activa desde la barra y se recuerda", async () => {
  window.localStorage.clear();
  mockApi({ "GET /api/auth/me": synthMe("Auditor"), "GET /api/health": { status: "ok", database: "ok" } });
  render(
    <ThemeProvider>
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/panel"]}>
          <AuthProvider>
            <Routes>
              <Route path="*" element={<Layout />} />
            </Routes>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    </ThemeProvider>,
  );
  await userEvent.click(await screen.findByRole("button", { name: "Cambiar a tema oscuro" }));
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(window.localStorage.getItem("risqit-theme")).toBe("dark");
  expect(screen.getByRole("button", { name: "Cambiar a tema claro" })).toBeTruthy();
});

test("sin permisos no hay ningún ítem", () => {
  expect(visibleNav([])).toEqual([]);
});

test("el catálogo tiene los 4 grupos pedidos en orden", () => {
  expect(NAV.map((g) => g.label)).toEqual(["Monitoreo", "Análisis", "Laboratorio", "Administración"]);
});

test("el menú de usuario muestra el nombre completo si existe", async () => {
  mockApi({
    "GET /api/auth/me": { ...synthMe("Auditor"), full_name: "Ana María Sintética" },
    "GET /api/health": { status: "ok", database: "ok" },
  });
  renderWith(
    <Routes>
      <Route path="*" element={<Layout />} />
    </Routes>,
    { path: "/panel" },
  );
  const button = await screen.findByRole("button", { name: /^Menú de Ana María Sintética/ });
  expect(button.textContent).toContain("AS"); // initials of the full name
  expect(button.textContent).toContain("Ana María Sintética");
});
