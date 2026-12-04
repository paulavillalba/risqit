// Password fields shared by every place where a password is set: admin create and reset, "Mi
// cuenta", the forced change on first login and the email recovery reset.
//
// The policy follows NIST SP 800-63B-4 (2025), "Password Verifiers" item 5 and Appendix A: a
// minimum length and a blocklist of common passwords, with NO composition rules (no required
// uppercase, digits or symbols). The checklist mirrors app/security/passwords.py; the server is
// still the authority and validates everything again.
import { Check, Eye, EyeOff, X } from "lucide-react";
import { useEffect, useId, useState, type InputHTMLAttributes } from "react";
import { ApiError } from "../api/client";

export const MIN_LENGTH = 12;
export const MAX_LENGTH = 128;

// --- common-password list (same file as the backend, served as a static asset) -------------------

let cache: Promise<Set<string>> | null = null;

/** Lowercase entries, without comments: the same parsing as the backend. */
export function parseCommonList(text: string): Set<string> {
  return new Set(
    text
      .split(/\r?\n/)
      .filter((l) => l.trim() && !l.startsWith("#"))
      .map((l) => l.trim()),
  );
}

/** Tests only: forget the loaded list. */
export function resetCommonPasswordsForTests() {
  cache = null;
}

function loadCommon(): Promise<Set<string>> {
  cache ??= fetch("/common-passwords.txt", { credentials: "omit" })
    .then((r) => {
      if (!r.ok) throw new Error(String(r.status));
      return r.text();
    })
    .then(parseCommonList)
    .catch((e) => {
      cache = null; // retried next time
      throw e;
    });
  return cache;
}

/** null while loading; "error" if it could not be loaded (the server still checks it). */
export function useCommonPasswords(): Set<string> | null | "error" {
  const [list, setList] = useState<Set<string> | null | "error">(null);
  useEffect(() => {
    let alive = true;
    loadCommon().then(
      (s) => alive && setList(s),
      () => alive && setList("error"),
    );
    return () => {
      alive = false;
    };
  }, []);
  return list;
}

// --- checks ----------------------------------------------------------------------------------------

export type CheckState = "ok" | "fail" | "unknown";
export interface PasswordCheck {
  id: "length" | "common" | "username" | "different" | "match";
  label: string;
  state: CheckState;
  /** Extra text next to the label, in plain words. */
  note?: string;
}
export type Strength = "Débil" | "Aceptable" | "Fuerte";

export function checkPassword({
  password,
  repeat,
  username,
  common,
  current,
  other = false,
}: {
  password: string;
  repeat: string;
  /** null if the person does not know it yet (registration) or this screen does not (recovery by
   * link or email): there is no such item, and the server checks it. */
  username: string | null;
  common: Set<string> | null | "error";
  /** An administrator sets someone else's password. */
  other?: boolean;
  /** Given when the current password is known (change it): the new one must differ. */
  current?: string;
}): { checks: PasswordCheck[]; ready: boolean; strength: Strength } {
  const lowered = password.toLowerCase();
  const empty = password.length === 0;
  const checks: PasswordCheck[] = [
    {
      id: "length",
      label: `Al menos ${MIN_LENGTH} caracteres`,
      state: password.length >= MIN_LENGTH && password.length <= MAX_LENGTH ? "ok" : "fail",
      note: password.length > MAX_LENGTH ? `como máximo ${MAX_LENGTH}` : undefined,
    },
  ];
  if (common !== "error")
    checks.push({
      id: "common",
      label: "No es una contraseña común",
      state: common === null ? "unknown" : !empty && !common.has(lowered) ? "ok" : "fail",
      note: common === null ? "comprobando…" : undefined,
    });
  if (username !== null)
    checks.push({
      id: "username",
      label: other ? "No es igual al nombre de usuario" : "No es igual a tu nombre de usuario",
      state: !empty && lowered !== username.trim().toLowerCase() ? "ok" : "fail",
    });
  if (current !== undefined)
    checks.push({
      id: "different",
      label: "Es distinta de la actual",
      state: !empty && password !== current ? "ok" : "fail",
    });
  checks.push({
    id: "match",
    label: "Las dos contraseñas coinciden",
    state: !empty && password === repeat ? "ok" : "fail",
  });
  const ready = checks.every((c) => c.state === "ok"); // also waits for the list to load
  const base = checks.filter((c) => c.id === "length" || c.id === "common" || c.id === "username");
  const strength: Strength = base.some((c) => c.state === "fail")
    ? "Débil"
    : password.length >= 16 && new Set(password).size >= 8
      ? "Fuerte"
      : "Aceptable";
  return { checks, ready, strength };
}

/** The server's answer when the password equals a username this screen does not know
 * (app/security/passwords.py): shown next to the password field. */
