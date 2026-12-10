// Guided tour (contract 3.2.0, RF-AYU-01): the welcome on the first login, the spotlight tour
// and the context the "Ayuda" button and page use to replay it. No library: a fixed layer with
// a "hole" (box-shadow) over the highlighted element and a tooltip next to it. Everything is
// styled from styles.css (strict CSP: no inline <style>); positions are set through the CSSOM.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { useLocation, useNavigate } from "react-router";
import { api, call } from "../api/client";
import { trapTab } from "../components/overlays";
import { useAuth } from "../lib/auth";
import { GuideBadge, SectionArt } from "./art";
import { NameRequiredDialog } from "./NameRequired";
import { postpone, postponedFor } from "./postpone";
import { SECTIONS, stepsFor, type SectionId, type TourStep } from "./steps";

const TARGET_WAIT_MS = 2500;

interface TourValue {
  /** Full tour (no section) or one section. `reset` marks it as not done first. */
  start: (section?: SectionId, opts?: { reset?: boolean }) => void;
  running: boolean;
}

const TourContext = createContext<TourValue>({ start: () => {}, running: false });

export function useTour(): TourValue {
  return useContext(TourContext);
}

function reducedMotion(): boolean {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}

function visible(el: Element): boolean {
  if (!(el instanceof HTMLElement) || el.closest("[hidden]")) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0;
}

/** First visible element among the step's candidates. */
export function findTarget(step: TourStep): HTMLElement | null {
  for (const t of step.targets) {
    // Targets are fixed identifiers (letters, ":", "/", "-", "_"): no quoting needed.
    for (const el of document.querySelectorAll(`[data-tour="${t}"]`))
      if (visible(el)) return el as HTMLElement;
  }
  return null;
}

export function TourProvider({ children }: { children: ReactNode }) {
  const { me } = useAuth();
  const qc = useQueryClient();
  const [run, setRun] = useState<{ steps: TourStep[]; full: boolean } | null>(null);
  const [welcomeClosed, setWelcomeClosed] = useState(false);
  const save = useMutation({
    mutationFn: (completed: boolean) => call(api.PUT("/api/auth/me/tour", { body: { completed } })),
    onSuccess: (data) => qc.setQueryData(["me"], data),
  });
  const saveTour = save.mutate; // stable across renders

  const start = useCallback(
    (section?: SectionId, opts?: { reset?: boolean }) => {
      if (!me) return;
      const steps = stepsFor(me.permissions, section);
      if (!steps.length) return;
      if (opts?.reset) saveTour(false);
      setWelcomeClosed(true);
      setRun({ steps, full: !section });
    },
    [me, saveTour],
  );

  const finish = useCallback(
    (how: "done" | "skip") => {
      // Finishing or skipping the full tour marks it as done; a section never changes it.
      if (run?.full) saveTour(true);
      void how; // "done" and "skip" are recorded the same way (decision D23)
      setRun(null);
    },
    [run, saveTour],
  );

  const value = useMemo(() => ({ start, running: !!run }), [start, run]);
  // Accounts without a given name or surname (migrated, decision D33) complete it first.
  const askName = !!me && !me.must_change_password && me.name_missing === true;
  const offerWelcome =
    !!me &&
    !askName &&
    me.tour_completed === false &&
    !me.must_change_password &&
    !run &&
    !welcomeClosed &&
    !postponedFor(me.id);

  return (
    <TourContext.Provider value={value}>
      {children}
      {askName && <NameRequiredDialog />}
      {offerWelcome && (
        <WelcomeDialog
          profile={me.profile.name}
          onStart={() => start()}
          onLater={() => {
            postpone(me.id);
            setWelcomeClosed(true);
          }}
        />
      )}
      {run && <TourOverlay steps={run.steps} onFinish={finish} />}
    </TourContext.Provider>
  );
}

