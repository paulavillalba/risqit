# Punto de control — cierre del incremento 4 (BD, autenticación, perfiles y seguridad)

**Fecha:** 23/11/2026 · **Estado:** cerrado, pendiente de tu confirmación para pasar al incremento 5.

## Qué quedó

- **Esquema aprobado** (`docs/db-schema.md`) implementado tal cual: modelos SQLAlchemy (`backend/app/db/models.py`, clases y atributos en inglés, nombres de la base en español) y migración inicial `0001` con las 11 tablas, los 9 enums, los índices (incluido el parcial de la cola), los disparadores de la salvaguarda y de solo inserción en `registroEvento`, y la siembra de permisos, perfiles y configuración.
- **Contraseñas:** Argon2id, ≥ 12 y ≤ 128 caracteres, lista local de 1.218 contraseñas comunes de 12 o más caracteres (SecLists NCSC 100k filtrada, MIT, más algunas en español), sin reglas de composición, distinta del nombre de usuario.
- **Sesiones:** token de 32 bytes, en la base solo su SHA-256; cookie `risqit_session` firmada (HMAC-SHA256 con `SESSION_SECRET`), `HttpOnly; Secure; SameSite=Strict; Path=/api`, de sesión del navegador; 30 min de inactividad controlados en el servidor; logout, desactivación, cambio de perfil y cambio o restablecimiento de contraseña revocan.
- **Bloqueo:** 5 fallos consecutivos → 15 min; siempre "Usuario o contraseña incorrectos." (mismo costo de Argon2 con usuario inexistente).
- **Autorización:** `require_permission(...)` por código, una sola dependencia; `require_session` para `/api/auth/*`; públicas solo `GET /api/health` y `POST /api/auth/login`. Un test recorre todos los routers (y comprueba contra el OpenAPI que no falte ninguno) y exige la guarda; otro fija qué permiso pide cada ruta.
- **Origin:** todo `POST/PUT/PATCH/DELETE` bajo `/api/` exige `Origin` igual a `PUBLIC_ORIGIN` (sin `Origin` también es 403); el rechazo se audita.
- **Perfiles y usuarios:** `GET /api/permissions`, `GET/POST/PATCH /api/profiles`, `GET/POST/PATCH /api/users`, `GET /api/audit` (filtros y paginación). Todo cambio se audita con antes/después.
- **Salvaguarda del último gestor de perfiles:** servicio (bloqueo consultivo + conteo → 409 auditado) y disparador diferido en la base (SQLSTATE `RQ001`). Probada en los 4 caminos y con concurrencia real, por la API y saltando el servicio.
- **CLI:** `make create-admin` (`python -m app.cli create-admin`), crea el usuario con el perfil Administrador.
- **Suite completa:** experimental 149 ✓, servicio **66** ✓ (eran 5), interfaz 1 ✓. Lint del servicio limpio.

## Cómo probarlo

```bash
make test-backend                  # 66 pruebas contra el Postgres efímero del perfil test
make up && make create-admin       # migra la base y crea tu usuario (pide la contraseña)
curl -sk https://localhost/api/auth/me                    # 401
# Iniciar sesión (guarda la cookie):
curl -sk -c /tmp/c -H 'Origin: https://localhost' -H 'Content-Type: application/json' \
     -d '{"username":"admin","password":"<tu contraseña>"}' https://localhost/api/auth/login
curl -sk -b /tmp/c https://localhost/api/profiles          # perfiles y permisos
```

Verificado sobre la aplicación levantada (sin crear usuarios en tu base): migración aplicada, `/api/auth/me` sin sesión → 401, Origin ajeno → 403 auditado, credenciales inválidas → 401 genérico auditado, `/api/users` sin sesión → 401. El inicio de sesión completo con cookie está cubierto por las pruebas.

## Decisiones tomadas en el incremento (avisame si querés otra cosa)

1. **Sin escalada de privilegios:** quien tiene "gestionar usuarios" (sin "gestionar perfiles") solo puede asignar perfiles cuyos permisos ya tiene, y no puede cambiarle el perfil a un usuario con más permisos que él. Quien tiene "gestionar perfiles" es, en la práctica, superusuario (puede darse cualquier permiso); así lo definía P29.
2. **`GET /api/profiles`** lo pueden usar "gestionar perfiles" **o** "gestionar usuarios" (hace falta la lista para asignar un perfil a un usuario).
3. **Perfil desactivado:** el usuario puede iniciar sesión, pero no tiene ningún permiso (`/api/auth/me` devuelve la lista vacía; todo lo demás, 403).
4. **Disparador de la salvaguarda:** solo actúa si la fila vieja aportaba gestores. Sin esto, en una base sin gestores (antes de `create-admin`) no se podía desactivar a nadie. La migración todavía no se había publicado, así que se corrigió en la `0001`.
5. **Cambio de contraseña propia:** exige la actual; equivocarse ahí no suma al bloqueo (ya hay una sesión válida). Un restablecimiento por un administrador desbloquea al usuario y revoca sus sesiones.
6. **Rutas nuevas para el contrato del incremento 5:** `/api/profiles`, `/api/permissions`. Los nombres de los parámetros siguen en inglés, como el resto del contrato (`from`, `to`, `user_id`, `type`, `page`, `page_size`).

## Dos arreglos de infraestructura encontrados al probar

- **nginx con 502 después de recrear `api`:** resolvía el nombre `api` una sola vez al arrancar. Ahora usa el DNS de Docker (`resolver 127.0.0.11`) con el upstream en una variable; verificado reiniciando `api` → 200.
- **Cookie de sesión:** la primera versión tenía `Max-Age` de 30 min puesta al iniciar sesión, así que el navegador la habría descartado a los 30 min aunque hubiera actividad. Ahora es cookie de sesión del navegador y la inactividad la controla el servidor (hay una prueba).

## Pendiente / limitaciones

- La lista de contraseñas comunes es local y finita (limitación ya prevista para el capítulo).
- `TestClient` de Starlette emite un aviso de deprecación de `httpx` (no afecta las pruebas; se revisa en el incremento 9).
- Las sesiones revocadas o vencidas no se purgan de la tabla (volumen despreciable para una tesis; se documenta).
