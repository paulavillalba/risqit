// "Ayuda" (contract 3.2.0, RF-AYU-01): the guided tour as text, to read at any time, with small
// animated illustrations (inline SVG animated from styles.css; still under
// prefers-reduced-motion). The sections and steps are the same as the tour's, for this profile.
import { PlayCircle } from "lucide-react";
import { PageHeader } from "../components/ui";
import { useAuth } from "../lib/auth";
import { GuideBadge, SectionArt } from "../tour/art";
import { useTour } from "../tour/Tour";
import { sectionsFor, stepsFor } from "../tour/steps";

export function HelpPage() {
  const { me } = useAuth();
  const { start } = useTour();
  const permissions = me?.permissions ?? [];
  const sections = sectionsFor(permissions);
  return (
    <>
      <div className="guide-hero">
        <GuideBadge />
        <PageHeader
          title="Ayuda"
          description="Guía de RisQit para tu perfil: lo mismo que el recorrido, para leer cuando quieras"
        >
          <button type="button" onClick={() => start(undefined, { reset: true })}>
            <PlayCircle size={16} aria-hidden="true" /> Ver recorrido de nuevo
          </button>
        </PageHeader>
      </div>
      <section className="card help-intro">
        <p>
          RisQit es un <strong>sistema de detección de intrusiones de red</strong> con aprendizaje automático, organizado
          según NIST SP 800-94: un <strong>sensor</strong> (tráfico simulado a partir de flujos de CIC-IDS2017 que el
          experimento nunca usó), un <strong>motor de detección</strong> con tres modelos (Random Forest, XGBoost y un
          QSVC simulado), una <strong>base</strong> de alertas, veredictos y auditoría, y esta <strong>consola</strong>.
          Las IPs son sintéticas: el tráfico es una simulación, no una red real.
        </p>
        <p className="muted small">
          Tu perfil es <strong>{me?.profile.name}</strong>: esta guía muestra solo lo que podés hacer con él.
        </p>
        <nav aria-label="Secciones de la guía" className="help-toc">
          {sections.map((s) => (
            <a key={s.id} href={`#ayuda-${s.id}`}>
              {s.title}
            </a>
          ))}
        </nav>
      </section>
      {sections.map((sec) => (
        <section
          key={sec.id}
          id={`ayuda-${sec.id}`}
          className="card help-section"
          aria-labelledby={`ayuda-${sec.id}-t`}
        >
          <div className="help-section-head">
            <SectionArt id={sec.id} className="help-art" />
            <div>
              <h2 id={`ayuda-${sec.id}-t`}>{sec.title}</h2>
              <p className="muted">{sec.summary}</p>
              {sec.id !== "ayuda" && sec.id !== "inicio" && (
                <button type="button" className="secondary" onClick={() => start(sec.id)}>
                  Recorrer esta sección
                </button>
              )}
            </div>
          </div>
          <ol className="help-steps">
            {stepsFor(permissions, sec.id).map((step) => (
              <li key={step.id}>
                <h3>{step.title}</h3>
                <p>{step.body}</p>
              </li>
            ))}
          </ol>
        </section>
      ))}
    </>
  );
}
