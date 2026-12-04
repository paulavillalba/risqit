// Right half of the public screens (login, registration, recovery, reset): a Bloch sphere with a
// precessing state vector, and a one-line caption. Decorative canvas (aria-hidden, not focusable),
// painted by lib/bloch.ts. At most 60 frames per second, nothing while the tab or the panel is
// hidden (narrow screens), and one still frame under prefers-reduced-motion.
import { useEffect, useRef } from "react";
import { createBlochPainter } from "../lib/bloch";

const FRAME_MS = 1000 / 60;

export function BlochSphere() {
  const stageRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const stage = stageRef.current;
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!stage || !canvas || !ctx) return; // no canvas support (e.g. the test DOM)
    const painter = createBlochPainter(ctx);
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const still = () => reduced?.matches === true;
    let width = 0;
    let height = 0;
    let ratio = 0;
    let raf = 0;
    let due = 0; // when the next frame may be drawn
    let last = 0;
    let time = 0; // own clock: it stops with the animation, so nothing jumps when it resumes
    let x = 0, y = 0, targetX = 0, targetY = 0; // pointer, eased

    function fit() {
      width = canvas!.clientWidth;
      height = canvas!.clientHeight;
      ratio = window.devicePixelRatio || 1;
      if (width && height) painter.resize(width, height, Math.min(ratio, 2));
    }
    const paint = () => {
      if (width && height) painter.draw(time, x, y);
    };
    function loop(now: number) {
      raf = requestAnimationFrame(loop);
      if (now < due - 1) return; // faster screens: cap at ~60 fps
      due = Math.max(due + FRAME_MS, now);
      const dt = last ? Math.min((now - last) / 1000, 0.05) : 0;
      last = now;
      time += dt;
      const ease = 1 - Math.exp(-dt * 2.5);
      x += (targetX - x) * ease;
      y += (targetY - y) * ease;
      if (window.devicePixelRatio !== ratio) fit(); // moved to another screen
      paint();
    }
    /** Starts or stops the loop according to the tab, the panel and the motion preference. */
    function update() {
      cancelAnimationFrame(raf);
      raf = 0;
      last = 0;
      const animated = !still();
      canvas!.dataset.animated = String(animated);
      if (!animated) time = x = y = targetX = targetY = 0; // the still frame is always the same
      if (!document.hidden) paint();
      if (animated && !document.hidden && width && height) raf = requestAnimationFrame(loop);
    }
    const setTheme = () => {
      painter.setTheme(document.documentElement.dataset.theme !== "dark");
      paint();
    };
    const onMove = (e: PointerEvent) => {
      if (still()) return;
      const box = canvas!.getBoundingClientRect();
      const dx = (e.clientX - box.left - box.width / 2) / (stage!.clientWidth / 2);
      const dy = (e.clientY - box.top - box.height / 2) / (stage!.clientHeight / 2);
      const norm = Math.max(1, Math.hypot(dx, dy));
      targetX = dx / norm;
      targetY = dy / norm;
    };
    const onLeave = () => {
      targetX = targetY = 0;
    };

    fit();
    setTheme();
    update();
    const sizes = new ResizeObserver(() => {
      fit();
      update();
    });
    sizes.observe(canvas);
    const themes = new MutationObserver(setTheme);
    themes.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    // The canvas does not repaint by itself when the font of the labels arrives.
    let mounted = true;
    document.fonts?.load('500 16px "JetBrains Mono"').then(() => mounted && !raf && paint(), () => {});
    stage.addEventListener("pointermove", onMove, { passive: true });
    stage.addEventListener("pointerleave", onLeave);
    document.addEventListener("visibilitychange", update);
    reduced?.addEventListener?.("change", update);
    return () => {
      mounted = false;
      cancelAnimationFrame(raf);
      sizes.disconnect();
      themes.disconnect();
      stage.removeEventListener("pointermove", onMove);
      stage.removeEventListener("pointerleave", onLeave);
      document.removeEventListener("visibilitychange", update);
      reduced?.removeEventListener?.("change", update);
    };
  }, []);

  return (
    <div className="auth-stage" ref={stageRef}>
      <canvas ref={canvasRef} className="bloch-canvas" aria-hidden="true" data-testid="esfera-bloch" />
      <div className="auth-caption">
        {/* ris|q⟩it: the bracket is drawn, because the bundled fonts do not have that glyph */}
        <p className="auth-wordmark" aria-hidden="true">
          ris
          <span>
            |q
            <svg viewBox="0 0 8 20" focusable="false">
              <path d="M1.5 1.5 6.5 10l-5 8.5" />
            </svg>
          </span>
          it
        </p>
        <p>Compará clasificadores clásicos y cuánticos simulados con el mismo protocolo.</p>
      </div>
    </div>
  );
}
