import { screen, within } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { Layout } from "../components/Layout";
import { NAV, visibleNav } from "../lib/nav";
import { mockApi, renderWith, SEEDED, synthMe } from "./helpers";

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

  test("la barra renderizada muestra exactamente esos ítems", async () => {
    mockApi({ "GET /api/auth/me": synthMe(profile), "GET /api/health": { status: "ok", database: "ok" } });
    renderWith(
      <Routes>
        <Route path="/" element={<Layout />} />
      </Routes>,
    );
    const nav = await screen.findByRole("complementary", { name: "Navegación principal" });
    await within(nav).findByText(Object.values(EXPECTED[profile])[0][0]);
    const groups = within(nav).getAllByRole("region");
    const rendered = Object.fromEntries(
      groups.map((g) => [g.getAttribute("aria-label"), within(g).getAllByRole("link").map((a) => a.textContent)]),
    );
    expect(rendered).toEqual(EXPECTED[profile]);
  });
});

test("sin permisos no hay ningún ítem", () => {
  expect(visibleNav([])).toEqual([]);
});

test("el catálogo tiene los 4 grupos pedidos en orden", () => {
  expect(NAV.map((g) => g.label)).toEqual(["Monitoreo", "Análisis", "Laboratorio", "Administración"]);
});
