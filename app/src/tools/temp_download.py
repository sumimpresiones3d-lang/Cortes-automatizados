# tools/temp_download.py
"""
Sistema de descarga temporal para endpoints en tiempo real.
Descarga reportes, los usa y los elimina automáticamente.
"""
import tempfile
import shutil
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Callable
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from ..log import get_logger

log = get_logger("tools.temp_download")

@dataclass
class PlanificacionRealtimeResult:
    matriz: pd.DataFrame
    urgentes: pd.DataFrame
    detalle: pd.DataFrame



@contextmanager
def temp_download_context():
    """
    Context manager para crear directorio temporal y limpiarlo después.
    
    Usage:
        with temp_download_context() as temp_dir:
            # Descargar archivos a temp_dir
            # Usar archivos
            pass
        # temp_dir se elimina automáticamente
    """
    temp_dir = Path(tempfile.mkdtemp(prefix="sumbot_"))
    log.info(f"📁 Directorio temporal creado: {temp_dir}")
    
    try:
        yield temp_dir
    finally:
        try:
            shutil.rmtree(temp_dir)
            log.info(f"🗑️ Directorio temporal eliminado: {temp_dir}")
        except Exception as e:
            log.warning(f"⚠️ No se pudo eliminar directorio temporal {temp_dir}: {e}")


def download_latest_ubicacion(temp_dir: Path, tz: ZoneInfo) -> Optional[Path]:
    """
    Descarga el reporte de ubicación más reciente a directorio temporal.
    
    Args:
        temp_dir: Directorio temporal donde descargar
        tz: Timezone
    
    Returns:
        Path al archivo descargado o None si falla
    """
    try:
        from ..stage2 import generate_ubicacion_report, UbicacionConfig
        
        log.info("📥 Descargando reporte de UBICACIÓN en tiempo real...")
        
        # Crear configuración
        cfg = UbicacionConfig(
            base_url=os.getenv("UBICACION_URL", "https://esum.red.pe"),
            user=os.getenv("UBICACION_USER", "72444207"),
            hashed_password=os.getenv("UBICACION_PASSWORD", ""),
            tz=tz
        )
        
        downloaded_file = generate_ubicacion_report(temp_dir, cfg)
        
        if downloaded_file and downloaded_file.exists():
            log.info(f"✅ Reporte UBICACIÓN descargado: {downloaded_file}")
            return downloaded_file
        else:
            log.error("❌ No se pudo descargar reporte de UBICACIÓN")
            return None
            
    except Exception as e:
        log.error(f"❌ Error descargando reporte de ubicación: {e}")
        return None


def download_latest_flujo(temp_dir: Path, tz: ZoneInfo) -> Optional[Path]:
    """
    Descarga el reporte de flujo más reciente a directorio temporal.
    
    Args:
        temp_dir: Directorio temporal donde descargar
        tz: Timezone
    
    Returns:
        Path al archivo descargado o None si falla
    """
    try:
        from ..stage1 import generate_flujo_report, FlujoConfig
        
        log.info("📥 Descargando reporte de FLUJO en tiempo real...")
        
        # Crear configuración
        cfg = FlujoConfig(
            base_url=os.getenv("FLUJO_URL", "https://esum.red.pe"),
            user=os.getenv("FLUJO_USER", "72444207"),
            hashed_password=os.getenv("FLUJO_PASSWORD", ""),
            tz=tz
        )
        
        downloaded_file = generate_flujo_report(temp_dir, cfg)
        
        if downloaded_file and downloaded_file.exists():
            log.info(f"✅ Reporte FLUJO descargado: {downloaded_file}")
            return downloaded_file
        else:
            log.error("❌ No se pudo descargar reporte de FLUJO")
            return None
            
    except Exception as e:
        log.error(f"❌ Error descargando reporte de flujo: {e}")
        return None


def download_latest_pintura(temp_dir: Path, tz: ZoneInfo) -> Optional[Path]:
    """
    Descarga el reporte de pintura más reciente a directorio temporal.
    
    Args:
        temp_dir: Directorio temporal donde descargar
        tz: Timezone
    
    Returns:
        Path al archivo descargado o None si falla
    """
    try:
        from ..stage3 import generate_pintura_report, PinturaConfig
        
        log.info("📥 Descargando reporte de PINTURA en tiempo real...")
        
        # Crear configuración
        cfg = PinturaConfig(
            base_url=os.getenv("PINTURA_URL", "https://esum.red.pe"),
            user=os.getenv("PINTURA_USER", "72444207"),
            hashed_password=os.getenv("PINTURA_PASSWORD", ""),
            tz=tz
        )
        
        downloaded_file = generate_pintura_report(temp_dir, cfg)
        
        if downloaded_file and downloaded_file.exists():
            log.info(f"✅ Reporte PINTURA descargado: {downloaded_file}")
            return downloaded_file
        else:
            log.error("❌ No se pudo descargar reporte de PINTURA")
            return None
            
    except Exception as e:
        log.error(f"❌ Error descargando reporte de pintura: {e}")
        return None



def get_planificacion_realtime(tz: ZoneInfo, horizonte_dias: int = 9) -> PlanificacionRealtimeResult:
    """
    Obtiene datos de planificacion en tiempo real desde Google Sheets.
    No requiere descarga temporal ya que lee directamente de la API.

    Args:
        tz: Timezone
        horizonte_dias: Numero de dias de horizonte (default: 9 = hoy + 8)

    Returns:
        PlanificacionRealtimeResult con la matriz resumida, urgentes y el detalle completo.
    """
    import os
    from ..dashboard.planificacion_helper import get_planificacion_matrix

    log.info(f"Obteniendo planificacion en tiempo real desde Google Sheets (horizonte: {horizonte_dias} dias)...")

    planificacion_url = os.getenv('PLANIFICACION_SHEET_URL', '')
    if not planificacion_url:
        raise ValueError('URL de planificacion no configurada')

    matriz, urgentes, detalle = get_planificacion_matrix(
        tz,
        planificacion_url,
        horizonte_dias=horizonte_dias,
        include_detalle=True,
    )

    total_urgentes = len(urgentes) if urgentes is not None and not urgentes.empty else 0
    total_detalle = len(detalle) if detalle is not None and not detalle.empty else 0
    log.info(f"Planificacion obtenida: {total_urgentes} registros urgentes, {total_detalle} en detalle")

    return PlanificacionRealtimeResult(matriz=matriz, urgentes=urgentes, detalle=detalle)
