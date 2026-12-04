// Contract 2.4.0 round: password recovery screens, Usuarios pattern, confusion matrix, notices,
// export menu, test email and tab titles. All data are synthetic.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { ExportMenu } from "../components/overlays";
import { ConfusionMatrix, confusionSummary, rowTenths } from "../components/results";
import { Notice, PageHeader } from "../components/ui";
import { LoginPage, RecoverPage, ResetPage } from "../pages/Login";
import { SettingsPage } from "../pages/Settings";
import { UsersPage } from "../pages/Users";
import { mockApi, renderWith, reply, synthMe } from "./helpers";

const user = (over: object) => ({
  id: 2, username: "synthetic-ana", full_name: "Ana Sintética", given_names: "Ana", surnames: "Sintética",
  email: "ana@ejemplo.test", active: true,
  profile: { id: 2, name: "Investigador", active: true }, locked_until: null, created_at: "2026-11-20T10:00:00Z",
  last_login_at: null, ...over,
});

test("el inicio de sesión ofrece recuperar la contraseña", async () => {
  mockApi({ "GET /api/auth/me": reply(401, { detail: "Tenés que iniciar sesión." }) });
  renderWith(
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/recuperar" element={<RecoverPage />} />
    </Routes>,
    { path: "/login" },
  );
  await userEvent.click(await screen.findByRole("link", { name: "¿Olvidaste tu contraseña?" }));
  expect(await screen.findByRole("heading", { name: "¿Olvidaste tu contraseña?" })).toBeTruthy();
  expect(document.title).toBe("RisQit · Recuperar contraseña");
});

test("pedir la recuperación muestra siempre el mensaje genérico", async () => {
  const calls = mockApi({
    "POST /api/auth/recovery": { message: "Si el usuario o el correo corresponde a una cuenta activa… (sintético)" },
  });
  renderWith(<RecoverPage />);
  await userEvent.type(await screen.findByLabelText("Usuario o correo"), "nadie@ejemplo.test");
  await userEvent.click(screen.getByRole("button", { name: "Enviar instrucciones" }));
  expect((await screen.findByRole("status")).textContent).toContain("Si el usuario o el correo corresponde");
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ identifier: "nadie@ejemplo.test" });
  expect(screen.getByRole("link", { name: "Ingresar el código" }).getAttribute("href")).toContain("usuario=nadie%40ejemplo.test");
});

test("restablecer con el código manda usuario, código sin espacios y contraseña", async () => {
  const calls = mockApi({ "POST /api/auth/reset": reply(204, null) });
  renderWith(
    <Routes>
      <Route path="/restablecer" element={<ResetPage />} />
      <Route path="/login" element={<p>pantalla de inicio</p>} />
    </Routes>,
    { path: "/restablecer?usuario=synthetic-ana" },
  );
  expect(document.title).toBe("RisQit · Restablecer contraseña");
  expect((screen.getByLabelText("Usuario o correo") as HTMLInputElement).value).toBe("synthetic-ana");
  // known username: checked live, like the other requirements
  const usernameItem = () => screen.getByText("No es igual a tu nombre de usuario").closest("li")!.className;
  await userEvent.type(screen.getByLabelText("Contraseña nueva"), "Synthetic-Ana");
  expect(usernameItem()).toBe("check-fail");
  await userEvent.clear(screen.getByLabelText("Contraseña nueva"));
  await userEvent.type(screen.getByLabelText("Código de 6 dígitos"), "123 456");
  await userEvent.type(screen.getByLabelText("Contraseña nueva"), "frase-sintetica-larga");
  await userEvent.type(screen.getByLabelText("Repetí la contraseña nueva"), "frase-sintetica-larga");
  await userEvent.click(screen.getByRole("button", { name: "Guardar contraseña" }));
  expect(await screen.findByText("pantalla de inicio")).toBeTruthy();
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({
    identifier: "synthetic-ana",
    code: "123456",
    new_password: "frase-sintetica-larga",
  });
});

