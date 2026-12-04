// Password checklist, strength meter, show toggle and the forced change on first login.
// Synthetic passwords and a synthetic common-password list only.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import backendList from "../../../backend/app/security/common_passwords.txt?raw";
import publicList from "../../public/common-passwords.txt?raw";
import { AppRoutes, makeQueryClient } from "../App";
import { checkPassword, NewPasswordFields, parseCommonList, resetCommonPasswordsForTests, useNewPassword } from "../components/password";
import { mockApi, renderWith, synthMe } from "./helpers";

const COMMON = "# lista sintética\nfrasecomunsintetica\ncontraseñacomun12\n";

beforeEach(() => resetCommonPasswordsForTests());

test("la lista de contraseñas comunes del navegador es la misma del servidor", () => {
  expect(publicList).toBe(backendList);
  expect(parseCommonList(publicList).size).toBeGreaterThan(1000);
});

test("checkPassword: los requisitos, el bloqueo y la seguridad estimada", () => {
  const common = parseCommonList(COMMON);
  const base = { username: "synthetic-ana", common };
  const states = (r: ReturnType<typeof checkPassword>) => Object.fromEntries(r.checks.map((c) => [c.id, c.state]));
  let r = checkPassword({ ...base, password: "corta", repeat: "corta" });
  expect(states(r)).toEqual({ length: "fail", common: "ok", username: "ok", match: "ok" });
  expect(r.ready).toBe(false);
  expect(r.strength).toBe("Débil");
  r = checkPassword({ ...base, password: "FraseComunSintetica", repeat: "FraseComunSintetica" });
  expect(states(r).common).toBe("fail"); // case-insensitive, as in the backend
  r = checkPassword({ ...base, password: "Synthetic-Ana", repeat: "Synthetic-Ana" });
  expect(states(r).username).toBe("fail");
  r = checkPassword({ ...base, password: "una frase larga", repeat: "una frase larg" });
  expect(states(r).match).toBe("fail");
  expect(r.ready).toBe(false);
  r = checkPassword({ ...base, password: "una frase larga", repeat: "una frase larga" });
  expect(r.ready).toBe(true);
  expect(r.strength).toBe("Aceptable");
  // No composition rules (NIST SP 800-63B-4): only lowercase letters and spaces is fine.
  r = checkPassword({ ...base, password: "caballo bateria grapa correcta", repeat: "caballo bateria grapa correcta" });
  expect(r.ready).toBe(true);
  expect(r.strength).toBe("Fuerte");
  // Changing it: must differ from the current one.
  r = checkPassword({ ...base, password: "una frase larga", repeat: "una frase larga", current: "una frase larga" });
  expect(states(r).different).toBe("fail");
  // Own password or someone else's (administrator); without a known username there is no item.
  const label = (r: ReturnType<typeof checkPassword>) => r.checks.find((c) => c.id === "username")?.label;
  const good = { ...base, password: "una frase larga", repeat: "una frase larga" };
  expect(label(checkPassword(good))).toBe("No es igual a tu nombre de usuario");
  expect(label(checkPassword({ ...good, other: true }))).toBe("No es igual al nombre de usuario");
  r = checkPassword({ ...good, username: null });
  expect(label(r)).toBeUndefined();
  expect(r.ready).toBe(true);
  // While the list loads the button stays disabled; if it cannot load, the item is not shown.
  expect(checkPassword({ ...base, common: null, password: "una frase larga", repeat: "una frase larga" }).ready).toBe(false);
  const offline = checkPassword({ ...base, common: "error", password: "una frase larga", repeat: "una frase larga" });
  expect(offline.ready).toBe(true);
  expect(offline.checks.map((c) => c.id)).toEqual(["length", "username", "match"]);
});

function Form() {
  const pw = useNewPassword("synthetic-ana");
  return (
    <form aria-label="Prueba">
      <NewPasswordFields {...pw.fields} />
      <button type="submit" disabled={!pw.ready}>
        Guardar
      </button>
    </form>
  );
}

