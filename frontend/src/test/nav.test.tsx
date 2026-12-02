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
    Experimentos: ["Panel", "Conjuntos de datos", "Entrenamientos", "Comparación"],
    Análisis: ["Clasificar", "Historial"],
    Administración: ["Usuarios", "Perfiles", "Auditoría", "Modelos", "Configuración", "Estado del sistema"],
  },
  Investigador: {
    Experimentos: ["Panel", "Conjuntos de datos", "Entrenamientos", "Comparación"],
    Análisis: ["Clasificar", "Historial"],
  },
  // Read-only: the reference experiment and everyone's results, never the datasets.
  Lector: {
    Experimentos: ["Panel", "Entrenamientos", "Comparación"],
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
    mockApi({ "GET /api/auth/me": synthMe("Investigador"), "GET /api/health": { status: "ok", database: "ok" } });
    renderWith(
      <Routes>
        <Route path="*" element={<Layout />} />
      </Routes>,
      { path: "/historial" },
    );
    const analysis = await screen.findByRole("button", { name: "Análisis" });
    await waitFor(() => expect(analysis.getAttribute("aria-expanded")).toBe("true"));
    expect(screen.getByRole("link", { name: "Historial" })).toBeTruthy();
    const lab = screen.getByRole("button", { name: "Experimentos" });
    expect(lab.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("link", { name: "Comparación" })).toBeNull();
    await userEvent.click(lab);
    expect(screen.getByRole("link", { name: "Comparación" })).toBeTruthy();
  });

  test("el logo de la barra la contrae al riel y el ícono del riel la vuelve a expandir", async () => {
    mockApi({ "GET /api/auth/me": synthMe("Investigador"), "GET /api/health": { status: "ok", database: "ok" } });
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
    mockApi({ "GET /api/auth/me": synthMe("Investigador"), "GET /api/health": { status: "ok", database: "ok" } });
    renderWith(
      <Routes>
        <Route path="*" element={<Layout />} />
      </Routes>,
      { path: "/panel" },
    );
    await userEvent.click(await screen.findByRole("button", { name: "Mostrar u ocultar navegación" }));
    expect(window.localStorage.getItem("risqit-sidebar")).toBe("rail");
    const lab = screen.getByRole("button", { name: "Experimentos" });
    expect(screen.queryByRole("link", { name: "Entrenamientos" })).toBeNull();
    await userEvent.click(lab);
    expect(screen.getByRole("link", { name: "Entrenamientos" })).toBeTruthy();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("link", { name: "Entrenamientos" })).toBeNull();
  });
});

describe("barra superior", () => {
  beforeEach(() => window.localStorage.clear());

  test("menú de usuario y tema; no hay campana de alertas (replanteo 01/12)", async () => {
    mockApi({
      "GET /api/auth/me": synthMe("Investigador"),
      "GET /api/health": { status: "ok", database: "ok" },
    });
    renderWith(
      <Routes>
        <Route path="*" element={<Layout />} />
      </Routes>,
      { path: "/panel" },
    );
    expect(await screen.findByText("Servicio operativo")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Alertas/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /^Menú de synthetic-investigador/ }));
    expect(screen.getByText("synthetic-investigador", { selector: ".user-name" })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: "Mi cuenta" })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: "Cerrar sesión" })).toBeTruthy();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).toBeNull();
  });

  test("la API caída se informa con texto", async () => {
    mockApi({ "GET /api/auth/me": synthMe("Investigador"), "GET /api/health": reply(503, { status: "degraded", database: "unreachable" }) });
    renderWith(
      <Routes>
        <Route path="*" element={<Layout />} />
      </Routes>,
      { path: "/panel" },
    );
    expect(await screen.findByText("Servicio no disponible")).toBeTruthy();
  });
});

test("el tema oscuro se activa desde la barra y se recuerda", async () => {
  window.localStorage.clear();
  mockApi({ "GET /api/auth/me": synthMe("Lector"), "GET /api/health": { status: "ok", database: "ok" } });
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

test("el catálogo tiene los 3 grupos pedidos en orden (replanteo 01/12)", () => {
  expect(NAV.map((g) => g.label)).toEqual(["Experimentos", "Análisis", "Administración"]);
});

test("el menú de usuario muestra el nombre completo si existe", async () => {
  mockApi({
    "GET /api/auth/me": { ...synthMe("Lector"), full_name: "Ana María Sintética" },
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
