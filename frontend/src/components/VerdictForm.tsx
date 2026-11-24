import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, call, type Schemas } from "../api/client";
import { classesFor } from "../lib/format";
import { ErrorBox } from "./ui";

/** Analyst verdict on the real class of a request (one per request; changes are audited). */
export function VerdictForm({ c }: { c: Schemas["ClassificationOut"] }) {
  const qc = useQueryClient();
  const [value, setValue] = useState<string>(c.verdict?.true_class ?? "");
  const save = useMutation({
    mutationFn: () =>
      call(
        api.PUT("/api/history/{request_id}/verdict", {
          params: { path: { request_id: c.request_id } },
          body: { true_class: value as Schemas["TrafficClass"] },
        }),
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["history"] });
      qc.invalidateQueries({ queryKey: ["classification", c.request_id] });
    },
  });
  return (
    <form
      className="inline-form"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <label>
        <span className="sr-only">Clase real según el analista</span>
        <select value={value} onChange={(e) => setValue(e.target.value)} aria-label="Clase real según el analista">
          <option value="">Clase real…</option>
          {classesFor(c.task).map((k) => (
            <option key={k}>{k}</option>
          ))}
        </select>
      </label>
      <button type="submit" className="small-button" disabled={!value || save.isPending}>
        Guardar veredicto
      </button>
      {save.isSuccess && <span className="ok-text small">Guardado</span>}
      <ErrorBox error={save.error} />
    </form>
  );
}
