// Item 12: alert retention settings. Every value here is synthetic (synthetic: true).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import { SettingsPage } from "../pages/Settings";
import { mockApi, renderWith, synthMe } from "./helpers";

test("configuración: la retención de alertas (días y acción anonimizar / eliminar)", async () => {
  const calls = mockApi({
    "GET /api/auth/me": synthMe("Administrador"),
    "GET /api/config/mail": { mode: "smtp", configured: true, sender: "risqit@ejemplo.test", host: "mailpit" },
    "GET /api/config/settings": [
      { key: "alerta_retencion_dias", value: 365, description: "Días de retención (sintético)", updated_at: null, updated_by: null },
      { key: "alerta_retencion_accion", value: "anonimizar", description: "Acción de retención (sintético)", updated_at: null, updated_by: null },
    ],
    "PUT /api/config/settings": { key: "alerta_retencion_accion", value: "eliminar", description: "Acción de retención (sintético)" },
  });
  renderWith(<SettingsPage />);
  expect(await screen.findByText("365")).toBeTruthy();
  const row = screen.getByText("Acción de retención (sintético)").closest("tr")!;
  expect(within(row).getByText("Anonimizar")).toBeTruthy();
  await userEvent.click(within(row).getByRole("button", { name: /Acciones/ }));
  await userEvent.click(await screen.findByRole("menuitem", { name: "Editar" }));
  await userEvent.click(screen.getByRole("radio", { name: /Eliminar/ }));
  await userEvent.click(screen.getByRole("button", { name: "Guardar" }));
  await waitFor(() =>
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ key: "alerta_retencion_accion", value: "eliminar" }),
  );
});
