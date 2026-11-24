import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, call } from "../api/client";
import { ErrorBox, Field, Notice, PageHeader } from "../components/ui";
import { useAuth } from "../lib/auth";
import { NAV, hasAny } from "../lib/nav";
import { PASSWORD_POLICY } from "./Login";

export function AccountPage() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const [fullName, setFullName] = useState(me?.full_name ?? "");
  const [email, setEmail] = useState(me?.email ?? "");
  const saveData = useMutation({
    mutationFn: () =>
      call(api.PATCH("/api/auth/me", { body: { full_name: fullName.trim() || null, email: email.trim() || null } })),
    onSuccess: (data) => {
      qc.setQueryData(["me"], data);
      setFullName(data.full_name ?? "");
      setEmail(data.email ?? "");
    },
  });
  const dataChanged = fullName.trim() !== (me?.full_name ?? "") || email.trim().toLowerCase() !== (me?.email ?? "");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const change = useMutation({
    mutationFn: () =>
      call(api.POST("/api/auth/password", { body: { current_password: current, new_password: next } })),
    onSuccess: () => {
      setCurrent("");
      setNext("");
      setRepeat("");
    },
  });
  const mismatch = repeat.length > 0 && next !== repeat;
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!mismatch) change.mutate();
  }
  const screens = NAV.flatMap((g) => g.items).filter((i) => hasAny(me?.permissions ?? [], i.anyOf));
  return (
    <>
      <PageHeader title="Mi cuenta" description="Tu usuario, tus datos y el cambio de contraseña" />
      <section className="card">
        <dl className="facts">
          <dt>Usuario</dt>
          <dd className="mono">{me?.username}</dd>
          <dt>Correo</dt>
          <dd>{me?.email ?? <span className="muted">sin correo (no vas a poder recuperar la contraseña)</span>}</dd>
          <dt>Perfil</dt>
          <dd>{me?.profile.name}</dd>
          <dt>Pantallas disponibles</dt>
          <dd>{screens.map((s) => s.label).join(", ") || "ninguna"}</dd>
        </dl>
      </section>
      <section className="card">
        <h2>Datos personales</h2>
        <p className="muted small">
          Opcionales. El nombre se muestra en el menú de usuario; el correo sirve para recuperar la contraseña si la
          olvidás.
        </p>
        <form
          className="form-narrow"
          onSubmit={(e) => {
            e.preventDefault();
            saveData.mutate();
          }}
        >
          <Field label="Nombre completo">
            <input maxLength={100} value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Por ejemplo, Ana Pérez" />
          </Field>
          <Field label="Correo" hint="Lo vas a usar en «¿Olvidaste tu contraseña?». No puede repetirse entre usuarios.">
            <input type="email" maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} placeholder="nombre@dominio.com" />
          </Field>
          <ErrorBox error={saveData.error} />
          {saveData.isSuccess && !dataChanged && <Notice kind="ok">Datos guardados.</Notice>}
          <button type="submit" disabled={saveData.isPending || !dataChanged}>
            {saveData.isPending ? "Guardando…" : "Guardar datos"}
          </button>
        </form>
      </section>
      <section className="card">
        <h2>Cambiar contraseña</h2>
        <p className="muted small">
          {PASSWORD_POLICY} Al cambiarla se cierran tus otras sesiones.
        </p>
        <form onSubmit={submit} className="form-narrow">
          <Field label="Contraseña actual">
            <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
          </Field>
          <Field label="Contraseña nueva">
            <input type="password" autoComplete="new-password" minLength={12} value={next} onChange={(e) => setNext(e.target.value)} required />
          </Field>
          <Field label="Repetí la contraseña nueva">
            <input type="password" autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} required />
          </Field>
          {mismatch && <Notice kind="error">Las contraseñas no coinciden.</Notice>}
          <ErrorBox error={change.error} />
          {change.isSuccess && <Notice kind="ok">Contraseña actualizada.</Notice>}
          <button type="submit" disabled={change.isPending || mismatch}>
            Cambiar contraseña
          </button>
        </form>
      </section>
    </>
  );
}
