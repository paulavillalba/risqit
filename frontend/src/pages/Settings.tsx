import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Mail } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api, call, type Schemas } from "../api/client";
import { RowMenu, SidePanel } from "../components/overlays";
import { Card, ErrorBox, Field, Loading, Notice, PageHeader, QueryState } from "../components/ui";
import { useAuth } from "../lib/auth";
import { int } from "../lib/format";

type Setting = Schemas["SettingOut"];

/** Settings whose value is one of a few strings (contract 5.0.0 and migration 0014). */
export const SEVERITY_KEY = "notificacion_severidad_minima";
export const SEVERITY_OPTIONS: { id: string; label: string; hint: string }[] = [
  { id: "critica", label: "Crítica", hint: "Solo los tres modelos de acuerdo en la misma familia de ataque." },
  { id: "alta", label: "Alta", hint: "Los tres modelos dicen ataque (aunque difieran en la familia)." },
  { id: "media", label: "Media", hint: "Dos de los tres modelos dicen ataque." },
  { id: "baja", label: "Baja", hint: "Cualquier alerta (un solo modelo alcanza): puede ser mucho correo." },
];

export const RETENTION_ACTION_KEY = "alerta_retencion_accion";
export const RETENTION_OPTIONS: { id: string; label: string; hint: string }[] = [
  {
    id: "anonimizar",
    label: "Anonimizar",
    hint: "Quita las IPs, el responsable y el comentario del veredicto; la clase del veredicto y los atributos quedan para el reentrenamiento.",
  },
  { id: "eliminar", label: "Eliminar", hint: "Borra la alerta, sus flujos y su veredicto." },
];
const CHOICES: Record<string, { legend: string; options: typeof SEVERITY_OPTIONS; done: string }> = {
  [SEVERITY_KEY]: { legend: "Severidad mínima que se notifica", options: SEVERITY_OPTIONS, done: "La severidad mínima notificada quedó" },
  [RETENTION_ACTION_KEY]: {
    legend: "Qué hacer con una alerta cerrada al vencer la retención",
    options: RETENTION_OPTIONS,
    done: "La acción de retención quedó",
  },
};

export function settingText(s: Setting): string {
  const choice = CHOICES[s.key];
  if (choice) return choice.options.find((m) => m.id === s.value)?.label ?? String(s.value);
  return int(Number(s.value));
}