function WelcomeDialog({ profile, onStart, onLater }: { profile: string; onStart: () => void; onLater: () => void }) {
  const id = useId();
  const desc = useId();
  const primary = useRef<HTMLButtonElement>(null);
  useEffect(() => primary.current?.focus(), []);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onLater();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onLater]);
  return createPortal(
    <>
      <div className="overlay-scrim tour-scrim" aria-hidden="true" />
      <div className="dialog welcome-dialog guide-frame" role="dialog" aria-modal="true" aria-labelledby={id} aria-describedby={desc} onKeyDown={trapTab}>
        <GuideBadge />
        <WelcomeArt />
        <h2 id={id}>Te damos la bienvenida a RisQit</h2>
        <div id={desc} className="dialog-body">
          <p>
            RisQit es un <strong>sistema de detección de intrusiones de red</strong> (NIST SP 800-94): un sensor de
            tráfico simulado, un motor de detección con Random Forest, XGBoost y un QSVC simulado, una base de alertas y
            esta consola para el triaje.
          </p>
          <p>
            El tráfico es <strong>simulado</strong>: flujos de CIC-IDS2017 que el experimento nunca usó, con IPs
            sintéticas. No vigila una red real.
          </p>
          <p className="muted small">
            El recorrido te muestra en un par de minutos lo que podés hacer con tu perfil ({profile}). Lo podés repetir
            cuando quieras desde «Ayuda».
          </p>
        </div>
        <div className="dialog-actions">
          <button type="button" className="secondary" onClick={onLater}>
            Más tarde
          </button>
          <button ref={primary} type="button" onClick={onStart}>
            Hacer el recorrido
          </button>
        </div>
      </div>
    </>,
    document.body,
  );
}

/** Small animated illustration of the welcome: two "classifiers" splitting a flow of points. */
function WelcomeArt() {
  return (
    <svg className="welcome-art" viewBox="0 0 240 64" role="presentation" aria-hidden="true">
      <rect x="0" y="8" width="240" height="48" rx="12" className="art-panel" />
      {[0, 1, 2, 3, 4].map((i) => (
        <circle key={i} className={`art-flow art-flow-${i}`} cx="20" cy="32" r="4" />
      ))}
      <rect x="104" y="18" width="32" height="28" rx="6" className="art-box" />
      <path d="M112 32h16M120 24v16" className="art-cross" />
      <circle cx="212" cy="22" r="6" className="art-ok" />
      <circle cx="212" cy="42" r="6" className="art-bad" />
    </svg>
  );
}

type Rect = { top: number; left: number; width: number; height: number };
const PAD = 6;
const GAP = 14;

function placeTip(rect: Rect | null, tip: { width: number; height: number }) {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const clampX = (x: number) => Math.max(12, Math.min(x, vw - tip.width - 12));
  const clampY = (y: number) => Math.max(12, Math.min(y, vh - tip.height - 12));
  if (!rect) return { top: clampY((vh - tip.height) / 2), left: clampX((vw - tip.width) / 2), side: "center" };
  const right = rect.left + rect.width + PAD + GAP;
  if (right + tip.width <= vw - 12)
    return { top: clampY(rect.top + rect.height / 2 - tip.height / 2), left: right, side: "right" };
  const below = rect.top + rect.height + PAD + GAP;
  if (below + tip.height <= vh - 12) return { top: below, left: clampX(rect.left), side: "bottom" };
  const above = rect.top - PAD - GAP - tip.height;
  if (above >= 12) return { top: above, left: clampX(rect.left), side: "top" };
  return { top: clampY((vh - tip.height) / 2), left: clampX((vw - tip.width) / 2), side: "center" };
}

