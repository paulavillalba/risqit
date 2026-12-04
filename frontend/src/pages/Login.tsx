import { useQuery, useQueryClient } from "@tanstack/react-query";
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
  "Plataforma de experimentación para comparar clasificadores clásicos y cuánticos simulados en la detección de intrusiones de red.";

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
export function useRegistrationMode() {
  return useQuery({
    queryKey: ["registration-mode"],
    queryFn: () => call(api.GET("/api/auth/registration")),
    staleTime: 60_000,
  });
}

/** 403 of the login with the right password of a self-registered account that is not active. */
function accountStateCode(err: unknown): string | null {
  if (!(err instanceof ApiError) || err.status !== 403) return null;
  const code = (err.body as { code?: string } | undefined)?.code;
  return code === "cuenta_pendiente" || code === "cuenta_rechazada" ? code : null;
}

/** Where "Continuar con Google" sent the browser back (?google=…), in the login's words. */
export const GOOGLE_OUTCOMES: Record<string, { kind: "info" | "warn" | "error"; text: string }> = {
  pendiente: {
    kind: "info",
    text: "Tu cuenta está pendiente de aprobación. Te avisamos por correo cuando un administrador la apruebe.",
  },
  rechazada: { kind: "warn", text: "Tu solicitud de cuenta fue rechazada." },
  cerrado: {
    kind: "warn",
    text: "El registro de cuentas está cerrado en esta instalación: tu cuenta de Google no tiene una cuenta de RisQit. Pedile una a un administrador.",
  },
  cancelado: { kind: "info", text: "Cancelaste el inicio de sesión con Google." },
  correo_no_verificado: {
    kind: "error",
    text: "Tu cuenta de Google no tiene el correo verificado: verificalo en Google y volvé a intentar.",
  },
  otra_cuenta: {
    kind: "error",
    text: "La cuenta de RisQit con ese correo ya está vinculada con otra cuenta de Google.",
  },
  error: { kind: "error", text: "No se pudo iniciar sesión con Google. Volvé a intentar." },
};

