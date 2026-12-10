// Guided tour (contract 3.2.0, RF-AYU-01): the steps, grouped in sections, filtered by the
// profile's permissions. The same content feeds the overlay tour and the "Ayuda" page.
//
// Each step highlights a real element marked with `data-tour="<target>"` (the first candidate
// that is visible wins: e.g. the sidebar link, or its group's icon when the sidebar is a rail);
// if none is visible the tooltip is shown centered, without a spotlight.
import { P, hasAny } from "../lib/nav";

export interface TourStep {
  id: string;
  section: SectionId;
  title: string;
  /** One or two short sentences. */
  body: string;
  /** Screen the step is shown on (the tour navigates there first). */
  path?: string;
  /** `data-tour` values, in order of preference. */
  targets: string[];
  /** Visible if the user has ANY of these permissions (none: everybody). */
  anyOf?: string[];
}

export type SectionId = "inicio" | "panel" | "experimentos" | "analisis" | "administracion" | "ayuda";

export interface TourSection {
  id: SectionId;
  title: string;
  summary: string;
}

export const SECTIONS: TourSection[] = [
  { id: "inicio", title: "Primeros pasos", summary: "Qué es RisQit (un IDS de red con aprendizaje automático) y cómo moverte." },
  { id: "panel", title: "Operaciones", summary: "El panel de operaciones, el sensor de tráfico simulado y la evaluación de los modelos." },
  { id: "experimentos", title: "Alertas y triaje", summary: "Cómo nace una alerta, su severidad, el triaje y el veredicto." },
  { id: "analisis", title: "Clasificar e historial", summary: "Clasificar flujos con los modelos activos y revisar lo hecho." },
  { id: "administracion", title: "Administración", summary: "Cuentas, perfiles, configuración, modelos, estado y auditoría." },
  { id: "ayuda", title: "Ayuda", summary: "Dónde volver a ver esta guía." },
];

const nav = (path: string, group: string) => [`nav:${path}`, `nav-group:${group}`];

