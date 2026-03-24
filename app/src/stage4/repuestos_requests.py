"""
Generación del reporte de repuestos desde eSUM mediante requests directos.
Descarga el reporte HTML/XLS y lo guarda en renovacion_reportes/repuestos.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from dateutil.relativedelta import relativedelta
import logging

from requests import Session, Timeout, RequestException

from app.src.utils.esum_session import (
    create_authenticated_session,
    ESumSessionConfig,
    ESumSessionError,
)

log = logging.getLogger("stage4.repuestos")


@dataclass(frozen=True)
class RepuestosConfig:
    """Configuración para la generación del reporte de repuestos."""

    base_url: str = "https://esum.red.pe"
    user: str = "72444207"
    hashed_password: str = ""
    tz: ZoneInfo = ZoneInfo("America/Lima")
    months_back: int = 1  # Siempre 1 mes hacia atrás
    taller: str = "0"
    inventario: str = "0"
    request_timeout: int = 180


class RepuestosError(RuntimeError):
    """Error durante la generación del reporte de repuestos."""


def generate_repuestos_report(downloads_dir: Path, cfg: RepuestosConfig) -> Path:
    """
    Descarga el reporte de repuestos desde eSUM y lo guarda en el directorio indicado.
    Args:
        downloads_dir: directorio base para los reportes (se crea subcarpeta repuestos/).
        cfg: configuración del reporte.
    Returns:
        Path al archivo guardado.
    """
    log.info("[repuestos] Iniciando generación de reporte de repuestos…")
    _ensure_directory(downloads_dir)

    try:
        from app.src.utils.esum_session import _DEFAULT_HASHED_PASSWORD

        session_cfg = ESumSessionConfig(
            base_url=cfg.base_url,
            user=cfg.user,
            hashed_password=cfg.hashed_password or _DEFAULT_HASHED_PASSWORD,
            request_timeout=cfg.request_timeout,
        )
        session = create_authenticated_session(session_cfg)
    except ESumSessionError as exc:
        raise RepuestosError(f"Error autenticando en eSUM: {exc}") from exc

    now = datetime.now(cfg.tz)
    fecha_fin = now.strftime("%Y-%m-%d")
    
    # Calcular fecha de inicio desde el día 1 del mes anterior
    # Ejemplo: si estamos el 7 de noviembre y months_back=1, fecha_inicio = 1 de octubre
    prev_month = now - relativedelta(months=cfg.months_back)
    fecha_inicio = prev_month.replace(day=1).strftime("%Y-%m-%d")

    log.info(
        "[repuestos] Descargando reporte del %s al %s (taller=%s, inventario=%s)",
        fecha_inicio,
        fecha_fin,
        cfg.taller,
        cfg.inventario,
    )

    content = _download_report(session, cfg, fecha_inicio, fecha_fin)
    final_path = _save_report(content, downloads_dir, cfg)
    log.info("[repuestos] Reporte descargado en %s", final_path)
    return final_path


def _ensure_directory(downloads_dir: Path) -> None:
    if not downloads_dir.exists():
        raise RepuestosError(f"downloads_dir no existe: {downloads_dir}")
    if not downloads_dir.is_dir():
        raise RepuestosError(f"downloads_dir no es directorio: {downloads_dir}")


def _download_report(
    session: Session,
    cfg: RepuestosConfig,
    fecha_inicio: str,
    fecha_fin: str,
) -> bytes:
    url = f"{cfg.base_url}/reportes/ListaReportesRepuestosGen.php"
    params = {
        "VFecha_Inicio": fecha_inicio,
        "VFecha_Fin": fecha_fin,
        "VTaller": cfg.taller,
        "VInventario": cfg.inventario,
    }

    log.debug("[repuestos] GET %s params=%s", url, params)
    try:
        response = session.get(url, params=params, timeout=cfg.request_timeout)
    except Timeout as exc:
        raise RepuestosError("Timeout descargando reporte de repuestos") from exc
    except RequestException as exc:
        raise RepuestosError(f"Error de red descargando repuestos: {exc}") from exc

    if response.status_code != 200:
        raise RepuestosError(
            f"Error HTTP {response.status_code}: {response.text[:200]}"
        )

    content = response.content
    if not content:
        raise RepuestosError("Reporte de repuestos vacío")

    return content


def _save_report(content: bytes, downloads_dir: Path, cfg: RepuestosConfig) -> Path:
    target_dir = downloads_dir / "repuestos"
    target_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(cfg.tz).strftime("%Y%m%d_%H%M%S")
    # El reporte puede llegar como XLS (binary) o HTML; guardamos como .xls por compatibilidad.
    filename = f"REPORTE_REPUESTOS_{timestamp}.xls"
    path = target_dir / filename
    path.write_bytes(content)
    return path

