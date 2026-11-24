// Readable groups for the 68 flow attributes of CIC-IDS2017 (names stay as in the dataset, so
// they match the CSV header and the schema). Unknown names go to "Otros".

export interface AttributeGroup {
  title: string;
  names: string[];
}

const RULES: [string, (n: string) => boolean][] = [
  ["Tiempos entre llegadas (IAT)", (n) => n.includes("IAT")],
  ["Banderas TCP", (n) => /flag/i.test(n)],
  ["Actividad e inactividad", (n) => /^(Active|Idle) /.test(n)],
  ["Duración y tasas", (n) => ["Flow Duration", "Flow Bytes/s", "Flow Packets/s", "Fwd Packets/s", "Bwd Packets/s", "Down/Up Ratio"].includes(n)],
  [
    "Longitud de los paquetes (ambos sentidos)",
    (n) => ["Min Packet Length", "Max Packet Length", "Packet Length Mean", "Packet Length Std", "Packet Length Variance", "Average Packet Size"].includes(n),
  ],
  ["Hacia adelante (origen → destino)", (n) => /fwd|forward/i.test(n)],
  ["Hacia atrás (destino → origen)", (n) => /bwd|backward/i.test(n)],
];

export function groupAttributes(names: string[]): AttributeGroup[] {
  const groups = new Map<string, string[]>();
  for (const [title] of RULES) groups.set(title, []);
  groups.set("Otros", []);
  for (const name of names) {
    const rule = RULES.find(([, test]) => test(name));
    groups.get(rule ? rule[0] : "Otros")!.push(name);
  }
  return [...groups].filter(([, n]) => n.length).map(([title, n]) => ({ title, names: n }));
}

/** A value as the experiment stores it (float32), shown without noise: up to 6 significant
 * digits, es-AR separators. */
export function attributeValue(v: number): string {
  if (!Number.isFinite(v)) return String(v);
  if (Number.isInteger(v)) return new Intl.NumberFormat("es-AR").format(v);
  return new Intl.NumberFormat("es-AR", { maximumSignificantDigits: 6 }).format(v);
}

/** Value for an input (dot decimal, no thousands separators, float32 noise trimmed). */
export function inputValue(v: number): string {
  if (Number.isInteger(v)) return String(v);
  return String(Number(v.toPrecision(7)));
}

/** Parse a field: accepts a dot or a comma as the decimal separator. */
export function parseField(text: string): { value?: number; problem?: string } {
  const t = text.trim().replace(",", ".");
  if (!t) return { problem: "falta el valor" };
  if (!/^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(t)) return { problem: "no es un número" };
  const value = Number(t);
  if (!Number.isFinite(value)) return { problem: "no puede ser infinito" };
  return { value };
}

/** CSV row with header (the API accepts the attributes in any order with a header). */
export function toCsvRow(values: Record<string, number>, names: string[]): string {
  const quote = (s: string) => (/[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s);
  return `${names.map(quote).join(",")}\n${names.map((n) => String(values[n])).join(",")}`;
}
