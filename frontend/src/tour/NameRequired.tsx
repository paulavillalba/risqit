// Accounts created before contract 4.0.0 whose name could not be split into given names and
// surnames (migration 0011, decision D33) are asked for them once, before anything else. The
// dialog cannot be dismissed: the name is required everywhere since 03/12/2026.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { api, call } from "../api/client";
import { trapTab } from "../components/overlays";
import { ErrorBox } from "../components/ui";
import { useAuth } from "../lib/auth";

export function NameRequiredDialog() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const title = useId();
  const first = useRef<HTMLInputElement>(null);
  const [given, setGiven] = useState(me?.given_names ?? "");
  const [surnames, setSurnames] = useState(me?.surnames ?? "");
  useEffect(() => first.current?.focus(), []);
  const save = useMutation({
    mutationFn: () => call(api.PATCH("/api/auth/me", { body: { given_names: given.trim(), surnames: surnames.trim() } })),
    onSuccess: (data) => qc.setQueryData(["me"], data),
  });
  const ready = !!given.trim() && !!surnames.trim();
  function submit(e: FormEvent) {
    e.preventDefault();
    if (ready) save.mutate();
  }
  return createPortal(
    <>
      <div className="overlay-scrim tour-scrim" aria-hidden="true" />
      <div className="dialog welcome-dialog" role="dialog" aria-modal="true" aria-labelledby={title} onKeyDown={trapTab}>
        <h2 id={title}>Completá tu nombre</h2>
        <form onSubmit={submit} aria-label="Completá tu nombre">
          <p className="muted small">
            RisQit ahora pide el nombre y el apellido por separado en todas las cuentas. Se muestran en el menú de
            usuario y los ve quien administra las cuentas; tu nombre de usuario no cambia.
          </p>
          <div className="name-fields">
            <label className="field">
              <span className="field-label">Nombre(s)</span>
              <input
                ref={first}
                autoComplete="given-name"
                maxLength={100}
                value={given}
                onChange={(e) => setGiven(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span className="field-label">Apellido(s)</span>
              <input
                autoComplete="family-name"
                maxLength={100}
                value={surnames}
                onChange={(e) => setSurnames(e.target.value)}
                required
              />
            </label>
          </div>
          <ErrorBox error={save.error} />
          <div className="dialog-actions">
            <button type="submit" disabled={!ready || save.isPending}>
              {save.isPending ? "Guardando…" : "Guardar"}
            </button>
          </div>
        </form>
      </div>
    </>,
    document.body,
  );
}
