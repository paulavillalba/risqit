// Typed API client generated from the frozen contract (docs/openapi.json → schema.d.ts).
import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];
export type Me = Schemas["Me"];

/** Error from the API, with a message ready to show in Spanish. */
export class ApiError extends Error {
  status: number;
  problems: { attribute: string | null; problem: string }[];
  body: unknown;
  constructor(status: number, message: string, problems: ApiError["problems"] = [], body?: unknown) {
    super(message);
    this.status = status;
    this.problems = problems;
    this.body = body;
  }
}

let onUnauthorized: () => void = () => {};
/** Called when any request answers 401 (session expired or revoked). */
export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler;
}

let onPasswordChangeRequired: () => void = () => {};
/** Called when a request answers 403 with code «cambio_contrasena_requerido». */
export function setPasswordChangeRequiredHandler(handler: () => void) {
  onPasswordChangeRequired = handler;
}
export const PASSWORD_CHANGE_REQUIRED = "cambio_contrasena_requerido";

const GENERIC: Record<number, string> = {
  400: "El pedido no es válido.",
  401: "Tenés que iniciar sesión.",
  403: "No tenés permiso para esta acción.",
  404: "No existe.",
  409: "Conflicto con el estado actual.",
  413: "El archivo supera el tamaño máximo.",
  422: "Los datos no son válidos.",
  503: "RisQit no está disponible en este momento.",
};

/** Turn any API error body into an ApiError (FastAPI detail string, our {message, errors}
 * objects, or Pydantic's validation list). */
export function toApiError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | undefined)?.detail;
  if (typeof detail === "string") return new ApiError(status, detail, [], body);
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const d = detail as { message?: string; errors?: ApiError["problems"] };
    return new ApiError(status, d.message ?? GENERIC[status] ?? "Error.", d.errors ?? [], detail);
  }
  if (Array.isArray(detail)) {
    const problems = detail.map((e: { loc?: unknown[]; msg?: string }) => ({
      attribute: e.loc ? String(e.loc[e.loc.length - 1]) : null,
      problem: e.msg ?? "valor inválido",
    }));
    return new ApiError(status, GENERIC[422], problems, body);
  }
  return new ApiError(status, GENERIC[status] ?? `Error ${status}.`, [], body);
}

// Absolute base (same origin): Request objects need an absolute URL outside the browser too.
export const api = createClient<paths>({
  baseUrl: globalThis.location?.origin ?? "",
  credentials: "same-origin",
  fetch: (request) => globalThis.fetch(request), // looked up per call (tests replace it)
});

api.use({
  async onResponse({ response, request }) {
    if (response.status === 401 && !request.url.endsWith("/api/auth/login")) onUnauthorized();
    if (response.status === 403) {
      const body = (await response
        .clone()
        .json()
        .catch(() => null)) as { code?: string } | null;
      if (body?.code === PASSWORD_CHANGE_REQUIRED) onPasswordChangeRequired();
    }
    return response;
  },
});

/** Unwrap an openapi-fetch result: return data or throw an ApiError. */
export async function call<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result;
  try {
    result = await promise;
  } catch {
    throw new ApiError(0, "No se pudo conectar con RisQit. Revisá tu conexión y volvé a intentar.");
  }
  const { data, error, response } = result;
  if (!response.ok) throw toApiError(response.status, error);
  return data as T;
}

/** Raw request for bodies openapi-fetch does not cover well (text/csv uploads). */
export async function rawRequest<T>(
  method: string,
  url: string,
  body?: BodyInit,
  headers: Record<string, string> = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, { method, body, headers, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "No se pudo conectar con RisQit. Revisá tu conexión y volvé a intentar.");
  }
  if (response.status === 401) onUnauthorized();
  const text = await response.text();
  const parsed = text ? safeJson(text) : undefined;
  if (!response.ok) throw toApiError(response.status, parsed);
  return parsed as T;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return { detail: text };
  }
}

/** Query string for export links (CSV downloads go through a plain link with the cookie). */
export function withQuery(path: string, params: Record<string, string | number | boolean | undefined | null>) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const s = q.toString();
  return s ? `${path}?${s}` : path;
}
