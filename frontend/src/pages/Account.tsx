import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, call } from "../api/client";
import { ErrorBox, Field, Notice, PageHeader } from "../components/ui";
import { useAuth } from "../lib/auth";
import { NAV, hasAny } from "../lib/nav";

export function AccountPage() {
  const { me } = useAuth();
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
      <PageHeader title="Mi cuenta" description="Tu usuario, tu perfil y el cambio de contraseña" />
      <section className="card">
        <dl className="facts">
          <dt>Usuario</dt>
          <dd>{me?.username}</dd>
          <dt>Perfil</dt>
          <dd>{me?.profile.name}</dd>
          <dt>Pantallas disponibles</dt>
          <dd>{screens.map((s) => s.label).join(", ") || "ninguna"}</dd>
        </dl>
      </section>
      <section className="card">
        <h2>Cambiar contraseña</h2>
        <p className="muted small">
          Mínimo 12 caracteres; no puede ser una contraseña común. Al cambiarla se cierran tus otras sesiones.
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
          {mismatch && <p className="error-text">Las contraseñas no coinciden.</p>}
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
