"""
Generación de reporte de PINTURA via requests directos (sin Selenium).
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

log = logging.getLogger("stage3.pintura")


# =============================
#  Config & Errors
# =============================

@dataclass(frozen=True)
class PinturaConfig:
    """Configuración para generación de reporte de Pintura"""
    base_url: str = "https://esum.red.pe"
    user: str = "72444207"
    hashed_password: str = ""  # Se usa el default de esum_session
    usuario_id: str = "303"  # ID de usuario para el reporte
    tz: ZoneInfo = ZoneInfo("America/Lima")
    months_back: int = 0  # 0 = mes actual, 2 = dos meses atrás
    
    # Timeouts
    request_timeout: int = 300  # Pintura puede tardar más


class PinturaError(RuntimeError):
    """Error durante generación de reporte de Pintura"""
    pass


# =============================
#  API principal
# =============================

def generate_pintura_report(downloads_dir: Path, cfg: PinturaConfig) -> Path:
    """
    Genera y descarga el reporte de PINTURA directamente via requests.
    
    Args:
        downloads_dir: Directorio donde guardar el reporte
        cfg: Configuración del reporte (incluye months_back: 0=mes actual, 2=dos meses atrás)
        
    Returns:
        Path del archivo descargado: downloads_dir/pintura/REPORTE_PINTURA_YYYYmmdd_HHMMSS.xls
        
    Raises:
        PinturaError: Si la descarga falla
    """
    log.info("=== Iniciando generación de reporte PINTURA (requests) ===")
    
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
        raise PinturaError(f"Error de autenticación: {e}") from e
    
    # Calcular rango de fechas
    from datetime import timedelta
    from dateutil.relativedelta import relativedelta
    now = datetime.now(cfg.tz)
    
    if cfg.months_back == 0:
        # Mes actual: desde día 1 hasta hoy
        fecha_inicio = now.replace(day=1).strftime("%Y-%m-%d")
    else:
        # N meses atrás, siempre desde el día 1 del mes anterior
        # Ejemplo: si estamos el 7 de noviembre y months_back=1, fecha_inicio = 1 de octubre
        prev_month = now - relativedelta(months=cfg.months_back)
        fecha_inicio = prev_month.replace(day=1).strftime("%Y-%m-%d")
    
    fecha_fin = now.strftime("%Y-%m-%d")
    
    # Descargar reporte
    log.info(f"Descargando reporte desde {fecha_inicio} hasta {fecha_fin} (months_back={cfg.months_back})")
    content = _download_pintura_report(session, cfg, fecha_inicio, fecha_fin)
    
    # Guardar archivo
    final_path = _save_report(content, downloads_dir, cfg)
    log.info(f"✓ Reporte PINTURA descargado: {final_path}")
    
    return final_path


# =============================
#  Funciones internas
# =============================

def _validate_downloads_dir(downloads_dir: Path) -> None:
    """Valida que el directorio de descargas exista y sea válido"""
    if not downloads_dir.exists():
        raise PinturaError(f"downloads_dir no existe: {downloads_dir}")
    if not downloads_dir.is_dir():
        raise PinturaError(f"downloads_dir no es carpeta: {downloads_dir}")


def _download_pintura_report(
    session: Session, 
    cfg: PinturaConfig,
    fecha_inicio: str,
    fecha_fin: str
) -> bytes:
    """
    Descarga el reporte de pintura usando la sesión autenticada.
    
    URL: https://esum.red.pe/reportes/ReportePintura.php
    Params:
        - inicio: fecha inicial (YYYY-MM-DD)
        - fin: fecha final (YYYY-MM-DD)
        - usuario: ID de usuario (303)
    
    Retorna archivo Excel con datos de pintura
    """
    url = f"{cfg.base_url}/reportes/ReportePintura.php"
    params = {
        "inicio": fecha_inicio,
        "fin": fecha_fin,
        "usuario": cfg.usuario_id,
    }
    
    log.debug(f"GET {url} con params: {params}")
    
    try:
        response = session.get(
            url, 
            params=params, 
            timeout=cfg.request_timeout
        )
    except Timeout as exc:
        raise PinturaError("Timeout descargando reporte de Pintura") from exc
    except RequestException as exc:
        raise PinturaError(f"Error de red descargando Pintura: {exc}") from exc
    
    # Validar respuesta
    if response.status_code != 200:
        raise PinturaError(
            f"Error HTTP {response.status_code} descargando Pintura: {response.text[:200]}"
        )
    
    content = response.content
    if len(content) == 0:
        raise PinturaError("Reporte de Pintura vacío (0 bytes)")
    
    # Validar que sea un archivo Excel válido
    if not (content.startswith(b'\xD0\xCF\x11\xE0') or content.startswith(b'PK\x03\x04')):
        log.warning(f"Contenido no parece Excel. Primeros bytes: {content[:50]}")
    
    log.info(f"✓ Reporte descargado: {len(content):,} bytes")
    return content


def _save_report(content: bytes, downloads_dir: Path, cfg: PinturaConfig) -> Path:
    """Guarda el contenido del reporte en archivo con nombre estandarizado"""
    # Crear subdirectorio
    target_dir = downloads_dir / "pintura"
    target_dir.mkdir(parents=True, exist_ok=True)
    
    # Nombre con timestamp
    ts = datetime.now(cfg.tz).strftime("%Y%m%d_%H%M%S")
    
    # Detectar extensión según magic bytes
    if content.startswith(b'PK\x03\x04'):  # Excel 2007+ (xlsx)
        ext = ".xlsx"
    else:  # Excel 97-2003 o fallback
        ext = ".xls"
    
    filename = f"REPORTE_PINTURA_{ts}{ext}"
    target_path = target_dir / filename
    
    # Escribir archivo
    target_path.write_bytes(content)
    log.debug(f"Archivo guardado: {target_path} ({len(content):,} bytes)")
    
    return target_path
