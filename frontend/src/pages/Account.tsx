import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, call } from "../api/client";
import { ErrorBox, Field, Notice, PageHeader } from "../components/ui";
import { useAuth } from "../lib/auth";
import { NAV, P, hasAny } from "../lib/nav";
import { NewPasswordFields, PasswordInput, useNewPassword } from "../components/password";

export function AccountPage() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const [given, setGiven] = useState(me?.given_names ?? "");
  const [surnames, setSurnames] = useState(me?.surnames ?? "");
  const [email, setEmail] = useState(me?.email ?? "");
  const saveData = useMutation({
    mutationFn: () =>
      call(
        api.PATCH("/api/auth/me", {
          body: {
            ...(given.trim() !== (me?.given_names ?? "") ? { given_names: given.trim() } : {}),
            ...(surnames.trim() !== (me?.surnames ?? "") ? { surnames: surnames.trim() } : {}),
            // The email can be changed but not cleared (25/11); sent only when it changed.
            ...(email.trim().toLowerCase() !== (me?.email ?? "") ? { email: email.trim() || null } : {}),
          },
        }),
      ),
    onSuccess: (data) => {
      qc.setQueryData(["me"], data);
      setGiven(data.given_names ?? "");
      setSurnames(data.surnames ?? "");
      setEmail(data.email ?? "");
    },
  });
  const { can } = useAuth();
  const toggle = useMutation({
    mutationFn: (on: boolean) => call(api.PATCH("/api/auth/me", { body: { notifications: on } })),
    onSuccess: (data) => qc.setQueryData(["me"], data),
  });
  const emailRequired = me?.email != null; // users without one (created before 2.5.0) may stay so
  const dataChanged =
    given.trim() !== (me?.given_names ?? "") ||
    surnames.trim() !== (me?.surnames ?? "") ||
    email.trim().toLowerCase() !== (me?.email ?? "");
  // A name can be corrected but not cleared; accounts still without one may save other data.
  const namesReady = !(me?.given_names && !given.trim()) && !(me?.surnames && !surnames.trim());
  const [current, setCurrent] = useState("");
  const pw = useNewPassword(me?.username ?? null, { current });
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
          <dt>Pantallas disponibles</dt>
          <dd>{screens.map((s) => s.label).join(", ") || "ninguna"}</dd>
        </dl>
      </section>
      <section className="card">
        <h2>Datos personales</h2>
        <p className="muted small">
          El nombre y el apellido se muestran en el menú de usuario: se pueden corregir, pero no borrar. El correo sirve
          para iniciar sesión y para recuperar la contraseña si la olvidás: se puede cambiar, pero no borrar.
        </p>
        <form
          className="form-narrow"
          onSubmit={(e) => {
            e.preventDefault();
            saveData.mutate();
          }}
        >
          <div className="name-fields">
            <Field label="Nombre(s)">
              <input maxLength={100} value={given} onChange={(e) => setGiven(e.target.value)} autoComplete="given-name" required={!!me?.given_names} />
            </Field>
            <Field label="Apellido(s)">
              <input
                maxLength={100}
                value={surnames}
                onChange={(e) => setSurnames(e.target.value)}
                autoComplete="family-name"
                required={!!me?.surnames}
              />
            </Field>
          </div>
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
          <button type="submit" disabled={saveData.isPending || !dataChanged || !namesReady || (emailRequired && !email.trim())}>
            {saveData.isPending ? "Guardando…" : "Guardar datos"}
          </button>
        </form>
      </section>
      {can(P.MANAGE_ALERTS) && (
        <section className="card" data-tour="cuenta-notificaciones">
          <h2>Notificaciones por correo</h2>
          <p className="muted small">
            Un resumen por correo con las alertas nuevas desde la severidad que fijó el administrador (por defecto,
            Alta): uno por ventana como máximo, con la severidad, la familia, las ocurrencias, la hora y el enlace a
            cada alerta. Nunca incluye datos de los flujos.
          </p>
          <label className="check">
            <input
              type="checkbox"
              checked={me?.notifications ?? false}
              disabled={toggle.isPending || (!me?.email && !me?.notifications)}
              onChange={(e) => toggle.mutate(e.target.checked)}
            />{" "}
            Recibir los resúmenes de alertas
          </label>
          {!me?.email && <p className="small muted">Cargá tu correo para poder activarlas.</p>}
          <ErrorBox error={toggle.error} />
        </section>
      )}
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