/** The verified Google identity waiting in this browser (to link, or to finish a sign-up). */
function useGoogleWaiting(enabled: boolean) {
  return useQuery({
    queryKey: ["google-pending"],
    enabled,
    retry: false,
    queryFn: async () => {
      try {
        return await call(api.GET("/api/auth/google/pending"));
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
  });
}

export function GoogleButton() {
  return (
    // A plain link: the API answers with a redirect to Google (top-level navigation, so the
    // strict CSP does not get in the way and nothing of Google's is loaded here).
    <a className="button google-button" href="/api/auth/google/start">
      <svg viewBox="0 0 48 48" width="18" height="18" aria-hidden="true" focusable="false">
        <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
        <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
        <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
        <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
      </svg>
      Continuar con Google
    </a>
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
  const [failedBefore, setFailedBefore] = useState(hadFailedLogin);
  const registration = useRegistrationMode();
  const canRegister = !!registration.data && registration.data.mode !== "cerrado";
  const [params] = useSearchParams();
  const googleOutcome = params.get("google");
  const linking = useGoogleWaiting(!!registration.data?.google && googleOutcome === "vincular");
  const waitingLink = linking.data?.purpose === "vincular" ? linking.data : null;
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
        {waitingLink ? (
          <Notice kind="info">
            Ya hay una cuenta con el correo <strong>{waitingLink.email}</strong>. Iniciá sesión con tu usuario y tu contraseña
            para vincularla con Google; después vas a poder entrar de las dos formas.
          </Notice>
        ) : (
          googleOutcome &&
          GOOGLE_OUTCOMES[googleOutcome] && (
            <Notice kind={GOOGLE_OUTCOMES[googleOutcome].kind}>{GOOGLE_OUTCOMES[googleOutcome].text}</Notice>
          )
        )}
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
        {accountStateCode(error) ? (
          <Notice kind={accountStateCode(error) === "cuenta_pendiente" ? "info" : "warn"}>
            {(error as ApiError).message}
            {accountStateCode(error) === "cuenta_pendiente" && " Te avisamos por correo cuando un administrador la apruebe."}
          </Notice>
        ) : (
          <ErrorBox error={error} />
        )}
        {failedBefore && <p className="small muted lockout-hint">{LOCKOUT_HINT}</p>}
        <button type="submit" disabled={busy}>
          {busy ? "Ingresando…" : "Iniciar sesión"}
        </button>
        {registration.data?.google && (
          <>
            <p className="or-divider" aria-hidden="true">
              <span>o</span>
            </p>
            <GoogleButton />
          </>
        )}
        <p className="link-row">
          <Link to="/recuperar">¿Olvidaste tu contraseña?</Link>
          {canRegister && <Link to="/registro">Crear cuenta</Link>}
        </p>
      </form>
    </AuthCard>
  );
}

export const REASON_MAX = 500;

/** Given names + surnames, side by side (contract 4.0.0): both required. */
function NameFields({
  idPrefix,
  given,
  surnames,
  onGiven,
  onSurnames,
}: {
  idPrefix: string;
  given: string;
  surnames: string;
  onGiven: (v: string) => void;
  onSurnames: (v: string) => void;
}) {
  return (
    <div className="name-fields">
      <div className="field">
        <label className="field-label" htmlFor={`${idPrefix}-given`}>
          Nombre(s)
        </label>
        <input
          id={`${idPrefix}-given`}
          autoComplete="given-name"
          maxLength={100}
          value={given}
          onChange={(e) => onGiven(e.target.value)}
          required
        />
      </div>
      <div className="field">
        <label className="field-label" htmlFor={`${idPrefix}-surnames`}>
          Apellido(s)
        </label>
        <input
          id={`${idPrefix}-surnames`}
          autoComplete="family-name"
          maxLength={100}
          value={surnames}
          onChange={(e) => onSurnames(e.target.value)}
          required
        />
      </div>
    </div>
  );
}

function ReasonField({ id, reason, onChange }: { id: string; reason: string; onChange: (v: string) => void }) {
  const length = reason.trim().length;
  return (
    <div className="field">
      <label className="field-label" htmlFor={id}>
        ¿Para qué vas a usar la plataforma?
      </label>
      <textarea id={id} rows={2} value={reason} onChange={(e) => onChange(e.target.value)} aria-describedby={`${id}-hint`} required />
      <span id={`${id}-hint`} className={length > REASON_MAX ? "hint error-text" : "hint"}>
        Una o dos líneas; lo ve quien aprueba la cuenta. {length} de {REASON_MAX} caracteres.
      </span>
    </div>
  );
}

/** Success of a registration: the assigned username when the account is active at once. */
function Registered({ done }: { done: { state: string; message: string; username?: string | null } }) {
  return (
    <AuthCard label="Crear cuenta">
      <h2>{done.state === "activo" ? "Cuenta creada" : "Solicitud enviada"}</h2>
      <Notice kind="ok">{done.message}</Notice>
      {done.username && (
        <p className="assigned-username">
          Tu usuario es <strong>{done.username}</strong>. Podés iniciar sesión con ese usuario o con tu correo.
        </p>
      )}
      <p className="link-row">
        <Link to="/login">{done.state === "activo" ? "Iniciar sesión" : "Volver a iniciar sesión"}</Link>
      </p>
    </AuthCard>
  );
}

/** "Crear cuenta" (contracts 3.1.0 and 4.0.0): given names, surnames, email, password (same
 * policy and live checklist) and the reason. RisQit assigns the username (surname + initial):
 * on approval, or at once in "abierto" mode. Wide card in two columns on a desktop (it fits a
 * 1080p screen without scrolling), one column on narrow screens; DOM order = tab order. */
export function RegisterPage() {
  useDocumentTitle("Crear cuenta");
  const registration = useRegistrationMode();
  const [given, setGiven] = useState("");
  const [surnames, setSurnames] = useState("");
  const [email, setEmail] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<{ state: string; message: string; username?: string | null } | null>(null);
  const pw = useNewPassword(null); // RisQit assigns the username
  const passwordError = isSameAsUsername(error) ? SAME_AS_USERNAME : undefined;
  const reasonLength = reason.trim().length;
  const ready =
    pw.ready && !!given.trim() && !!surnames.trim() && !!email.trim() && reasonLength > 0 && reasonLength <= REASON_MAX;
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError(null);
    try {
      const r = await call(
        api.POST("/api/auth/register", {
          body: {
            given_names: given.trim(),
            surnames: surnames.trim(),
            email: email.trim(),
            password: pw.password,
            reason: reason.trim(),
          },
        }),
      );
      setDone(r);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  if (done) return <Registered done={done} />;
  const mode = registration.data?.mode;
  if (mode === "cerrado")
    return (
      <AuthCard label="Crear cuenta">
        <h2>Crear cuenta</h2>
        <Notice kind="warn">El registro de cuentas está cerrado en esta instalación. Pedile una cuenta a un administrador.</Notice>
        <p className="link-row">
          <Link to="/login">Volver a iniciar sesión</Link>
        </p>
      </AuthCard>
    );
  return (
    <AuthCard label="Crear cuenta" wide>
      <h2>Crear cuenta</h2>
      <form onSubmit={submit} aria-label="Crear cuenta" className="register-form">
        <p className="muted small register-intro">
          {mode === "abierto"
            ? "La cuenta queda activa apenas la creás, con el perfil Investigador."
            : "Un administrador revisa cada solicitud; te avisamos por correo cuando la apruebe."}{" "}
          Tu nombre de usuario lo asigna RisQit (apellido + inicial del nombre) y también vas a poder entrar con tu
          correo.
        </p>
        <div className="register-columns">
          <div className="register-column">
            <NameFields idPrefix="reg" given={given} surnames={surnames} onGiven={setGiven} onSurnames={setSurnames} />
            <div className="field">
              <label className="field-label" htmlFor="reg-email">
                Correo
              </label>
              <input
                id="reg-email"
                type="email"
                autoComplete="email"
                maxLength={254}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                aria-describedby="reg-email-hint"
                required
              />
              <span id="reg-email-hint" className="hint">
                Para avisarte cuando se apruebe la cuenta, para iniciar sesión y para recuperar la contraseña.
              </span>
            </div>
          </div>
          <div className="register-column">
            <NewPasswordFields
              {...pw.fields}
              setPassword={(v) => {
                pw.fields.setPassword(v);
                if (passwordError) setError(null);
              }}
              error={passwordError}
              label="Contraseña"
            />
          </div>
        </div>
        <ReasonField id="reg-reason" reason={reason} onChange={setReason} />
        {!passwordError && <ErrorBox error={error} />}
        <div className="register-actions">
          <button type="submit" disabled={busy || !ready}>
            {busy ? "Enviando…" : mode === "abierto" ? "Crear cuenta" : "Enviar solicitud"}
          </button>
          {registration.data?.google && <GoogleButton />}
        </div>
        <p className="link-row">
          <Link to="/login">Ya tengo cuenta</Link>
        </p>
      </form>
    </AuthCard>
  );
}

/** First "Continuar con Google" of a new person (contracts 3.2.0 and 4.0.0): the given names and
 * surnames come from the Google profile (editable) and only the reason is new; the account
 * follows the installation's mode (pending, or active with the session already open). */
export function GoogleRegisterPage() {
  useDocumentTitle("Crear cuenta con Google");
  const qc = useQueryClient();
  const navigate = useNavigate();
  const registration = useRegistrationMode();
  const waiting = useGoogleWaiting(true);
  const [reason, setReason] = useState("");
  // null: not touched yet, so the value from Google is shown (and sent)
  const [given, setGiven] = useState<string | null>(null);
  const [surnames, setSurnames] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<{ state: string; message: string } | null>(null);
  const identity = waiting.data?.purpose === "registro" ? waiting.data : null;
  const givenValue = given ?? identity?.given_names ?? "";
  const surnamesValue = surnames ?? identity?.surnames ?? "";
  const reasonLength = reason.trim().length;
  const ready = reasonLength > 0 && reasonLength <= REASON_MAX && !!givenValue.trim() && !!surnamesValue.trim();
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError(null);
    try {
      const r = await call(
        api.POST("/api/auth/google/register", {
          body: { reason: reason.trim(), given_names: givenValue.trim(), surnames: surnamesValue.trim() },
        }),
      );
      qc.removeQueries({ queryKey: ["google-pending"] });
      if (r.state === "activo") {
        await qc.invalidateQueries({ queryKey: ["me"] });
        navigate("/", { replace: true });
        return;
      }
      setDone(r);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  if (done)
    return (
      <AuthCard label="Crear cuenta">
        <h2>Solicitud enviada</h2>
        <Notice kind="ok">{done.message}</Notice>
        <p className="link-row">
          <Link to="/login">Volver a iniciar sesión</Link>
        </p>
      </AuthCard>
    );
  return (
    <AuthCard label="Crear cuenta">
      <h2>Crear cuenta con Google</h2>
      {waiting.isPending ? (
        <p className="muted">Cargando…</p>
      ) : !identity ? (
        <>
          <Notice kind="warn">
            El inicio con Google venció o no se hizo en este navegador. Volvé a intentar con «Continuar con Google».
          </Notice>
          <p className="link-row">
            <Link to="/login">Volver a iniciar sesión</Link>
          </p>
        </>
      ) : (
        <form onSubmit={submit} aria-label="Crear cuenta con Google" className="register-form">
          <p className="muted small">
            Vas a entrar con <strong>{identity.email}</strong>, sin contraseña de RisQit. Revisá tu nombre y tu apellido:
            con ellos se arma tu nombre de usuario.{" "}
            {registration.data?.mode === "abierto"
              ? "La cuenta queda activa apenas la creás, con el perfil Investigador."
              : "Un administrador revisa cada solicitud; te avisamos por correo cuando la apruebe."}
          </p>
          <NameFields
            idPrefix="google"
            given={givenValue}
            surnames={surnamesValue}
            onGiven={setGiven}
            onSurnames={setSurnames}
          />
          <ReasonField id="google-reason" reason={reason} onChange={setReason} />
          <ErrorBox error={error} />
          <button type="submit" disabled={busy || !ready}>
            {busy ? "Enviando…" : registration.data?.mode === "abierto" ? "Crear cuenta" : "Enviar solicitud"}
          </button>
          <p className="link-row">
            <Link to="/login">Cancelar</Link>
          </p>
        </form>
      )}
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
