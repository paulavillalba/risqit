import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router";
import { ApiError, api, call } from "../api/client";
import logoUrl from "../assets/brand/risqit-logo-transparente-para-fondos-oscuros.svg";
import { BlochSphere } from "../components/BlochSphere";
import { useDocumentTitle } from "../components/chrome";
import { isSameAsUsername, NewPasswordFields, PasswordInput, SAME_AS_USERNAME, useNewPassword } from "../components/password";
import { ErrorBox, Notice, Segmented } from "../components/ui";
import { clearSessionExpired, sessionExpired, useAuth } from "../lib/auth";
import { homePath } from "../lib/nav";

export const FORCED_CHANGE_PATH = "/elegir-contrasena";

/** Where a logged-in user lands: the forced change first, if pending. */
export function landingPath(me: { permissions: string[]; must_change_password?: boolean }): string {
  return me.must_change_password ? FORCED_CHANGE_PATH : homePath(me.permissions);
}

/** What RisQit is, in one line (login screen and welcome). */
export const TAGLINE =
  "Sistema de detección de intrusiones de red con aprendizaje automático clásico y cuántico simulado, sobre tráfico simulado.";

/** The public screens share the same dark card (always dark, whatever the app theme) on the
 * left and the Bloch sphere on the right (from 1024 px); `wide` is the two-column card of "Crear
 * cuenta", which takes a bit more than half. */
function AuthCard({
  label,
  children,
  lead,
  wide = false,
}: {
  label: string;
  children: ReactNode;
  lead?: ReactNode;
  wide?: boolean;
}) {
  return (
    <main className={wide ? "login wide theme-dark" : "login theme-dark"}>
      <div className={wide ? "login-card wide" : "login-card"} role="region" aria-label={label}>
        <h1 className="sr-only">RisQit — {label}</h1>
        <img src={logoUrl} alt="RisQit" className="login-logo" />
        {lead && <p className="lead">{lead}</p>}
        {children}
      </div>
      <BlochSphere />
    </main>
  );
}

/** Shown under the form once a login has failed in this browser. The same text whether or not
 * the account exists: the failure message itself stays generic. */
export const LOCKOUT_HINT = "Después de 5 intentos fallidos, la cuenta se bloquea durante 15 minutos.";
const FAILED_KEY = "risqit.inicioFallido";

function hadFailedLogin(): boolean {
  try {
    return localStorage.getItem(FAILED_KEY) === "1";
  } catch {
    return false;
  }
}

function rememberFailedLogin() {
  try {
    localStorage.setItem(FAILED_KEY, "1");
  } catch {
    /* storage disabled: the hint shows for this page only */
  }
}

/** How accounts are created here (public): decides whether "Crear cuenta" is offered. */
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
  const [failedBefore, setFailedBefore] = useState(hadFailedLogin);
  const state = location.state as { expired?: boolean; reset?: boolean } | null;
  // Stays until the next login: redirects to this screen can race and remount it.
  const expired = !me && (sessionExpired() || !!state?.expired);
  if (me) return <Navigate to={landingPath(me)} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user = await call(api.POST("/api/auth/login", { body: { username, password } }));
      clearSessionExpired();
      qc.setQueryData(["me"], user);
      navigate(landingPath(user), { replace: true });
    } catch (err) {
      setError(err);
      if (err instanceof ApiError && err.status === 401) {
        rememberFailedLogin();
        setFailedBefore(true);
      }
    } finally {
      setBusy(false);
    }
  }
  // Editing either field hides the last error; the next failed attempt shows it again.
  const edit = (set: (v: string) => void) => (v: string) => {
    set(v);
    if (error) setError(null);
  };

  return (
    <AuthCard label="Inicio de sesión" lead={TAGLINE}>
      <form onSubmit={submit} aria-label="Inicio de sesión">
        {expired && <Notice kind="warn">Tu sesión venció. Volvé a iniciar sesión.</Notice>}
        {state?.reset && <Notice kind="ok">Contraseña restablecida. Ya podés iniciar sesión con la nueva.</Notice>}
        <label className="field">
          <span className="field-label">Usuario o correo</span>
          <input
            autoComplete="username"
            maxLength={320}
            value={username}
            onChange={(e) => edit(setUsername)(e.target.value)}
            required
          />
        </label>
        <PasswordInput label="Contraseña" autoComplete="current-password" value={password} onChange={edit(setPassword)} required />
        <ErrorBox error={error} />
        {failedBefore && <p className="small muted lockout-hint">{LOCKOUT_HINT}</p>}
        <button type="submit" disabled={busy}>
          {busy ? "Ingresando…" : "Iniciar sesión"}
        </button>
        <p className="link-row">
          <Link to="/recuperar">¿Olvidaste tu contraseña?</Link>
          <span className="small muted">Las cuentas las crea un administrador.</span>
        </p>
      </form>
    </AuthCard>
  );
}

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
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const useLink = method === "enlace" && !!token;
  // The username is known only when it was typed (not an email address, not the link).
  const knownUser = useLink || identifier.includes("@") ? null : identifier.trim();
  const pw = useNewPassword(knownUser);
  const password = pw.password;
  const passwordError = isSameAsUsername(error) ? SAME_AS_USERNAME : undefined;
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!pw.ready) return;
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
        <NewPasswordFields
          {...pw.fields}
          setPassword={(v) => {
            pw.fields.setPassword(v);
            if (passwordError) setError(null);
          }}
          error={passwordError}
        />
        {!passwordError && <ErrorBox error={error} />}
        <button type="submit" disabled={busy || !pw.ready}>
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

/** Forced change on first login (or after an administrator reset the password): the only
 * screen available until the user chooses their own password. The API answers 403
 * cambio_contrasena_requerido to everything else. */
export function ForcedChangePage() {
  useDocumentTitle("Elegí tu contraseña");
  const { me, loading, logout } = useAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [current, setCurrent] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const pw = useNewPassword(me?.username ?? null, { current });
  if (loading) return null;
  if (!me) return <Navigate to="/login" replace />;
  if (!me.must_change_password) return <Navigate to={homePath(me.permissions)} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!pw.ready || !current) return;
    setBusy(true);
    setError(null);
    try {
      await call(api.POST("/api/auth/password", { body: { current_password: current, new_password: pw.password } }));
      const fresh = await call(api.GET("/api/auth/me"));
      qc.setQueryData(["me"], fresh);
      navigate(homePath(fresh.permissions), { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  return (
    <AuthCard label="Elegí tu contraseña">
      <h2>Elegí tu contraseña</h2>
      <p className="muted small">
        Hola, <strong>{me.full_name ?? me.username}</strong>. Tu contraseña la puso un administrador: antes de seguir,
        elegí una propia que solo vos conozcas. Se van a cerrar tus otras sesiones.
      </p>
      <form onSubmit={submit} aria-label="Elegí tu contraseña" className="forced-change">
        <PasswordInput
          label="Contraseña actual"
          autoComplete="current-password"
          value={current}
          onChange={setCurrent}
          required
        />
        <NewPasswordFields {...pw.fields} />
        <ErrorBox error={error} />
        <button type="submit" disabled={busy || !pw.ready || !current}>
          {busy ? "Guardando…" : "Guardar y continuar"}
        </button>
        <p className="link-row">
          <button type="button" className="link" onClick={() => logout().then(() => navigate("/login", { replace: true }))}>
            Cerrar sesión
          </button>
        </p>
      </form>
    </AuthCard>
  );
}
