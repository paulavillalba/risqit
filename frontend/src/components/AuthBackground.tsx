// Animated background of the public screens (login, registration, recovery, reset): a curved
// wireframe mesh, like a warped space-time grid, with a slowly drifting "well" and glowing
// nodes joined by faint links (a nod to entangled qubits). Our own canvas code: no libraries
// (strict CSP). Budget: at most 30 frames per second, nothing while the tab is hidden, and a
// single still frame under prefers-reduced-motion. The canvas is fixed behind the card and
// aria-hidden, so it never shifts the layout nor reaches assistive technology.
import { useEffect, useRef } from "react";

const FRAME_MS = 1000 / 30;
const COLS = 34;
const ROWS = 24;
const NODES = 16;

type Palette = {
  top: string;
  bottom: string;
  line: [number, number, number];
  glow: [number, number, number];
  accent: [number, number, number];
  lineAlpha: number;
};

const DARK: Palette = {
  top: "#0d1433",
  bottom: "#050817",
  line: [139, 92, 246], // violet
  glow: [167, 139, 250],
  accent: [34, 211, 238], // a touch of cyan
  lineAlpha: 0.5,
};
const LIGHT: Palette = {
  top: "#f6f4ff",
  bottom: "#e4e0fa",
  line: [76, 29, 149],
  glow: [109, 40, 217],
  accent: [8, 145, 178],
  lineAlpha: 0.32,
};

const rgba = ([r, g, b]: [number, number, number], a: number) => `rgba(${r},${g},${b},${a.toFixed(3)})`;

interface Node {
  x: number;
  z: number;
  speed: number;
  radius: number;
  phase: number;
  cyan: boolean;
}

/** Deterministic pseudo-random numbers, so the still frame is always the same. */
function seeded(seed: number) {
  let s = seed;
  return () => {
    s = (s * 1664525 + 1013904223) % 4294967296;
    return s / 4294967296;
  };
}

function makeNodes(): Node[] {
  const rand = seeded(42);
  return Array.from({ length: NODES }, (_, i) => ({
    x: rand() * 3.2 - 1.6,
    z: 1.4 + rand() * 3.6,
    speed: 0.04 + rand() * 0.08,
    radius: 0.35 + rand() * 1.1,
    phase: rand() * Math.PI * 2,
    cyan: i % 4 === 0,
  }));
}

