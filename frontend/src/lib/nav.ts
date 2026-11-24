// Grouped sidebar. Items without permission are hidden; authorization stays with the API.

export const P = {
  VIEW_DASHBOARD: "ver_panel",
  CLASSIFY: "clasificar_flujos",
  VIEW_HISTORY: "ver_historial",
  MANAGE_USERS: "gestionar_usuarios",
  MANAGE_PROFILES: "gestionar_perfiles",
  VIEW_AUDIT: "ver_auditoria",
  EDIT_SETTINGS: "modificar_configuracion",
  VIEW_ALERTS: "ver_alertas",
  MANAGE_ALERTS: "gestionar_alertas",
  RECORD_FEEDBACK: "registrar_retroalimentacion",
  RUN_SIMULATION: "ejecutar_simulacion",
  VIEW_LAB: "ver_laboratorio",
  MANAGE_DATASETS: "gestionar_conjuntos_datos",
  TRAIN_MODELS: "entrenar_modelos",
  VIEW_SYSTEM_STATUS: "ver_estado_sistema",
  VIEW_ALL_DATASETS: "ver_todos_los_conjuntos",
} as const;

/** Same rule as the API's lab read routes: any of these grants read access. */
export const LAB_READ = [P.VIEW_LAB, P.MANAGE_DATASETS, P.TRAIN_MODELS];

export interface NavItem {
  label: string;
  path: string;
  /** Visible if the user has ANY of these permissions. */
  anyOf: string[];
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const NAV: NavGroup[] = [
  {
    label: "Monitoreo",
    items: [
      { label: "Panel", path: "/panel", anyOf: [P.VIEW_DASHBOARD] },
      { label: "Alertas", path: "/alertas", anyOf: [P.VIEW_ALERTS] },
      { label: "Simulación en vivo", path: "/simulacion", anyOf: [P.RUN_SIMULATION] },
    ],
  },
  {
    label: "Análisis",
    items: [
      { label: "Clasificar", path: "/clasificar", anyOf: [P.CLASSIFY] },
      { label: "Historial", path: "/historial", anyOf: [P.VIEW_HISTORY] },
    ],
  },
  {
    label: "Laboratorio",
    items: [
      { label: "Conjuntos de datos", path: "/laboratorio/conjuntos", anyOf: LAB_READ },
      { label: "Entrenamientos", path: "/laboratorio/entrenamientos", anyOf: LAB_READ },
      { label: "Comparación", path: "/laboratorio/comparacion", anyOf: LAB_READ },
    ],
  },
  {
    label: "Administración",
    items: [
      { label: "Usuarios", path: "/admin/usuarios", anyOf: [P.MANAGE_USERS] },
      { label: "Perfiles", path: "/admin/perfiles", anyOf: [P.MANAGE_PROFILES] },
      { label: "Auditoría", path: "/admin/auditoria", anyOf: [P.VIEW_AUDIT] },
      { label: "Modelos", path: "/admin/modelos", anyOf: [P.EDIT_SETTINGS] },
      { label: "Configuración", path: "/admin/configuracion", anyOf: [P.EDIT_SETTINGS] },
      { label: "Estado del sistema", path: "/admin/estado", anyOf: [P.VIEW_SYSTEM_STATUS] },
    ],
  },
];

export function hasAny(permissions: Iterable<string>, anyOf: string[]): boolean {
  const set = new Set(permissions);
  return anyOf.some((p) => set.has(p));
}

/** Groups and items the user can see; empty groups are dropped. */
export function visibleNav(permissions: Iterable<string>): NavGroup[] {
  const perms = [...permissions];
  return NAV.map((g) => ({ ...g, items: g.items.filter((i) => hasAny(perms, i.anyOf)) })).filter(
    (g) => g.items.length > 0,
  );
}

/** First screen the user can open (landing page after login). */
export function homePath(permissions: Iterable<string>): string {
  return visibleNav(permissions)[0]?.items[0]?.path ?? "/cuenta";
}
