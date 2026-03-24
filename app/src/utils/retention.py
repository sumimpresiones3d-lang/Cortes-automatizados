from __future__ import annotations

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import sqlite3
import os
import logging

# Retención: por cada tipo de reporte, mantener (cortes_del_dia * 7) archivos más recientes
# Estructura en subcarpetas dentro de downloads/
#  - downloads/flujo/REPORTE_FLUJO_*.xls
#  - downloads/ubicacion/REPORTE_UBICACION_*.xls*
#  - downloads/pintura/REPORTE_PINTURA_*.xls*
#  - downloads/dashboard_html/DASHBOARD_*.html
#  - downloads/dashboard_pdf/DASHBOARD_*.pdf
SUBFOLDER_PATTERNS = {
    "flujo": ("flujo", "REPORTE_FLUJO_*.xls*"),  # .xls, .xlsx, .csv
    "ubicacion": ("ubicacion", "REPORTE_UBICACION_*.xls*"),
    "pintura": ("pintura", "REPORTE_PINTURA_*.xls*"),
    "dashboard": ("dashboard_html", "DASHBOARD_*.html"),
    "dashboard_pdf": ("dashboard_pdf", "DASHBOARD_*.pdf"),
}

def _db_path() -> Path:
    db_env = os.getenv("DB_PATH", "app/src/data/app.db")
    return Path(db_env)

def _get_cortes_del_dia(tz: ZoneInfo) -> int:
    """Cuenta cuántos registros de 'flujo' se han generado hoy en la tabla reports."""
    db_path = _db_path()
    if not db_path.exists():
        return 0
    today = datetime.now(tz).date().isoformat()
    sql = """
        SELECT COUNT(*) FROM reports
        WHERE kind = 'flujo' AND substr(ts,1,10) = ? AND success = 1
    """
    with sqlite3.connect(str(db_path)) as c:
        row = c.execute(sql, (today,)).fetchone()
        return int(row[0] or 0)

def _target_keep_count(cortes_hoy: int) -> int:
    # Mantener SIEMPRE 21 por tipo/carpeta, sin depender de cortes_hoy
    return 21

log = logging.getLogger("retention")

def _prune_files_for_pattern(base: Path, subfolder: str, pattern: str, keep: int) -> int:
    folder = base / subfolder
    folder.mkdir(parents=True, exist_ok=True)
    files = sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    log.info(f"Retención archivos: patrón={pattern} total={len(files)} mantener={keep}")
    deleted = 0
    for p in files[keep:]:
        try:
            p.unlink(missing_ok=True)
            deleted += 1
            log.info(f"Eliminado archivo antiguo: {p}")
        except Exception:
            pass
    return deleted

def _prune_db_for_kind(kind: str, keep: int) -> int:
    """Mantiene solo 'keep' registros más recientes por kind en la tabla reports."""
    db_path = _db_path()
    if not db_path.exists():
        return 0
    with sqlite3.connect(str(db_path)) as conn:
        cursor = conn.cursor()
        # Obtener IDs ordenados por recencia
        rows = cursor.execute(
            "SELECT id FROM reports WHERE kind=? ORDER BY id DESC",
            (kind,),
        ).fetchall()
        ids = [r[0] for r in rows]
        to_delete = ids[keep:]
        log.info(f"Retención DB: kind={kind} total={len(ids)} mantener={keep} eliminar={len(to_delete)}")
        if to_delete:
            q = "DELETE FROM reports WHERE id IN ({})".format(
                ",".join(["?"] * len(to_delete))
            )
            cursor.execute(q, to_delete)
            conn.commit()
            return cursor.rowcount or 0
    return 0

def enforce_retention(downloads: Path, tz: ZoneInfo) -> dict:
    cortes_hoy = _get_cortes_del_dia(tz)
    keep = _target_keep_count(cortes_hoy)
    log.info(f"Aplicando retención: cortes_hoy={cortes_hoy} mantener_por_tipo={keep} downloads={downloads}")
    deleted = {}
    # Archivos por subcarpeta
    for key, (subfolder, pattern) in SUBFOLDER_PATTERNS.items():
        deleted[key] = _prune_files_for_pattern(downloads, subfolder, pattern, keep)
    # DB por cada kind relevante
    db_deleted = {}
    for kind in ("flujo", "ubicacion", "pintura", "dashboard"):
        db_deleted[kind] = _prune_db_for_kind(kind, keep)
    log.info(f"Retención aplicada: archivos={deleted} db={db_deleted}")
    return {"files": deleted, "db": db_deleted, "keep": keep, "cortes_hoy": cortes_hoy}
