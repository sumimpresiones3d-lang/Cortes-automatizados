"""
Generación de reporte de UBICACIÓN via requests directos (sin Selenium).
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

log = logging.getLogger("stage2.ubicacion")


# =============================
#  Config & Errors
# =============================

@dataclass(frozen=True)
class UbicacionConfig:
    """Configuración para generación de reporte de Ubicación"""
    base_url: str = "https://esum.red.pe"
    user: str = "72444207"
    hashed_password: str = ""  # Se usa el default de esum_session
    tz: ZoneInfo = ZoneInfo("America/Lima")
    
    # Filtros de taller (3 = VARI OVALO)
    taller_id: str = "3"
    
    # Timeouts
    request_timeout: int = 180


class UbicacionError(RuntimeError):
    """Error durante generación de reporte de Ubicación"""
    pass


# =============================
#  API principal
# =============================

def generate_ubicacion_report(downloads_dir: Path, cfg: UbicacionConfig) -> Path:
    """
    Genera y descarga el reporte de UBICACIÓN directamente via requests.
    
    Args:
        downloads_dir: Directorio donde guardar el reporte
        cfg: Configuración del reporte
        
    Returns:
        Path del archivo descargado: downloads_dir/ubicacion/REPORTE_UBICACION_YYYYmmdd_HHMMSS.xls
        
    Raises:
        UbicacionError: Si la descarga falla
    """
    log.info("=== Iniciando generación de reporte UBICACIÓN (requests) ===")
    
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
        raise UbicacionError(f"Error de autenticación: {e}") from e
    
    # Descargar reporte
    log.info(f"Descargando reporte con Taller={cfg.taller_id}")
    content = _download_ubicacion_report(session, cfg)
    
    # Guardar archivo
    final_path = _save_report(content, downloads_dir, cfg)
    log.info(f"✓ Reporte UBICACIÓN descargado: {final_path}")
    
    return final_path


# =============================
#  Funciones internas
# =============================

def _validate_downloads_dir(downloads_dir: Path) -> None:
    """Valida que el directorio de descargas exista y sea válido"""
    if not downloads_dir.exists():
        raise UbicacionError(f"downloads_dir no existe: {downloads_dir}")
    if not downloads_dir.is_dir():
        raise UbicacionError(f"downloads_dir no es carpeta: {downloads_dir}")


def _download_ubicacion_report(session: Session, cfg: UbicacionConfig) -> bytes:
    """
    Descarga el reporte de ubicación usando la sesión autenticada.
    
    URL: https://esum.red.pe/reportes/ReporteFlujoTrabajoUbicacionAuto.php
    Params:
        - VTaller: ID del taller (3 = VARI OVALO)
    
    Retorna CSV con ubicaciones actuales de todos los vehículos
    """
    url = f"{cfg.base_url}/reportes/ReporteFlujoTrabajoUbicacionAuto.php"
    params = {
        "VTaller": cfg.taller_id,
    }
    
    log.debug(f"GET {url} con params: {params}")
    
    try:
        response = session.get(
            url, 
            params=params, 
            timeout=cfg.request_timeout
        )
    except Timeout as exc:
        raise UbicacionError("Timeout descargando reporte de Ubicación") from exc
    except RequestException as exc:
        raise UbicacionError(f"Error de red descargando Ubicación: {exc}") from exc
    
    # Validar respuesta
    if response.status_code != 200:
        raise UbicacionError(
            f"Error HTTP {response.status_code} descargando Ubicación: {response.text[:200]}"
        )
    
    content = response.content
    if len(content) == 0:
        raise UbicacionError("Reporte de Ubicación vacío (0 bytes)")
    
    log.info(f"✓ Reporte descargado: {len(content):,} bytes")
    return content


def _save_report(content: bytes, downloads_dir: Path, cfg: UbicacionConfig) -> Path:
    """Guarda el contenido del reporte en archivo con nombre estandarizado"""
    # Crear subdirectorio
    target_dir = downloads_dir / "ubicacion"
    target_dir.mkdir(parents=True, exist_ok=True)
    
    # Nombre con timestamp
    ts = datetime.now(cfg.tz).strftime("%Y%m%d_%H%M%S")
    
    # Detectar extensión según contenido
    # CSV suele empezar con texto, Excel con magic bytes
    if content.startswith(b'\xD0\xCF\x11\xE0'):  # Excel 97-2003
        ext = ".xls"
    elif content.startswith(b'PK\x03\x04'):  # Excel 2007+ (xlsx)
        ext = ".xlsx"
    else:  # Asumir CSV
        ext = ".csv"
        log.debug("Contenido detectado como CSV/texto")
    
    filename = f"REPORTE_UBICACION_{ts}{ext}"
    target_path = target_dir / filename
    
    # Escribir archivo
    target_path.write_bytes(content)
    log.debug(f"Archivo guardado: {target_path} ({len(content):,} bytes)")
    
    return target_path
