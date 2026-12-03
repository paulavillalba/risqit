// 03/12/2026 corrections: login with username or email and the new tagline, the guide's own
// visual identity (tour, welcome, Ayuda), the "completá tu nombre" dialog for migrated accounts
// and the animated background of the public screens. Users and texts are synthetic.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import { HelpPage } from "../pages/Help";
import { LoginPage, RegisterPage, TAGLINE } from "../pages/Login";
import { TourProvider } from "../tour/Tour";
import { mockApi, renderWith, reply, synthMe } from "./helpers";

const anonymous = {
  "GET /api/auth/me": reply(401, { detail: "Tenés que iniciar sesión." }),
  "GET /api/auth/registration": { mode: "con_aprobacion", google: false },
};

describe("pantallas públicas", () => {
  test("el inicio de sesión acepta usuario o correo y describe la plataforma sin «híbrida»", async () => {
    const calls = mockApi({ ...anonymous, "POST /api/auth/login": reply(401, { detail: "Usuario o contraseña incorrectos." }) });
    const user = userEvent.setup();
    renderWith(<LoginPage />, { path: "/login" });
    const id = await screen.findByLabelText("Usuario o correo");
    expect(screen.getByText(TAGLINE)).toBeTruthy();
    expect(TAGLINE).toMatch(/clasificadores clásicos y cuánticos simulados/);
    expect(document.body.textContent).not.toMatch(/híbrid/i);
    await user.type(id, "ana@ejemplo.test");
    await user.type(screen.getByLabelText("Contraseña"), "una-contrasena-sintetica");
    await user.click(screen.getByRole("button", { name: "Iniciar sesión" }));
    // the same generic message, whichever identifier was used
    expect(await screen.findByText("Usuario o contraseña incorrectos.")).toBeTruthy();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      username: "ana@ejemplo.test",
      password: "una-contrasena-sintetica",
    });
  });

  test("el fondo animado es decorativo y está detrás de la tarjeta en todas las pantallas públicas", async () => {
    mockApi(anonymous);
    const { unmount } = renderWith(<LoginPage />, { path: "/login" });
    await screen.findByLabelText("Usuario o correo");
    let bg = screen.getByTestId("fondo-animado");
    expect(bg.tagName).toBe("CANVAS");
    expect(bg.getAttribute("aria-hidden")).toBe("true");
    expect(bg.className).toBe("auth-background");
    unmount();
    renderWith(<RegisterPage />, { path: "/registro" });
    await screen.findByLabelText("Nombre(s)");
    bg = screen.getByTestId("fondo-animado");
    expect(bg.getAttribute("aria-hidden")).toBe("true");
  });
});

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

describe("identidad visual de la guía", () => {
  test("la bienvenida y cada paso llevan el marco con degradé, la insignia «Guía» y una ilustración", async () => {
    mockApi({
      "GET /api/auth/me": { ...synthMe("Lector"), tour_completed: false },
      "PUT /api/auth/me/tour": { ...synthMe("Lector"), tour_completed: true },
    });
    const user = userEvent.setup();
    renderWith(
      <TourProvider>
        <span data-tour="sidebar">menú</span>
      </TourProvider>,
      { path: "/panel" },
    );
    const welcome = await screen.findByRole("dialog", { name: "Te damos la bienvenida a RisQit" });
    expect(welcome.className).toContain("guide-frame");
    expect(within(welcome).getByText("Guía")).toBeTruthy();
    await user.click(within(welcome).getByRole("button", { name: "Hacer el recorrido" }));
    const tip = await screen.findByRole("dialog", { name: "El menú" });
    expect(tip.className).toContain("guide-frame");
    expect(within(tip).getByText("Guía").className).toBe("guide-badge");
    // a small illustration per step, hidden from assistive technology
    const art = tip.querySelector("svg.tour-art");
    expect(art?.getAttribute("aria-hidden")).toBe("true");
    expect(tip.querySelector(".tour-progress .dot.current")).toBeTruthy();
  });

  test("la cabecera de Ayuda comparte la identidad", async () => {
    mockApi({ "GET /api/auth/me": { ...synthMe("Lector"), tour_completed: true } });
    renderWith(<HelpPage />, { path: "/ayuda" });
    const heading = await screen.findByRole("heading", { name: "Ayuda", level: 1 });
    const hero = heading.closest(".guide-hero");
    expect(hero).toBeTruthy();
    expect(within(hero as HTMLElement).getByText("Guía")).toBeTruthy();
  });
});

describe("cuentas sin nombre (migradas)", () => {
  test("piden nombre y apellido antes de la bienvenida y no se puede cerrar sin guardarlos", async () => {
    let me: Record<string, unknown> = {
      ...synthMe("Lector"),
      given_names: "Ana",
      surnames: null,
      name_missing: true,
      tour_completed: false,
    };
    const calls = mockApi({
      "GET /api/auth/me": () => ({ body: me }),
      "PATCH /api/auth/me": (_u: URL, init: { body: unknown }) => {
        me = { ...me, ...(init.body as object), name_missing: false };
        return { body: me };
      },
    });
    const user = userEvent.setup();
    renderWith(<TourProvider>contenido</TourProvider>, { path: "/panel" });
    const dialog = await screen.findByRole("dialog", { name: "Completá tu nombre" });
    expect(screen.queryByRole("dialog", { name: "Te damos la bienvenida a RisQit" })).toBeNull();
    expect((within(dialog).getByLabelText("Nombre(s)") as HTMLInputElement).value).toBe("Ana");
    const save = within(dialog).getByRole("button", { name: "Guardar" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog", { name: "Completá tu nombre" })).toBeTruthy();
    await user.type(within(dialog).getByLabelText("Apellido(s)"), "Sintética");
    await user.click(save);
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ given_names: "Ana", surnames: "Sintética" }));
    // then the welcome, as on any first login
    expect(await screen.findByRole("dialog", { name: "Te damos la bienvenida a RisQit" })).toBeTruthy();
  });
});
