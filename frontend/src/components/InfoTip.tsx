import { Info } from "lucide-react";
import { useId, useState } from "react";
import { METRIC_HELP, type MetricKey } from "../lib/metricHelp";

/** Small (i) button that shows an explanation on hover, focus or click (keyboard reachable). */
export function InfoTip({ text, label = "Más información" }: { text: string; label?: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <span className="infotip" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        className="infotip-button"
        aria-label={label}
        aria-describedby={open ? id : undefined}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
      >
        <Info size={15} aria-hidden="true" />
      </button>
      {open && (
        <span role="tooltip" id={id} className="tooltip-text">
          {text}
        </span>
      )}
    </span>
  );
}

/** A metric label followed by its (i) explanation (see lib/metricHelp.ts). */
export function MetricLabel({ label, help }: { label: string; help: MetricKey }) {
  return (
    <span className="metric-label">
      {label}
      <InfoTip text={METRIC_HELP[help]} label={`Qué significa ${label}`} />
    </span>
  );
}