test("la lista de requisitos se marca en vivo, con ícono y texto, y se anuncia", async () => {
  mockApi({ "GET /common-passwords.txt": COMMON });
  renderWith(<Form />);
  const list = screen.getByRole("list", { name: "Requisitos de la contraseña" });
  expect(list.getAttribute("aria-live")).toBe("polite");
  const item = (text: RegExp) => within(list).getByText(text).closest("li")!;
  await waitFor(() => expect(item(/No es una contraseña común/).className).not.toBe("check-unknown"));
  const save = screen.getByRole("button", { name: "Guardar" });
  expect(save).toHaveProperty("disabled", true);

  const field = screen.getByLabelText("Contraseña nueva");
  await userEvent.type(field, "frasecomunsintetica");
  expect(item(/No es una contraseña común/).className).toBe("check-fail");
  expect(item(/No es una contraseña común/).textContent).toContain("no cumple");
  expect(item(/Al menos 12 caracteres/).className).toBe("check-ok");
  expect(item(/Al menos 12 caracteres/).textContent).toContain("cumple");
  expect(item(/Al menos 12 caracteres/).querySelector("svg")).not.toBeNull();
  expect(screen.getByText("Débil")).toBeTruthy();

  await userEvent.clear(field);
  await userEvent.type(field, "otra frase sintetica larga");
  await userEvent.type(screen.getByLabelText("Repetí la contraseña nueva"), "otra frase sintetica larga");
  for (const li of within(list).getAllByRole("listitem")) expect(li.className).toBe("check-ok");
  expect(screen.getByText("Fuerte")).toBeTruthy();
  expect(save).toHaveProperty("disabled", false);

  // "Mostrar contraseña" on each field.
  const toggles = screen.getAllByRole("button", { name: "Mostrar contraseña" });
  expect(toggles).toHaveLength(2);
  expect(field.getAttribute("type")).toBe("password");
  await userEvent.click(toggles[0]);
  expect(toggles[0].getAttribute("aria-pressed")).toBe("true");
  expect(field.getAttribute("type")).toBe("text");
});

test("con el cambio pendiente, cualquier pantalla lleva a «Elegí tu contraseña», sin menú", async () => {
  const me = { ...synthMe("Investigador"), username: "synthetic-nueva", must_change_password: true };
  const calls = mockApi({
    "GET /api/auth/me": me,
    "GET /common-passwords.txt": COMMON,
    "POST /api/auth/password": () => {
      me.must_change_password = false;
      return { status: 204, body: null };
    },
  });
  const client = makeQueryClient();
  renderWith(<AppRoutes client={client} />, { path: "/historial", client });
  expect(await screen.findByRole("heading", { name: "Elegí tu contraseña" })).toBeTruthy();
  expect(screen.queryByRole("complementary", { name: "Navegación principal" })).toBeNull();
  expect(document.title).toBe("RisQit · Elegí tu contraseña");
  expect(calls.some((c) => c.path === "/api/history")).toBe(false);

  const save = screen.getByRole("button", { name: "Guardar y continuar" });
  await userEvent.type(screen.getByLabelText("Contraseña actual"), "frase inicial sintetica");
  await userEvent.type(screen.getByLabelText("Contraseña nueva"), "frase inicial sintetica");
  await userEvent.type(screen.getByLabelText("Repetí la contraseña nueva"), "frase inicial sintetica");
  const list = screen.getByRole("list", { name: "Requisitos de la contraseña" });
  expect(within(list).getByText(/Es distinta de la actual/).closest("li")!.className).toBe("check-fail");
  expect(within(list).getByText("No es igual a tu nombre de usuario").closest("li")!.className).toBe("check-ok");
  expect(save).toHaveProperty("disabled", true);
  expect(screen.getByRole("button", { name: "Cerrar sesión" })).toBeTruthy();

  await userEvent.clear(screen.getByLabelText("Contraseña nueva"));
  await userEvent.clear(screen.getByLabelText("Repetí la contraseña nueva"));
  await userEvent.type(screen.getByLabelText("Contraseña nueva"), "frase elegida sintetica");
  await userEvent.type(screen.getByLabelText("Repetí la contraseña nueva"), "frase elegida sintetica");
  await waitFor(() => expect(save).toHaveProperty("disabled", false));
  await userEvent.click(save);
  await waitFor(() =>
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      current_password: "frase inicial sintetica",
      new_password: "frase elegida sintetica",
    }),
  );
  expect(await screen.findByRole("complementary", { name: "Navegación principal" })).toBeTruthy();
});