export function AuthBackground() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return; // no canvas support (e.g. the test DOM): the CSS gradient stays
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const nodes = makeNodes();
    let width = 0;
    let height = 0;
    let raf = 0;
    let last = 0;
    // Pointer, eased: parallax and a local warp around it.
    const pointer = { x: 0.5, y: 0.5, tx: 0.5, ty: 0.5, active: false };

    function resize() {
      const ratio = Math.min(window.devicePixelRatio || 1, 1.5); // CPU budget
      width = window.innerWidth;
      height = window.innerHeight;
      canvas!.width = Math.round(width * ratio);
      canvas!.height = Math.round(height * ratio);
      ctx!.setTransform(ratio, 0, 0, ratio, 0, 0);
    }

    function draw(t: number) {
      const palette = document.documentElement.dataset.theme === "light" ? LIGHT : DARK;
      pointer.x += (pointer.tx - pointer.x) * 0.06;
      pointer.y += (pointer.ty - pointer.y) * 0.06;
      const sky = ctx!.createLinearGradient(0, 0, 0, height);
      sky.addColorStop(0, palette.top);
      sky.addColorStop(1, palette.bottom);
      ctx!.fillStyle = sky;
      ctx!.fillRect(0, 0, width, height);

      const time = t / 1000;
      // The well drifts on a slow ellipse; the pointer adds parallax to the whole mesh.
      const wellX = Math.sin(time * 0.07) * 0.9;
      const wellZ = 3.1 + Math.cos(time * 0.05) * 0.8;
      const parallaxX = (pointer.x - 0.5) * 40;
      const parallaxY = (pointer.y - 0.5) * 24;
      const horizon = height * 0.36;
      const px = pointer.x * width;
      const py = pointer.y * height;
      const warpR2 = (Math.min(width, height) * 0.16) ** 2;

      const heightAt = (x: number, z: number) => {
        const dx = x - wellX;
        const dz = z - wellZ;
        const well = -0.55 * Math.exp(-(dx * dx + dz * dz) / 0.7);
        const ripple = 0.05 * Math.sin(1.6 * x + time * 0.5) * Math.cos(1.1 * z - time * 0.35);
        return well + ripple;
      };
      const project = (x: number, z: number, h: number): [number, number] => {
        const scale = 1 / z;
        let sx = width / 2 + x * width * 0.62 * scale + parallaxX * scale;
        let sy = horizon + (0.62 - h) * height * 0.62 * scale + parallaxY * scale;
        if (pointer.active) {
          const dx = sx - px;
          const dy = sy - py;
          const pull = Math.exp(-(dx * dx + dy * dy) / warpR2);
          sx -= dx * pull * 0.18; // the mesh gathers gently under the pointer
          sy -= dy * pull * 0.18 - pull * 10;
        }
        return [sx, sy];
      };

      // Mesh points, rows from far (z = 6) to near (z = 0.9).
      const points: [number, number, number][][] = [];
      for (let r = 0; r < ROWS; r++) {
        const z = 6 - (r / (ROWS - 1)) * 5.1;
        const row: [number, number, number][] = [];
        for (let c = 0; c < COLS; c++) {
          const x = -2.2 + (c / (COLS - 1)) * 4.4;
          const h = heightAt(x, z);
          const [sx, sy] = project(x, z, h);
          row.push([sx, sy, h]);
        }
        points.push(row);
      }
      ctx!.lineWidth = 1;
      for (let r = 0; r < ROWS; r++) {
        const depth = r / (ROWS - 1); // 0 far, 1 near
        ctx!.strokeStyle = rgba(palette.line, palette.lineAlpha * (0.15 + depth * 0.65));
        ctx!.beginPath();
        points[r].forEach(([x, y], c) => (c ? ctx!.lineTo(x, y) : ctx!.moveTo(x, y)));
        ctx!.stroke();
      }
      for (let c = 0; c < COLS; c++) {
        const edge = 1 - Math.abs(c / (COLS - 1) - 0.5) * 1.4;
        const grad = ctx!.createLinearGradient(0, horizon, 0, height);
        grad.addColorStop(0, rgba(palette.line, 0));
        grad.addColorStop(1, rgba(palette.line, palette.lineAlpha * 0.7 * edge));
        ctx!.strokeStyle = grad;
        ctx!.beginPath();
        for (let r = 0; r < ROWS; r++) {
          const [x, y] = points[r][c];
          if (r) ctx!.lineTo(x, y);
          else ctx!.moveTo(x, y);
        }
        ctx!.stroke();
      }

      // Nodes orbit the well; near ones are linked with faint lines.
      const placed = nodes.map((n) => {
        const angle = n.phase + time * n.speed;
        const x = wellX + Math.cos(angle) * n.radius * 1.3 + (n.x - wellX) * 0.35;
        const z = Math.max(1.1, wellZ + Math.sin(angle) * n.radius + (n.z - wellZ) * 0.35);
        const [sx, sy] = project(x, z, heightAt(x, z) + 0.06);
        return { sx, sy, size: 2.2 + 3.4 / z, node: n, twinkle: 0.65 + 0.35 * Math.sin(time * 1.3 + n.phase) };
      });
      for (let i = 0; i < placed.length; i++) {
        for (let j = i + 1; j < placed.length; j++) {
          const a = placed[i];
          const b = placed[j];
          const d = Math.hypot(a.sx - b.sx, a.sy - b.sy);
          if (d < 170) {
            ctx!.strokeStyle = rgba(palette.accent, 0.22 * (1 - d / 170));
            ctx!.beginPath();
            ctx!.moveTo(a.sx, a.sy);
            ctx!.lineTo(b.sx, b.sy);
            ctx!.stroke();
          }
        }
      }
      for (const p of placed) {
        const color = p.node.cyan ? palette.accent : palette.glow;
        const halo = ctx!.createRadialGradient(p.sx, p.sy, 0, p.sx, p.sy, p.size * 5);
        halo.addColorStop(0, rgba(color, 0.55 * p.twinkle));
        halo.addColorStop(1, rgba(color, 0));
        ctx!.fillStyle = halo;
        ctx!.beginPath();
        ctx!.arc(p.sx, p.sy, p.size * 5, 0, Math.PI * 2);
        ctx!.fill();
        ctx!.fillStyle = rgba(color, 0.95);
        ctx!.beginPath();
        ctx!.arc(p.sx, p.sy, p.size * 0.6, 0, Math.PI * 2);
        ctx!.fill();
      }
    }

    const still = () => reduced?.matches === true;
    function loop(t: number) {
      raf = requestAnimationFrame(loop);
      if (t - last < FRAME_MS) return; // cap at ~30 fps
      last = t;
      draw(t);
    }
    function start() {
      cancelAnimationFrame(raf);
      raf = 0;
      canvas!.dataset.animated = String(!still());
      if (still() || document.hidden) {
        draw(20_000); // one still frame, always the same
        return;
      }
      raf = requestAnimationFrame(loop);
    }
    const onMove = (e: PointerEvent) => {
      if (still()) return;
      pointer.tx = e.clientX / Math.max(width, 1);
      pointer.ty = e.clientY / Math.max(height, 1);
      pointer.active = true;
    };
    const onLeave = () => {
      pointer.active = false;
      pointer.tx = 0.5;
      pointer.ty = 0.5;
    };
    const onResize = () => {
      resize();
      if (!raf) draw(20_000);
    };

    resize();
    start();
    window.addEventListener("resize", onResize);
    window.addEventListener("pointermove", onMove, { passive: true });
    document.documentElement.addEventListener("pointerleave", onLeave);
    document.addEventListener("visibilitychange", start);
    reduced?.addEventListener?.("change", start);
    // Theme switches redraw the still frame at once (the loop picks them up by itself).
    const themes = new MutationObserver(() => !raf && draw(20_000));
    themes.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("pointermove", onMove);
      document.documentElement.removeEventListener("pointerleave", onLeave);
      document.removeEventListener("visibilitychange", start);
      reduced?.removeEventListener?.("change", start);
      themes.disconnect();
    };
  }, []);

  return <canvas ref={ref} className="auth-background" aria-hidden="true" data-testid="fondo-animado" />;
}
