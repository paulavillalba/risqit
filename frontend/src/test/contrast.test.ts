// Every cell color of the confusion matrix and the heatmap, in both themes, has a text color
// with at least 4.5:1 (WCAG AA). Pure color math, no experiment data.
import { accessibleShade, contrastRatio, heatShade, luminance, matrixBorder, matrixShade } from "../lib/colors";

const steps = Array.from({ length: 101 }, (_, i) => i / 100);

const SURFACE = { claro: "#ffffff", oscuro: "#0d1330" } as const;

test.each([
  ["claro", false],
  ["oscuro", true],
] as const)("matriz de confusión (%s): texto legible en cada celda", (theme, dark) => {
  for (const kind of ["good", "bad"] as const)
    for (const t of steps) {
      const { background, color } = accessibleShade(matrixShade(kind, dark), t);
      expect(contrastRatio(background, color)).toBeGreaterThanOrEqual(4.5);
      void theme;
    }
});

/** Hue of "#rrggbb" in degrees. */
function hue(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b);
  const d = max - Math.min(r, g, b);
  if (!d) return 0;
  const h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return (h * 60 + 360) % 360;
}

test.each([
  ["claro", false],
  ["oscuro", true],
] as const)("matriz de confusión (%s): errores en rojo y aciertos en verde, distinguibles del fondo", (theme, dark) => {
  const surface = SURFACE[theme];
  for (const t of steps) {
    const bad = accessibleShade(matrixShade("bad", dark), t).background;
    const good = accessibleShade(matrixShade("good", dark), t).background;
    expect(Math.min(hue(bad), 360 - hue(bad))).toBeLessThan(20); // red
    expect(Math.abs(hue(good) - 158)).toBeLessThan(15); // green
    // Even the weakest cell is clearly apart from the card surface.
    for (const bg of [bad, good]) expect(Math.abs(luminance(bg) - luminance(surface))).toBeGreaterThan(dark ? 0.03 : 0.05);
  }
  // The borders separate every cell from the card (non-text contrast, 3:1).
  for (const kind of ["good", "bad"] as const) expect(contrastRatio(matrixBorder(kind, dark), surface)).toBeGreaterThanOrEqual(3);
});

test("mapa de calor: texto legible en cada celda, en los dos temas", () => {
  for (const t of steps) {
    for (const dark of [false, true]) {
      const { background, color } = accessibleShade(heatShade(dark), t);
      expect(contrastRatio(background, color)).toBeGreaterThanOrEqual(4.5);
    }
  }
});
