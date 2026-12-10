import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, call, type Schemas } from "../api/client";
import { ConfirmDialog, RowMenu, SidePanel } from "../components/overlays";
import { Badge, ErrorBox, Field, Notice, PageHeader, QueryState } from "../components/ui";
import { useAuth } from "../lib/auth";
import { dateTime } from "../lib/format";
import { formatInstant, parseUtc } from "../lib/dates";
import { NewPasswordFields, useNewPassword } from "../components/password";
import { UsernameField, useUsernameSuggestion } from "../components/UsernameField";

type User = Schemas["UserOut"];
type Action =
  | { kind: "new" }
  | { kind: "edit"; user: User }
  | { kind: "password"; user: User }
  | { kind: "recovery"; user: User }
  | { kind: "toggle"; user: User }
  | { kind: "unlock"; user: User };

function locked(u: User) {
  return !!u.locked_until && parseUtc(u.locked_until) > new Date();
}

export function UsersPage() {
  const { me } = useAuth();
  const users = useQuery({ queryKey: ["users"], queryFn: () => call(api.GET("/api/users")) });
  const profiles = useQuery({ queryKey: ["profiles"], queryFn: () => call(api.GET("/api/profiles")) });
  const [action, setAction] = useState<Action | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const accounts = users.data ?? [];
  const done = (message: string) => {
    setAction(null);
    setFlash(message);
  };
  return (
    <>
      <PageHeader title="Usuarios" description="Cuentas, perfiles, correo y acceso; cada cambio queda auditado">
        <button type="button" onClick={() => setAction({ kind: "new" })}>
          <UserPlus size={16} aria-hidden="true" /> Nuevo usuario
        </button>
      </PageHeader>
      {flash && <Notice kind="ok">{flash}</Notice>}
      <section className="card flush">
        <QueryState query={users} empty={accounts.length === 0}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Usuario</th>
                  <th>Nombre</th>
                  <th>Correo</th>
                  <th>Perfil</th>
                  <th>Estado</th>
                  <th>Último acceso</th>
                  <th>Alta</th>
                  <th>
                    <span className="sr-only">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {accounts.map((u) => (
                  <tr key={u.id}>
                    <td className="mono">{u.username}</td>
                    <td>{u.full_name ?? <span className="muted">—</span>}</td>
                    <td>
                      {u.email ?? (
                        <Badge value="sin-correo" kind="warn">
                          Sin correo
                        </Badge>
                      )}
                    </td>
                    <td>
                      <Badge value={u.profile.name} kind={u.profile.active ? "violet" : "neutral"}>
                        {u.profile.name}
                        {u.profile.active ? "" : " (inactivo)"}
                      </Badge>
                    </td>
                    <td>
                      {!u.active ? (
                        <Badge value="desactivado" kind="neutral">
                          Desactivado
                        </Badge>
                      ) : locked(u) ? (
                        <Badge value="bloqueado" kind="warn">
                          Bloqueado hasta las {formatInstant(u.locked_until, "hourMinute")}
                        </Badge>
                      ) : u.must_change_password ? (
                        <Badge value="cambio-pendiente" kind="info">
                          Debe elegir contraseña
                        </Badge>
                      ) : (
                        <Badge value="activo" kind="ok">
                          Activo
                        </Badge>
                      )}
                    </td>
                    <td className="nowrap">{u.last_login_at ? dateTime(u.last_login_at) : <span className="muted">nunca</span>}</td>
                    <td className="nowrap">{dateTime(u.created_at)}</td>
                    <td className="row-actions">
                      <RowMenu
                        label={`Acciones de ${u.username}`}
                        actions={[
                          { label: "Editar", onSelect: () => setAction({ kind: "edit", user: u }) },
                          { label: "Restablecer contraseña", onSelect: () => setAction({ kind: "password", user: u }) },
                          {
                            label: "Enviar correo de recuperación",
                            onSelect: () => setAction({ kind: "recovery", user: u }),
                            disabled: !u.email || !u.active || u.has_password === false,
                            hint: !u.email
                              ? "El usuario no tiene correo"
                              : !u.active
                                ? "El usuario está desactivado"
                                : undefined,
                          },
                          // Only for locked accounts (5 failed attempts): clears the lock and the counter.
                          ...(locked(u) ? [{ label: "Desbloquear", onSelect: () => setAction({ kind: "unlock", user: u }) }] : []),
                          {
                            label: u.active ? "Desactivar" : "Activar",
                            danger: u.active,
                            disabled: u.id === me?.id,
                            hint: u.id === me?.id ? "No podés desactivar tu propio usuario" : undefined,
                            onSelect: () => setAction({ kind: "toggle", user: u }),
                          },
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
      {(action?.kind === "new" || action?.kind === "edit") && (
        <UserForm
          user={action.kind === "edit" ? action.user : null}
          profiles={profiles.data ?? []}
          onClose={() => setAction(null)}
          onDone={done}
        />
      )}
      {action?.kind === "password" && <PasswordForm user={action.user} onClose={() => setAction(null)} onDone={done} />}
      {action?.kind === "recovery" && <SendRecovery user={action.user} onClose={() => setAction(null)} onDone={done} />}
      {action?.kind === "toggle" && <ToggleActive user={action.user} onClose={() => setAction(null)} onDone={done} />}
      {action?.kind === "unlock" && <Unlock user={action.user} onClose={() => setAction(null)} onDone={done} />}
    </>
  );
}

function UserForm({
  user,
  profiles,
  onClose,
  onDone,
}: {
  user: User | null;
  profiles: Schemas["ProfileOut"][];
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [given, setGiven] = useState(user?.given_names ?? "");
  const [surnames, setSurnames] = useState(user?.surnames ?? "");
  // New users: the rule proposes the username from the names until the administrator edits it.
  const [typedUsername, setTypedUsername] = useState<string | null>(null);
  const [usernameOk, setUsernameOk] = useState(false);
  const suggestion = useUsernameSuggestion(user ? "" : given, user ? "" : surnames);
  const username = user ? user.username : (typedUsername ?? suggestion.data?.username ?? "");
  const [email, setEmail] = useState(user?.email ?? "");
  const [profileId, setProfileId] = useState(user ? String(user.profile.id) : "");
  const pw = useNewPassword(username, { other: true });
  const password = pw.password;
  const namesReady = !!given.trim() && !!surnames.trim();
  const save = useMutation({
    mutationFn: () => {
      if (user) {
        const body: Schemas["UserUpdate"] = {};
        if (given.trim() !== (user.given_names ?? "")) body.given_names = given.trim();
        if (surnames.trim() !== (user.surnames ?? "")) body.surnames = surnames.trim();
        // The email can be changed but not cleared (decided 25/11); sent only when it changed.
        if (email.trim().toLowerCase() !== (user.email ?? "")) body.email = email.trim() || null;
        if (Number(profileId) !== user.profile.id) body.profile_id = Number(profileId);
        return call(api.PATCH("/api/users/{user_id}", { params: { path: { user_id: user.id } }, body }));
      }
      return call(
        api.POST("/api/users", {
          body: {
            given_names: given.trim(),
            surnames: surnames.trim(),
            email: email.trim(),
            username,
            password,
            profile_id: Number(profileId),
          },
        }),
      );
    },
    onSuccess: (u) => {
      qc.invalidateQueries({ queryKey: ["users"] });
      onDone(user ? `Cambios guardados para ${u.username}.` : `Usuario ${u.username} creado.`);
    },
  });
  const id = "user-form";
  // Required on create and for users that already have one; users without an email (created
  // before contract 2.5.0) can still be edited until someone adds it.
  const emailRequired = !user || user.email != null;
  function submit(e: FormEvent) {
    e.preventDefault();
    if (user ? namesReady || !user.given_names : pw.ready && usernameOk && namesReady) save.mutate();
  }
  return (
    <SidePanel
      open
      title={user ? `Editar ${user.username}` : "Nuevo usuario"}
      subtitle={user ? "El nombre de usuario no se puede cambiar." : "Cada alta queda en el registro de eventos."}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="secondary" onClick={onClose}>
            Cancelar
          </button>
          <button
            type="submit"
            form={id}
            disabled={
              save.isPending ||
              (emailRequired && !email.trim()) ||
              (!user && (!pw.ready || !usernameOk || !namesReady)) ||
              (!!user && !!user.given_names && !namesReady)
            }
          >
            {save.isPending ? "Guardando…" : user ? "Guardar cambios" : "Crear usuario"}
          </button>
        </>
      }
    >
      <form id={id} onSubmit={submit}>
        <div className="name-fields">
          <Field label="Nombre(s)">
            <input maxLength={100} value={given} onChange={(e) => setGiven(e.target.value)} required={!user || !!user.given_names} />
          </Field>
          <Field label="Apellido(s)">
            <input
              maxLength={100}
              value={surnames}
              onChange={(e) => setSurnames(e.target.value)}
              required={!user || !!user.surnames}
            />
          </Field>
        </div>
        {!user && (
          <UsernameField
            value={username}
            onChange={setTypedUsername}
            onValidity={setUsernameOk}
            hint={
              typedUsername === null
                ? "Se arma con el apellido y la inicial del nombre. Podés cambiarlo."
                : "3 a 50 caracteres: minúsculas, números, punto, guion y guion bajo."
            }
          />
        )}
        <Field
          label={emailRequired ? "Correo (obligatorio)" : "Correo"}
          hint={
            emailRequired
              ? "Para recuperar la contraseña por correo. Se puede cambiar, pero no borrar. No puede repetirse entre usuarios."
              : "Este usuario no tiene correo y no puede recuperar la contraseña; cargalo para habilitarlo. No puede repetirse entre usuarios."
          }
        >
          <input
            type="email"
            maxLength={254}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="off"
            required={emailRequired}
          />
        </Field>
        <Field label="Perfil">
          <select value={profileId} onChange={(e) => setProfileId(e.target.value)} required>
            <option value="">Elegí un perfil…</option>
            {profiles
              .filter((p) => p.active || String(p.id) === profileId)
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                  {p.active ? "" : " (inactivo)"}
                </option>
              ))}
          </select>
        </Field>
        {!user && (
          <>
            <NewPasswordFields {...pw.fields} label="Contraseña inicial" />
            <Notice kind="info">En el primer ingreso el usuario va a tener que elegir su propia contraseña.</Notice>
          </>
        )}
        {user && Number(profileId) !== user.profile.id && (
          <Notice kind="warn">Al cambiar el perfil se cierran las sesiones abiertas del usuario.</Notice>
        )}
        <ErrorBox error={save.error} />
      </form>
    </SidePanel>
  );
}

function PasswordForm({ user, onClose, onDone }: { user: User; onClose: () => void; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const pw = useNewPassword(user.username, { other: true });
  const save = useMutation({
    mutationFn: () =>
      call(api.PATCH("/api/users/{user_id}", { params: { path: { user_id: user.id } }, body: { password: pw.password } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["users"] });
      onDone(`Contraseña de ${user.username} restablecida; sus sesiones se cerraron.`);
    },
  });
  return (
    <SidePanel
      open
      title={`Restablecer la contraseña de ${user.username}`}
      subtitle="Elegís vos una contraseña provisoria y se la comunicás al usuario. Para que la elija directamente, usá «Enviar correo de recuperación»."
      onClose={onClose}
      footer={
        <>
          <button type="button" className="secondary" onClick={onClose}>
            Cancelar
          </button>
          <button type="submit" form="password-form" disabled={save.isPending || !pw.ready}>
            Guardar contraseña
          </button>
        </>
      }
    >
      <form
        id="password-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (pw.ready) save.mutate();
        }}
      >
        <NewPasswordFields {...pw.fields} />
        <Notice kind="info">
          Se desbloquea la cuenta y se cierran todas sus sesiones. En el próximo ingreso va a tener que elegir su propia
          contraseña.
        </Notice>
        <ErrorBox error={save.error} />
      </form>
    </SidePanel>
  );
}

function SendRecovery({ user, onClose, onDone }: { user: User; onClose: () => void; onDone: (m: string) => void }) {
  const send = useMutation({
    mutationFn: () => call(api.POST("/api/users/{user_id}/recovery", { params: { path: { user_id: user.id } } })),
    onSuccess: (r) => onDone(r.message),
  });
  return (
    <ConfirmDialog
      open
      title="Enviar correo de recuperación"
      confirmLabel={send.isPending ? "Enviando…" : "Enviar"}
      busy={send.isPending}
      onConfirm={() => send.mutate()}
      onClose={onClose}
    >
      <p>
        Se envía a <strong>{user.email}</strong> un enlace y un código de 6 dígitos para que {user.username} elija una
        contraseña nueva. Vencen en 30 minutos.
      </p>
      <ErrorBox error={send.error} />
    </ConfirmDialog>
  );
}

function ToggleActive({ user, onClose, onDone }: { user: User; onClose: () => void; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const toggle = useMutation({
    mutationFn: () =>
      call(api.PATCH("/api/users/{user_id}", { params: { path: { user_id: user.id } }, body: { active: !user.active } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["users"] });
      onDone(user.active ? `${user.username} quedó desactivado.` : `${user.username} quedó activo.`);
    },
  });
  return (
    <ConfirmDialog
      open
      title={user.active ? `¿Desactivar a ${user.username}?` : `¿Activar a ${user.username}?`}
      confirmLabel={user.active ? "Desactivar" : "Activar"}
      danger={user.active}
      busy={toggle.isPending}
      onConfirm={() => toggle.mutate()}
      onClose={onClose}
    >
      <p>
        {user.active
          ? "No va a poder iniciar sesión y se cierran sus sesiones abiertas. Su historial se conserva."
          : "Va a poder volver a iniciar sesión con su contraseña."}
      </p>
      <ErrorBox error={toggle.error} />
    </ConfirmDialog>
  );
}

function Unlock({ user, onClose, onDone }: { user: User; onClose: () => void; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const unlock = useMutation({
    mutationFn: () => call(api.POST("/api/users/{user_id}/unlock", { params: { path: { user_id: user.id } } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["users"] });
      onDone(`${user.username} quedó desbloqueado.`);
    },
  });
  return (
    <ConfirmDialog
      open
      title={`¿Desbloquear a ${user.username}?`}
      confirmLabel="Desbloquear"
      busy={unlock.isPending}
      onConfirm={() => unlock.mutate()}
      onClose={onClose}
    >
      <p>
        Se quita el bloqueo por intentos fallidos y el contador vuelve a cero: puede volver a iniciar sesión con su
        contraseña. Queda en el registro de eventos.
      </p>
      <ErrorBox error={unlock.error} />
    </ConfirmDialog>
  );
}
