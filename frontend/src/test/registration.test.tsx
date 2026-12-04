// Contracts 3.1.0 and 4.0.0: "Crear cuenta" (names, no username: RisQit assigns it), the
// pending login message, the Solicitudes tab with the proposed (editable) username, the
// registration mode in Configuración and the trainings filters. Users and texts are synthetic.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import { resetCommonPasswordsForTests } from "../components/password";
import { filterTrainings, ownersOf } from "../components/trainingFilters";
import { LoginPage, RegisterPage } from "../pages/Login";
import { SettingsPage } from "../pages/Settings";
import { UsersPage } from "../pages/Users";
import { mockApi, renderWith, reply, synthMe } from "./helpers";

const COMMON = "123456\npassword\n";
const PASSWORD = "frase-sintetica-larga-para-pruebas";
const REASON = "Comparar clasificadores en un trabajo práctico (sintético).";

beforeEach(() => resetCommonPasswordsForTests());

async function fillForm(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText("Nombre(s)"), "Ana Prueba");
  await user.type(screen.getByLabelText("Apellido(s)"), "Sintética Ejemplo");
  await user.type(screen.getByLabelText("Correo"), "ana@ejemplo.test");
  await user.type(screen.getByLabelText("Contraseña"), PASSWORD);
  await user.type(screen.getByLabelText("Repetí la contraseña nueva"), PASSWORD);
  await user.type(screen.getByLabelText("¿Para qué vas a usar la plataforma?"), REASON);
}

