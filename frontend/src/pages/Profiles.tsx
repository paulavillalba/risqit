import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, call, type Schemas } from "../api/client";
import { ErrorBox, Field, Notice, PageHeader, QueryState } from "../components/ui";

type Perm = Schemas["Permission"];

export function ProfilesPage() {
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: () => call(api.GET("/api/profiles")) });
  const permissions = useQuery({ queryKey: ["permissions"], queryFn: () => call(api.GET("/api/permissions")) });
  const [editing, setEditing] = useState<number | "new" | null>(null);
  return (
    <>
      <PageHeader
        title="Perfiles"
        description="Conjuntos de permisos asignables a los usuarios"
        info="Los permisos son un catálogo fijo. Siempre tiene que quedar al menos un usuario activo con «Gestionar perfiles»."
      >
        <button type="button" onClick={() => setEditing("new")}>
          Nuevo perfil
        </button>
      </PageHeader>
      {editing !== null && permissions.data && (
        <ProfileForm
          key={String(editing)}
          profile={editing === "new" ? null : (profiles.data?.find((p) => p.id === editing) ?? null)}
          catalog={permissions.data}
          onClose={() => setEditing(null)}
        />
      )}
      <QueryState query={profiles}>
        <section className="card">
          <table className="table">
            <thead>
              <tr>
                <th>Perfil</th>
                <th>Estado</th>
                <th>Usuarios</th>
                <th>Permisos</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {profiles.data?.map((p) => (
                <tr key={p.id}>
                  <td>
                    <strong>{p.name}</strong>
                    {p.description && <div className="small muted">{p.description}</div>}
                  </td>
                  <td>{p.active ? "Activo" : "Desactivado"}</td>
                  <td>{p.user_count}</td>
                  <td className="small">
                    {p.permissions
                      .map((c) => permissions.data?.find((x) => x.code === c)?.name ?? c)
                      .join(", ")}
                  </td>
                  <td>
                    <button type="button" className="link" onClick={() => setEditing(p.id)}>
                      Editar
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </QueryState>
    </>
  );
}

function ProfileForm({
  profile,
  catalog,
  onClose,
}: {
  profile: Schemas["ProfileOut"] | null;
  catalog: Schemas["PermissionOut"][];
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [name, setName] = useState(profile?.name ?? "");
  const [description, setDescription] = useState(profile?.description ?? "");
  const [active, setActive] = useState(profile?.active ?? true);
  const [perms, setPerms] = useState<Set<string>>(new Set(profile?.permissions ?? []));
  const save = useMutation({
    mutationFn: () => {
      const permissions = [...perms] as Perm[];
      return profile
        ? call(
            api.PATCH("/api/profiles/{profile_id}", {
              params: { path: { profile_id: profile.id } },
              body: { name, description: description || null, active, permissions },
            }),
          )
        : call(api.POST("/api/profiles", { body: { name, description: description || null, permissions } }));
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["profiles"] });
      qc.invalidateQueries({ queryKey: ["me"] });
      onClose();
    },
  });
  const toggle = (code: string) => {
    const next = new Set(perms);
    if (next.has(code)) next.delete(code);
    else next.add(code);
    setPerms(next);
  };
  return (
    <section className="card">
      <h2>{profile ? `Editar «${profile.name}»` : "Nuevo perfil"}</h2>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <div className="filters">
          <Field label="Nombre">
            <input value={name} maxLength={50} onChange={(e) => setName(e.target.value)} required />
          </Field>
          <Field label="Descripción">
            <input value={description} maxLength={200} onChange={(e) => setDescription(e.target.value)} />
          </Field>
          {profile && (
            <label className="check">
              <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> Activo
            </label>
          )}
        </div>
        <fieldset className="permissions">
          <legend>Permisos</legend>
          {catalog.map((p) => (
            <label key={p.code} className="check">
              <input type="checkbox" checked={perms.has(p.code)} onChange={() => toggle(p.code)} />
              <span>
                <strong>{p.name}</strong> <span className="small muted">— {p.description}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <ErrorBox error={save.error} />
        {profile && !active && <Notice kind="warn">Un perfil desactivado no da ningún permiso a sus usuarios.</Notice>}
        <div className="actions">
          <button type="submit" disabled={save.isPending}>
            Guardar
          </button>
          <button type="button" className="secondary" onClick={onClose}>
            Cancelar
          </button>
        </div>
      </form>
    </section>
  );
}