export function SettingsPage() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => call(api.GET("/api/config/settings")) });
  const [editing, setEditing] = useState<Setting | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  return (
    <>
      <PageHeader
        title="Configuración"
        description="Parámetros de la aplicación y envío de correo; cada cambio queda auditado"
        info="Los de seguridad (30 min de inactividad, 5 intentos, 15 min de bloqueo, 60 s y 3 intentos del trabajador) son fijos y no se pueden cambiar desde acá."
      />
      {flash && <Notice kind="ok">{flash}</Notice>}
      <MailCard />
      <section className="card flush">
        <header className="card-header">
          <div className="card-titles">
            <h2>Parámetros</h2>
            <span className="card-subtitle">
              sensor (tasa máxima), agrupación y retención de alertas, notificaciones por correo y límites del lote
            </span>
          </div>
        </header>
        <QueryState query={settings}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Parámetro</th>
                  <th className="num">Valor</th>
                  <th>
                    <span className="sr-only">Acciones</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {settings.data?.map((s) => (
                  <tr key={s.key} data-tour={`setting:${s.key}`}>
                    <td>
                      {s.description}
                      <div className="small muted">
                        <code>{s.key}</code>
                      </div>
                    </td>
                    <td className="num setting-value">{settingText(s)}</td>
                    <td className="row-actions">
                      <RowMenu label={`Acciones de «${s.description}»`} actions={[{ label: "Editar", onSelect: () => setEditing(s) }]} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </QueryState>
      </section>
      {editing && (
        <SettingForm
          setting={editing}
          onClose={() => setEditing(null)}
          onDone={(m) => {
            setEditing(null);
            setFlash(m);
          }}
        />
      )}
    </>
  );
}

function SettingForm({ setting, onClose, onDone }: { setting: Setting; onClose: () => void; onDone: (m: string) => void }) {
  const qc = useQueryClient();
  const [value, setValue] = useState(String(setting.value));
  const choice = CHOICES[setting.key];
  const isMode = choice !== undefined;
  const save = useMutation({
    mutationFn: () =>
      call(api.PUT("/api/config/settings", { body: { key: setting.key, value: isMode ? value : Number(value) } })),
    onSuccess: (saved) => {
      qc.invalidateQueries({ queryKey: ["settings"] });
      onDone(isMode ? `${choice.done} «${settingText(saved)}».` : `«${setting.description}» quedó en ${int(Number(value))}.`);
    },
  });
  return (
    <SidePanel
      open
      title="Editar parámetro"
      subtitle={setting.description}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="secondary" onClick={onClose}>
            Cancelar
          </button>
          <button type="submit" form="setting-form" disabled={save.isPending || value === String(setting.value)}>
            Guardar
          </button>
        </>
      }
    >
      <form
        id="setting-form"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {isMode ? (
          <fieldset className="radio-list">
            <legend className="field-label">{choice.legend}</legend>
            {choice.options.map((m) => (
              <label key={m.id} className="radio-option">
                <input type="radio" name={setting.key} value={m.id} checked={value === m.id} onChange={() => setValue(m.id)} />
                <span>
                  <strong>{m.label}</strong>
                  <span className="hint">{m.hint}</span>
                </span>
              </label>
            ))}
          </fieldset>
        ) : (
          <Field label="Valor" hint={`Valor actual: ${int(Number(setting.value))}. El servicio rechaza los valores fuera de rango y dice cuál es.`}>
            <input type="number" min={0} step={1} value={value} onChange={(e) => setValue(e.target.value)} required />
          </Field>
        )}
        <p className="small muted">
          Clave: <code>{setting.key}</code>
        </p>
        <ErrorBox error={save.error} />
      </form>
    </SidePanel>
  );
}

/** How mail is sent (MAIL_MODE in .env) and the "Probar envío de correo" button. */
function MailCard() {
  const { me } = useAuth();
  const status = useQuery({ queryKey: ["mail-status"], queryFn: () => call(api.GET("/api/config/mail")) });
  const [jobId, setJobId] = useState<string | null>(null);
  const start = useMutation({
    mutationFn: () => call(api.POST("/api/config/mail/test")),
    onSuccess: (job) => setJobId(job.id),
  });
  const job = useQuery({
    queryKey: ["mail-test", jobId],
    enabled: jobId !== null,
    queryFn: () => call(api.GET("/api/config/mail/test/{job_id}", { params: { path: { job_id: jobId! } } })),
    refetchInterval: (q) => (q.state.data?.state === "enviando" || !q.state.data ? 1000 : false),
  });
  const s = status.data;
  const running = start.isPending || job.data?.state === "enviando" || (jobId !== null && !job.data);
  return (
    <Card
      title="Correo"
      subtitle="recuperación de contraseña"
      actions={
        <button
          type="button"
          disabled={running || !me?.email}
          title={!me?.email ? "Cargá tu correo en Mi cuenta" : undefined}
          onClick={() => {
            setJobId(null);
            start.mutate();
          }}
        >
          <Mail size={16} aria-hidden="true" /> {running ? "Enviando…" : "Probar envío de correo"}
        </button>
      }
    >
      <QueryState query={status}>
        {s && (
          <dl className="facts">
            <dt>Modo</dt>
            <dd>
              {s.mode === "smtp" ? "Correo real (SMTP)" : "Mailpit (correo local de prueba)"}
              {s.mailpit_ui && (
                <>
                  {" · "}
                  <a href={s.mailpit_ui} target="_blank" rel="noreferrer">
                    abrir la bandeja de Mailpit
                  </a>
                </>
              )}
            </dd>
            <dt>Servidor</dt>
            <dd>{s.server ?? "—"}</dd>
            <dt>Remitente</dt>
            <dd>{s.sender ?? "—"}</dd>
            <dt>Destino de la prueba</dt>
            <dd>{me?.email ?? <Link to="/cuenta">cargá tu correo en Mi cuenta</Link>}</dd>
          </dl>
        )}
        {s && !s.configured && <Notice kind="error">{s.problem}</Notice>}
      </QueryState>
      <p className="small muted">
        El modo y la cuenta se configuran en el archivo <code>.env</code> (README, sección «Correo»); las contraseñas
        nunca se muestran acá.
      </p>
      <ErrorBox error={start.error} />
      <div aria-live="polite">
        {jobId && !job.data && <Loading what="Enviando el correo de prueba…" />}
        {job.data?.state === "enviando" && (
          <Loading what={`Enviando el correo de prueba a ${job.data.to} (intento ${Math.max(1, job.data.attempt)} de ${job.data.attempts})…`} />
        )}
        {job.data?.state === "enviado" && (
          <Notice kind="ok">
            Correo de prueba enviado a <strong>{job.data.to}</strong>. Revisá la bandeja de entrada (y la carpeta de spam).
          </Notice>
        )}
        {job.data?.state === "fallido" && (
          <Notice kind="error">
            <strong>No se pudo enviar el correo</strong> ({job.data.attempt} intentos): {job.data.error}
          </Notice>
        )}
      </div>
    </Card>
  );
}