test("restablecer con el enlace usa el token de la dirección", async () => {
  const calls = mockApi({ "POST /api/auth/reset": reply(204, null) });
  renderWith(<ResetPage />, { path: "/restablecer?token=tok-sintetico" });
  expect(screen.queryByLabelText("Código de 6 dígitos")).toBeNull();
  await userEvent.type(screen.getByLabelText("Contraseña nueva"), "frase-sintetica-larga");
  await userEvent.type(screen.getByLabelText("Repetí la contraseña nueva"), "otra-frase-distinta");
  const checks = screen.getByRole("list", { name: "Requisitos de la contraseña" });
  expect(within(checks).queryByText(/nombre de usuario/)).toBeNull(); // the link does not say it
  expect(within(checks).getByText(/Las dos contraseñas coinciden/).closest("li")!.className).toBe("check-fail");
  expect(screen.getByRole("button", { name: "Guardar contraseña" })).toHaveProperty("disabled", true);
  await userEvent.clear(screen.getByLabelText("Repetí la contraseña nueva"));
  await userEvent.type(screen.getByLabelText("Repetí la contraseña nueva"), "frase-sintetica-larga");
  await userEvent.click(screen.getByRole("button", { name: "Guardar contraseña" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ token: "tok-sintetico", new_password: "frase-sintetica-larga" }));
});

test("usuarios: tabla de solo lectura con acciones en el menú ⋯ y edición en un panel lateral", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Administrador"),
    "GET /api/users": [user({}), user({ id: 3, username: "synthetic-sin-correo", email: null, full_name: null, given_names: null, surnames: null })],
    "GET /api/profiles": [{ id: 2, name: "Investigador", active: true, description: null, permissions: [], user_count: 1 }],
    "PATCH /api/users/2": (_u: URL, init: { body: unknown }) => ({ body: user(init.body as object) }),
  });
  renderWith(<UsersPage />);
  const table = await screen.findByRole("table");
  expect(within(table).queryAllByRole("textbox")).toHaveLength(0);
  expect(within(table).queryAllByRole("combobox")).toHaveLength(0);
  expect(within(table).getByText("Sin correo").className).toContain("tone-warn");
  // The recovery email needs an email address.
  await userEvent.click(screen.getByRole("button", { name: "Acciones de synthetic-sin-correo" }));
  expect(screen.getByRole("menuitem", { name: "Enviar correo de recuperación" }).getAttribute("aria-disabled")).toBe("true");
  await userEvent.keyboard("{Escape}");
  await userEvent.click(screen.getByRole("button", { name: "Acciones de synthetic-ana" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Editar" }));
  const panel = await screen.findByRole("dialog", { name: "Editar synthetic-ana" });
  const email = within(panel).getByLabelText(/^Correo/);
  await userEvent.clear(email);
  await userEvent.type(email, "nueva@ejemplo.test");
  await userEvent.click(within(panel).getByRole("button", { name: "Guardar cambios" }));
  expect(await screen.findByText("Cambios guardados para synthetic-ana.")).toBeTruthy();
  // only what changed travels (the names did not)
  expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ email: "nueva@ejemplo.test" });
});

