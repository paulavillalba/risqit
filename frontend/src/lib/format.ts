// Formatting helpers (es-AR).
import { formatInstant } from "./dates";

const nf = (digits: number) =>
  new Intl.NumberFormat("es-AR", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export function num(v: number | null | undefined, digits = 3): string {
  return v === null || v === undefined || Number.isNaN(v) ? "—" : nf(digits).format(v);
}

export function int(v: number | null | undefined): string {
  return v === null || v === undefined ? "—" : new Intl.NumberFormat("es-AR").format(v);
}

export function pct(v: number | null | undefined, digits = 1): string {
  // Non-breaking space: "98,0 %" never splits across lines.
  return v === null || v === undefined ? "—" : `${nf(digits).format(v * 100)}\u00a0%`;
}

/** Mean ± SD (as in the thesis tables). */
export function meanSd(v: { value: number; std?: number | null } | null | undefined, digits = 3): string {
  if (!v) return "—";
  return v.std === null || v.std === undefined ? num(v.value, digits) : `${num(v.value, digits)} ± ${num(v.std, digits)}`;
}

/** Date and time in Argentina time (see lib/dates.ts). */
export function dateTime(iso: string | null | undefined): string {
  return formatInstant(iso);
}

/**
 * Total training time = CV search + final fit (+ the final kernel matrix for the QSVC),
 * from the per-phase times already recorded (27/11). null if the search or the fit is missing.
 */
export function trainTotal(
  t: { cv_search_s?: { value: number } | null; train_s?: { value: number } | null; train_kernel_s?: { value: number } | null } | null | undefined,
): number | null {
  if (!t?.cv_search_s || !t.train_s) return null;
  return t.cv_search_s.value + t.train_s.value + (t.train_kernel_s?.value ?? 0);
}

export function seconds(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  if (v < 1) return `${num(v * 1000, 0)} ms`;
  if (v < 60) return `${num(v, 1)} s`;
  const m = Math.floor(v / 60);
  return `${m} min ${Math.round(v - m * 60)} s`;
}

export const STATE_LABEL: Record<string, string> = {
  pendiente: "Pendiente",
  en_proceso: "En proceso",
  completado: "Completado",
  fallido: "Fallido",
  nueva: "Nueva",
  en_revision: "En revisión",
  confirmada: "Confirmada",
  falso_positivo: "Falso positivo",
  cerrada: "Cerrada",
  critica: "Crítica",
  alta: "Alta",
  media: "Media",
  baja: "Baja",
};

export const ORIGIN_LABEL: Record<string, string> = {
  prueba: "Conjunto de prueba",
  manual: "Registro manual",
  lote: "Lote CSV",
  simulacion: "Simulación en vivo (retirada)",
  sensor: "Tráfico simulado (sensor)",
};

export const TASK_LABEL: Record<string, string> = { binaria: "Binaria", multiclase: "Multiclase" };

export const BINARY_CLASSES = ["Benigno", "Ataque"] as const;
export const MULTICLASS_CLASSES = ["Benigno", "DoS", "DDoS", "PortScan", "FuerzaBruta", "Web", "Botnet"] as const;
export const ATTACK_CLASSES = ["DoS", "DDoS", "PortScan", "FuerzaBruta", "Web", "Botnet"] as const;

export function classesFor(task: string): readonly string[] {
  return task === "binaria" ? BINARY_CLASSES : MULTICLASS_CLASSES;
}

/** Contract 5.0.0: alert severities, most severe first. */
export const SEVERITIES = ["critica", "alta", "media", "baja"] as const;
export const ALERT_STATES = ["nueva", "en_revision", "confirmada", "falso_positivo", "cerrada"] as const;
