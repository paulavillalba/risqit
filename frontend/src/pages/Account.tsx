import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, call } from "../api/client";
import { ErrorBox, Field, Notice, PageHeader } from "../components/ui";
import { useAuth } from "../lib/auth";
import { NAV, hasAny } from "../lib/nav";
import { NewPasswordFields, PasswordInput, useNewPassword } from "../components/password";

export function AccountPage() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const [fullName, setFullName] = useState(me?.full_name ?? "");
  const [email, setEmail] = useState(me?.email ?? "");
  const saveData = useMutation({
    mutationFn: () =>
      call(
        api.PATCH("/api/auth/me", {
          body: {
            full_name: fullName.trim() || null,
            // The email can be changed but not cleared (25/11); sent only when it changed.
            ...(email.trim().toLowerCase() !== (me?.email ?? "") ? { email: email.trim() || null } : {}),
          },
        }),
      ),
    onSuccess: (data) => {
      qc.setQueryData(["me"], data);
      setFullName(data.full_name ?? "");
      setEmail(data.email ?? "");
    },
  });
  const emailRequired = me?.email != null; // users without one (created before 2.5.0) may stay so
  const dataChanged = fullName.trim() !== (me?.full_name ?? "") || email.trim().toLowerCase() !== (me?.email ?? "");
  const [current, setCurrent] = useState("");
  const pw = useNewPassword(me?.username ?? null, current);
  const change = useMutation({
    mutationFn: () =>
      call(api.POST("/api/auth/password", { body: { current_password: current, new_password: pw.password } })),
    onSuccess: () => {
      setCurrent("");
      pw.reset();
    },
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    if (pw.ready && current) change.mutate();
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
          <dt>Inicio de sesión</dt>
          <dd>
            {me?.has_password === false
              ? "Con Google (sin contraseña de RisQit)"
              : me?.google
                ? "Con tu contraseña o con Google (cuenta vinculada)"
                : "Con tu contraseña"}
          </dd>
          <dt>Pantallas disponibles</dt>
          <dd>{screens.map((s) => s.label).join(", ") || "ninguna"}</dd>
        </dl>
      </section>
      <section className="card">
        <h2>Datos personales</h2>
        <p className="muted small">
          El nombre es opcional y se muestra en el menú de usuario. El correo sirve para recuperar la contraseña si la
          olvidás: se puede cambiar, pero no borrar.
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
          <Field
            label={emailRequired ? "Correo (obligatorio)" : "Correo"}
            hint={
              emailRequired
                ? "Lo vas a usar en «¿Olvidaste tu contraseña?». Se puede cambiar, pero no borrar. No puede repetirse entre usuarios."
                : "Sin correo no vas a poder recuperar la contraseña: cargalo. No puede repetirse entre usuarios."
            }
          >
            <input
              type="email"
              maxLength={254}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="nombre@dominio.com"
              required={emailRequired}
            />
          </Field>
          <ErrorBox error={saveData.error} />
          {saveData.isSuccess && !dataChanged && <Notice kind="ok">Datos guardados.</Notice>}
          <button type="submit" disabled={saveData.isPending || !dataChanged || (emailRequired && !email.trim())}>
            {saveData.isPending ? "Guardando…" : "Guardar datos"}
          </button>
        </form>
      </section>
      {me?.has_password !== false && (
      <section className="card">
        <h2>Cambiar contraseña</h2>
        <p className="muted small">Al cambiarla se cierran tus otras sesiones.</p>
        <form onSubmit={submit} className="form-narrow">
          <PasswordInput label="Contraseña actual" autoComplete="current-password" value={current} onChange={setCurrent} required />
          <NewPasswordFields {...pw.fields} />
          <ErrorBox error={change.error} />
          {change.isSuccess && !pw.password && <Notice kind="ok">Contraseña actualizada.</Notice>}
          <button type="submit" disabled={change.isPending || !pw.ready || !current}>
            Cambiar contraseña
          </button>
        </form>
      </section>
      )}
    </>
  );
}
