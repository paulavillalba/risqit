// Test helpers. All data here is synthetic (no experiment results).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { AuthProvider } from "../lib/auth";

/** Permissions of the seeded profiles (replanteo 01/12, migration 0008, docs/db-schema.md §22). */
export const SEEDED: Record<string, string[]> = {
  Administrador: [
    "ver_panel", "clasificar_flujos", "ver_historial", "gestionar_usuarios", "gestionar_perfiles", "ver_auditoria",
    "modificar_configuracion", "ver_laboratorio", "gestionar_conjuntos_datos", "entrenar_modelos", "ver_estado_sistema",
    "ver_todos_los_conjuntos", "ver_todos_los_experimentos",
  ],
  Investigador: [
    "ver_panel", "clasificar_flujos", "ver_historial", "ver_laboratorio", "gestionar_conjuntos_datos", "entrenar_modelos",
  ],
  Lector: ["ver_panel", "ver_laboratorio", "ver_todos_los_experimentos"],
};

export function synthMe(profile: string) {
  return { id: 1, username: `synthetic-${profile.toLowerCase()}`, full_name: null as string | null, profile: { id: 1, name: profile, active: true }, permissions: SEEDED[profile] };
}

class Reply {
  constructor(
    public status: number,
    public body: unknown,
  ) {}
}
/** A response with an explicit status code. */
export const reply = (status: number, body: unknown) => new Reply(status, body);

type Handler = (url: URL, init: { method: string; body: unknown }) => { status?: number; body: unknown } | undefined;

/** Mock fetch: routes by "METHOD /path"; unknown routes answer 404. */
export function mockApi(routes: Record<string, unknown | Handler>) {
  const calls: { method: string; path: string; body: unknown; query?: string }[] = [];
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const isReq = input instanceof Request;
    const url = new URL(isReq ? input.url : String(input), "http://localhost");
    const method = (isReq ? input.method : (init?.method ?? "GET")).toUpperCase();
    let body: unknown = undefined;
    const raw = isReq ? input.clone() : init?.body;
    const text =
      raw === undefined || raw === null
        ? ""
        : typeof raw === "string"
          ? raw
          : await (raw as Blob | Request).text().catch(() => "");
    try {
      body = text ? JSON.parse(text) : undefined;
    } catch {
      body = text;
    }
    calls.push({ method, path: url.pathname, body, query: url.search });
    const entry = routes[`${method} ${url.pathname}`];
    let out: { status?: number; body: unknown } | undefined;
    if (typeof entry === "function") out = (entry as Handler)(url, { method, body });
    else if (entry instanceof Reply) out = entry;
    else if (entry !== undefined) out = { body: entry };
    const status = out?.status ?? (out ? 200 : 404);
    const payload = out ? out.body : { detail: "No existe." };
    if (url.pathname.endsWith(".txt") && typeof payload === "string")
      return new Response(payload, { status, headers: { "Content-Type": "text/plain" } });
    return new Response(status === 204 ? null : JSON.stringify(payload), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  }) as typeof fetch;
  return calls;
}

export function renderWith(ui: ReactNode, { path = "/", client: given }: { path?: string; client?: QueryClient } = {}) {
  const client = given ?? new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>{ui}</AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