export const SAME_AS_USERNAME = "La contraseña no puede ser igual a tu nombre de usuario.";
export const isSameAsUsername = (error: unknown) => error instanceof ApiError && error.message === SAME_AS_USERNAME;

// --- components ------------------------------------------------------------------------------------

/** Password input with a "Mostrar contraseña" toggle. */
export function PasswordInput({
  label,
  value,
  onChange,
  autoComplete,
  describedBy,
  id: givenId,
  ...rest
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  autoComplete: "current-password" | "new-password";
  describedBy?: string;
  id?: string;
} & Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type">) {
  const generated = useId();
  const id = givenId ?? generated;
  const [shown, setShown] = useState(false);
  return (
    <div className="field">
      <label className="field-label" htmlFor={id}>
        {label}
      </label>
      <div className="password-input">
        <input
          {...rest}
          id={id}
          type={shown ? "text" : "password"}
          autoComplete={autoComplete}
          value={value}
          maxLength={MAX_LENGTH + 1}
          spellCheck={false}
          autoCapitalize="off"
          onChange={(e) => onChange(e.target.value)}
          aria-describedby={describedBy}
        />
        <button
          type="button"
          className="icon-button password-toggle"
          aria-pressed={shown}
          aria-controls={id}
          onClick={() => setShown((s) => !s)}
          title={shown ? "Ocultar contraseña" : "Mostrar contraseña"}
        >
          {shown ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
          <span className="sr-only">Mostrar contraseña</span>
        </button>
      </div>
    </div>
  );
}

const STRENGTH_LEVEL: Record<Strength, number> = { Débil: 1, Aceptable: 2, Fuerte: 3 };

/** New password + confirmation, the live requirements checklist and the strength meter. The
 * parent keeps the values and enables its submit button with `ready` from checkPassword. */
export function NewPasswordFields({
  password,
  setPassword,
  repeat,
  setRepeat,
  username,
  current,
  other,
  label = "Contraseña nueva",
  common,
  error,
}: {
  password: string;
  setPassword: (v: string) => void;
  repeat: string;
  setRepeat: (v: string) => void;
  username: string | null;
  current?: string;
  other?: boolean;
  label?: string;
  common: Set<string> | null | "error";
  /** Error of the password field itself. */
  error?: string;
}) {
  const id = useId();
  const { checks, strength } = checkPassword({ password, repeat, username, common, current, other });
  const level = password ? STRENGTH_LEVEL[strength] : 0;
  return (
    <div className="new-password">
      <PasswordInput
        label={label}
        value={password}
        onChange={setPassword}
        autoComplete="new-password"
        describedBy={`${error ? `${id}-error ` : ""}${id}-checks ${id}-strength`}
        aria-invalid={error ? true : undefined}
        required
      />
      {error && (
        <p className="password-error error-text small" id={`${id}-error`} role="alert">
          {error}
        </p>
      )}
      <div className="strength" id={`${id}-strength`} data-level={level}>
        <div className="strength-bar" aria-hidden="true">
          {[1, 2, 3].map((i) => (
            <span key={i} className={i <= level ? "on" : undefined} />
          ))}
        </div>
        <span className="strength-label">
          Seguridad estimada: <strong>{password ? strength : "—"}</strong>
        </span>
        <span className="hint">Orientativa: lo que más ayuda es el largo (por ejemplo, una frase de varias palabras).</span>
      </div>
      <PasswordInput label="Repetí la contraseña nueva" value={repeat} onChange={setRepeat} autoComplete="new-password" required />
      <ul className="password-checks" id={`${id}-checks`} aria-live="polite" aria-label="Requisitos de la contraseña">
        {checks.map((c) => (
          <li key={c.id} className={`check-${c.state}`} data-check={c.id}>
            {c.state === "ok" ? (
              <Check size={16} aria-hidden="true" />
            ) : c.state === "fail" ? (
              <X size={16} aria-hidden="true" />
            ) : (
              <span className="check-dot" aria-hidden="true">
                ·
              </span>
            )}
            <span>
              {c.label}
              {c.note && <span className="muted"> ({c.note})</span>}
              <span className="sr-only">
                {c.state === "ok" ? ": cumple" : c.state === "fail" ? ": no cumple" : ": sin comprobar"}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** State + checks for a new-password form: `fields` goes to <NewPasswordFields>, `ready`
 * enables the submit button. */
export function useNewPassword(username: string | null, { current, other }: { current?: string; other?: boolean } = {}) {
  const common = useCommonPasswords();
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const { ready } = checkPassword({ password, repeat, username, common, current, other });
  return {
    password,
    ready,
    reset: () => {
      setPassword("");
      setRepeat("");
    },
    fields: { password, setPassword, repeat, setRepeat, username, current, other, common },
  };
}
