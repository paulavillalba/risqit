// Every cell color of the confusion matrix and the heatmap, in both themes, has a text color
// with at least 4.5:1 (WCAG AA). Pure color math, no experiment data.
import { accessibleShade, contrastRatio, hslToHex, mixHex } from "../lib/colors";

const steps = Array.from({ length: 101 }, (_, i) => i / 100);

test.each([
  ["claro", "#ffffff", "#0d9474", "#e11d48"],
  ["oscuro", "#0d1330", "#10b981", "#f43f5e"],
])("matriz de confusión (%s): texto legible en cada celda", (_theme, surface, good, bad) => {
  for (const base of [good, bad])
    for (const s of steps) {
      const { background, color } = accessibleShade((x) => mixHex(surface, base, x), 0.12 + 0.78 * s);
      expect(contrastRatio(background, color)).toBeGreaterThanOrEqual(4.5);
    }
});

test("mapa de calor: texto legible en cada celda, en los dos temas", () => {
  for (const t of steps) {
    for (const shade of [(x: number) => hslToHex(258, 70, 20 + x * 52), (x: number) => hslToHex(258, 75, 96 - x * 58)]) {
      const { background, color } = accessibleShade(shade, t);
      expect(contrastRatio(background, color)).toBeGreaterThanOrEqual(4.5);
    }
  }
});
