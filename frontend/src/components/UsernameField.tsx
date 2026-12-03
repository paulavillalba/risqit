// Assigned usernames (contract 4.0.0): RisQit proposes one from the person's names (surname +
// initial; GET /api/users/username-suggestion) and the administrator may edit it. The field
// checks format and uniqueness live (GET /api/users/username-check, debounced), and says why it
// cannot be used right next to the input.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import { api, call } from "../api/client";

const USERNAME_PATTERN = /^[a-z0-9._-]{3,50}$/;

/** The value after `delay` ms without changes. */
export function useDebounced<T>(value: T, delay = 300): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(t);
  }, [value, delay]);
  return settled;
}

/** The rule's proposal for these names (null until both are filled in). */
export function useUsernameSuggestion(given: string, surnames: string, excludeId?: number) {
  const g = useDebounced(given.trim());
  const s = useDebounced(surnames.trim());
  return useQuery({
    queryKey: ["username-suggestion", g, s, excludeId ?? null],
    enabled: !!g && !!s,
    queryFn: () =>
      call(
        api.GET("/api/users/username-suggestion", {
          params: { query: { given_names: g, surnames: s, exclude_id: excludeId ?? null } },
        }),
      ),
    staleTime: 10_000,
  });
}

/** Live-checked username input. `onValidity` (a stable setter) receives whether the server
 * confirmed format and uniqueness for the current value. */
export function UsernameField({
  value,
  onChange,
  excludeId,
  onValidity,
  hint = "Propuesto por la regla (apellido + inicial del nombre). Podés cambiarlo.",
}: {
  value: string;
  onChange: (v: string) => void;
  excludeId?: number;
  onValidity: (ok: boolean) => void;
  hint?: string;
}) {
  const id = useId();
  const settled = useDebounced(value.trim());
  const localProblem =
    value.trim() && !USERNAME_PATTERN.test(value.trim())
      ? "3 a 50 caracteres: minúsculas, números, punto, guion y guion bajo."
      : null;
  const check = useQuery({
    queryKey: ["username-check", settled, excludeId ?? null],
    enabled: !!settled && USERNAME_PATTERN.test(settled),
    queryFn: () =>
      call(api.GET("/api/users/username-check", { params: { query: { username: settled, exclude_id: excludeId ?? null } } })),
  });
  const current = check.data && check.data.username === value.trim() ? check.data : null;
  const ok = !localProblem && !!current?.ok;
  useEffect(() => onValidity(ok), [ok, onValidity]);
  const problem = localProblem ?? (current && !current.ok ? current.message : null);
  const status = problem ? null : current?.ok ? "Disponible." : value.trim() ? "Comprobando…" : null;
  return (
    <div className="field">
      <label className="field-label" htmlFor={id}>
        Nombre de usuario
      </label>
      <input
        id={id}
        className="mono"
        value={value}
        autoComplete="off"
        spellCheck={false}
        maxLength={50}
        onChange={(e) => onChange(e.target.value.toLowerCase().replace(/\s/g, ""))}
        aria-invalid={problem ? true : undefined}
        aria-describedby={`${id}-hint ${id}-status`}
        required
      />
      <span id={`${id}-hint`} className="hint">
        {hint}
      </span>
      <span id={`${id}-status`} className={problem ? "hint error-text" : "hint ok-text"} aria-live="polite">
        {problem ?? status}
      </span>
    </div>
  );
}