describe("crear cuenta", () => {
  test("con aprobación: completa el formulario con la lista de requisitos y queda pendiente", async () => {
    const calls = mockApi({
      "GET /common-passwords.txt": COMMON,
      "GET /api/auth/me": reply(401, { detail: "Tenés que iniciar sesión." }),
      "GET /api/auth/registration": { mode: "con_aprobacion" },
      "POST /api/auth/register": reply(201, {
        state: "pendiente",
        message: "Recibimos tu solicitud. Un administrador la va a revisar.",
      }),
    });
    const user = userEvent.setup();
    renderWith(<RegisterPage />, { path: "/registro" });
    expect(await screen.findByText(/Un administrador revisa cada solicitud/)).toBeTruthy();
    const submit = screen.getByRole("button", { name: "Enviar solicitud" });
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    // RisQit assigns the username: the form does not ask for one
    expect(screen.queryByLabelText(/Usuario/)).toBeNull();
    expect(screen.getByText(/Tu nombre de usuario lo asigna RisQit/)).toBeTruthy();
    // wide card in two columns (names and email | password and checklist)
    expect(screen.getByRole("region", { name: "Crear cuenta" }).className).toContain("wide");
    expect(document.querySelectorAll(".register-column").length).toBe(2);
    await fillForm(user);
    // the same live checklist as every new password
    const checks = screen.getByRole("list", { name: "Requisitos de la contraseña" });
    await waitFor(() => expect(within(checks).queryAllByText(/no cumple/).length).toBe(0));
    // without the username item (the person does not choose one) nor implementation details
    expect(within(checks).getAllByRole("listitem").map((li) => li.dataset.check)).toEqual(["length", "common", "match"]);
    expect(document.body.textContent).not.toMatch(/servidor/i);
    expect(screen.getByText(new RegExp(`${REASON.length} de 500 caracteres`))).toBeTruthy();
    await waitFor(() => expect((submit as HTMLButtonElement).disabled).toBe(false));
    await user.click(submit);
    expect(await screen.findByRole("heading", { name: "Solicitud enviada" })).toBeTruthy();
    expect(screen.getByText(/Recibimos tu solicitud/)).toBeTruthy();
    const sent = calls.find((c) => c.method === "POST" && c.path === "/api/auth/register");
    expect(sent?.body).toEqual({
      given_names: "Ana Prueba",
      surnames: "Sintética Ejemplo",
      email: "ana@ejemplo.test",
      password: PASSWORD,
      reason: REASON,
    });
    expect(screen.queryByText(/Tu usuario es/)).toBeNull(); // assigned on approval
  });

  test("abierto: la pantalla de éxito muestra el usuario asignado", async () => {
    mockApi({
      "GET /common-passwords.txt": COMMON,
      "GET /api/auth/me": reply(401, { detail: "x" }),
      "GET /api/auth/registration": { mode: "abierto" },
      "POST /api/auth/register": reply(201, {
        state: "activo",
        message: "Tu cuenta quedó activa con el usuario sinteticaa.",
        username: "sinteticaa",
      }),
    });
    const user = userEvent.setup();
    renderWith(<RegisterPage />, { path: "/registro" });
    const submit = await screen.findByRole("button", { name: "Crear cuenta" });
    await fillForm(user);
    await waitFor(() => expect((submit as HTMLButtonElement).disabled).toBe(false));
    await user.click(submit);
    expect(await screen.findByRole("heading", { name: "Cuenta creada" })).toBeTruthy();
    const assigned = screen.getByText(/Tu usuario es/);
    expect(assigned.textContent).toContain("sinteticaa");
    expect(assigned.textContent).toContain("con ese usuario o con tu correo");
  });

  test("el motivo es obligatorio y tiene un máximo", async () => {
    mockApi({
      "GET /common-passwords.txt": COMMON,
      "GET /api/auth/me": reply(401, { detail: "x" }),
      "GET /api/auth/registration": { mode: "abierto" },
    });
    const user = userEvent.setup();
    renderWith(<RegisterPage />, { path: "/registro" });
    const submit = await screen.findByRole("button", { name: "Crear cuenta" });
    expect(screen.getByText(/queda activa apenas la creás/)).toBeTruthy();
    await fillForm(user);
    await waitFor(() => expect((submit as HTMLButtonElement).disabled).toBe(false));
    const reason = screen.getByLabelText("¿Para qué vas a usar la plataforma?");
    await user.clear(reason);
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    await user.click(reason);
    await user.paste("x".repeat(501));
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/501 de 500 caracteres/).className).toContain("error-text");
  });

  test("una contraseña igual al usuario asignado se informa junto al campo", async () => {
    const message = "La contraseña no puede ser igual a tu nombre de usuario.";
    mockApi({
      "GET /common-passwords.txt": COMMON,
      "GET /api/auth/me": reply(401, { detail: "x" }),
      "GET /api/auth/registration": { mode: "con_aprobacion" },
      "POST /api/auth/register": reply(422, { detail: message }),
    });
    const user = userEvent.setup();
    renderWith(<RegisterPage />, { path: "/registro" });
    const submit = await screen.findByRole("button", { name: "Enviar solicitud" });
    await fillForm(user);
    await waitFor(() => expect((submit as HTMLButtonElement).disabled).toBe(false));
    await user.click(submit);
    const error = await screen.findByText(message);
    const field = screen.getByLabelText("Contraseña");
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(field.getAttribute("aria-describedby")).toContain(error.id);
    await user.type(field, "x"); // correcting it hides the error
    expect(screen.queryByText(message)).toBeNull();
  });

  test("muestra el error del servicio (correo en uso)", async () => {
    mockApi({
      "GET /common-passwords.txt": COMMON,
      "GET /api/auth/me": reply(401, { detail: "x" }),
      "GET /api/auth/registration": { mode: "con_aprobacion" },
      "POST /api/auth/register": reply(409, { detail: "Ese correo ya está registrado (sintético)." }),
    });
    const user = userEvent.setup();
    renderWith(<RegisterPage />, { path: "/registro" });
    await screen.findByRole("button", { name: "Enviar solicitud" });
    await fillForm(user);
    const submit = screen.getByRole("button", { name: "Enviar solicitud" });
    await waitFor(() => expect((submit as HTMLButtonElement).disabled).toBe(false));
    await user.click(submit);
    expect(await screen.findByText("Ese correo ya está registrado (sintético).")).toBeTruthy();
  });

  test("cerrado: no hay formulario", async () => {
    mockApi({
      "GET /api/auth/me": reply(401, { detail: "x" }),
      "GET /api/auth/registration": { mode: "cerrado" },
    });
    renderWith(<RegisterPage />, { path: "/registro" });
    expect(await screen.findByText(/El registro de cuentas está cerrado/)).toBeTruthy();
    expect(screen.queryByLabelText("¿Para qué vas a usar la plataforma?")).toBeNull();
  });
});

