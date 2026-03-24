from pathlib import Path
import sqlite3, os
from datetime import datetime

DB_PATH = Path(os.getenv("DB_PATH", "app/src/data/app.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

def _conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def init_db():
    with _conn() as c:
        c.execute("PRAGMA journal_mode=WAL;")
        c.execute("""CREATE TABLE IF NOT EXISTS settings(
            key TEXT PRIMARY KEY, value TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS reports(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            filename TEXT, size_bytes INTEGER,
            success INTEGER, duration_ms INTEGER,
            error TEXT, kind TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS schedules(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hour INTEGER NOT NULL,
            minute INTEGER NOT NULL,
            enabled INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(hour, minute))""")
        c.execute("""CREATE TABLE IF NOT EXISTS email_recipients(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            name TEXT,
            enabled INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        
        # Tablas de renovación
        c.execute("""CREATE TABLE IF NOT EXISTS renovacion_config(
            id INTEGER PRIMARY KEY,
            interval_minutes INTEGER DEFAULT 15,
            enabled INTEGER DEFAULT 1,
            last_run TEXT,
            last_success TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS renovacion_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            kind TEXT,
            success INTEGER,
            error TEXT,
            filename TEXT)""")
        
        # Tabla de automation status (flags de procesos activos)
        c.execute("""CREATE TABLE IF NOT EXISTS automation_status(
            automation_type TEXT PRIMARY KEY,
            is_running INTEGER DEFAULT 0,
            started_at TEXT,
            last_update TEXT)""")
        
        # Tablas de validación de paños
        c.execute("""CREATE TABLE IF NOT EXISTS validacion_schedules(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hour INTEGER NOT NULL,
            minute INTEGER NOT NULL,
            enabled INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(hour, minute))""")
        c.execute("""CREATE TABLE IF NOT EXISTS validacion_emails(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            name TEXT,
            enabled INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.execute("""CREATE TABLE IF NOT EXISTS validacion_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            carros_sin_validar INTEGER,
            success INTEGER,
            error TEXT,
            email_sent INTEGER)""")
        c.execute("""CREATE TABLE IF NOT EXISTS validacion_excluded_vins(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vin TEXT UNIQUE NOT NULL,
            reason TEXT,
            enabled INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")

def settings_get(key, default=None):
    with _conn() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

def settings_set(key, value):
    with _conn() as c:
        c.execute("""INSERT INTO settings(key,value) VALUES(?,?)
                     ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (key, str(value)))

def insert_report(ts, filename, size_bytes, success, duration_ms, error, kind):
    with _conn() as c:
        c.execute("""INSERT INTO reports(ts, filename, size_bytes, success, duration_ms, error, kind)
                     VALUES(?,?,?,?,?,?,?)""",
                  (ts, filename or "", size_bytes or 0, 1 if success else 0,
                   int(duration_ms or 0), error, kind))

def last_reports(limit=50):
    with _conn() as c:
        rows = c.execute("""SELECT id, ts, filename, size_bytes, success, duration_ms, error, kind
                            FROM reports ORDER BY id DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(id=r[0], ts=r[1], filename=r[2], size_bytes=r[3], success=bool(r[4]),
                 duration_ms=r[5], error=r[6], kind=r[7]) for r in rows]

def latest():
    items = last_reports(1)
    return items[0] if items else None

def latest_by_kind(kind):
    for r in last_reports(200):
        if (r.get("kind") or "") == kind:
            return r
    return None


# --- Schedules ---
def get_schedules():
    """Obtener todos los horarios programados."""
    with _conn() as c:
        rows = c.execute("""SELECT id, hour, minute, enabled, created_at 
                            FROM schedules ORDER BY hour, minute""").fetchall()
    return [dict(id=r[0], hour=r[1], minute=r[2], enabled=bool(r[3]), created_at=r[4]) for r in rows]

def add_schedule(hour: int, minute: int):
    """Agregar un nuevo horario."""
    if not (0 <= hour <= 23) or not (0 <= minute <= 59):
        raise ValueError("Hora/minuto inválido")
    with _conn() as c:
        cursor = c.execute("INSERT INTO schedules(hour, minute) VALUES(?,?)", (hour, minute))
        return cursor.lastrowid

def delete_schedule(schedule_id: int):
    """Eliminar un horario."""
    with _conn() as c:
        cursor = c.execute("DELETE FROM schedules WHERE id=?", (schedule_id,))
        return cursor.rowcount > 0

def toggle_schedule(schedule_id: int, enabled: bool):
    """Habilitar/deshabilitar un horario."""
    with _conn() as c:
        cursor = c.execute("UPDATE schedules SET enabled=? WHERE id=?", (1 if enabled else 0, schedule_id))
        return cursor.rowcount > 0

def get_enabled_schedules():
    """Obtener solo horarios habilitados."""
    with _conn() as c:
        rows = c.execute("""SELECT id, hour, minute FROM schedules 
                            WHERE enabled=1 ORDER BY hour, minute""").fetchall()
    return [dict(id=r[0], hour=r[1], minute=r[2]) for r in rows]

# --- Email Recipients ---
def get_email_recipients():
    """Obtener todos los destinatarios de email."""
    with _conn() as c:
        rows = c.execute("""SELECT id, email, name, enabled, created_at 
                            FROM email_recipients ORDER BY email""").fetchall()
    return [dict(id=r[0], email=r[1], name=r[2], enabled=bool(r[3]), created_at=r[4]) for r in rows]

def add_email_recipient(email: str, name: str = None):
    """Agregar un nuevo destinatario."""
    with _conn() as c:
        cursor = c.execute("INSERT INTO email_recipients(email, name) VALUES(?,?)", (email, name))
        return cursor.lastrowid

def delete_email_recipient(recipient_id: int):
    """Eliminar un destinatario."""
    with _conn() as c:
        cursor = c.execute("DELETE FROM email_recipients WHERE id=?", (recipient_id,))
        return cursor.rowcount > 0

def toggle_email_recipient(recipient_id: int, enabled: bool):
    """Habilitar/deshabilitar un destinatario."""
    with _conn() as c:
        cursor = c.execute("UPDATE email_recipients SET enabled=? WHERE id=?", (1 if enabled else 0, recipient_id))
        return cursor.rowcount > 0

def get_enabled_email_recipients():
    """Obtener solo destinatarios habilitados."""
    with _conn() as c:
        rows = c.execute("""SELECT id, email, name FROM email_recipients 
                            WHERE enabled=1 ORDER BY email""").fetchall()
    return [dict(id=r[0], email=r[1], name=r[2]) for r in rows]


# --- Renovación Config ---
def get_renovacion_config():
    """Obtener configuración de renovación."""
    with _conn() as c:
        row = c.execute("""SELECT id, interval_minutes, enabled, last_run, last_success 
                           FROM renovacion_config WHERE id=1""").fetchone()
        if not row:
            # Crear config por defecto
            c.execute("""INSERT INTO renovacion_config(id, interval_minutes, enabled) 
                         VALUES(1, 15, 1)""")
            return {"id": 1, "interval_minutes": 15, "enabled": True, "last_run": None, "last_success": None}
        return dict(id=row[0], interval_minutes=row[1], enabled=bool(row[2]), 
                   last_run=row[3], last_success=row[4])

def update_renovacion_config(interval_minutes: int = None, enabled: bool = None):
    """Actualizar configuración de renovación."""
    with _conn() as c:
        if interval_minutes is not None:
            c.execute("UPDATE renovacion_config SET interval_minutes=? WHERE id=1", (interval_minutes,))
        if enabled is not None:
            c.execute("UPDATE renovacion_config SET enabled=? WHERE id=1", (1 if enabled else 0,))

def update_renovacion_last_run(success: bool):
    """Actualizar último intento de renovación."""
    ts = datetime.now().isoformat()
    with _conn() as c:
        if success:
            c.execute("UPDATE renovacion_config SET last_run=?, last_success=? WHERE id=1", (ts, ts))
        else:
            c.execute("UPDATE renovacion_config SET last_run=? WHERE id=1", (ts,))


# --- Renovación Logs ---
def insert_renovacion_log(ts: str, kind: str, success: bool, error: str = None, filename: str = None):
    """Insertar log de renovación."""
    with _conn() as c:
        c.execute("""INSERT INTO renovacion_logs(ts, kind, success, error, filename)
                     VALUES(?,?,?,?,?)""", (ts, kind, 1 if success else 0, error, filename))

def get_renovacion_logs(limit: int = 50):
    """Obtener últimos logs de renovación."""
    with _conn() as c:
        rows = c.execute("""SELECT id, ts, kind, success, error, filename
                            FROM renovacion_logs ORDER BY id DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(id=r[0], ts=r[1], kind=r[2], success=bool(r[3]), 
                error=r[4], filename=r[5]) for r in rows]


# --- Automation Status (Flags) ---
def set_automation_running(automation_type: str, is_running: bool, tz=None):
    """Activar/desactivar flag de automatización en ejecución."""
    from zoneinfo import ZoneInfo
    if tz is None:
        tz = ZoneInfo("America/Lima")
    ts = datetime.now(tz).isoformat()
    
    with _conn() as c:
        c.execute("""INSERT INTO automation_status(automation_type, is_running, started_at, last_update)
                     VALUES(?,?,?,?)
                     ON CONFLICT(automation_type) DO UPDATE SET 
                     is_running=excluded.is_running,
                     started_at=CASE WHEN excluded.is_running=1 THEN excluded.started_at ELSE started_at END,
                     last_update=excluded.last_update""",
                  (automation_type, 1 if is_running else 0, ts if is_running else None, ts))

def is_automation_running(automation_type: str) -> bool:
    """Verificar si una automatización está en ejecución."""
    with _conn() as c:
        row = c.execute("""SELECT is_running FROM automation_status 
                           WHERE automation_type=?""", (automation_type,)).fetchone()
        return bool(row[0]) if row else False

def get_all_automation_status():
    """Obtener status de todas las automatizaciones."""
    with _conn() as c:
        rows = c.execute("""SELECT automation_type, is_running, started_at, last_update
                            FROM automation_status""").fetchall()
    return [dict(automation_type=r[0], is_running=bool(r[1]), 
                started_at=r[2], last_update=r[3]) for r in rows]


# --- Validación Schedules ---
def get_validacion_schedules():
    """Obtener todos los horarios de validación."""
    with _conn() as c:
        rows = c.execute("""SELECT id, hour, minute, enabled, created_at 
                            FROM validacion_schedules ORDER BY hour, minute""").fetchall()
    return [dict(id=r[0], hour=r[1], minute=r[2], enabled=bool(r[3]), created_at=r[4]) for r in rows]

def add_validacion_schedule(hour: int, minute: int):
    """Agregar un nuevo horario de validación."""
    if not (0 <= hour <= 23) or not (0 <= minute <= 59):
        raise ValueError("Hora/minuto inválido")
    with _conn() as c:
        cursor = c.execute("INSERT INTO validacion_schedules(hour, minute) VALUES(?,?)", (hour, minute))
        return cursor.lastrowid

def delete_validacion_schedule(schedule_id: int):
    """Eliminar un horario de validación."""
    with _conn() as c:
        cursor = c.execute("DELETE FROM validacion_schedules WHERE id=?", (schedule_id,))
        return cursor.rowcount > 0

def toggle_validacion_schedule(schedule_id: int, enabled: bool):
    """Habilitar/deshabilitar un horario de validación."""
    with _conn() as c:
        cursor = c.execute("UPDATE validacion_schedules SET enabled=? WHERE id=?", 
                          (1 if enabled else 0, schedule_id))
        return cursor.rowcount > 0

def get_enabled_validacion_schedules():
    """Obtener solo horarios de validación habilitados."""
    with _conn() as c:
        rows = c.execute("""SELECT id, hour, minute FROM validacion_schedules 
                            WHERE enabled=1 ORDER BY hour, minute""").fetchall()
    return [dict(id=r[0], hour=r[1], minute=r[2]) for r in rows]


# --- Validación Emails ---
def get_validacion_emails():
    """Obtener todos los destinatarios de validación."""
    with _conn() as c:
        rows = c.execute("""SELECT id, email, name, enabled, created_at 
                            FROM validacion_emails ORDER BY email""").fetchall()
    return [dict(id=r[0], email=r[1], name=r[2], enabled=bool(r[3]), created_at=r[4]) for r in rows]

def add_validacion_email(email: str, name: str = None):
    """Agregar un nuevo destinatario de validación."""
    with _conn() as c:
        cursor = c.execute("INSERT INTO validacion_emails(email, name) VALUES(?,?)", (email, name))
        return cursor.lastrowid

def delete_validacion_email(email_id: int):
    """Eliminar un destinatario de validación."""
    with _conn() as c:
        cursor = c.execute("DELETE FROM validacion_emails WHERE id=?", (email_id,))
        return cursor.rowcount > 0

def toggle_validacion_email(email_id: int, enabled: bool):
    """Habilitar/deshabilitar un destinatario de validación."""
    with _conn() as c:
        cursor = c.execute("UPDATE validacion_emails SET enabled=? WHERE id=?", 
                          (1 if enabled else 0, email_id))
        return cursor.rowcount > 0

def get_enabled_validacion_emails():
    """Obtener solo destinatarios de validación habilitados."""
    with _conn() as c:
        rows = c.execute("""SELECT id, email, name FROM validacion_emails 
                            WHERE enabled=1 ORDER BY email""").fetchall()
    return [dict(id=r[0], email=r[1], name=r[2]) for r in rows]


# --- Validación Logs ---
def insert_validacion_log(ts: str, carros_sin_validar: int, success: bool, 
                         error: str = None, email_sent: bool = False):
    """Insertar log de validación."""
    with _conn() as c:
        c.execute("""INSERT INTO validacion_logs(ts, carros_sin_validar, success, error, email_sent)
                     VALUES(?,?,?,?,?)""", 
                  (ts, carros_sin_validar, 1 if success else 0, error, 1 if email_sent else 0))

def get_validacion_logs(limit: int = 50):
    """Obtener últimos logs de validación."""
    with _conn() as c:
        rows = c.execute("""SELECT id, ts, carros_sin_validar, success, error, email_sent
                            FROM validacion_logs ORDER BY id DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(id=r[0], ts=r[1], carros_sin_validar=r[2], success=bool(r[3]), 
                error=r[4], email_sent=bool(r[5])) for r in rows]


# --- Validaci��n Excluded VINs ---
def _normalize_vin(vin: str) -> str:
    return (vin or "").strip().upper()

def get_validacion_excluded_vins(include_disabled: bool = True):
    """Obtener VINs excluidos de validaci��n."""
    query = """SELECT id, vin, reason, enabled, created_at FROM validacion_excluded_vins"""
    if not include_disabled:
        query += " WHERE enabled=1"
    query += " ORDER BY vin"
    with _conn() as c:
        rows = c.execute(query).fetchall()
    return [
        dict(id=r[0], vin=_normalize_vin(r[1]), reason=r[2], enabled=bool(r[3]), created_at=r[4])
        for r in rows
    ]

def get_enabled_validacion_excluded_vins():
    """Obtener solo VINs excluidos habilitados."""
    return get_validacion_excluded_vins(include_disabled=False)

def add_validacion_excluded_vin(vin: str, reason: str = None):
    """Agregar un VIN a la lista de excluidos."""
    vin_norm = _normalize_vin(vin)
    if not vin_norm:
        raise ValueError("VIN invalido")
    reason_norm = reason.strip() if isinstance(reason, str) else None
    with _conn() as c:
        cursor = c.execute(
            "INSERT INTO validacion_excluded_vins(vin, reason) VALUES(?, ?)",
            (vin_norm, reason_norm),
        )
        return cursor.lastrowid

def delete_validacion_excluded_vin(excluded_id: int):
    """Eliminar un VIN excluido."""
    with _conn() as c:
        cursor = c.execute("DELETE FROM validacion_excluded_vins WHERE id=?", (excluded_id,))
        return cursor.rowcount > 0

def toggle_validacion_excluded_vin(excluded_id: int, enabled: bool):
    """Habilitar/deshabilitar un VIN excluido."""
    with _conn() as c:
        cursor = c.execute(
            "UPDATE validacion_excluded_vins SET enabled=? WHERE id=?",
            (1 if enabled else 0, excluded_id),
        )
        return cursor.rowcount > 0
