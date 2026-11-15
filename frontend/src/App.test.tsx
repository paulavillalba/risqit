import { render, screen } from "@testing-library/react";
import { App } from "./App";

test("muestra el título y el estado de la API", async () => {
  globalThis.fetch = vi.fn().mockResolvedValue({ ok: true });
  render(<App />);
  expect(screen.getByRole("heading", { name: "RisQit" })).toBeTruthy();
  expect(await screen.findByText("Estado de la API: disponible")).toBeTruthy();
});
