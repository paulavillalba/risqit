import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { api, call, type Schemas } from "../api/client";
import { ConfirmDialog, RowMenu, SidePanel } from "../components/overlays";
import { Badge, ErrorBox, Field, Notice, PageHeader, QueryState } from "../components/ui";

type Perm = Schemas["Permission"];
type Profile = Schemas["ProfileOut"];

export function ProfilesPage() {
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: () => call(api.GET("/api/profiles")) });
  const permissions = useQuery({ queryKey: ["permissions"], queryFn: () => call(api.GET("/api/permissions")) });
  const [editing, setEditing] = useState<Profile | "new" | null>(null);
  const [toggling, setToggling] = useState<Profile | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const nameOf = (code: string) => permissions.data?.find((x) => x.code === code)?.name ?? code;
  return (
    <>
      <PageHeader
        title="Perfiles"
        description="Conjuntos de permisos asignables a los usuarios"
        info="Los permisos son un catálogo fijo. Siempre tiene que quedar al menos un usuario activo con «Gestionar perfiles»."
      >
        <button type="button" onClick={() => setEditing("new")}>
          <Plus size={16} aria-hidden="true" /> Nuevo perfil
        </button>
      </PageHeader>
      {flash && <Notice kind="ok">{flash}</Notice>}
      <section className="card flush">
        <QueryState query={profiles}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Perfil</th>
                  <th>Estado</th>
                  <th className="num">Usuarios</th>
                  <th>Permisos</th>
                  <th>
                    <span className="sr-only">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {profiles.data?.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <strong>{p.name}</strong>
                      {p.description && <div className="small muted">{p.description}</div>}
                    </td>
                    <td>
                      <Badge value={p.active ? "activo" : "desactivado"} kind={p.active ? "ok" : "neutral"}>
                        {p.active ? "Activo" : "Desactivado"}
                      </Badge>
                    </td>
                    <td className="num">{p.user_count}</td>
                    <td className="small">
                      <strong>{p.permissions.length}</strong> · {p.permissions.map(nameOf).join(", ") || "ninguno"}
                    </td>
                    <td className="row-actions">
                      <RowMenu
                        label={`Acciones del perfil ${p.name}`}
                        actions={[
                          { label: "Editar", onSelect: () => setEditing(p) },
                          { label: p.active ? "Desactivar" : "Activar", danger: p.active, onSelect: () => setToggling(p) },
                        ]}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </QueryState>
      </section>
      {editing !== null && permissions.data && (
        <ProfileForm
          profile={editing === "new" ? null : editing}
          catalog={permissions.data}
          onClose={() => setEditing(null)}
          onDone={(m) => {
            setEditing(null);
            setFlash(m);
          }}
        />
      )}
      {toggling && (
        <ToggleProfile
          profile={toggling}
          onClose={() => setToggling(null)}
          onDone={(m) => {
            setToggling(null);
            setFlash(m);
          }}
        />
      )}
    </>
  );
}

function ProfileForm({
  profile,
  catalog,
  onClose,
  onDone,
}: {
  profile: Profile | null;
  catalog: Schemas["PermissionOut"][];
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [name, setName] = useState(profile?.name ?? "");
  const [description, setDescription] = useState(profile?.description ?? "");
  const [perms, setPerms] = useState<Set<string>>(new Set(profile?.permissions ?? []));
  const save = useMutation({
    mutationFn: () => {
      const permissions = [...perms] as Perm[];
      return profile
        ? call(
            api.PATCH("/api/profiles/{profile_id}", {
              params: { path: { profile_id: profile.id } },
              body: { name, description: description || null, permissions },
            }),
          )
        : call(api.POST("/api/profiles", { body: { name, description: description || null, permissions } }));
    },
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["profiles"] });
      qc.invalidateQueries({ queryKey: ["me"] });
      onDone(profile ? `Perfil «${p.name}» guardado.` : `Perfil «${p.name}» creado.`);
    },
  });
  const toggle = (code: string) => {
    const next = new Set(perms);
    if (next.has(code)) next.delete(code);
    else next.add(code);
    setPerms(next);
  };
  return (
    <SidePanel
      open
      title={profile ? `Editar «${profile.name}»` : "Nuevo perfil"}
      subtitle={`${perms.size} de ${catalog.length} permisos elegidos`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="secondary" onClick={onClose}>
            Cancelar
          </button>
          <button type="submit" form="profile-form" disabled={save.isPending}>
            {save.isPending ? "Guardando…" : "Guardar"}
          </button>
        </>
      }
    >
      <form
        id="profile-form"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <Field label="Nombre">
          <input value={name} maxLength={50} onChange={(e) => setName(e.target.value)} required />
        </Field>
        <Field label="Descripción (opcional)">
          <input value={description} maxLength={200} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <fieldset className="permissions">
          <legend>Permisos</legend>
          {catalog.map((p) => (
            <label key={p.code} className="check">
              <input type="checkbox" checked={perms.has(p.code)} onChange={() => toggle(p.code)} />
              <span>
                <strong>{p.name}</strong>
                <span className="small muted"> — {p.description}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <ErrorBox error={save.error} />
      </form>
    </SidePanel>
  );
}

function ToggleProfile({ profile, onClose, onDone }: { profile: Profile; onClose: () => void; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const toggle = useMutation({
    mutationFn: () =>
      call(
        api.PATCH("/api/profiles/{profile_id}", {
          params: { path: { profile_id: profile.id } },
          body: { active: !profile.active },
        }),
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["profiles"] });
      qc.invalidateQueries({ queryKey: ["users"] });
      qc.invalidateQueries({ queryKey: ["me"] });
      onDone(profile.active ? `Perfil «${profile.name}» desactivado.` : `Perfil «${profile.name}» activado.`);
    },
  });
  return (
    <ConfirmDialog
      open
      title={profile.active ? `¿Desactivar «${profile.name}»?` : `¿Activar «${profile.name}»?`}
      confirmLabel={profile.active ? "Desactivar" : "Activar"}
      danger={profile.active}
      busy={toggle.isPending}
      onConfirm={() => toggle.mutate()}
      onClose={onClose}
    >
      <p>
        {profile.active
          ? `Sus ${profile.user_count} usuarios se quedan sin ninguno de sus permisos hasta que lo vuelvas a activar o les asignes otro perfil.`
          : "Sus usuarios recuperan los permisos del perfil."}
      </p>
      <ErrorBox error={toggle.error} />
    </ConfirmDialog>
  );
}
