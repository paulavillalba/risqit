// Grouped sidebar. Items without permission are hidden; authorization stays with the API.
import {
  BarChart3,
  Boxes,
  Gauge,
  History,
  LayoutDashboard,
  type LucideIcon,
  Radar,
  ScanSearch,
  ScrollText,
  Settings,
  Settings2,
  ShieldAlert,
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
  VIEW_SYSTEM_STATUS: "ver_estado_sistema",
  // Contract 5.0.0: the IDS.
  VIEW_ALERTS: "ver_alertas",
  MANAGE_ALERTS: "gestionar_alertas",
  CONTROL_SIMULATION: "controlar_simulacion",
} as const;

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

// Contract 5.0.0: RisQit is a NIDS (NIST SP 800-94): console of operations, alerts and the models'
// evaluation; the reference experiment's results are the models' version 1.
export const NAV: NavGroup[] = [
  {
    label: "Operaciones",
    icon: Radar,
    items: [
      { label: "Panel de operaciones", path: "/panel", icon: LayoutDashboard, anyOf: [P.VIEW_DASHBOARD], description: "Alertas abiertas, tráfico simulado, acuerdo entre modelos y estado del sensor" },
      { label: "Alertas", path: "/alertas", icon: ShieldAlert, anyOf: [P.VIEW_ALERTS], description: "Flujos que algún modelo detectó como ataque: severidad, triaje y veredicto" },
      { label: "Evaluación de modelos", path: "/evaluacion", icon: BarChart3, anyOf: [P.VIEW_DASHBOARD], description: "Experimento de referencia (versión 1 de cada modelo) sobre el conjunto de prueba común" },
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
      { label: "Configuración", path: "/admin/configuracion", icon: Settings, anyOf: [P.EDIT_SETTINGS], description: "Parámetros del sensor, de las alertas y de las notificaciones; envío de correo" },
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
