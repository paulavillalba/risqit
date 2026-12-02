// Grouped sidebar. Items without permission are hidden; authorization stays with the API.
import {
  Boxes,
  BrainCircuit,
  Columns2,
  Database,
  FlaskConical,
  Gauge,
  History,
  LayoutDashboard,
  type LucideIcon,
  ScanSearch,
  ScrollText,
  Settings,
  Settings2,
  ShieldCheck,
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
  VIEW_LAB: "ver_laboratorio",
  MANAGE_DATASETS: "gestionar_conjuntos_datos",
  TRAIN_MODELS: "entrenar_modelos",
  VIEW_SYSTEM_STATUS: "ver_estado_sistema",
  VIEW_ALL_DATASETS: "ver_todos_los_conjuntos",
  VIEW_ALL_EXPERIMENTS: "ver_todos_los_experimentos",
} as const;

/** Same rule as the API's lab read routes: any of these grants read access. */
export const LAB_READ = [P.VIEW_LAB, P.MANAGE_DATASETS, P.TRAIN_MODELS];
/** Dataset screens: only who uploads datasets or sees everyone's (a Lector never sees them). */
export const DATASETS_READ = [P.MANAGE_DATASETS, P.VIEW_ALL_DATASETS];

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

// Replanteo 01/12: RisQit is an experimentation platform. The "Laboratorio" screens are shown as
// "Experimentos" (UI text only: the paths stay under /laboratorio).
export const NAV: NavGroup[] = [
  {
    label: "Experimentos",
    icon: FlaskConical,
    items: [
      { label: "Panel", path: "/panel", icon: LayoutDashboard, anyOf: [P.VIEW_DASHBOARD], description: "Resultados del experimento de referencia (tesis) y de los entrenamientos visibles" },
      { label: "Conjuntos de datos", path: "/laboratorio/conjuntos", icon: Database, anyOf: DATASETS_READ, description: "Conjuntos propios para entrenar o clasificar, con su ficha y su linaje" },
      { label: "Entrenamientos", path: "/laboratorio/entrenamientos", icon: BrainCircuit, anyOf: LAB_READ, description: "Experimentos: los 4 modelos entrenados con el protocolo de referencia sobre un conjunto" },
      { label: "Comparación", path: "/laboratorio/comparacion", icon: Columns2, anyOf: LAB_READ, description: "Clásicos frente al cuántico sobre un conjunto clasificado" },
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
    label: "Administración",
    icon: Settings2,
    items: [
      { label: "Usuarios", path: "/admin/usuarios", icon: Users, anyOf: [P.MANAGE_USERS], description: "Altas, perfiles, activación y contraseñas" },
      { label: "Perfiles", path: "/admin/perfiles", icon: UserCog, anyOf: [P.MANAGE_PROFILES], description: "Conjuntos de permisos asignables a los usuarios" },
      { label: "Auditoría", path: "/admin/auditoria", icon: ScrollText, anyOf: [P.VIEW_AUDIT], description: "Registro de solo agregado de lo que pasó en el sistema" },
      { label: "Modelos", path: "/admin/modelos", icon: Boxes, anyOf: [P.EDIT_SETTINGS], description: "Modelos del experimento de referencia y modelo activo por algoritmo y tarea" },
      { label: "Configuración", path: "/admin/configuracion", icon: Settings, anyOf: [P.EDIT_SETTINGS], description: "Parámetros de la aplicación, incluido el cupo de entrenamientos por usuario" },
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
