import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, call, type Schemas } from "../api/client";
import { ErrorBox, PageHeader, QueryState } from "../components/ui";

export function SettingsPage() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => call(api.GET("/api/config/settings")) });
  return (
    <>
      <PageHeader title="Configuración" />
      <p className="muted small">
        Parámetros de la aplicación. Los de seguridad (30 min de inactividad, 5 intentos, 15 min de bloqueo, 60 s y 3
        intentos del trabajador) son fijos y no se pueden cambiar desde acá. Cada cambio queda auditado.
      </p>
      <QueryState query={settings}>
        <section className="card">
          <table className="table">
            <thead>
              <tr>
                <th>Parámetro</th>
                <th>Valor</th>
              </tr>
            </thead>
            <tbody>
              {settings.data?.map((s) => (
                <SettingRow key={s.key} s={s} />
              ))}
            </tbody>
          </table>
        </section>
      </QueryState>
    </>
  );
}

function SettingRow({ s }: { s: Schemas["SettingOut"] }) {
  const qc = useQueryClient();
  const [value, setValue] = useState(String(s.value));
  const save = useMutation({
    mutationFn: () => call(api.PUT("/api/config/settings", { body: { key: s.key, value: Number(value) } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["settings"] }),
  });
  const changed = value !== String(s.value);
  return (
    <tr>
      <td>
        {s.description}
        <div className="small muted">
          <code>{s.key}</code>
        </div>
        <ErrorBox error={save.error} />
      </td>
      <td>
        <form
          className="inline-form"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <input
            type="number"
            min={1}
            step={1}
            value={value}
            aria-label={s.description}
            onChange={(e) => setValue(e.target.value)}
          />
          <button type="submit" className="small-button" disabled={!changed || save.isPending}>
            Guardar
          </button>
        </form>
      </td>
    </tr>
  );
}
