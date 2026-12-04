// Painter of the Bloch sphere of the public screens (components/BlochSphere.tsx): plain canvas 2D,
// no libraries. Every buffer, gradient and sprite is created on setup, resize or theme change, so
// `draw` allocates nothing. Bloch frame: right-handed, z up (|0⟩ north, |1⟩ south). View frame:
// right, up, depth (towards the viewer).

const TAU = Math.PI * 2;
const DEG = Math.PI / 180;
const SPIN = TAU / 50; // one turn every 50 s about the vertical axis
const PITCH = 16 * DEG; // seen slightly from above
const MAX_TILT = 15 * DEG; // pointer parallax
const LEAN = 0.2; // how much the tip of the vector leans towards the pointer
const CAMERA = 5; // distance in radii (mild perspective)

const SEGMENTS = 48;
const MERIDIANS = 6; // full circles through the poles
const LATITUDES = [0, 30, -30, 60, -60];
const TRAIL = 44;
const TRAIL_SECONDS = 2.6;
const PARTICLES = 14;

interface Palette {
  wire: string;
  ink: string;
  from: string;
  to: string;
  glowA: string;
  glowB: string;
  front: number;
  back: number;
  axis: number;
  particle: number;
}
const DARK: Palette = {
  wire: "#a78bfa", ink: "#dcd6fb", from: "#8b5cf6", to: "#22d3ee",
  glowA: "167,139,250", glowB: "34,211,238", front: 0.34, back: 0.13, axis: 0.3, particle: 0.6,
};
const LIGHT: Palette = {
  wire: "#6d28d9", ink: "#4c1d95", from: "#7c3aed", to: "#0891b2",
  glowA: "124,58,237", glowB: "8,145,178", front: 0.3, back: 0.12, axis: 0.3, particle: 0.42,
};

/** Unit-sphere polylines: the meridians first, then the latitudes. */
function wireframe(): Float32Array {
  const lines = MERIDIANS + LATITUDES.length;
  const out = new Float32Array(lines * (SEGMENTS + 1) * 3);
  let k = 0;
  for (let l = 0; l < lines; l++) {
    const azimuth = (l / MERIDIANS) * Math.PI;
    const lat = (LATITUDES[l - MERIDIANS] ?? 0) * DEG;
    for (let s = 0; s <= SEGMENTS; s++) {
      const a = (s / SEGMENTS) * TAU;
      const meridian = l < MERIDIANS;
      out[k++] = meridian ? Math.sin(a) * Math.cos(azimuth) : Math.cos(lat) * Math.cos(a);
      out[k++] = meridian ? Math.sin(a) * Math.sin(azimuth) : Math.cos(lat) * Math.sin(a);
      out[k++] = meridian ? Math.cos(a) : Math.sin(lat);
    }
  }
  return out;
}

/** Orbits (radius, inclination, node, phase, speed), spread evenly: always the same picture. */
function orbits(): Float32Array {
  const out = new Float32Array(PARTICLES * 5);
  for (let i = 0; i < PARTICLES; i++) {
    const u = (i * 0.618034) % 1; // golden ratio: no clusters
    out.set([1.1 + 0.26 * u, (0.15 + 1.1 * ((i * 0.381966) % 1)) * (i % 2 ? 1 : -1), ((i * 0.754878) % 1) * TAU, u * TAU, 0.05 + 0.07 * u], i * 5);
  }
  return out;
}

export interface BlochPainter {
  resize(width: number, height: number, ratio: number): void;
  setTheme(light: boolean): void;
  /** `time` in seconds; pointer position relative to the center, inside the unit disc (y down). */
  draw(time: number, pointerX: number, pointerY: number): void;
}