describe("inicio de sesión", () => {
  test("«Crear cuenta» aparece salvo con el registro cerrado", async () => {
    mockApi({ "GET /api/auth/me": reply(401, { detail: "x" }), "GET /api/auth/registration": { mode: "con_aprobacion" } });
    const { unmount } = renderWith(<LoginPage />, { path: "/login" });
    expect(await screen.findByRole("link", { name: "Crear cuenta" })).toBeTruthy();
    unmount();
    mockApi({ "GET /api/auth/me": reply(401, { detail: "x" }), "GET /api/auth/registration": { mode: "cerrado" } });
    renderWith(<LoginPage />, { path: "/login" });
    await screen.findByRole("button", { name: "Iniciar sesión" });
    await waitFor(() => expect(screen.queryByRole("link", { name: "Crear cuenta" })).toBeNull());
  });

  test("cuenta pendiente: el mensaje propio, no el genérico", async () => {
    mockApi({
      "GET /api/auth/me": reply(401, { detail: "x" }),
      "GET /api/auth/registration": { mode: "con_aprobacion" },
      "POST /api/auth/login": reply(403, { detail: "Tu cuenta está pendiente de aprobación.", code: "cuenta_pendiente" }),
    });
    const user = userEvent.setup();
    renderWith(<LoginPage />, { path: "/login" });
    await user.type(await screen.findByLabelText("Usuario o correo"), "ana@ejemplo.test");
    await user.type(screen.getByLabelText("Contraseña"), PASSWORD);
    await user.click(screen.getByRole("button", { name: "Iniciar sesión" }));
    expect(await screen.findByText(/Tu cuenta está pendiente de aprobación\./)).toBeTruthy();
    expect(screen.queryByText(/Después de 5 intentos fallidos/)).toBeNull();
  });
});

const PENDING = {
  id: 9, username: "sinteticaa", full_name: "Ana Prueba Sintética Ejemplo", given_names: "Ana Prueba",
  surnames: "Sintética Ejemplo", email: "ana@ejemplo.test", active: false,
  profile: { id: 2, name: "Investigador", active: true }, locked_until: null, created_at: "2026-12-02T12:00:00Z",
  last_login_at: null, must_change_password: false, state: "pendiente", registration_reason: REASON,
  rejection_reason: null,
};
const ADMIN_ROW = {
  ...PENDING, id: 1, username: "synthetic-admin", full_name: "Admin Sintético", given_names: "Admin",
  surnames: "Sintético", active: true, state: "activo",
  registration_reason: null, profile: { id: 1, name: "Administrador", active: true },
};
const PROFILES = [
  { id: 1, name: "Administrador", description: null, active: true, permissions: [], user_count: 1, created_at: "2026-12-01T00:00:00Z" },
  { id: 2, name: "Investigador", description: null, active: true, permissions: [], user_count: 1, created_at: "2026-12-01T00:00:00Z" },
  { id: 3, name: "Lector", description: null, active: true, permissions: [], user_count: 0, created_at: "2026-12-01T00:00:00Z" },
];

