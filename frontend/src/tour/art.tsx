// Visual identity of the guide (decided 03/12/2026): the "Guía" badge and the per-section
// illustrations shared by the tour, the welcome dialog and the Ayuda page. Inline SVG animated
// from styles.css (strict CSP), still under prefers-reduced-motion.
import { Compass } from "lucide-react";
import type { ReactNode } from "react";
import type { SectionId } from "./steps";

/** The badge that tells the guide apart from the rest of the app. */
export function GuideBadge() {
  return (
    <span className="guide-badge">
      <Compass size={13} aria-hidden="true" /> Guía
    </span>
  );
}

const LABELS: Record<SectionId, string> = {
  inicio: "Ilustración: el menú lateral con la pantalla actual resaltada",
  panel: "Ilustración: barras de métricas de cuatro modelos que crecen",
  experimentos: "Ilustración: un archivo CSV que sube y un checklist que se completa",
  analisis: "Ilustración: un flujo que entra a un clasificador y sale como benigno o ataque",
  administracion: "Ilustración: solicitudes de cuenta aprobadas y rechazadas",
  ayuda: "Ilustración: el botón de ayuda que late",
};

/** One small animated illustration per section (Ayuda, and every tour step of the section). */
export function SectionArt({
  id,
  className,
  decorative = false,
}: {
  id: SectionId;
  className: string;
  decorative?: boolean;
}) {
  const art: Record<SectionId, ReactNode> = {
    inicio: (
      <>
        <rect x="8" y="8" width="44" height="80" rx="8" className="art-panel" />
        {[0, 1, 2, 3].map((i) => (
          <rect key={i} x="16" y={20 + i * 16} width="28" height="8" rx="3" className="art-line" />
        ))}
        <rect x="13" y="16" width="34" height="16" rx="5" className="art-highlight art-slide" />
        <rect x="62" y="8" width="90" height="80" rx="8" className="art-panel" />
        <rect x="72" y="20" width="60" height="8" rx="3" className="art-line" />
        <rect x="72" y="36" width="70" height="40" rx="5" className="art-box" />
      </>
    ),
    panel: (
      <>
        <rect x="8" y="8" width="144" height="80" rx="8" className="art-panel" />
        {[0, 1, 2, 3].map((i) => (
          <rect key={i} x={28 + i * 30} y="22" width="18" height="56" rx="3" className={`art-bar art-bar-${i}`} />
        ))}
        <path d="M20 78h120" className="art-axis" />
      </>
    ),
    experimentos: (
      <>
        <rect x="8" y="8" width="144" height="80" rx="8" className="art-panel" />
        <path d="M24 30h22l8 8v30H24z" className="art-box" />
        <path d="M35 60V44m-6 6 6-6 6 6" className="art-arrow art-rise" />
        {[0, 1, 2].map((i) => (
          <g key={i} className={`art-check art-check-${i}`}>
            <rect x="74" y={24 + i * 18} width="12" height="12" rx="3" className="art-line" />
            <path d={`M76 ${31 + i * 18}l3 3 6-7`} className="art-tick" />
            <rect x="92" y={27 + i * 18} width="46" height="6" rx="3" className="art-line" />
          </g>
        ))}
      </>
    ),
    analisis: (
      <>
        <rect x="8" y="8" width="144" height="80" rx="8" className="art-panel" />
        <circle cx="24" cy="48" r="5" className="art-flow art-flow-0" />
        <circle cx="24" cy="48" r="5" className="art-flow art-flow-2" />
        <rect x="64" y="32" width="32" height="32" rx="6" className="art-box" />
        <path d="M72 48h16M80 40v16" className="art-cross" />
        <circle cx="134" cy="32" r="7" className="art-ok" />
        <circle cx="134" cy="64" r="7" className="art-bad" />
      </>
    ),
    administracion: (
      <>
        <rect x="8" y="8" width="144" height="80" rx="8" className="art-panel" />
        {[0, 1].map((i) => (
          <g key={i}>
            <circle cx="30" cy={32 + i * 32} r="8" className="art-line" />
            <rect x="44" y={28 + i * 32} width="56" height="8" rx="3" className="art-line" />
            <circle
              cx="128"
              cy={32 + i * 32}
              r="8"
              className={i === 0 ? "art-ok art-pop" : "art-bad art-pop art-pop-late"}
            />
          </g>
        ))}
      </>
    ),
    ayuda: (
      <>
        <rect x="8" y="8" width="144" height="80" rx="8" className="art-panel" />
        <circle cx="80" cy="48" r="20" className="art-highlight art-pulse" />
        <path d="M74 42a6 6 0 1 1 8 6c-2 1-2 2-2 5" className="art-arrow" />
        <circle cx="80" cy="58" r="1.8" className="art-dot" />
      </>
    ),
  };
  return (
    <svg
      className={className}
      viewBox="0 0 160 96"
      {...(decorative ? { "aria-hidden": true } : { role: "img", "aria-label": LABELS[id] })}
    >
      {art[id]}
    </svg>
  );
}
