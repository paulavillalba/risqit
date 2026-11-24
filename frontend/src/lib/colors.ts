// Kept for modules that only need the light palette (e.g. print-only output). Screens use
// useTheme().modelColor so the colors follow the theme.
import { MODEL_COLORS } from "./theme";

export const MODEL_COLOR = MODEL_COLORS.light;
export const MODEL_ORDER = ["rf", "xgb", "qsvc", "svm"] as const;
export const MODEL_SHORT: Record<string, string> = { rf: "RF", xgb: "XGBoost", qsvc: "QSVC", svm: "SVM" };
/** Full names for sentences (the switches use the short ones). */
export const MODEL_FULL: Record<string, string> = {
  rf: "Random Forest",
  xgb: "XGBoost",
  qsvc: "QSVC (simulado)",
  svm: "SVM clásico (control)",
};

/** sRGB relative luminance (WCAG 2) of "#rrggbb". */
export function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrastRatio(a: string, b: string): number {
  const [l1, l2] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (l1 + 0.05) / (l2 + 0.05);
}

const DARK_TEXT = "#0b1024";
const LIGHT_TEXT = "#ffffff";

/** The text color (navy or white) with more contrast on this background. Every cell color is
 * chosen so the best of the two reaches WCAG AA (4.5:1); tests check it. */
export function readableOn(bg: string): string {
  return contrastRatio(bg, DARK_TEXT) >= contrastRatio(bg, LIGHT_TEXT) ? DARK_TEXT : LIGHT_TEXT;
}

export function mixHex(a: string, b: string, t: number): string {
  const ch = (h: string, i: number) => parseInt(h.slice(i, i + 2), 16);
  return "#" + [1, 3, 5].map((i) => Math.round(ch(a, i) + (ch(b, i) - ch(a, i)) * t).toString(16).padStart(2, "0")).join("");
}

export function hslToHex(h: number, s: number, l: number): string {
  const sat = s / 100;
  const light = l / 100;
  const k = (n: number) => (n + h / 30) % 12;
  const a = sat * Math.min(light, 1 - light);
  const f = (n: number) => light - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return "#" + [f(0), f(8), f(4)].map((x) => Math.round(x * 255).toString(16).padStart(2, "0")).join("");
}

/** A background on a color scale whose text reaches 4.5:1: if the requested shade falls in the
 * narrow band where neither navy nor white does, the nearest shade that passes is used. */
export function accessibleShade(shade: (t: number) => string, t: number): { background: string; color: string } {
  for (let d = 0; d <= 0.3; d += 0.01) {
    for (const candidate of d === 0 ? [t] : [t + d, t - d]) {
      if (candidate < 0 || candidate > 1) continue;
      const bg = shade(candidate);
      const fg = readableOn(bg);
      if (contrastRatio(bg, fg) >= 4.5) return { background: bg, color: fg };
    }
  }
  const bg = shade(t);
  return { background: bg, color: readableOn(bg) };
}

// --- cell scales (confusion matrix and heatmap) ------------------------------------------------
// Saturated hues with a visible floor: on the dark theme the lightest value is already clearly
// red / green / violet against the navy surface (mixing with the surface gave a maroon almost
// identical to it). t = 0 is the weakest value, t = 1 the strongest.

const HUE = { good: 158, bad: 350 } as const;
export type CellKind = keyof typeof HUE;

export function matrixShade(kind: CellKind, dark: boolean): (t: number) => string {
  const h = HUE[kind];
  return (t) => (dark ? hslToHex(h, 72, 30 + t * 32) : hslToHex(h, 75, 93 - t * 50));
}

/** Border of a matrix cell: the hue itself, visible on both themes. */
export function matrixBorder(kind: CellKind, dark: boolean): string {
  return hslToHex(HUE[kind], 80, dark ? 60 : 33);
}

/** Heatmap (F1 macro): single violet hue; on the dark theme it starts clearly above the surface. */
export function heatShade(dark: boolean): (t: number) => string {
  return (t) => (dark ? hslToHex(258, 70, 30 + t * 42) : hslToHex(258, 75, 95 - t * 57));
}

export function heatBorder(dark: boolean): string {
  return hslToHex(258, 70, dark ? 62 : 55);
}
