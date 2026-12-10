import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

export type Theme = "light" | "dark";
const KEY = "risqit-theme";

/** Model colors per theme, validated with the dataviz palette checker (CVD separation and
 * ≥ 3:1 against the chart surface). SVM (control) is a deliberate slate gray. */
export const MODEL_COLORS: Record<Theme, Record<string, string>> = {
  light: { rf: "#4B9BF7", xgb: "#0E9F90", qsvc: "#7C3AED", svm: "#3F4B5E" },
  dark: { rf: "#4C8DF5", xgb: "#1FAE9E", qsvc: "#C4B5FD", svm: "#5F6E88" },
};

/** Chart chrome per theme (grid, axis ink, tooltip). */
/** Alert severity (ordinal: baja -> crítica), checked with the dataviz validator; always shown
 * with its name (legend, badges and the counts table), never color alone. */
export const SEVERITY_COLORS: Record<Theme, Record<string, string>> = {
  light: { baja: "#D4A017", media: "#E4572E", alta: "#A3195B", critica: "#4B3FA8" },
  dark: { baja: "#E8B730", media: "#F2704B", alta: "#D9468F", critica: "#8C84F0" },
};

export const CHART: Record<Theme, { grid: string; ink: string; ink2: string; surface: string }> = {
  light: { grid: "#E4E2F3", ink: "#0B1024", ink2: "#4A5072", surface: "#FFFFFF" },
  dark: { grid: "#2A3370", ink: "#EEF0FA", ink2: "#9AA3C7", surface: "#0D1330" },
};

export function readStored<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const v = window.localStorage.getItem(key);
    return v && (allowed as readonly string[]).includes(v) ? (v as T) : fallback;
  } catch {
    return fallback;
  }
}

export function store(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* private mode or storage disabled: the preference just isn't remembered */
  }
}

interface ThemeValue {
  theme: Theme;
  toggle: () => void;
  modelColor: Record<string, string>;
  chart: (typeof CHART)["light"];
}

const ThemeContext = createContext<ThemeValue>({
  theme: "light",
  toggle: () => {},
  modelColor: MODEL_COLORS.light,
  chart: CHART.light,
});

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(() => readStored(KEY, ["light", "dark"] as const, "light"));
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    store(KEY, theme);
  }, [theme]);
  const toggle = useCallback(() => setTheme((t) => (t === "light" ? "dark" : "light")), []);
  const value = useMemo(
    () => ({ theme, toggle, modelColor: MODEL_COLORS[theme], chart: CHART[theme] }),
    [theme, toggle],
  );
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  return useContext(ThemeContext);
}
