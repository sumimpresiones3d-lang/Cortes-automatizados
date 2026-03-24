# tools/vehiculos.py
"""
API para estadísticas y análisis de vehículos
- Conteos por zona/proceso
- Distribución de vehículos
- Estadísticas de retrasados
- TIEMPO REAL: Descarga datos actualizados en directorio temporal
- RETORNA: Mensajes formateados para WhatsApp (texto plano)
"""
from pathlib import Path
from typing import Optional
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
from fastapi import APIRouter, HTTPException, Response

from ..log import get_logger
from ..dashboard.common import norm
from ..dashboard.metrics.ubicacion_metrics import parse_ubicacion
from .utils_tools import get_renovacion_report_path, add_metadata_footer
from .temp_download import get_planificacion_realtime
from .whatsapp_formatter import format_stats_message

log = get_logger("tools.vehiculos")
router = APIRouter(prefix="/tools/vehiculos", tags=["SUMBOT - Vehículos"])

@router.get("/estadisticas-retrasados", response_class=Response)
def get_estadisticas_retrasados(tz: str = "America/Lima") -> str:
    """
    Obtiene estadísticas de vehículos retrasados EN TIEMPO REAL (sin datos individuales).
    Descarga datos actualizados desde Google Sheets.
    
    Returns:
        str: Mensaje formateado para WhatsApp con estadísticas de retrasados
    """
    try:
        tz_info = ZoneInfo(tz)
        
        # TIEMPO REAL: Obtener datos actualizados desde Google Sheets
        log.info("🔄 Consultando estadísticas de RETRASADOS en tiempo real...")
        plan_rt = get_planificacion_realtime(tz_info)

        urgentes_df = plan_rt.urgentes
        
        if urgentes_df.empty:
            return {
                "total": 0,
                "promedio_dias_retraso": 0.0,
                "max_dias_retraso": 0,
                "por_ubicacion": {}
            }
        
        # Filtrar solo los que tienen tipo "Retraso"
        retrasados = urgentes_df[urgentes_df["Tipo"] == "Retraso"] if "Tipo" in urgentes_df.columns else urgentes_df
        
        if retrasados.empty:
            return {
                "total": 0,
                "promedio_dias_retraso": 0.0,
                "max_dias_retraso": 0,
                "por_ubicacion": {}
            }
        
        # Calcular estadísticas
        total = len(retrasados)
        promedio = float(retrasados["Delta"].mean()) if "Delta" in retrasados.columns else 0.0
        max_retraso = int(retrasados["Delta"].max()) if "Delta" in retrasados.columns else 0
        
        # Agrupar por ubicación
        por_ubicacion = {}
        if "Ubicacion" in retrasados.columns:
            for ubicacion, count in retrasados["Ubicacion"].value_counts().items():
                por_ubicacion[str(ubicacion)] = int(count)
        
        # Formatear mensaje para WhatsApp
        stats = {
            "Total Retrasados": total,
            "Promedio de Retraso": f"{round(promedio, 1)} días",
            "Máximo Retraso": f"{max_retraso} días",
            "Por Ubicación": por_ubicacion
        }
        
        mensaje_formateado = format_stats_message(
            titulo="ESTADÍSTICAS DE VEHÍCULOS RETRASADOS",
            stats=stats,
            emoji_titulo="⏰"
        )
        
        # Retornar SOLO el mensaje formateado para WhatsApp
        return mensaje_formateado
        
    except Exception as e:
        log.error(f"Error obteniendo estadísticas de retrasados: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error obteniendo conteo por zona: {e}")
        raise HTTPException(status_code=500, detail=str(e))
