// Every date/time is stored and sent in UTC and always shown in Argentina time, whatever the
// browser's or the server's time zone (27/11). Argentina has no DST since 2009: UTC−03:00.

export const APP_TIME_ZONE = "America/Argentina/Buenos_Aires";
const APP_OFFSET = "-03:00";

/** Parses an API timestamp; a string without an offset is UTC (never the browser's zone). */
export function parseUtc(iso: string): Date {
  const hasZone = /([zZ]|[+-]\d{2}:?\d{2})$/.test(iso);
  return new Date(hasZone || !iso.includes("T") ? iso : `${iso}Z`);
}

const FORMATS = {
  // 24-hour clock, as in the mockups: 27/10/2026 14:18:05
  dateTime: { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" },
  time: { hour: "2-digit", minute: "2-digit", second: "2-digit" },
  hourMinute: { hour: "2-digit", minute: "2-digit" },
} satisfies Record<string, Intl.DateTimeFormatOptions>;

/** The one shared date/time formatter (Argentina time, es-AR, 24 h). */
export function formatInstant(value: string | number | Date | null | undefined, style: keyof typeof FORMATS = "dateTime"): string {
  if (value === null || value === undefined || value === "") return "—";
  const d = typeof value === "string" ? parseUtc(value) : new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  // Built from parts so every browser prints the same text (no engine-specific comma).
  const p = Object.fromEntries(
    new Intl.DateTimeFormat("es-AR", { ...FORMATS[style], hourCycle: "h23", timeZone: APP_TIME_ZONE })
      .formatToParts(d)
      .map((x) => [x.type, x.value]),
  );
  const time = style === "hourMinute" ? `${p.hour}:${p.minute}` : `${p.hour}:${p.minute}:${p.second}`;
  return style === "dateTime" ? `${p.day}/${p.month}/${p.year} ${time}` : time;
}

/** <input type="datetime-local"> value, read as Argentina time → ISO 8601 UTC (or undefined). */
export function localToIso(v: string): string | undefined {
  if (!v) return undefined;
  const withSeconds = /T\d{2}:\d{2}$/.test(v) ? `${v}:00` : v;
  const d = new Date(`${withSeconds}${APP_OFFSET}`);
  return Number.isNaN(d.getTime()) ? undefined : d.toISOString();
}
