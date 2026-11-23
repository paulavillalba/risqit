"""Security parameters fixed by the specification. Deliberately not editable from the UI
(docs/db-schema.md, section 3.11)."""

from datetime import timedelta

SESSION_IDLE_TIMEOUT = timedelta(minutes=30)
MAX_FAILED_LOGINS = 5
LOCKOUT_DURATION = timedelta(minutes=15)
GENERIC_LOGIN_ERROR = "Usuario o contraseña incorrectos."
