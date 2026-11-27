// 27/11 round: Argentina time regardless of the browser zone, total training time, metric help.
import { describe, expect, test } from "vitest";
import { formatInstant, localToIso, parseUtc } from "../lib/dates";
import { dateTime, trainTotal } from "../lib/format";

describe("fechas en hora de Argentina", () => {
  test("un instante UTC se muestra 3 h antes", () => {
    expect(dateTime("2026-11-27T15:00:05Z")).toBe("27/11/2026 12:00:05");
    expect(dateTime("2026-11-27T15:00:05+00:00")).toBe("27/11/2026 12:00:05");
  });
  test("una marca sin zona se toma como UTC", () => {
    expect(parseUtc("2026-11-27T02:30:00").toISOString()).toBe("2026-11-27T02:30:00.000Z");
    expect(formatInstant("2026-11-27T02:30:00", "hourMinute")).toBe("23:30");
  });
  test("los filtros datetime-local se leen en hora de Argentina", () => {
    expect(localToIso("2026-11-27T12:00")).toBe("2026-11-27T15:00:00.000Z");
    expect(localToIso("")).toBeUndefined();
  });
});

test("entrenamiento (total) = búsqueda CV + ajuste final + kernel final (datos sintéticos)", () => {
  expect(trainTotal({ cv_search_s: { value: 10 }, train_s: { value: 0.5 }, train_kernel_s: { value: 2 } })).toBe(12.5);
  expect(trainTotal({ cv_search_s: { value: 10 }, train_s: { value: 0.5 }, train_kernel_s: null })).toBe(10.5);
  expect(trainTotal({ cv_search_s: null, train_s: { value: 0.5 } })).toBeNull();
});
