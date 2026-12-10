// The guided tour (contract 3.2.0; rewritten per profile for 5.0.0): steps per profile, welcome,
// completion and Ayuda. Users and texts are synthetic.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import { Route, Routes } from "react-router";
import { HelpPage } from "../pages/Help";
import { TourProvider } from "../tour/Tour";
import { STEPS, sectionsFor, stepsFor } from "../tour/steps";
import { SEEDED, mockApi, renderWith, synthMe } from "./helpers";

const ids = (profile: string) => stepsFor(SEEDED[profile]).map((s) => s.id);

describe("pasos del recorrido según el perfil", () => {
  test("Analista: operaciones, evaluación, alertas con triaje y notificaciones, clasificar e historial", () => {
    expect(ids("Analista")).toEqual([
      "menu", "soc", "sensor-read", "evaluation", "alerts", "triage", "notifications", "classify", "history", "status", "help",
    ]);
    expect(stepsFor(SEEDED.Analista).find((s) => s.id === "alerts")?.body).toMatch(/Crítica/);
  });

  test("Auditor: lee el panel y las alertas, sin triaje, y ve la auditoría", () => {
    const steps = ids("Auditor");
    expect(steps.slice(0, 5)).toEqual(["menu", "soc", "sensor-read", "evaluation", "alerts"]);
    for (const hidden of ["triage", "notifications", "classify", "sensor-control", "users", "settings"])
      expect(steps).not.toContain(hidden);
    expect(steps).toContain("audit");
  });

  test("Administrador: controla el sensor y ve usuarios, perfiles, configuración, modelos, estado y auditoría", () => {
    const steps = ids("Administrador");
    for (const id of ["soc", "sensor-control", "alerts", "triage", "classify", "history", "users", "profiles",
      "settings", "models", "status", "audit"])
      expect(steps).toContain(id);
    expect(steps).not.toContain("sensor-read");
    expect(steps).not.toContain("requests");
    expect(stepsFor(SEEDED.Administrador).find((s) => s.id === "settings")?.body).toMatch(/notificaciones/);
    expect(stepsFor(SEEDED.Administrador, "administracion").every((s) => s.section === "administracion")).toBe(true);
  });

  test("cada paso tiene título, una o dos oraciones y al menos un elemento a resaltar", () => {
    for (const s of STEPS) {
      expect(s.title.length).toBeGreaterThan(3);
      expect((s.body.match(/[.!?](\s|$)/g) ?? []).length).toBeLessThanOrEqual(2);
      expect(s.targets.length).toBeGreaterThan(0);
    }
  });
});

/** Every element the steps point at, on every screen (jsdom has no layout: give them a size). */
function Targets() {
  const all = [...new Set(STEPS.flatMap((s) => s.targets))];
  return (
    <div>
      {all.map((t) => (
        <span key={t} data-tour={t}>
          {t}
        </span>
      ))}
    </div>
  );
}

function renderTour(path = "/panel") {
  return renderWith(
    <TourProvider>
      <Routes>
        <Route path="/ayuda" element={<><HelpPage /><Targets /></>} />
        <Route path="*" element={<Targets />} />
      </Routes>
    </TourProvider>,
    { path },
  );
}

const realRect = HTMLElement.prototype.getBoundingClientRect;
beforeEach(() => {
  sessionStorage.clear();
  HTMLElement.prototype.getBoundingClientRect = function () {
    return { top: 40, left: 20, width: 120, height: 24, right: 140, bottom: 64, x: 20, y: 40, toJSON: () => ({}) } as DOMRect;
  };
});
afterEach(() => {
  HTMLElement.prototype.getBoundingClientRect = realRect;
});

function tourApi(me: object) {
  let current = me as Record<string, unknown>;
  return mockApi({
    "GET /api/auth/me": () => ({ body: current }),
    "PUT /api/auth/me/tour": (_u: URL, init: { body: unknown }) => {
      current = { ...current, tour_completed: (init.body as { completed: boolean }).completed };
      return { body: current };
    },
  });
}

