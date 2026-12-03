// Contract 3.2.0: the guided tour (steps per profile, welcome, completion, Ayuda) and the
// "Continuar con Google" pieces of the login. Users, identities and texts are synthetic.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import { Route, Routes } from "react-router";
import { GoogleRegisterPage, LoginPage } from "../pages/Login";
import { HelpPage } from "../pages/Help";
import { TourProvider } from "../tour/Tour";
import { STEPS, sectionsFor, stepsFor } from "../tour/steps";
import { SEEDED, mockApi, renderWith, reply, synthMe } from "./helpers";

const ids = (profile: string) => stepsFor(SEEDED[profile]).map((s) => s.id);

describe("pasos del recorrido según el perfil", () => {
  test("Investigador: panel, referencia, conjuntos, entrenamientos con cupo, comparación, clasificar e historial", () => {
    expect(ids("Investigador")).toEqual([
      "menu", "panel-selector", "panel-reference", "panel-metrics", "datasets", "trainings", "comparison",
      "classify", "history", "help",
    ]);
    expect(stepsFor(SEEDED.Investigador).find((s) => s.id === "trainings")?.body).toMatch(/cupo/);
  });

  test("Lector: panel, selector y cómo leer las métricas (más lo que puede leer de los experimentos)", () => {
    const steps = ids("Lector");
    expect(steps.slice(0, 4)).toEqual(["menu", "panel-selector", "panel-reference", "panel-metrics"]);
    expect(steps).toContain("trainings-read");
    for (const hidden of ["datasets", "trainings", "classify", "history", "requests", "settings"])
      expect(steps).not.toContain(hidden);
    expect(sectionsFor(SEEDED.Lector).map((s) => s.id)).not.toContain("administracion");
  });

  test("Administrador: todo lo anterior más solicitudes, usuarios, perfiles, configuración, modelos, estado y auditoría", () => {
    const steps = ids("Administrador");
    for (const id of ["panel-selector", "datasets", "trainings", "classify", "history", "requests", "users", "profiles",
      "settings", "models", "status", "audit"])
      expect(steps).toContain(id);
    expect(steps).not.toContain("trainings-read");
    expect(stepsFor(SEEDED.Administrador).find((s) => s.id === "settings")?.body).toMatch(/registro de usuarios/);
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
    const calls = tourApi({ ...synthMe("Lector"), tour_completed: false });
    const user = userEvent.setup();
    renderTour();
    const dialog = await screen.findByRole("dialog", { name: "Te damos la bienvenida a RisQit" });
    expect(within(dialog).getByText(/plataforma de experimentación/)).toBeTruthy();
    expect(within(dialog).getByText(/No es un sistema de detección de intrusiones para producción/)).toBeTruthy();
    await user.click(within(dialog).getByRole("button", { name: "Más tarde" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
    expect(sessionStorage.getItem("risqit.recorridoPospuesto")).toBe("1");
  });

  test("recorrido completo del Lector: paso a paso con Anterior y Siguiente; Terminar lo marca como hecho", async () => {
    const calls = tourApi({ ...synthMe("Lector"), tour_completed: false });
    const user = userEvent.setup();
    renderTour();
    await user.click(await screen.findByRole("button", { name: "Hacer el recorrido" }));
    const total = stepsFor(SEEDED.Lector).length;
    let tip = await screen.findByRole("dialog", { name: "El menú" });
    expect(within(tip).getByText(`Paso 1 de ${total}`, { exact: false })).toBeTruthy();
    expect((within(tip).getByRole("button", { name: "Anterior" }) as HTMLButtonElement).disabled).toBe(true);
    await user.click(within(tip).getByRole("button", { name: "Siguiente" }));
    tip = await screen.findByRole("dialog", { name: "Elegí el experimento" });
    expect(document.querySelector(".tour-spotlight")).toBeTruthy(); // the element is highlighted
    await user.click(within(tip).getByRole("button", { name: "Anterior" }));
    tip = await screen.findByRole("dialog", { name: "El menú" });
    for (let i = 1; i < total; i++) {
      await user.click(within(tip).getByRole("button", { name: "Siguiente" }));
      tip = await screen.findByRole("dialog", { name: stepsFor(SEEDED.Lector)[i].title });
      expect(within(tip).getByText(`Paso ${i + 1} de ${total}`, { exact: false })).toBeTruthy();
    }
    await user.click(within(tip).getByRole("button", { name: "Terminar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ completed: true });
  });

  test("«Saltar» (o Escape) también lo marca como hecho", async () => {
    const calls = tourApi({ ...synthMe("Investigador"), tour_completed: false });
    const user = userEvent.setup();
    renderTour();
    await user.click(await screen.findByRole("button", { name: "Hacer el recorrido" }));
    await screen.findByRole("dialog", { name: "El menú" });
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ completed: true });
  });

  test("no aparece si ya lo hizo ni mientras tiene que elegir su contraseña", async () => {
    tourApi({ ...synthMe("Lector"), tour_completed: true });
    const first = renderTour();
    await screen.findAllByText("sidebar");
    expect(screen.queryByRole("dialog")).toBeNull();
    first.unmount();
    tourApi({ ...synthMe("Lector"), tour_completed: false, must_change_password: true });
    renderTour();
    await screen.findAllByText("sidebar");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("Ayuda", () => {
  test("la guía muestra las secciones del perfil y «Ver recorrido de nuevo» lo reinicia", async () => {
    const calls = tourApi({ ...synthMe("Lector"), tour_completed: true });
    const user = userEvent.setup();
    renderTour("/ayuda");
    expect(await screen.findByRole("heading", { name: "Panel" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Cómo leer las métricas" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Administración" })).toBeNull();
    expect(screen.getAllByRole("img").length).toBe(sectionsFor(SEEDED.Lector).length); // one illustration each
    await user.click(screen.getByRole("button", { name: /Ver recorrido de nuevo/ }));
    await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ completed: false }));
    expect(await screen.findByRole("dialog", { name: "El menú" })).toBeTruthy();
  });

  test("«Recorrer esta sección» muestra solo esa sección y no cambia la marca", async () => {
    const calls = tourApi({ ...synthMe("Lector"), tour_completed: true });
    const user = userEvent.setup();
    renderTour("/ayuda");
    const panel = (await screen.findByRole("heading", { name: "Panel" })).closest("section")!;
    await user.click(within(panel).getByRole("button", { name: "Recorrer esta sección" }));
    const tip = await screen.findByRole("dialog", { name: "Elegí el experimento" });
    expect(within(tip).getByText("Paso 1 de 3", { exact: false })).toBeTruthy();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });
});

describe("Continuar con Google", () => {
  const anonymous = { "GET /api/auth/me": reply(401, { detail: "Tenés que iniciar sesión." }) };

  test("el botón aparece solo si la instalación lo configuró", async () => {
    mockApi({ ...anonymous, "GET /api/auth/registration": { mode: "con_aprobacion", google: true } });
    const first = renderWith(<LoginPage />, { path: "/login" });
    const link = await screen.findByRole("link", { name: "Continuar con Google" });
    expect(link.getAttribute("href")).toBe("/api/auth/google/start");
    first.unmount();
    mockApi({ ...anonymous, "GET /api/auth/registration": { mode: "con_aprobacion", google: false } });
    renderWith(<LoginPage />, { path: "/login" });
    await screen.findByRole("link", { name: "Crear cuenta" });
    expect(screen.queryByRole("link", { name: "Continuar con Google" })).toBeNull();
  });

  test("la vuelta de Google explica el resultado; «vincular» pide la contraseña de la cuenta con ese correo", async () => {
    mockApi({
      ...anonymous,
      "GET /api/auth/registration": { mode: "con_aprobacion", google: true },
      "GET /api/auth/google/pending": { purpose: "vincular", email: "ana@ejemplo.test", full_name: null },
    });
    const first = renderWith(<LoginPage />, { path: "/login?google=vincular" });
    expect(await screen.findByText(/Iniciá sesión con tu usuario y tu contraseña/)).toBeTruthy();
    expect(screen.getByText("ana@ejemplo.test")).toBeTruthy();
    first.unmount();
    renderWith(<LoginPage />, { path: "/login?google=pendiente" });
    expect(await screen.findByText(/Tu cuenta está pendiente de aprobación/)).toBeTruthy();
  });

  test("cuenta nueva con Google: el nombre viene de Google (editable) y pide para qué la va a usar", async () => {
    const calls = mockApi({
      ...anonymous,
      "GET /api/auth/registration": { mode: "con_aprobacion", google: true },
      "GET /api/auth/google/pending": {
        purpose: "registro",
        email: "beto@ejemplo.test",
        full_name: "Beto Sintético",
        given_names: "Beto",
        surnames: "Sintético",
      },
      "POST /api/auth/google/register": reply(201, { state: "pendiente", message: "Recibimos tu solicitud." }),
    });
    const user = userEvent.setup();
    renderWith(<GoogleRegisterPage />, { path: "/registro/google" });
    expect(await screen.findByText("beto@ejemplo.test")).toBeTruthy();
    expect(screen.queryByLabelText("Contraseña")).toBeNull();
    const submit = screen.getByRole("button", { name: "Enviar solicitud" });
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByLabelText("Nombre(s)") as HTMLInputElement).value).toBe("Beto");
    const surnames = screen.getByLabelText("Apellido(s)") as HTMLInputElement;
    expect(surnames.value).toBe("Sintético");
    await user.clear(surnames);
    await user.type(surnames, "Sintético Ejemplo");
    await user.type(screen.getByLabelText("¿Para qué vas a usar la plataforma?"), "Un trabajo práctico (sintético).");
    await user.click(submit);
    expect(await screen.findByRole("heading", { name: "Solicitud enviada" })).toBeTruthy();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      reason: "Un trabajo práctico (sintético).",
      given_names: "Beto",
      surnames: "Sintético Ejemplo",
    });
  });
});
