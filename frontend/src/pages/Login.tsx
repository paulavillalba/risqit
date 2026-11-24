import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { api, call } from "../api/client";
import logoUrl from "../assets/brand/risqit-logo-transparente-para-fondos-oscuros.svg";
import { ErrorBox, Notice } from "../components/ui";
import { useAuth } from "../lib/auth";
import { homePath } from "../lib/nav";

export function LoginPage() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  if (me) return <Navigate to={homePath(me.permissions)} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user = await call(api.POST("/api/auth/login", { body: { username, password } }));
      qc.setQueryData(["me"], user);
      navigate(homePath(user.permissions), { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <form onSubmit={submit} className="login-card" aria-label="Inicio de sesión">
        <h1 className="sr-only">RisQit — Inicio de sesión</h1>
        <img src={logoUrl} alt="RisQit" className="login-logo" />
        <p className="lead">Detección de intrusiones híbrida clásico-cuántica sobre CIC-IDS2017.</p>
        {(location.state as { expired?: boolean } | null)?.expired && (
          <Notice kind="warn">Tu sesión venció. Volvé a iniciar sesión.</Notice>
        )}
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
      </form>
    </main>
  );
}
