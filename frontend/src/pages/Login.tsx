import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router";
import { api, call } from "../api/client";
import logoUrl from "../assets/brand/risqit-logo-transparente-para-fondos-oscuros.svg";
import { useDocumentTitle } from "../components/chrome";
import { ErrorBox, Notice, Segmented } from "../components/ui";
import { clearSessionExpired, sessionExpired, useAuth } from "../lib/auth";
import { homePath } from "../lib/nav";

export const PASSWORD_POLICY =
  "Mínimo 12 caracteres, sin reglas de composición; no puede ser una contraseña común ni igual al nombre de usuario.";

/** The public screens share the same dark card (always dark, whatever the app theme). */
function AuthCard({ label, children, lead }: { label: string; children: ReactNode; lead?: ReactNode }) {
  return (
    <main className="login theme-dark">
      <div className="login-card" role="region" aria-label={label}>
        <h1 className="sr-only">RisQit — {label}</h1>
        <img src={logoUrl} alt="RisQit" className="login-logo" />
        {lead && <p className="lead">{lead}</p>}
        {children}
      </div>
    </main>
  );
}

export function LoginPage() {
  useDocumentTitle("Iniciar sesión");
  const { me } = useAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const state = location.state as { expired?: boolean; reset?: boolean } | null;
  // Stays until the next login: redirects to this screen can race and remount it.
  const expired = !me && (sessionExpired() || !!state?.expired);
  if (me) return <Navigate to={homePath(me.permissions)} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user = await call(api.POST("/api/auth/login", { body: { username, password } }));
      clearSessionExpired();
      qc.setQueryData(["me"], user);
      navigate(homePath(user.permissions), { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard label="Inicio de sesión" lead="Detección de intrusiones híbrida clásico-cuántica sobre CIC-IDS2017.">
      <form onSubmit={submit} aria-label="Inicio de sesión">
        {expired && <Notice kind="warn">Tu sesión venció. Volvé a iniciar sesión.</Notice>}
        {state?.reset && <Notice kind="ok">Contraseña restablecida. Ya podés iniciar sesión con la nueva.</Notice>}
        <label className="field">
          <span className="field-label">Usuario</span>
          <input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
        </label>
        <label className="field">
          <span className="field-label">Contraseña</span>
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        <ErrorBox error={error} />
        <button type="submit" disabled={busy}>
          {busy ? "Ingresando…" : "Iniciar sesión"}
        </button>
        <p className="link-row">
          <Link to="/recuperar">¿Olvidaste tu contraseña?</Link>
        </p>
      </form>
    </AuthCard>
  );
}

/** Step 1: ask for a recovery email (always the same generic answer). */
export function RecoverPage() {
  useDocumentTitle("Recuperar contraseña");
  const [identifier, setIdentifier] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await call(api.POST("/api/auth/recovery", { body: { identifier } }));
      setSent(r.message);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  return (
    <AuthCard label="Recuperar contraseña">
      <h2>¿Olvidaste tu contraseña?</h2>
      {sent ? (
        <>
          <Notice kind="ok">{sent}</Notice>
          <p className="muted small">
            El correo trae un <strong>código de 6 dígitos</strong> (podés leerlo en el teléfono) y un enlace que se
            abre en esta computadora.
          </p>
          <Link className="button" to={`/restablecer?usuario=${encodeURIComponent(identifier)}`}>
            Ingresar el código
          </Link>
          <p className="link-row">
            <Link to="/login">Volver a iniciar sesión</Link>
            <button type="button" className="link" onClick={() => setSent(null)}>
              Pedir otro correo
            </button>
          </p>
        </>
      ) : (
        <form onSubmit={submit} aria-label="Pedir recuperación">
          <p className="muted small">
            Escribí tu nombre de usuario o tu correo. Si la cuenta tiene un correo registrado, te enviamos un enlace y
            un código para elegir una contraseña nueva.
          </p>
          <label className="field">
            <span className="field-label">Usuario o correo</span>
            <input
              autoComplete="username"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              maxLength={320}
              required
            />
          </label>
          <ErrorBox error={error} />
          <button type="submit" disabled={busy || !identifier.trim()}>
            {busy ? "Enviando…" : "Enviar instrucciones"}
          </button>
          <p className="link-row">
            <Link to="/login">Volver a iniciar sesión</Link>
            <Link to="/restablecer">Ya tengo un código</Link>
          </p>
        </form>
      )}
    </AuthCard>
  );
}

/** Step 2: new password with the link (token in the URL) or with the 6-digit code. */
export function ResetPage() {
  useDocumentTitle("Restablecer contraseña");
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const token = params.get("token");
  const [method, setMethod] = useState<"codigo" | "enlace">(token ? "enlace" : "codigo");
  const [identifier, setIdentifier] = useState(params.get("usuario") ?? "");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const mismatch = repeat.length > 0 && password !== repeat;
  const useLink = method === "enlace" && !!token;
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (mismatch) return;
    setBusy(true);
    setError(null);
    try {
      const body = useLink
        ? { token: token!, new_password: password }
        : { identifier, code: code.replace(/\s/g, ""), new_password: password };
      await call(api.POST("/api/auth/reset", { body }));
      navigate("/login", { replace: true, state: { reset: true } });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  return (
    <AuthCard label="Restablecer contraseña">
      <h2>Elegí una contraseña nueva</h2>
      <form onSubmit={submit} aria-label="Restablecer contraseña">
        {token && (
          <Segmented
            label="Cómo restablecer"
            value={method}
            onChange={setMethod}
            options={[
              { id: "enlace", label: "Con el enlace" },
              { id: "codigo", label: "Con el código" },
            ]}
          />
        )}
        {useLink ? (
          <p className="muted small">Abriste el enlace del correo: solo falta la contraseña nueva.</p>
        ) : (
          <>
            <label className="field">
              <span className="field-label">Usuario o correo</span>
              <input
                autoComplete="username"
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                required
              />
            </label>
            <div className="field">
              <label className="field-label" htmlFor="reset-code">
                Código de 6 dígitos
              </label>
              <input
                id="reset-code"
                className="code-input"
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9 ]{6,7}"
                maxLength={7}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/[^0-9 ]/g, ""))}
                aria-describedby="code-hint"
                required
              />
              <span id="code-hint" className="hint">
                Está en el correo; vence a los 30 minutos y sirve una sola vez (5 intentos).
              </span>
            </div>
          </>
        )}
        <label className="field">
          <span className="field-label">Contraseña nueva</span>
          <input
            type="password"
            autoComplete="new-password"
            minLength={12}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-describedby="policy"
            required
          />
        </label>
        <p id="policy" className="policy">
          {PASSWORD_POLICY}
        </p>
        <label className="field">
          <span className="field-label">Repetí la contraseña nueva</span>
          <input
            type="password"
            autoComplete="new-password"
            value={repeat}
            onChange={(e) => setRepeat(e.target.value)}
            required
          />
        </label>
        {mismatch && <Notice kind="error">Las contraseñas no coinciden.</Notice>}
        <ErrorBox error={error} />
        <button type="submit" disabled={busy || mismatch}>
          {busy ? "Guardando…" : "Guardar contraseña"}
        </button>
        <p className="link-row">
          <Link to="/login">Volver a iniciar sesión</Link>
          <Link to="/recuperar">Pedir otro código</Link>
        </p>
      </form>
    </AuthCard>
  );
}