describe("bienvenida y recorrido", () => {
  test("primer ingreso: la bienvenida explica qué es RisQit; «Más tarde» la cierra sin marcarlo", async () => {
    const calls = tourApi({ ...synthMe("Auditor"), tour_completed: false });
    const user = userEvent.setup();
    renderTour();
    const dialog = await screen.findByRole("dialog", { name: "Te damos la bienvenida a RisQit" });
    expect(within(dialog).getByText(/sistema de detección de intrusiones de red/)).toBeTruthy();
    expect(within(dialog).getByText(/No vigila una red real/)).toBeTruthy();
    await user.click(within(dialog).getByRole("button", { name: "Más tarde" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
    expect(sessionStorage.getItem("risqit.recorridoPospuesto")).toBe("1");
  });

  test("recorrido completo del Auditor: paso a paso con Anterior y Siguiente; Terminar lo marca como hecho", async () => {
    const calls = tourApi({ ...synthMe("Auditor"), tour_completed: false });
    const user = userEvent.setup();
    renderTour();
    await user.click(await screen.findByRole("button", { name: "Hacer el recorrido" }));
    const total = stepsFor(SEEDED.Auditor).length;
    let tip = await screen.findByRole("dialog", { name: "El menú" });
    expect(within(tip).getByText(`Paso 1 de ${total}`, { exact: false })).toBeTruthy();
    expect((within(tip).getByRole("button", { name: "Anterior" }) as HTMLButtonElement).disabled).toBe(true);
    await user.click(within(tip).getByRole("button", { name: "Siguiente" }));
    tip = await screen.findByRole("dialog", { name: "Panel de operaciones" });
    expect(document.querySelector(".tour-spotlight")).toBeTruthy(); // the element is highlighted
    await user.click(within(tip).getByRole("button", { name: "Anterior" }));
    tip = await screen.findByRole("dialog", { name: "El menú" });
    for (let i = 1; i < total; i++) {
      await user.click(within(tip).getByRole("button", { name: "Siguiente" }));
      tip = await screen.findByRole("dialog", { name: stepsFor(SEEDED.Auditor)[i].title });
      expect(within(tip).getByText(`Paso ${i + 1} de ${total}`, { exact: false })).toBeTruthy();
    }
    await user.click(within(tip).getByRole("button", { name: "Terminar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ completed: true });
  });

  test("«Saltar» (o Escape) también lo marca como hecho", async () => {
    const calls = tourApi({ ...synthMe("Analista"), tour_completed: false });
    const user = userEvent.setup();
    renderTour();
    await user.click(await screen.findByRole("button", { name: "Hacer el recorrido" }));
    await screen.findByRole("dialog", { name: "El menú" });
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ completed: true });
  });

  test("no aparece si ya lo hizo ni mientras tiene que elegir su contraseña", async () => {
    tourApi({ ...synthMe("Auditor"), tour_completed: true });
    const first = renderTour();
    await screen.findAllByText("sidebar");
    expect(screen.queryByRole("dialog")).toBeNull();
    first.unmount();
    tourApi({ ...synthMe("Auditor"), tour_completed: false, must_change_password: true });
    renderTour();
    await screen.findAllByText("sidebar");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("Ayuda", () => {
  test("la guía muestra las secciones del perfil y «Ver recorrido de nuevo» lo reinicia", async () => {
    const calls = tourApi({ ...synthMe("Auditor"), tour_completed: true });
    const user = userEvent.setup();
    renderTour("/ayuda");
    expect(await screen.findByRole("heading", { name: "Operaciones" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Evaluación de modelos" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Triaje" })).toBeNull();
    expect(screen.getAllByRole("img").length).toBe(sectionsFor(SEEDED.Auditor).length); // one illustration each
    await user.click(screen.getByRole("button", { name: /Ver recorrido de nuevo/ }));
    await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ completed: false }));
    expect(await screen.findByRole("dialog", { name: "El menú" })).toBeTruthy();
  });

  test("«Recorrer esta sección» muestra solo esa sección y no cambia la marca", async () => {
    const calls = tourApi({ ...synthMe("Auditor"), tour_completed: true });
    const user = userEvent.setup();
    renderTour("/ayuda");
    const panel = (await screen.findByRole("heading", { name: "Operaciones" })).closest("section")!;
    await user.click(within(panel).getByRole("button", { name: "Recorrer esta sección" }));
    const tip = await screen.findByRole("dialog", { name: "Panel de operaciones" });
    expect(within(tip).getByText("Paso 1 de 3", { exact: false })).toBeTruthy();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });
});
