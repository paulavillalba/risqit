// Grouped sidebar. Items without permission are hidden; authorization stays with the API.
import {
  Activity,
  Boxes,
  BrainCircuit,
  Columns2,
  Database,
  FlaskConical,
  Gauge,
  History,
  LayoutDashboard,
  type LucideIcon,
  Radar,
  ScanSearch,
  ScrollText,
  Settings,
  Settings2,
  ShieldCheck,
  Siren,
  UserCog,
  Users,
} from "lucide-react";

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
  icon: LucideIcon;
  /** One-line description shown under the page title. */
  description: string;
  /** Visible if the user has ANY of these permissions. */
  anyOf: string[];
}

export interface NavGroup {
  label: string;
  icon: LucideIcon;
  items: NavItem[];
}

export const NAV: NavGroup[] = [
  {
    label: "Monitoreo",
    icon: Radar,
    items: [
      { label: "Panel", path: "/panel", icon: LayoutDashboard, anyOf: [P.VIEW_DASHBOARD], description: "Comparación de los modelos del experimento sobre el conjunto de prueba común" },
      { label: "Alertas", path: "/alertas", icon: Siren, anyOf: [P.VIEW_ALERTS], description: "Flujos que algún modelo clasificó como ataque, con su severidad y seguimiento" },
      { label: "Simulación en vivo", path: "/simulacion", icon: Activity, anyOf: [P.RUN_SIMULATION], description: "Reproduce el conjunto de prueba como tráfico en tiempo real" },
    ],
  },
  {
    label: "Análisis",
    icon: ScanSearch,
    items: [
      { label: "Clasificar", path: "/clasificar", icon: ShieldCheck, anyOf: [P.CLASSIFY], description: "Clasificá un flujo de prueba, un registro propio o un lote CSV con los modelos activos" },
      { label: "Historial", path: "/historial", icon: History, anyOf: [P.VIEW_HISTORY], description: "Registro de cada clasificación con la versión exacta de modelo que la respaldó" },
    ],
  },
  {
    label: "Laboratorio",
    icon: FlaskConical,
    items: [
      { label: "Conjuntos de datos", path: "/laboratorio/conjuntos", icon: Database, anyOf: LAB_READ, description: "Conjuntos propios para entrenar o clasificar, con su ficha y su linaje" },
      { label: "Entrenamientos", path: "/laboratorio/entrenamientos", icon: BrainCircuit, anyOf: LAB_READ, description: "Los 4 modelos entrenados con el protocolo del experimento sobre tus conjuntos" },
      { label: "Comparación", path: "/laboratorio/comparacion", icon: Columns2, anyOf: LAB_READ, description: "Clásicos frente al cuántico sobre un conjunto clasificado" },
    ],
  },
  {
    label: "Administración",
    icon: Settings2,
    items: [
      { label: "Usuarios", path: "/admin/usuarios", icon: Users, anyOf: [P.MANAGE_USERS], description: "Altas, perfiles, activación y contraseñas" },
      { label: "Perfiles", path: "/admin/perfiles", icon: UserCog, anyOf: [P.MANAGE_PROFILES], description: "Conjuntos de permisos asignables a los usuarios" },
      { label: "Auditoría", path: "/admin/auditoria", icon: ScrollText, anyOf: [P.VIEW_AUDIT], description: "Registro de solo agregado de lo que pasó en el sistema" },
      { label: "Modelos", path: "/admin/modelos", icon: Boxes, anyOf: [P.EDIT_SETTINGS], description: "Artefactos registrados y modelo activo por algoritmo y tarea" },
      { label: "Configuración", path: "/admin/configuracion", icon: Settings, anyOf: [P.EDIT_SETTINGS], description: "Parámetros de la aplicación" },
      { label: "Estado del sistema", path: "/admin/estado", icon: Gauge, anyOf: [P.VIEW_SYSTEM_STATUS], description: "Colas, trabajadores, modelos cargados y tiempos" },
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

/** Group and item a path belongs to (longest matching prefix), for the title and the sidebar. */
export function locate(path: string): { group: NavGroup; item: NavItem } | null {
  let best: { group: NavGroup; item: NavItem } | null = null;
  for (const group of NAV)
    for (const item of group.items)
      if ((path === item.path || path.startsWith(item.path + "/")) && (!best || item.path.length > best.item.path.length))
        best = { group, item };
  return best;
}
