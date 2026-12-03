// Guided tour (contract 3.2.0, RF-AYU-01): the steps, grouped in sections, filtered by the
// profile's permissions. The same content feeds the overlay tour and the "Ayuda" page.
//
// Each step highlights a real element marked with `data-tour="<target>"` (the first candidate
// that is visible wins: e.g. the sidebar link, or its group's icon when the sidebar is a rail);
// if none is visible the tooltip is shown centered, without a spotlight.
import { DATASETS_READ, LAB_READ, P, hasAny } from "../lib/nav";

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
  { id: "inicio", title: "Primeros pasos", summary: "Qué es RisQit y cómo moverte por la aplicación." },
  { id: "panel", title: "Panel", summary: "El experimento de referencia y cómo leer sus métricas." },
  { id: "experimentos", title: "Experimentos", summary: "Tus conjuntos de datos, tus entrenamientos y la comparación." },
  { id: "analisis", title: "Clasificar e historial", summary: "Clasificar flujos con los modelos activos y revisar lo hecho." },
  { id: "administracion", title: "Administración", summary: "Cuentas, solicitudes, perfiles, configuración, modelos y auditoría." },
  { id: "ayuda", title: "Ayuda", summary: "Dónde volver a ver esta guía." },
];

const nav = (path: string, group: string) => [`nav:${path}`, `nav-group:${group}`];

export const STEPS: TourStep[] = [
  {
    id: "menu",
    section: "inicio",
    title: "El menú",
    body: "Las pantallas están agrupadas en Experimentos, Análisis y Administración. Solo ves las que tu perfil permite.",
    targets: ["sidebar"],
  },
  // --- Panel --------------------------------------------------------------------------------
  {
    id: "panel-selector",
    section: "panel",
    title: "Elegí el experimento",
    body: "El Panel muestra primero el experimento de referencia de la tesis. Con «Experimento» cambiás a un entrenamiento y lo buscás por nombre.",
    path: "/panel",
    targets: ["panel-selector", ...nav("/panel", "Experimentos")],
    anyOf: [P.VIEW_DASHBOARD],
  },
  {
    id: "panel-reference",
    section: "panel",
    title: "El experimento de referencia",
    body: "Random Forest, XGBoost, el QSVC simulado y el SVM clásico (control), con el mismo protocolo y el mismo conjunto de prueba de 10.000 flujos.",
    path: "/panel",
    targets: ["panel-filters", "panel-selector"],
    anyOf: [P.VIEW_DASHBOARD],
  },
  {
    id: "panel-metrics",
    section: "panel",
    title: "Cómo leer las métricas",
    body: "La tabla compara F1, precisión y exhaustividad (macro o micro) en la prueba; la (i) de cada métrica explica qué mide. El F1 de CV es la media ± el desvío entre pliegues.",
    path: "/panel",
    targets: ["panel-metrics", "panel-selector"],
    anyOf: [P.VIEW_DASHBOARD],
  },
  // --- Experimentos ---------------------------------------------------------------------------
  {
    id: "datasets",
    section: "experimentos",
    title: "Conjuntos de datos",
    body: "Subí un CSV propio. Antes de guardarlo ves un análisis previo (clases, atributos, columnas excluidas) y solo lo confirmás si el checklist pasa.",
    path: "/laboratorio/conjuntos",
    targets: ["datasets-new", ...nav("/laboratorio/conjuntos", "Experimentos")],
    anyOf: DATASETS_READ,
  },
  {
    id: "trainings",
    section: "experimentos",
    title: "Entrenamientos",
    body: "Desde un conjunto entrenás los 4 modelos con el protocolo de referencia. Hay un cupo de entrenamientos en cola o en curso por usuario: esperá a que termine uno para lanzar otro.",
    path: "/laboratorio/entrenamientos",
    targets: nav("/laboratorio/entrenamientos", "Experimentos"),
    anyOf: [P.TRAIN_MODELS, P.MANAGE_DATASETS],
  },
  {
    id: "trainings-read",
    section: "experimentos",
    title: "Entrenamientos",
    body: "Acá están los experimentos de los usuarios, con su nombre, su estado y sus resultados. Podés buscarlos por nombre y filtrarlos por usuario.",
    path: "/laboratorio/entrenamientos",
    targets: nav("/laboratorio/entrenamientos", "Experimentos"),
    anyOf: [P.VIEW_LAB],
  },
  {
    id: "comparison",
    section: "experimentos",
    title: "Comparación",
    body: "Clasificá un conjunto con los modelos de un entrenamiento y mirá los clásicos frente al cuántico, lado a lado.",
    path: "/laboratorio/comparacion",
    targets: nav("/laboratorio/comparacion", "Experimentos"),
    anyOf: LAB_READ,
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
    id: "requests",
    section: "administracion",
    title: "Solicitudes de cuenta",
    body: "Las cuentas pedidas con «Crear cuenta» o con Google esperan acá. Al aprobar elegís el perfil (Investigador por defecto) y revisás el usuario que propone RisQit (apellido + inicial), que podés cambiar; también podés rechazarlas con un motivo.",
    path: "/admin/usuarios",
    targets: ["tab:solicitudes", ...nav("/admin/usuarios", "Administración")],
    anyOf: [P.MANAGE_USERS],
  },
  {
    id: "users",
    section: "administracion",
    title: "Usuarios",
    body: "Altas, perfil, activación, desbloqueo y contraseñas. Las cuentas que crea un administrador eligen su contraseña en el primer ingreso.",
    path: "/admin/usuarios",
    targets: nav("/admin/usuarios", "Administración"),
    anyOf: [P.MANAGE_USERS],
  },
  {
    id: "profiles",
    section: "administracion",
    title: "Perfiles",
    body: "Cada perfil es un conjunto de permisos. Administrador, Investigador y Lector vienen sembrados y se pueden editar.",
    path: "/admin/perfiles",
    targets: nav("/admin/perfiles", "Administración"),
    anyOf: [P.MANAGE_PROFILES],
  },
  {
    id: "settings",
    section: "administracion",
    title: "Configuración",
    body: "Límites de los lotes y de los experimentos, el cupo de entrenamientos y el registro de usuarios: con aprobación, abierto o cerrado.",
    path: "/admin/configuracion",
    targets: ["setting:registro_usuarios", ...nav("/admin/configuracion", "Administración")],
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
    body: "Registro de solo agregado: inicios de sesión, cambios de cuentas y de configuración, entrenamientos y exportaciones.",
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
    // The Lector reads trainings; whoever trains gets the version about training instead.
    (s) => s.id !== "trainings-read" || !hasAny(perms, [P.TRAIN_MODELS, P.MANAGE_DATASETS]),
  );
}

/** Sections with at least one step for this user (the "Ayuda" menu and page). */
export function sectionsFor(permissions: Iterable<string>): TourSection[] {
  const perms = [...permissions];
  return SECTIONS.filter((sec) => stepsFor(perms, sec.id).length > 0);
}
