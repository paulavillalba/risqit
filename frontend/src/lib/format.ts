// Formatting helpers (es-AR).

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

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  // 24-hour clock, as in the mockups: 27/10/2026 14:18:05
  return new Date(iso).toLocaleString("es-AR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  });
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
  alta: "Alta",
  media: "Media",
  baja: "Baja",
};

export const ORIGIN_LABEL: Record<string, string> = {
  prueba: "Conjunto de prueba",
  manual: "Registro manual",
  lote: "Lote CSV",
  simulacion: "Simulación",
};

export const TASK_LABEL: Record<string, string> = { binaria: "Binaria", multiclase: "Multiclase" };

export const BINARY_CLASSES = ["Benigno", "Ataque"] as const;
export const MULTICLASS_CLASSES = ["Benigno", "DoS", "DDoS", "PortScan", "FuerzaBruta", "Web", "Botnet"] as const;
export const ATTACK_CLASSES = ["DoS", "DDoS", "PortScan", "FuerzaBruta", "Web", "Botnet"] as const;

export function classesFor(task: string): readonly string[] {
  return task === "binaria" ? BINARY_CLASSES : MULTICLASS_CLASSES;
}
