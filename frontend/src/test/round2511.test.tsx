// Testing round of 25/11: lockout notice and error hiding on the login screen, Desbloquear in
// Usuarios, row menus as popovers in a portal, and the batch template/example downloads.
// All data are synthetic, except the committed example files (real test flows, docs/ejemplos/).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { placeMenu } from "../components/overlays";
import { ClassifyPage } from "../pages/Classify";
import { LOCKOUT_HINT, LoginPage } from "../pages/Login";
import { UsersPage } from "../pages/Users";
import { mockApi, renderWith, reply, synthMe } from "./helpers";
import docsErrors from "../../../docs/ejemplos/lote_con_errores.csv?raw";
import docsManual from "../../../docs/ejemplos/fila_manual.csv?raw";
import docsValid from "../../../docs/ejemplos/lote_binario_valido.csv?raw";
import publicErrors from "../../public/ejemplos/lote_con_errores.csv?raw";
import publicManual from "../../public/ejemplos/fila_manual.csv?raw";
import publicValid from "../../public/ejemplos/lote_binario_valido.csv?raw";

beforeEach(() => localStorage.clear());

const FAIL = reply(401, { detail: "Usuario o contraseña incorrectos." });

test("inicio de sesión: el aviso de bloqueo aparece tras un intento fallido y queda; editar oculta el error", async () => {
  const calls = mockApi({ "GET /api/auth/me": reply(401, { detail: "Tenés que iniciar sesión." }), "POST /api/auth/login": FAIL });
  const { unmount } = renderWith(<LoginPage />, { path: "/login" });
  const user = await screen.findByLabelText("Usuario o correo");
  expect(screen.queryByText(LOCKOUT_HINT)).toBeNull(); // nothing failed yet in this browser
  await userEvent.type(user, "synthetic-nadie");
  await userEvent.type(screen.getByLabelText("Contraseña"), "una-contrasena-mala");
  await userEvent.click(screen.getByRole("button", { name: "Iniciar sesión" }));
  expect(await screen.findByText("Usuario o contraseña incorrectos.")).toBeTruthy();
  expect(screen.getByText(LOCKOUT_HINT)).toBeTruthy();
  // Editing either field hides the error; the lockout notice stays.
  await userEvent.type(user, "x");
  expect(screen.queryByText("Usuario o contraseña incorrectos.")).toBeNull();
  expect(screen.getByText(LOCKOUT_HINT)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Iniciar sesión" }));
  expect(await screen.findByText("Usuario o contraseña incorrectos.")).toBeTruthy(); // shown again
  await userEvent.type(screen.getByLabelText("Contraseña"), "z");
  expect(screen.queryByText("Usuario o contraseña incorrectos.")).toBeNull();
  expect(calls.filter((c) => c.path === "/api/auth/login")).toHaveLength(2);
  // Same text in a new visit from this browser, whatever the account.
  unmount();
  renderWith(<LoginPage />, { path: "/login" });
  expect(await screen.findByText(LOCKOUT_HINT)).toBeTruthy();
});

const userRow = (over: object) => ({
  id: 2, username: "synthetic-ana", full_name: null, email: "ana@ejemplo.test", active: true, must_change_password: false,
  profile: { id: 2, name: "Investigador", active: true }, locked_until: null, created_at: "2026-11-20T10:00:00Z", last_login_at: null, ...over,
});

test("usuarios: «Desbloquear» solo en cuentas bloqueadas, con confirmación", async () => {
  const lockedUntil = new Date(Date.now() + 10 * 60_000).toISOString();
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Administrador"),
    "GET /api/users": [userRow({}), userRow({ id: 3, username: "synthetic-bloqueado", locked_until: lockedUntil })],
    "GET /api/profiles": [],
    "POST /api/users/3/unlock": userRow({ id: 3, username: "synthetic-bloqueado" }),
  });
  renderWith(<UsersPage />);
  await userEvent.click(await screen.findByRole("button", { name: "Acciones de synthetic-ana" }));
  expect(screen.queryByRole("menuitem", { name: "Desbloquear" })).toBeNull();
  await userEvent.keyboard("{Escape}");
  await userEvent.click(screen.getByRole("button", { name: "Acciones de synthetic-bloqueado" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Desbloquear" }));
  const dialog = screen.getByRole("alertdialog", { name: "¿Desbloquear a synthetic-bloqueado?" });
  expect(calls.some((c) => c.path.endsWith("/unlock"))).toBe(false);
  await userEvent.click(within(dialog).getByRole("button", { name: "Desbloquear" }));
  expect(await screen.findByText("synthetic-bloqueado quedó desbloqueado.")).toBeTruthy();
  expect(calls.filter((c) => c.method === "POST" && c.path === "/api/users/3/unlock")).toHaveLength(1);
});

test("menú ⋯: popover en un portal fuera de la tabla, Escape y clic afuera lo cierran, flechas lo recorren", async () => {
  mockApi({ "GET /api/auth/me": synthMe("Administrador"), "GET /api/users": [userRow({})], "GET /api/profiles": [] });
  renderWith(<UsersPage />);
  const trigger = await screen.findByRole("button", { name: "Acciones de synthetic-ana" });
  await userEvent.click(trigger);
  const menu = screen.getByRole("menu", { name: "Acciones de synthetic-ana" });
  expect(menu.parentElement).toBe(document.body); // not inside .table-wrap
  expect(screen.getByRole("table").contains(menu)).toBe(false);
  expect(menu.className).toContain("menu-floating");
  const items = within(menu).getAllByRole("menuitem");
  expect(document.activeElement).toBe(items[0]);
  await userEvent.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(items[1]);
  await userEvent.keyboard("{End}");
  expect(document.activeElement).toBe(items[items.length - 1]);
  await userEvent.keyboard("{Home}");
  expect(document.activeElement).toBe(items[0]);
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("menu")).toBeNull();
  expect(document.activeElement).toBe(trigger);
  await userEvent.click(trigger);
  expect(screen.getByRole("menu")).toBeTruthy();
  await userEvent.click(document.body);
  await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
});

test("menú ⋯: se abre hacia arriba cuando no hay lugar abajo y nunca sale de la ventana", () => {
  const viewport = { width: 1000, height: 800 };
  const menu = { width: 220, height: 200 };
  const near = (top: number) => ({ top, bottom: top + 34, left: 900, right: 934 });
  const below = placeMenu(near(100), menu, viewport, "right");
  expect(below).toEqual({ placement: "below", top: 140, left: 714 });
  const above = placeMenu(near(700), menu, viewport, "right");
  expect(above.placement).toBe("above");
  expect(above.top).toBe(700 - 6 - 200);
  const left = placeMenu({ top: 100, bottom: 134, left: 900, right: 934 }, menu, viewport, "left");
  expect(left.left).toBe(1000 - 220 - 6); // clamped inside the window
});

test("lote CSV: la plantilla trae el encabezado de los modelos activos y el ejemplo es el archivo de docs/ejemplos", async () => {
  const features = ["Flow Duration", "Total Fwd Packets", "Flow Bytes/s"];
  mockApi({
    "GET /api/auth/me": synthMe("Investigador"),
    "GET /api/test-flows": { items: [], total: 0, page: 1, page_size: 10 },
    "GET /api/config/settings": [],
    "GET /api/classify/attributes": { task: "binaria", features },
  });
  const blobs: Blob[] = [];
  URL.createObjectURL = vi.fn((b: Blob) => (blobs.push(b), "blob:synthetic"));
  URL.revokeObjectURL = vi.fn();
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  renderWith(<ClassifyPage />);
  await userEvent.click(await screen.findByRole("tab", { name: "Lote CSV" }));
  const template = await screen.findByRole("button", { name: "Descargar plantilla" });
  await waitFor(() => expect(template.hasAttribute("disabled")).toBe(false));
  await userEvent.click(template);
  expect(click).toHaveBeenCalled();
  expect(await blobs[0].text()).toBe("Flow Duration,Total Fwd Packets,Flow Bytes/s\n");
  const example = screen.getByRole("link", { name: "Descargar ejemplo" });
  expect(example.getAttribute("href")).toBe("/ejemplos/lote_binario_valido.csv");
  click.mockRestore();
});

test("los ejemplos que sirve la interfaz son los mismos de docs/ejemplos", () => {
  expect(publicValid).toBe(docsValid);
  expect(publicErrors).toBe(docsErrors);
  expect(publicManual).toBe(docsManual);
  const [header, ...rows] = docsValid.trim().split("\n");
  expect(header.split(",")).toHaveLength(68);
  expect(rows).toHaveLength(20);
  expect(header).not.toMatch(/label|etiqueta|family/i);
  expect(docsManual.trim().split("\n")).toHaveLength(2);
});

test("mi cuenta: el correo propio se puede cambiar pero no borrar; sin correo, el resto se edita igual", async () => {
  const { AccountPage } = await import("../pages/Account");
  const withEmail = { ...synthMe("Investigador"), email: "yo@ejemplo.test" };
  const calls = mockApi({
    "GET /api/auth/me": withEmail,
    "PATCH /api/auth/me": (_u: URL, init: { body: unknown }) => ({ body: { ...withEmail, ...(init.body as object) } }),
  });
  const { unmount } = renderWith(<AccountPage />);
  const email = (await screen.findByLabelText("Correo (obligatorio)")) as HTMLInputElement;
  expect(email.required).toBe(true);
  await userEvent.clear(email);
  expect(screen.getByRole("button", { name: "Guardar datos" }).hasAttribute("disabled")).toBe(true);
  await userEvent.type(email, "otro@ejemplo.test");
  await userEvent.click(screen.getByRole("button", { name: "Guardar datos" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ email: "otro@ejemplo.test" }));
  unmount();

  const noEmail = { ...synthMe("Investigador"), email: null };
  const later = mockApi({
    "GET /api/auth/me": noEmail,
    "PATCH /api/auth/me": (_u: URL, init: { body: unknown }) => ({ body: { ...noEmail, ...(init.body as object) } }),
  });
  renderWith(<AccountPage />);
  expect(((await screen.findByLabelText("Correo")) as HTMLInputElement).required).toBe(false);
  await userEvent.type(screen.getByLabelText("Nombre(s)"), "Usuario");
  await userEvent.type(screen.getByLabelText("Apellido(s)"), "Viejo");
  await userEvent.click(screen.getByRole("button", { name: "Guardar datos" }));
  await waitFor(() => expect(later.find((c) => c.method === "PATCH")?.body).toEqual({ given_names: "Usuario", surnames: "Viejo" }));
});
