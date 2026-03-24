import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Query, Response

from ..log import get_logger
from ..dashboard.metrics.entregas_zona_metrics import get_entregas_zona_data, get_entregas_zona_detalle
from .whatsapp_formatter import format_stats_message, format_list_message

log = get_logger("tools.entregas_zona")
router = APIRouter(prefix="/tools/entregas-zona", tags=["SUMBOT - Entregas Zona"])


@router.get("/resumen", response_class=Response)
async def get_resumen_entregas_zona(tz: str = "America/Lima") -> str:
    """Retorna un resumen de estados de entregas a zona."""
    tz_info = ZoneInfo(tz)
    data = await asyncio.to_thread(get_entregas_zona_data)

    stats = {
        "Total registros": data.get("total", 0),
        "Aceptados": data.get("aceptado", 0),
        "Pendientes": data.get("pendiente", 0),
        "Rechazados (Retrasados)": data.get("rechazado", 0),
        "No revisado": data.get("no_revisado", 0),
    }

    info = {
        "Actualizado": datetime.now(tz_info).strftime("%d/%m/%Y %H:%M"),
        "Fuente": "Entregas a Zona (Google Sheet)",
    }

    return format_stats_message(
        titulo="ENTREGAS A ZONA - RESUMEN",
        stats=stats,
        emoji_titulo="AUTO",
        info_adicional=info,
    )


@router.get("/detalles", response_class=Response)
async def get_detalles_entregas_zona(
    estado: str = Query(
        "all",
        description="Estado a filtrar (aceptado, rechazado, pendiente, no_revisado, all)",
    ),
    tz: str = "America/Lima",
) -> str:
    """Lista los VIN segun el estado solicitado."""
    tz_info = ZoneInfo(tz)
    detalle = await asyncio.to_thread(get_entregas_zona_detalle, estado)

    items_raw = detalle.get("items", [])
    items = []
    for item in items_raw:
        vin = str(item.get("vin", "")).strip()
        if not vin:
            continue
        entry = {
            "nombre": vin,
            "estado": item.get("estado", "N/A"),
        }
        if item.get("modelo"):
            entry["modelo"] = item["modelo"]
        if item.get("color"):
            entry["color"] = item["color"]
        if item.get("observaciones"):
            entry["observaciones"] = item["observaciones"]
        if item.get("ubicacion"):
            entry["ubicacion"] = item["ubicacion"]
        items.append(entry)

    total = detalle.get("total", 0)
    info = {
        "Estado": detalle.get("estado", "Todos"),
        "Estados disponibles": ", ".join(detalle.get("estados_disponibles", [])),
        "Actualizado": datetime.now(tz_info).strftime("%d/%m/%Y %H:%M"),
    }

    return format_list_message(
        titulo="DETALLE ENTREGAS A ZONA",
        items=items,
        total=total,
        emoji_titulo="AUTO",
        info_adicional=info,
        show_pagination=True,
        mostrando=len(items),
    )



