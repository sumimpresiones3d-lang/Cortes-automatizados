"""
Generación de reporte de FLUJO via requests directos (sin Selenium).
Descarga directa desde eSUM usando sesión autenticada.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import logging

from zoneinfo import ZoneInfo
from requests import Session, Timeout, RequestException

from app.src.utils.esum_session import (
    create_authenticated_session, 
    ESumSessionConfig,
    ESumSessionError
)

log = logging.getLogger("stage1.flujo")


# =============================
#  Config & Errors
# =============================

@dataclass(frozen=True)
class FlujoConfig:
    """Configuración para generación de reporte de Flujo"""
    base_url: str = "https://esum.red.pe"
    user: str = "72444207"
    hashed_password: str = ""  # Se usa el default de esum_session
    tz: ZoneInfo = ZoneInfo("America/Lima")
    
    # Filtros de taller (3 = VARI OVALO)
    taller_id: str = "3"
    flujo_trabajo: str = "TODOS"
    
    # Rango de fechas (opcional)
    # Si months_back = 0: solo hoy
    # Si months_back > 0: desde N meses atrás hasta hoy
    months_back: int = 0
    
    # Timeouts
    request_timeout: int = 180


class FlujoError(RuntimeError):
    """Error durante generación de reporte de Flujo"""
    pass


# =============================
#  API principal
# =============================

def generate_flujo_report(downloads_dir: Path, cfg: FlujoConfig) -> Path:
    """
    Genera y descarga el reporte de FLUJO directamente via requests.
    
    Args:
        downloads_dir: Directorio donde guardar el reporte
        cfg: Configuración del reporte
        
    Returns:
        Path del archivo descargado: downloads_dir/flujo/REPORTE_FLUJO_YYYYmmdd_HHMMSS.xls
        
    Raises:
        FlujoError: Si la descarga falla
    """
    log.info("=== Iniciando generación de reporte FLUJO (requests) ===")
    
    # Validar directorio
    _validate_downloads_dir(downloads_dir)
    
    # Crear sesión autenticada
    log.info("Autenticando con eSUM...")
    try:
        from app.src.utils.esum_session import _DEFAULT_HASHED_PASSWORD
        session_cfg = ESumSessionConfig(
            base_url=cfg.base_url,
            user=cfg.user,
            hashed_password=cfg.hashed_password or _DEFAULT_HASHED_PASSWORD,
            request_timeout=cfg.request_timeout
        )
        session = create_authenticated_session(session_cfg)
    except ESumSessionError as e:
        raise FlujoError(f"Error de autenticación: {e}") from e
    
    # Descargar reporte
    if cfg.months_back > 0:
        log.info(f"Descargando reporte con Taller={cfg.taller_id}, Flujo={cfg.flujo_trabajo}, Rango={cfg.months_back} meses atrás")
    else:
        log.info(f"Descargando reporte con Taller={cfg.taller_id}, Flujo={cfg.flujo_trabajo}, Fecha=HOY")
    content = _download_flujo_report(session, cfg)
    
    # Guardar archivo
    final_path = _save_report(content, downloads_dir, cfg)
    log.info(f"✓ Reporte FLUJO descargado: {final_path}")
    
    return final_path


# =============================
#  Funciones internas
# =============================

def _validate_downloads_dir(downloads_dir: Path) -> None:
    """Valida que el directorio de descargas exista y sea válido"""
    if not downloads_dir.exists():
        raise FlujoError(f"downloads_dir no existe: {downloads_dir}")
    if not downloads_dir.is_dir():
        raise FlujoError(f"downloads_dir no es carpeta: {downloads_dir}")


def _download_flujo_report(session: Session, cfg: FlujoConfig) -> bytes:
    """
    Descarga el reporte de flujo usando la sesión autenticada.
    
    URL: https://esum.red.pe/reportes/ReporteFlujoTrabajo.php
    Params:
        - VFecha_Inicio: fecha inicial (YYYY-MM-DD)
        - VFecha_Fin: fecha final (YYYY-MM-DD)
        - VTaller: ID del taller (3 = VARI OVALO)
        - VFlujoTrabajo: flujo de trabajo (TODOS)
    """
    from datetime import timedelta
    from dateutil.relativedelta import relativedelta
    now = datetime.now(cfg.tz)
    
    # Calcular rango de fechas según months_back
    if cfg.months_back == 0:
        # Solo hoy
        fecha_inicio = now.strftime("%Y-%m-%d")
        fecha_fin = now.strftime("%Y-%m-%d")
    else:
        # N meses atrás, siempre desde el día 1 del mes anterior
        # Ejemplo: si estamos el 7 de noviembre y months_back=1, fecha_inicio = 1 de octubre
        prev_month = now - relativedelta(months=cfg.months_back)
        fecha_inicio = prev_month.replace(day=1).strftime("%Y-%m-%d")
        fecha_fin = now.strftime("%Y-%m-%d")
    
    url = f"{cfg.base_url}/reportes/ReporteFlujoTrabajo.php"
    params = {
        "VFecha_Inicio": fecha_inicio,
        "VFecha_Fin": fecha_fin,
        "VTaller": cfg.taller_id,
        "VFlujoTrabajo": cfg.flujo_trabajo,
    }
    
    log.info(f"[flujo] Descargando con months_back={cfg.months_back}, fecha_inicio={fecha_inicio}, fecha_fin={fecha_fin}")
    log.debug(f"GET {url} con params: {params}")
    
    try:
        response = session.get(
            url, 
            params=params, 
            timeout=cfg.request_timeout
        )
    except Timeout as exc:
        raise FlujoError("Timeout descargando reporte de Flujo") from exc
    except RequestException as exc:
        raise FlujoError(f"Error de red descargando Flujo: {exc}") from exc
    
    # Validar respuesta
    if response.status_code != 200:
        raise FlujoError(
            f"Error HTTP {response.status_code} descargando Flujo: {response.text[:200]}"
        )
    
    content = response.content
    if len(content) == 0:
        raise FlujoError("Reporte de Flujo vacío (0 bytes)")
    
    # Validar que sea un archivo Excel válido (magic bytes)
    if not content.startswith(b'\xD0\xCF\x11\xE0'):  # Excel 97-2003 (.xls)
        log.warning(f"Contenido no parece Excel (.xls). Primeros bytes: {content[:50]}")
    
    log.info(f"✓ Reporte descargado: {len(content):,} bytes")
    return content


def _save_report(content: bytes, downloads_dir: Path, cfg: FlujoConfig) -> Path:
    """Guarda el contenido del reporte en archivo con nombre estandarizado"""
    # Crear subdirectorio
    target_dir = downloads_dir / "flujo"
    target_dir.mkdir(parents=True, exist_ok=True)
    
    # Nombre con timestamp
    ts = datetime.now(cfg.tz).strftime("%Y%m%d_%H%M%S")
    filename = f"REPORTE_FLUJO_{ts}.xls"
    target_path = target_dir / filename
    
    # Escribir archivo
    target_path.write_bytes(content)
    log.debug(f"Archivo guardado: {target_path} ({len(content):,} bytes)")
    
    return target_path
