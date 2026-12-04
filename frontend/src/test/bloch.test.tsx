// Bloch sphere of the public screens: decorative, still under prefers-reduced-motion and paused
// while the tab is hidden. The canvas context is a stub that counts the frames.
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { BlochSphere } from "../components/BlochSphere";
import { LoginPage, RegisterPage } from "../pages/Login";
import { mockApi, renderWith, reply } from "./helpers";

let frames: Map<number, FrameRequestCallback>;
let draws: number;
let hidden: boolean;
let reduce: boolean;
let now: number;

/** Runs `n` animation frames, 20 ms apart. */
function run(n: number) {
  for (let i = 0; i < n; i++) {
    const pending = [...frames.values()];
    frames.clear();
    now += 20;
    pending.forEach((f) => f(now));
  }
}
function setHidden(value: boolean) {
  hidden = value;
  act(() => void document.dispatchEvent(new Event("visibilitychange")));
}

beforeEach(() => {
  frames = new Map();
  draws = 0;
  hidden = reduce = false;
  now = 1000;
  let id = 0;
  vi.stubGlobal("requestAnimationFrame", (f: FrameRequestCallback) => (frames.set(++id, f), id));
  vi.stubGlobal("cancelAnimationFrame", (n: number) => void frames.delete(n));
  vi.stubGlobal("matchMedia", () => ({ matches: reduce, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(600);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(function (this: HTMLCanvasElement) {
    const gradient = { addColorStop() {} };
    return new Proxy({ canvas: this } as Record<string, unknown>, {
      get: (target, key: string) =>
        key in target
          ? target[key]
          : key === "clearRect"
            ? () => void draws++
            : () => gradient,
    }) as unknown as CanvasRenderingContext2D;
  } as never);
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

test("con «reducir movimiento» dibuja un cuadro quieto y no anima", () => {
  reduce = true;
  render(<BlochSphere />);
  expect(screen.getByTestId("esfera-bloch").dataset.animated).toBe("false");
  expect(draws).toBeGreaterThan(0);
  expect(frames.size).toBe(0);
});

test("se anima, se pausa con la pestaña oculta y sigue al volver", () => {
  const { unmount } = render(<BlochSphere />);
  expect(screen.getByTestId("esfera-bloch").dataset.animated).toBe("true");
  let before = draws;
  run(5);
  expect(draws).toBe(before + 5);

  setHidden(true);
  before = draws;
  expect(frames.size).toBe(0);
  run(5);
  expect(draws).toBe(before);

  setHidden(false);
  before = draws;
  run(5);
  expect(draws).toBe(before + 5);
  unmount();
  expect(frames.size).toBe(0);
});

test("es decorativa y está en las pantallas públicas", async () => {
  mockApi({
    "GET /api/auth/me": reply(401, { detail: "Tenés que iniciar sesión." }),
    "GET /api/auth/registration": { mode: "con_aprobacion", google: false },
  });
  for (const page of [<LoginPage />, <RegisterPage />]) {
    const { unmount } = renderWith(page);
    const canvas = await screen.findByTestId("esfera-bloch");
    expect(canvas.getAttribute("aria-hidden")).toBe("true");
    expect(canvas.tabIndex).toBe(-1);
    unmount();
  }
});
