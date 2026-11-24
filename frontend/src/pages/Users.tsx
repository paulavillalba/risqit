import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, call, type Schemas } from "../api/client";
import { ErrorBox, Field, Notice, PageHeader, QueryState } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime } from "../lib/format";

export function UsersPage() {
  const qc = useQueryClient();
  const { me } = useAuth();
  const users = useQuery({ queryKey: ["users"], queryFn: () => call(api.GET("/api/users")) });
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: () => call(api.GET("/api/profiles")) });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schemas["UserUpdate"] }) =>
      call(api.PATCH("/api/users/{user_id}", { params: { path: { user_id: id } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
  });
  const [reset, setReset] = useState<{ id: number; password: string } | null>(null);
  return (
    <>
      <PageHeader title="Usuarios" description="Altas, perfiles, activación y contraseñas" />
      <NewUser profiles={profiles.data ?? []} />
      <section className="card">
        <QueryState query={users}>
          <table className="table">
            <thead>
              <tr>
                <th>Usuario</th>
                <th>Perfil</th>
                <th>Estado</th>
                <th>Alta</th>
                <th>Acciones</th>
              </tr>
            </thead>
            <tbody>
              {users.data?.map((u) => (
                <tr key={u.id}>
                  <td>
                    {u.username}
                    {u.locked_until && new Date(u.locked_until) > new Date() && (
                      <div className="small error-text">bloqueado hasta {dateTime(u.locked_until)}</div>
                    )}
                  </td>
                  <td>
                    <select
                      aria-label={`Perfil de ${u.username}`}
                      value={u.profile.id}
                      disabled={update.isPending}
                      onChange={(e) => update.mutate({ id: u.id, body: { profile_id: Number(e.target.value) } })}
                    >
                      {profiles.data?.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name}
                          {p.active ? "" : " (inactivo)"}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>{u.active ? "Activo" : "Desactivado"}</td>
                  <td>{dateTime(u.created_at)}</td>
                  <td className="actions">
                    <button
                      type="button"
                      className="secondary small-button"
                      disabled={update.isPending || u.id === me?.id}
                      onClick={() => update.mutate({ id: u.id, body: { active: !u.active } })}
                    >
                      {u.active ? "Desactivar" : "Activar"}
                    </button>
                    <button type="button" className="secondary small-button" onClick={() => setReset({ id: u.id, password: "" })}>
                      Nueva contraseña
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </QueryState>
        <ErrorBox error={update.error} />
        {reset && (
          <form
            className="inline-form"
            onSubmit={(e) => {
              e.preventDefault();
              update.mutate({ id: reset.id, body: { password: reset.password } }, { onSuccess: () => setReset(null) });
            }}
          >
            <Field label={`Nueva contraseña para ${users.data?.find((u) => u.id === reset.id)?.username}`}>
              <input
                type="password"
                autoComplete="new-password"
                minLength={12}
                value={reset.password}
                onChange={(e) => setReset({ ...reset, password: e.target.value })}
                required
              />
            </Field>
            <button type="submit" disabled={update.isPending}>
              Guardar
            </button>
            <button type="button" className="secondary" onClick={() => setReset(null)}>
              Cancelar
            </button>
          </form>
        )}
      </section>
    </>
  );
}

function NewUser({ profiles }: { profiles: Schemas["ProfileOut"][] }) {
  const qc = useQueryClient();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [profileId, setProfileId] = useState("");
  const create = useMutation({
    mutationFn: () =>
      call(api.POST("/api/users", { body: { username, password, profile_id: Number(profileId) } })),
    onSuccess: () => {
      setUsername("");
      setPassword("");
      qc.invalidateQueries({ queryKey: ["users"] });
    },
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    create.mutate();
  }
  return (
    <section className="card">
      <h2>Nuevo usuario</h2>
      <form onSubmit={submit} className="filters">
        <Field label="Usuario" hint="3 a 50: minúsculas, números, punto, guion y guion bajo">
          <input value={username} pattern="[a-z0-9._\-]{3,50}" onChange={(e) => setUsername(e.target.value.toLowerCase())} required />
        </Field>
        <Field label="Contraseña" hint="Mínimo 12 caracteres, no común">
          <input type="password" autoComplete="new-password" minLength={12} value={password} onChange={(e) => setPassword(e.target.value)} required />
        </Field>
        <Field label="Perfil">
          <select value={profileId} onChange={(e) => setProfileId(e.target.value)} required>
            <option value="">Elegí…</option>
            {profiles
              .filter((p) => p.active)
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
          </select>
        </Field>
        <div className="field">
          <button type="submit" disabled={create.isPending}>
            Crear
          </button>
        </div>
      </form>
      <ErrorBox error={create.error} />
      {create.isSuccess && <Notice kind="ok">Usuario creado.</Notice>}
    </section>
  );
}