describe("solicitudes", () => {
  test("pestaña con el conteo; aprobar con Investigador y el usuario propuesto, que se puede cambiar", async () => {
    let state = "pendiente";
    const TAKEN = new Set(["synthetic-admin", "sinteticaa"]);
    const calls = mockApi({
      "GET /api/auth/me": synthMe("Administrador"),
      "GET /api/users": () => ({ body: [ADMIN_ROW, { ...PENDING, state, active: state === "activo" }] }),
      "GET /api/profiles": PROFILES,
      // the rule's proposal for this person (their own reserved name does not count)
      "GET /api/users/username-suggestion": (url: URL) => {
        expect(url.searchParams.get("exclude_id")).toBe("9");
        return { body: { username: "sinteticaa" } };
      },
      "GET /api/users/username-check": (url: URL) => {
        const name = url.searchParams.get("username")!;
        // "sinteticaa" is reserved by applicant 9 itself
        const taken = TAKEN.has(name) && !(name === "sinteticaa" && url.searchParams.get("exclude_id") === "9");
        return {
          body: { username: name, ok: !taken, message: taken ? "Ese nombre de usuario ya está en uso." : null },
        };
      },
      "POST /api/users/9/approve": (_url: URL, init: { body: unknown }) => {
        state = "activo";
        const username = (init.body as { username: string }).username;
        return { body: { ...PENDING, username, state: "activo", active: true } };
      },
    });
    const user = userEvent.setup();
    renderWith(<UsersPage />, { path: "/admin/usuarios?pestana=solicitudes" });
    const tab = await screen.findByRole("tab", { name: /Solicitudes/ });
    expect(tab.getAttribute("aria-selected")).toBe("true");
    await waitFor(() => expect(tab.textContent).toContain("1 pendientes"));
    const table = await screen.findByRole("table");
    expect(within(table).getByText(REASON)).toBeTruthy();
    expect(within(table).queryByText("synthetic-admin")).toBeNull(); // only pending accounts here
    await user.click(within(table).getByRole("button", { name: "Aprobar" }));
    const profile = await screen.findByLabelText("Perfil");
    expect((profile as HTMLSelectElement).selectedOptions[0].textContent).toBe("Investigador");
    const dialog = screen.getByRole("dialog");
    const approve = within(dialog).getByRole("button", { name: "Aprobar" }) as HTMLButtonElement;
    const name = within(dialog).getByLabelText("Nombre de usuario") as HTMLInputElement;
    await waitFor(() => expect(name.value).toBe("sinteticaa"));
    await waitFor(() => expect(within(dialog).getByText("Disponible.")).toBeTruthy());
    await waitFor(() => expect(approve.disabled).toBe(false));
    // a taken name is refused next to the field, live
    await user.clear(name);
    await user.type(name, "synthetic-admin");
    expect(await within(dialog).findByText("Ese nombre de usuario ya está en uso.")).toBeTruthy();
    expect(approve.disabled).toBe(true);
    // an invalid one too, without asking the server
    await user.clear(name);
    await user.type(name, "a!");
    expect(within(dialog).getByText(/3 a 50 caracteres/)).toBeTruthy();
    expect(approve.disabled).toBe(true);
    await user.clear(name);
    await user.type(name, "ana.sintetica");
    await waitFor(() => expect(approve.disabled).toBe(false));
    await user.click(approve);
    expect(await screen.findByText(/quedó aprobado con el usuario ana.sintetica y el perfil Investigador/)).toBeTruthy();
    expect(calls.find((c) => c.path === "/api/users/9/approve")?.body).toEqual({
      profile_id: 2,
      username: "ana.sintetica",
    });
    await waitFor(() => expect(screen.getByText("No hay solicitudes pendientes.")).toBeTruthy());
  });

  test("rechazar con motivo opcional", async () => {
    const calls = mockApi({
      "GET /api/auth/me": synthMe("Administrador"),
      "GET /api/users": [ADMIN_ROW, PENDING],
      "GET /api/profiles": PROFILES,
      "POST /api/users/9/reject": { ...PENDING, state: "rechazado", rejection_reason: "Sin datos." },
    });
    const user = userEvent.setup();
    renderWith(<UsersPage />, { path: "/admin/usuarios?pestana=solicitudes" });
    await user.click(await screen.findByRole("button", { name: "Rechazar" }));
    await user.type(await screen.findByLabelText("Motivo (opcional)"), "Sin datos.");
    const dialog = screen.getByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Rechazar" }));
    expect(await screen.findByText(/quedó rechazada/)).toBeTruthy();
    expect(calls.find((c) => c.path === "/api/users/9/reject")?.body).toEqual({ reason: "Sin datos." });
  });
});

test("configuración: el registro de usuarios se elige entre tres modos", async () => {
  const calls = mockApi({
    "GET /api/auth/me": { ...synthMe("Administrador"), email: "admin@ejemplo.test" },
    "GET /api/config/mail": { mode: "mailpit", server: "x", sender: "x", configured: true, problem: null, mailpit_ui: null },
    "GET /api/config/settings": [
      { key: "registro_usuarios", value: "con_aprobacion", description: "Registro de usuarios" },
    ],
    "PUT /api/config/settings": { key: "registro_usuarios", value: "cerrado", description: "Registro de usuarios" },
  });
  const user = userEvent.setup();
  renderWith(<SettingsPage />, { path: "/admin/configuracion" });
  expect(await screen.findByText("Con aprobación")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: /Acciones de «Registro de usuarios»/ }));
  await user.click(await screen.findByRole("menuitem", { name: "Editar" }));
  await user.click(await screen.findByRole("radio", { name: /Cerrado/ }));
  await user.click(screen.getByRole("button", { name: "Guardar" }));
  expect(await screen.findByText("El registro de usuarios quedó «Cerrado».")).toBeTruthy();
  expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ key: "registro_usuarios", value: "cerrado" });
});

test("filtros de entrenamientos: nombre sin distinguir mayúsculas y dueño", () => {
  const rows = [
    { id: 1, name: "Kernel 50%", user: "synthetic-beto", user_id: 3 },
    { id: 2, name: "Árboles", user: "synthetic-ana", user_id: 2 },
    { id: 3, name: "kernel   5%", user: "synthetic-ana", user_id: 2 },
  ];
  expect(filterTrainings(rows, { q: "KERNEL", owner: "" }).map((r) => r.id)).toEqual([1, 3]);
  expect(filterTrainings(rows, { q: " kernel ", owner: "2" }).map((r) => r.id)).toEqual([3]);
  expect(filterTrainings(rows, { q: "", owner: "" }).map((r) => r.id)).toEqual([1, 2, 3]);
  expect(ownersOf(rows)).toEqual([
    { id: 2, name: "synthetic-ana" },
    { id: 3, name: "synthetic-beto" },
  ]);
});
