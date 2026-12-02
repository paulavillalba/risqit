import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, call, type Schemas } from "../api/client";
import { Field, PageHeader, Pager, PrintButton, QueryState } from "../components/ui";
import { localToIso } from "../lib/dates";
import { dateTime } from "../lib/format";

const PAGE = 50;
const TYPES: Schemas["EventType"][] = [
  "inicio_sesion", "inicio_sesion_fallido", "bloqueo_usuario", "cierre_sesion", "cambio_contrasena",
  "alta_usuario", "modificacion_usuario", "desactivacion_usuario", "alta_perfil", "modificacion_perfil",
  "desactivacion_perfil", "cambio_permisos_perfil", "registro_modelo", "rechazo_artefacto",
  "cambio_modelo_activo", "cambio_configuracion", "clasificacion_lote", "acceso_denegado", "carga_conjunto",
  "eliminacion_conjunto", "alta_entrenamiento", "fin_entrenamiento", "alta_clasificacion_conjunto",
  "cambio_estado_alerta", "asignacion_alerta", "comentario_alerta", "retroalimentacion", "inicio_simulacion",
  "fin_simulacion", "exportacion", "solicitud_recuperacion", "restablecimiento_contrasena", "envio_correo",
  "fallo_envio_correo", "cambio_contrasena_obligatorio", "desbloqueo_usuario", "rechazo_entrenamiento",
];

export function AuditPage() {
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [type, setType] = useState("");
  const [page, setPage] = useState(1);
  const query = {
    from: localToIso(from),
    to: localToIso(to),
    type: (type || undefined) as Schemas["EventType"] | undefined,
  };
  const audit = useQuery({
    queryKey: ["audit", query, page],
    queryFn: () => call(api.GET("/api/audit", { params: { query: { ...query, page, page_size: PAGE } } })),
  });
  return (
    <>
      <PageHeader title="Auditoría" description="Registro de solo agregado de lo que pasó en el sistema" info="Ningún evento se puede modificar ni borrar: la base de datos lo impide con un disparador.">
        <PrintButton />
      </PageHeader>
      <div className="filters no-print">
        <Field label="Desde">
          <input type="datetime-local" value={from} onChange={(e) => { setFrom(e.target.value); setPage(1); }} />
        </Field>
        <Field label="Hasta">
          <input type="datetime-local" value={to} onChange={(e) => { setTo(e.target.value); setPage(1); }} />
        </Field>
        <Field label="Tipo de evento">
          <select value={type} onChange={(e) => { setType(e.target.value); setPage(1); }}>
            <option value="">Todos</option>
            {TYPES.map((t) => (
              <option key={t} value={t}>
                {t.replaceAll("_", " ")}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <QueryState query={audit} empty={audit.data?.items.length === 0}>
        <table className="table compact">
          <thead>
            <tr>
              <th>Fecha</th>
              <th>Usuario</th>
              <th>Evento</th>
              <th>IP</th>
              <th>Detalle</th>
            </tr>
          </thead>
          <tbody>
            {audit.data?.items.map((e) => (
              <tr key={e.id}>
                <td>{dateTime(e.occurred_at)}</td>
                <td>{e.username ?? "sistema"}</td>
                <td>{e.type.replaceAll("_", " ")}</td>
                <td>{e.ip ?? "—"}</td>
                <td>
                  <code className="detail-json">{JSON.stringify(e.detail)}</code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {audit.data && <Pager page={page} pageSize={PAGE} total={audit.data.total} onPage={setPage} />}
      </QueryState>
    </>
  );
}
