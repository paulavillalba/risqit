// Kept for modules that only need the light palette (e.g. print-only output). Screens use
// useTheme().modelColor so the colors follow the theme.
import { MODEL_COLORS } from "./theme";

export const MODEL_COLOR = MODEL_COLORS.light;
export const MODEL_ORDER = ["rf", "xgb", "qsvc", "svm"] as const;
export const MODEL_SHORT: Record<string, string> = { rf: "RF", xgb: "XGBoost", qsvc: "QSVC", svm: "SVM" };