function TourOverlay({ steps, onFinish }: { steps: TourStep[]; onFinish: (how: "done" | "skip") => void }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [index, setIndex] = useState(0);
  const [rect, setRect] = useState<Rect | null>(null);
  const [ready, setReady] = useState(false);
  const target = useRef<HTMLElement | null>(null);
  const tipRef = useRef<HTMLDivElement>(null);
  const spotRef = useRef<HTMLDivElement>(null);
  const next = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  const bodyId = useId();
  const step = steps[index];
  const last = index === steps.length - 1;
  const section = SECTIONS.find((s) => s.id === step.section)?.title;

  // Go to the step's screen, then wait (briefly) for its element to show up.
  useEffect(() => {
    setReady(false);
    target.current = null;
    if (step.path && location.pathname !== step.path) {
      navigate(step.path);
      return;
    }
    const started = Date.now();
    const timer = window.setInterval(() => {
      const el = findTarget(step);
      if (el || Date.now() - started > TARGET_WAIT_MS) {
        window.clearInterval(timer);
        target.current = el;
        el?.scrollIntoView?.({ block: "center", inline: "nearest", behavior: reducedMotion() ? "auto" : "smooth" });
        setReady(true);
      }
    }, 80);
    return () => window.clearInterval(timer);
  }, [step, location.pathname, navigate]);

  // Follow the element while the page scrolls or resizes.
  useEffect(() => {
    if (!ready) return;
    let frame = 0;
    const measure = () => {
      const el = target.current;
      if (!el || !el.isConnected) return setRect(null);
      const r = el.getBoundingClientRect();
      setRect((prev) =>
        prev && prev.top === r.top && prev.left === r.left && prev.width === r.width && prev.height === r.height
          ? prev
          : { top: r.top, left: r.left, width: r.width, height: r.height },
      );
    };
    const loop = () => {
      measure();
      frame = window.requestAnimationFrame(loop);
    };
    loop();
    return () => window.cancelAnimationFrame(frame);
  }, [ready]);

  // Place the spotlight and the tooltip (CSSOM, allowed by the CSP).
  useLayoutEffect(() => {
    const spot = spotRef.current;
    if (spot && rect) {
      spot.style.top = `${rect.top - PAD}px`;
      spot.style.left = `${rect.left - PAD}px`;
      spot.style.width = `${rect.width + PAD * 2}px`;
      spot.style.height = `${rect.height + PAD * 2}px`;
    }
    const tip = tipRef.current;
    if (!tip) return;
    const place = placeTip(rect, { width: tip.offsetWidth, height: tip.offsetHeight });
    tip.style.top = `${place.top}px`;
    tip.style.left = `${place.left}px`;
    tip.dataset.side = place.side;
  }, [rect, ready, index]);

  useEffect(() => {
    if (ready) next.current?.focus({ preventScroll: true });
  }, [ready, index]);

  const go = useCallback(
    (delta: number) => {
      if (delta > 0 && last) return onFinish("done");
      setIndex((i) => Math.max(0, Math.min(steps.length - 1, i + delta)));
    },
    [last, onFinish, steps.length],
  );

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") onFinish("skip");
      else if (e.key === "ArrowRight") go(1);
      else if (e.key === "ArrowLeft") go(-1);
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [go, onFinish]);

  return createPortal(
    <div className="tour-layer" data-ready={ready ? "true" : "false"}>
      {rect ? (
        <div ref={spotRef} className="tour-spotlight" aria-hidden="true" />
      ) : (
        <div className="tour-backdrop" aria-hidden="true" />
      )}
      <div
        key={step.id}
        ref={tipRef}
        className="tour-tip guide-frame"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={bodyId}
        onKeyDown={trapTab}
        hidden={!ready}
      >
        <div className="tour-head">
          <GuideBadge />
          <p className="tour-count">
            Paso {index + 1} de {steps.length}
            {section && <span> · {section}</span>}
          </p>
        </div>
        <SectionArt id={step.section} className="tour-art" decorative />
        <h2 id={titleId}>{step.title}</h2>
        <p id={bodyId}>{step.body}</p>
        <div className="tour-progress" aria-hidden="true">
          {steps.map((s, i) => (
            <span key={s.id} className={i === index ? "dot current" : i < index ? "dot done" : "dot"} />
          ))}
        </div>
        <div className="tour-actions">
          <button type="button" className="link" onClick={() => onFinish("skip")}>
            Saltar
          </button>
          <span className="spacer" />
          <button type="button" className="secondary" onClick={() => go(-1)} disabled={index === 0}>
            Anterior
          </button>
          <button ref={next} type="button" onClick={() => go(1)}>
            {last ? "Terminar" : "Siguiente"}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
