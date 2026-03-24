# tools/despachos.py
"""
API para consultas de despachos y entregas
- Estado de despachos por lista
- Entregas por zona
- Cumplimiento de despachos
"""
from pathlib import Path
from typing import Optional
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import APIRouter, HTTPException, Response

from ..log import get_logger
from ..dashboard.metrics.despacho_metrics import get_despachos_data
from ..dashboard.metrics.entregas_zona_metrics import get_entregas_zona_data
from .whatsapp_formatter import format_stats_message

log = get_logger("tools.despachos")
router = APIRouter(prefix="/tools/despachos", tags=["SUMBOT - Despachos"])

@router.get("/estado", response_class=Response)
def get_estado_despachos(tz: str = "America/Lima") -> str:
    """
    Obtiene el estado actual de los despachos.
    
    Returns:
        str: Mensaje de WhatsApp formateado con estado de despachos
    """
    try:
        tz_info = ZoneInfo(tz)
        despachos = get_despachos_data(tz_info)
        
        total_ejecutados = sum(d.get("ejecutados", 0) for d in despachos.values() if isinstance(d, dict))
        total_planificados = sum(d.get("planificados", 0) for d in despachos.values() if isinstance(d, dict))
        
        cumplimiento = 0.0
        if total_planificados > 0:
            cumplimiento = round((total_ejecutados / total_planificados) * 100, 2)
        
        por_lista = {}
        for lista, datos in despachos.items():
            if isinstance(datos, dict):
                ejecutados = datos.get("ejecutados", 0)
                planificados = datos.get("planificados", 0)
                cumpl_lista = 0.0
                if planificados > 0:
                    cumpl_lista = round((ejecutados / planificados) * 100, 2)
                
                estado_lista = "OK" if cumpl_lista >= 90 else "ATENCIÓN" if cumpl_lista >= 70 else "CRÍTICO"
                por_lista[lista] = {
                    "ejecutados": ejecutados,
                    "planificados": planificados,
                    "cumplimiento": cumpl_lista,
                    "estado": estado_lista
                }
        
        # Formatear mensaje para WhatsApp
        stats = {
            "Total Ejecutados": total_ejecutados,
            "Total Planificados": total_planificados,
            "Cumplimiento General": f"{cumplimiento:.1f}%",
            "Por Lista": {
                lista.title(): f"{datos['cumplimiento']:.1f}% ({datos['ejecutados']}/{datos['planificados']}) - {datos['estado']}"
                for lista, datos in por_lista.items()
            }
        }
        
        mensaje_formateado = format_stats_message(
            titulo="ESTADO DE DESPACHOS",
            stats=stats,
            emoji_titulo="🚚"
        )
        
        return mensaje_formateado
        
    except Exception as e:
        log.error(f"Error obteniendo estado de despachos: {e}")
        raise HTTPException(status_code=500, detail=str(e))