test("usuarios: el correo se puede cambiar pero no borrar; quien no tiene sigue editable", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Administrador"),
    "GET /api/users": [user({}), user({ id: 3, username: "synthetic-sin-correo", email: null, full_name: null, given_names: null, surnames: null })],
    "GET /api/profiles": [{ id: 2, name: "Investigador", active: true, description: null, permissions: [], user_count: 2 }],
    "PATCH /api/users/3": (_u: URL, init: { body: unknown }) => ({ body: user({ id: 3, username: "synthetic-sin-correo", email: null, ...(init.body as object) }) }),
  });
  renderWith(<UsersPage />);
  // With an email: required, and «Guardar cambios» stays disabled while it is empty.
  await userEvent.click(await screen.findByRole("button", { name: "Acciones de synthetic-ana" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Editar" }));
  let panel = await screen.findByRole("dialog", { name: "Editar synthetic-ana" });
  let email = within(panel).getByLabelText(/^Correo \(obligatorio\)/) as HTMLInputElement;
  expect(email.required).toBe(true);
  expect(within(panel).getByText(/Se puede cambiar, pero no borrar/)).toBeTruthy();
  await userEvent.clear(email);
  expect(within(panel).getByRole("button", { name: "Guardar cambios" }).hasAttribute("disabled")).toBe(true);
  await userEvent.click(within(panel).getByRole("button", { name: "Cancelar" }));
  // Without an email: optional, and saving another field does not send the email at all.
  await userEvent.click(screen.getByRole("button", { name: "Acciones de synthetic-sin-correo" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Editar" }));
  panel = await screen.findByRole("dialog", { name: "Editar synthetic-sin-correo" });
  email = within(panel).getByLabelText(/^Correo/) as HTMLInputElement;
  expect(email.required).toBe(false);
  expect(within(panel).getByText(/no tiene correo y no puede recuperar la contraseña/)).toBeTruthy();
  await userEvent.type(within(panel).getByLabelText("Nombre(s)"), "Usuario");
  await userEvent.type(within(panel).getByLabelText("Apellido(s)"), "Viejo");
  await userEvent.click(within(panel).getByRole("button", { name: "Guardar cambios" }));
  expect(await screen.findByText("Cambios guardados para synthetic-sin-correo.")).toBeTruthy();
  expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ given_names: "Usuario", surnames: "Viejo" });
  expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(1);
});

test("usuarios: desactivar pide confirmación", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Administrador"),
    "GET /api/users": [user({})],
    "GET /api/profiles": [],
    "PATCH /api/users/2": user({ active: false }),
  });
  renderWith(<UsersPage />);
  await userEvent.click(await screen.findByRole("button", { name: "Acciones de synthetic-ana" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Desactivar" }));
  const dialog = screen.getByRole("alertdialog", { name: "¿Desactivar a synthetic-ana?" });
  expect(calls.some((c) => c.method === "PATCH")).toBe(false);
  await userEvent.click(within(dialog).getByRole("button", { name: "Desactivar" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ active: false }));
});

test("matriz de confusión binaria: porcentaje y cantidad, nombre de cada celda y resumen en una oración", async () => {
  mockApi({ "GET /api/auth/me": synthMe("Investigador") });
  const data = { labels: ["Benigno", "Ataque"], matrix: [[8117, 42], [202, 1639]] };
  renderWith(<ConfusionMatrix data={data} model="QSVC (simulado)" />);
  const table = await screen.findByRole("table");
  for (const name of ["Verdaderos negativos", "Falsos positivos", "Falsos negativos", "Verdaderos positivos"]) {
    expect(within(table).getByText(name)).toBeTruthy();
  }
  expect(within(table).getByText("8.117 flujos")).toBeTruthy();
  // One decimal everywhere; each row adds up to 100,0 %.
  expect(within(table).getAllByText(/^\d+,\d %$/)).toHaveLength(4);
  for (const v of ["99,5 %", "0,5 %", "11,0 %", "89,0 %"]) expect(within(table).getByText(v)).toBeTruthy();
  expect(
    screen.getByText("Cada celda: porcentaje sobre el total de flujos de esa clase real, y cantidad de flujos"),
  ).toBeTruthy();
  expect(screen.getByText("Clase real")).toBeTruthy();
  expect(screen.getByText("Clase asignada")).toBeTruthy();
  expect(
    screen.getByText("De 1.841 ataques, QSVC (simulado) detectó 1.639 y dejó pasar 202; marcó como ataque 42 de 8.159 flujos benignos."),
  ).toBeTruthy();
});

test("porcentajes por fila: un decimal y suma exacta de 100,0 % (mayor resto)", () => {
  expect(rowTenths([1, 1, 1])).toEqual([334, 333, 333]);
  expect(rowTenths([8117, 42])).toEqual([995, 5]);
  expect(rowTenths([0, 0])).toEqual([0, 0]);
  // Synthetic rows: every one adds up to exactly 1000 tenths.
  for (const row of [[7, 3, 1, 0, 2, 9, 5], [1, 2, 3], [9999, 1], [123, 456, 789, 1011]])
    expect(rowTenths(row).reduce((a, b) => a + b, 0)).toBe(1000);
});

test("matriz de confusión multiclase: resumen con aciertos, ataques que pasan y la confusión más frecuente", () => {
  const labels = ["Benigno", "DoS", "Web"];
  const text = confusionSummary(labels, [[90, 5, 5], [10, 80, 0], [3, 7, 40]], "el RF");
  expect(text).toContain("De 240 flujos, el RF asignó la clase correcta a 210");
  expect(text).toContain("Dejó pasar como benignos 13 de 140 ataques");
  expect(text).toContain("10 flujos de DoS asignados como Benigno");
});

test("los avisos tienen su rol y su tono", () => {
  renderWith(
    <>
      <Notice kind="error">Error sintético</Notice>
      <Notice kind="warn">Aviso sintético</Notice>
    </>,
  );
  expect(screen.getByRole("alert").className).toContain("notice-error");
  expect(screen.getByRole("status").className).toContain("notice-warn");
});

test("exportar ofrece CSV y PDF", async () => {
  renderWith(<ExportMenu csv="/api/history/export.csv?origin=prueba" pdf="/api/history/export.pdf?origin=prueba" />);
  await userEvent.click(screen.getByRole("button", { name: /Exportar/ }));
  expect(screen.getByRole("menuitem", { name: "CSV (Excel)" }).getAttribute("href")).toBe("/api/history/export.csv?origin=prueba");
  expect(screen.getByRole("menuitem", { name: "PDF" }).getAttribute("href")).toBe("/api/history/export.pdf?origin=prueba");
});

test("configuración: probar el envío de correo muestra el error del servidor en español", async () => {
  let polls = 0;
  mockApi({
    "GET /api/auth/me": { ...synthMe("Administrador"), email: "admin@ejemplo.test" },
    "GET /api/config/settings": [],
    "GET /api/config/mail": { mode: "smtp", server: "SMTP smtp.gmail.com:587 con STARTTLS", sender: "x@gmail.com", configured: true, problem: null, mailpit_ui: null },
    "POST /api/config/mail/test": { id: "j1", to: "admin@ejemplo.test", state: "enviando", attempt: 0, attempts: 3, error: null },
    "GET /api/config/mail/test/j1": () => {
      polls += 1;
      return polls < 2
        ? { body: { id: "j1", to: "admin@ejemplo.test", state: "enviando", attempt: 1, attempts: 3, error: null } }
        : { body: { id: "j1", to: "admin@ejemplo.test", state: "fallido", attempt: 1, attempts: 3, error: "El servidor de correo rechazó el usuario o la contraseña (sintético)." } };
    },
  });
  renderWith(<SettingsPage />);
  await userEvent.click(await screen.findByRole("button", { name: /Probar envío de correo/ }));
  const alert = await screen.findByRole("alert", {}, { timeout: 4000 });
  expect(alert.textContent).toContain("No se pudo enviar el correo");
  expect(alert.textContent).toContain("rechazó el usuario o la contraseña");
});

test("el título de la pestaña empieza con RisQit", () => {
  renderWith(<PageHeader title="Historial" />);
  expect(screen.getByRole("heading", { name: "Historial" })).toBeTruthy();
  expect(document.title).toBe("RisQit · Historial");
});