export const STEPS: TourStep[] = [
  {
    id: "menu",
    section: "inicio",
    title: "El menú",
    body: "RisQit es un IDS de red (NIST SP 800-94): sensor, motor de detección, base de alertas y esta consola. Las pantallas están agrupadas en Operaciones, Análisis y Administración; solo ves las que tu perfil permite.",
    targets: ["sidebar"],
  },
  // --- Operaciones ----------------------------------------------------------------------------
  {
    id: "soc",
    section: "panel",
    title: "Panel de operaciones",
    body: "Alertas abiertas por severidad, alertas en el tiempo, por familia y por estado, el acuerdo entre los tres modelos y los orígenes con más alertas. Se actualiza solo.",
    path: "/panel",
    targets: ["soc-tiles", ...nav("/panel", "Operaciones")],
    anyOf: [P.VIEW_DASHBOARD],
  },
  {
    id: "sensor-control",
    section: "panel",
    title: "El sensor",
    body: "Iniciá o detené el tráfico simulado y elegí cuántos flujos por segundo. Son flujos de CIC-IDS2017 que el experimento nunca usó (ni la prueba ni el entrenamiento), con IPs sintéticas.",
    path: "/panel",
    targets: ["soc-sensor"],
    anyOf: [P.CONTROL_SIMULATION],
  },
  {
    id: "sensor-read",
    section: "panel",
    title: "El sensor",
    body: "El estado del tráfico simulado: si está en curso, a qué tasa y cuántos flujos generaron alertas. Lo inicia y lo detiene un administrador.",
    path: "/panel",
    targets: ["soc-sensor"],
    anyOf: [P.VIEW_DASHBOARD],
  },
  {
    id: "evaluation",
    section: "panel",
    title: "Evaluación de modelos",
    body: "Los resultados del experimento de referencia (la versión 1 de cada modelo) sobre el conjunto de prueba común de 10.000 flujos: F1, precisión, exhaustividad, matriz de confusión y tiempos.",
    path: "/evaluacion",
    targets: ["panel-metrics", ...nav("/evaluacion", "Operaciones")],
    anyOf: [P.VIEW_DASHBOARD],
  },
  // --- Alertas ---------------------------------------------------------------------------------
  {
    id: "alerts",
    section: "experimentos",
    title: "Alertas",
    body: "Nace cuando algún modelo detecta un ataque; la severidad es Crítica si los tres coinciden en la familia, Alta si los tres dicen ataque, Media si dos y Baja si uno. El mismo origen con la misma familia dentro de la ventana suma ocurrencias.",
    path: "/alertas",
    targets: nav("/alertas", "Operaciones"),
    anyOf: [P.VIEW_ALERTS],
  },
  {
    id: "triage",
    section: "experimentos",
    title: "Triaje",
    body: "Tomá una alerta (pasa a En revisión y queda asignada a vos), registrá el veredicto con la clase real y un comentario (Benigno = Falso positivo, una familia = Confirmada) y cerrala. Todo queda auditado.",
    path: "/alertas",
    targets: nav("/alertas", "Operaciones"),
    anyOf: [P.MANAGE_ALERTS],
  },
  {
    id: "notifications",
    section: "experimentos",
    title: "Notificaciones",
    body: "En «Mi cuenta» activás los resúmenes por correo de las alertas desde la severidad mínima configurada (Alta por defecto).",
    path: "/cuenta",
    targets: ["cuenta-notificaciones"],
    anyOf: [P.MANAGE_ALERTS],
  },
  // --- Análisis --------------------------------------------------------------------------------
  {
    id: "classify",
    section: "analisis",
    title: "Clasificar",
    body: "Clasificá un flujo del conjunto de prueba, un registro cargado a mano o un lote CSV. El QSVC responde después que los clásicos: lo calcula un trabajador aparte.",
    path: "/clasificar",
    targets: nav("/clasificar", "Análisis"),
    anyOf: [P.CLASSIFY],
  },
  {
    id: "history",
    section: "analisis",
    title: "Historial",
    body: "Cada clasificación queda registrada con la versión exacta del modelo que la respaldó. Se exporta en CSV o PDF.",
    path: "/historial",
    targets: nav("/historial", "Análisis"),
    anyOf: [P.VIEW_HISTORY],
  },
  // --- Administración --------------------------------------------------------------------------
  {
    id: "users",
    section: "administracion",
    title: "Usuarios",
    body: "Solo un administrador crea cuentas: el usuario elige su contraseña en el primer ingreso. También perfil, activación, desbloqueo y contraseñas.",
    path: "/admin/usuarios",
    targets: nav("/admin/usuarios", "Administración"),
    anyOf: [P.MANAGE_USERS],
  },
  {
    id: "profiles",
    section: "administracion",
    title: "Perfiles",
    body: "Cada perfil es un conjunto de permisos. Administrador, Analista y Auditor vienen sembrados y se pueden editar.",
    path: "/admin/perfiles",
    targets: nav("/admin/perfiles", "Administración"),
    anyOf: [P.MANAGE_PROFILES],
  },
  {
    id: "settings",
    section: "administracion",
    title: "Configuración",
    body: "La tasa máxima del sensor, la ventana de agrupación de alertas y las notificaciones: severidad mínima, ventana del resumen y tope de correos por hora.",
    path: "/admin/configuracion",
    targets: ["setting:notificacion_severidad_minima", ...nav("/admin/configuracion", "Administración")],
    anyOf: [P.EDIT_SETTINGS],
  },
  {
    id: "models",
    section: "administracion",
    title: "Modelos",
    body: "Los modelos del experimento de referencia y cuál está activo por algoritmo y tarea. Cada artefacto se verifica con su SHA-256 antes de cargarse.",
    path: "/admin/modelos",
    targets: nav("/admin/modelos", "Administración"),
    anyOf: [P.EDIT_SETTINGS],
  },
  {
    id: "status",
    section: "administracion",
    title: "Estado del sistema",
    body: "Colas, trabajadores (el cuántico y el de entrenamiento), modelos cargados y tiempos.",
    path: "/admin/estado",
    targets: nav("/admin/estado", "Administración"),
    anyOf: [P.VIEW_SYSTEM_STATUS],
  },
  {
    id: "audit",
    section: "administracion",
    title: "Auditoría",
    body: "Registro de solo agregado: inicios de sesión, cambios de cuentas y de configuración, el sensor, el triaje de alertas, los veredictos y los correos.",
    path: "/admin/auditoria",
    targets: nav("/admin/auditoria", "Administración"),
    anyOf: [P.VIEW_AUDIT],
  },
  // --- Ayuda ------------------------------------------------------------------------------------
  {
    id: "help",
    section: "ayuda",
    title: "¿Querés verlo de nuevo?",
    body: "«Ayuda» repite el recorrido completo o una sección, y abre la guía para leerla cuando quieras.",
    targets: ["help-button"],
  },
];

/** The steps a user sees, in order; `section` limits them to one section. */
export function stepsFor(permissions: Iterable<string>, section?: SectionId): TourStep[] {
  const perms = [...permissions];
  return STEPS.filter((s) => (!s.anyOf || hasAny(perms, s.anyOf)) && (!section || s.section === section)).filter(
    // Who controls the sensor gets that version of the step instead of the read-only one.
    (s) => s.id !== "sensor-read" || !hasAny(perms, [P.CONTROL_SIMULATION]),
  );
}

/** Sections with at least one step for this user (the "Ayuda" menu and page). */
export function sectionsFor(permissions: Iterable<string>): TourSection[] {
  const perms = [...permissions];
  return SECTIONS.filter((sec) => stepsFor(perms, sec.id).length > 0);
}