export function createBlochPainter(ctx: CanvasRenderingContext2D): BlochPainter {
  const wire = wireframe();
  const particles = orbits();
  const points = wire.length / 3;
  const px = new Float32Array(points);
  const py = new Float32Array(points);
  const depth = new Float32Array(points);
  const spriteA = document.createElement("canvas");
  const spriteB = document.createElement("canvas");
  let palette = DARK;
  let arrow: CanvasGradient | string = DARK.to;
  let width = 0;
  let height = 0;
  let ratio = 1;
  let cx = 0;
  let cy = 0;
  let radius = 0;
  let labelSize = 0;
  let font = "";

  // Rotation of the current frame, and the last point (registers instead of returned objects).
  let cosA = 1, sinA = 0, cosP = 1, sinP = 0, cosR = 1, sinR = 0;
  let right = 0, up = 0, near = 0;
  let sx = 0, sy = 0;

  function rotate(x: number, y: number, z: number) {
    const toViewer = x * cosA - y * sinA;
    const side = x * sinA + y * cosA;
    const lift = z * cosP - toViewer * sinP;
    near = toViewer * cosP + z * sinP;
    right = side * cosR + lift * sinR;
    up = lift * cosR - side * sinR;
  }
  function place() {
    const scale = (radius * CAMERA) / (CAMERA - near);
    sx = cx + right * scale;
    sy = cy - up * scale;
  }
  /** Tip of the state vector at `t`: precession about z with a slow nutation. */
  function state(t: number, leanX: number, leanY: number) {
    const theta = 0.92 + 0.34 * Math.sin(0.23 * t);
    const phi = 0.7 + 0.5 * t;
    rotate(Math.sin(theta) * Math.cos(phi), Math.sin(theta) * Math.sin(phi), Math.cos(theta));
    right += leanX;
    up -= leanY;
    const norm = 1 / Math.sqrt(right * right + up * up + near * near); // stays on the surface
    right *= norm;
    up *= norm;
    near *= norm;
    place();
  }
  function strokeWire(front: boolean) {
    ctx.beginPath();
    for (let i = 0; i < points; i++) {
      if (i % (SEGMENTS + 1) === SEGMENTS) continue; // last point of its line
      if (depth[i] + depth[i + 1] >= 0 !== front) continue;
      ctx.moveTo(px[i], py[i]);
      ctx.lineTo(px[i + 1], py[i + 1]);
    }
    ctx.stroke();
  }
  function axis(x: number, y: number, z: number) {
    rotate(x, y, z);
    place();
    ctx.moveTo(sx, sy);
    rotate(-x, -y, -z);
    place();
    ctx.lineTo(sx, sy);
  }
  /** "|0⟩" or "|1⟩", just outside the outline in the direction of its pole. The bracket is drawn,
   * because the bundled fonts do not have that glyph. */
  function ket(digit: string, z: number) {
    rotate(0, 0, z);
    const out = (radius * 1.13) / Math.sqrt(right * right + up * up);
    sx = cx + right * out;
    sy = cy - up * out;
    const u = labelSize * 0.4;
    ctx.fillText(digit, sx, sy);
    ctx.beginPath();
    ctx.moveTo(sx - u * 1.7, sy - u * 1.7);
    ctx.lineTo(sx - u * 1.7, sy + u * 1.7);
    ctx.moveTo(sx + u * 1.5, sy - u * 1.7);
    ctx.lineTo(sx + u * 2.4, sy);
    ctx.lineTo(sx + u * 1.5, sy + u * 1.7);
    ctx.stroke();
  }
  function glow(sprite: HTMLCanvasElement, size: number, alpha: number) {
    ctx.globalAlpha = alpha;
    ctx.drawImage(sprite, sx - size, sy - size, size * 2, size * 2);
  }
  function paintSprite(sprite: HTMLCanvasElement, rgb: string) {
    sprite.width = sprite.height = 64;
    const c = sprite.getContext("2d");
    if (!c) return;
    const g = c.createRadialGradient(32, 32, 0, 32, 32, 32);
    g.addColorStop(0, `rgba(${rgb},1)`);
    g.addColorStop(0.18, `rgba(${rgb},0.55)`);
    g.addColorStop(1, `rgba(${rgb},0)`);
    c.fillStyle = g;
    c.fillRect(0, 0, 64, 64);
  }

  return {
    resize(w, h, dpr) {
      width = w;
      height = h;
      ratio = dpr;
      ctx.canvas.width = Math.round(w * dpr);
      ctx.canvas.height = Math.round(h * dpr);
      cx = w / 2;
      cy = h / 2;
      radius = Math.min(w, h) * 0.355;
      labelSize = Math.min(17, Math.max(12, radius * 0.075));
      font = `500 ${labelSize.toFixed(1)}px "JetBrains Mono", ui-monospace, monospace`;
    },
    setTheme(light) {
      palette = light ? LIGHT : DARK;
      paintSprite(spriteA, palette.glowA);
      paintSprite(spriteB, palette.glowB);
      // In unit coordinates: the transform of the shaft stretches it to the arrow's length.
      arrow = ctx.createLinearGradient(0, 0, 1, 0);
      arrow.addColorStop(0, palette.from);
      arrow.addColorStop(1, palette.to);
    },
    draw(time, pointerX, pointerY) {
      const spin = 0.35 + time * SPIN;
      const pitch = PITCH + pointerY * MAX_TILT;
      const roll = pointerX * MAX_TILT;
      cosA = Math.cos(spin);
      sinA = Math.sin(spin);
      cosP = Math.cos(pitch);
      sinP = Math.sin(pitch);
      cosR = Math.cos(roll);
      sinR = Math.sin(roll);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.lineCap = "butt";
      ctx.lineJoin = "round";

      for (let i = 0; i < points; i++) {
        rotate(wire[i * 3], wire[i * 3 + 1], wire[i * 3 + 2]);
        place();
        px[i] = sx;
        py[i] = sy;
        depth[i] = near;
      }
      ctx.strokeStyle = palette.wire;
      ctx.lineWidth = 1;
      ctx.globalAlpha = palette.back;
      strokeWire(false);
      ctx.globalAlpha = palette.axis;
      ctx.beginPath();
      axis(1, 0, 0);
      axis(0, 1, 0);
      axis(0, 0, 1);
      ctx.stroke();
      ctx.globalAlpha = palette.front;
      strokeWire(true);
      ctx.beginPath(); // silhouette, with the same perspective
      ctx.arc(cx, cy, (radius * CAMERA) / Math.sqrt(CAMERA * CAMERA - 1), 0, TAU);
      ctx.stroke();

      for (let i = 0; i < PARTICLES; i++) {
        const o = i * 5;
        const r = particles[o];
        const a = particles[o + 3] + time * particles[o + 4];
        const x = Math.cos(a) * r;
        const y = Math.sin(a) * r * Math.cos(particles[o + 1]);
        const z = Math.sin(a) * r * Math.sin(particles[o + 1]);
        const cn = Math.cos(particles[o + 2]);
        const sn = Math.sin(particles[o + 2]);
        rotate(x * cn - y * sn, x * sn + y * cn, z);
        place();
        const closeness = 0.5 + near / 2.8; // farther particles are smaller and fainter
        glow(i % 3 ? spriteA : spriteB, radius * (0.018 + 0.018 * closeness), palette.particle * (0.35 + 0.65 * closeness));
      }

      // Trail: the same path a moment ago, fading out.
      const leanX = pointerX * LEAN;
      const leanY = pointerY * LEAN;
      ctx.strokeStyle = palette.to;
      ctx.lineWidth = Math.max(1.5, radius * 0.009);
      state(time - TRAIL_SECONDS, leanX, leanY);
      for (let i = 1; i <= TRAIL; i++) {
        const f = i / TRAIL;
        ctx.globalAlpha = 0.7 * f * f;
        ctx.beginPath();
        ctx.moveTo(sx, sy);
        state(time - TRAIL_SECONDS * (1 - f), leanX, leanY);
        ctx.lineTo(sx, sy);
        ctx.stroke();
      }

      // State vector (the last point of the trail is its tip).
      glow(spriteB, radius * 0.17, 0.5);
      const dx = sx - cx;
      const dy = sy - cy;
      const length = Math.max(1, Math.sqrt(dx * dx + dy * dy));
      const cos = (dx / length) * ratio;
      const sin = (dy / length) * ratio;
      const head = Math.min(radius * 0.085, length * 0.6);
      const shaft = length - head * 0.8;
      const half = Math.max(1.25, radius * 0.0085);
      ctx.globalAlpha = 1;
      ctx.fillStyle = arrow;
      ctx.setTransform(cos * shaft, sin * shaft, -sin, cos, cx * ratio, cy * ratio);
      ctx.fillRect(0, -half, 1, half * 2);
      ctx.fillStyle = palette.to;
      ctx.setTransform(cos, sin, -sin, cos, sx * ratio, sy * ratio);
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(-head, head * 0.38);
      ctx.lineTo(-head * 0.78, 0);
      ctx.lineTo(-head, -head * 0.38);
      ctx.fill();
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);

      ctx.globalAlpha = 0.85;
      ctx.fillStyle = palette.ink;
      ctx.strokeStyle = palette.ink;
      ctx.lineWidth = 1.2;
      ctx.font = font;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ket("0", 1);
      ket("1", -1);
      ctx.globalAlpha = 1;
    },
  };
}
