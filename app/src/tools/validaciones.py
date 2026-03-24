import asyncio
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo
from fastapi import APIRouter, HTTPException, Query, Response

from ..log import get_logger
from ..validacion.validacion_service import get_validacion_dashboard_data
from .whatsapp_formatter import format_stats_message, format_list_message

log = get_logger("tools.validaciones")
router = APIRouter(prefix="/tools/validaciones", tags=["SUMBOT - Validaciones"])


@router.get("/resumen", response_class=Response)
async def get_resumen_validaciones(tz: str = "America/Lima") -> str:
    """Retorna el resumen de retrasos en validaciones."""
    tz_info = ZoneInfo(tz)
    try:
        data = await asyncio.to_thread(get_validacion_dashboard_data, tz_info)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover - log y propagar como 500
        log.error("[validaciones] Error obteniendo resumen: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Error obteniendo resumen de validaciones") from exc

    total = data.get("total", 0)
    pendientes_hoy = data.get("pendientes_hoy", 0)
    con_retraso = max(total - pendientes_hoy, 0)
    max_retraso = data.get("max_retraso", 0)

    stats = {
        "Total sin validar": total,
        "Listos hoy": pendientes_hoy,
        "Con retraso": con_retraso,
    }

    conteo_por_dia = data.get("conteo_por_dia", {})
    if conteo_por_dia:
        stats["Retrasos por dia"] = {
            f"{dias} dia{'s' if dias != 1 else ''}": conteo_por_dia[dias]
            for dias in sorted(conteo_por_dia.keys(), reverse=True)
        }
        stats["Maximo retraso"] = f"{max_retraso} dia{'s' if max_retraso != 1 else ''}"

    info = {
        "Actualizado": data.get("timestamp", datetime.now(tz_info)).strftime("%d/%m/%Y %H:%M"),
        "Fuente": "Reportes renovacion (ubicacion, pintura, flujo)",
    }

    return format_stats_message(
        titulo="RESUMEN DE VALIDACIONES",
        stats=stats,
        emoji_titulo="VALID",
        info_adicional=info,
    )


@router.get("/detalles", response_class=Response)
async def get_detalles_validaciones(
    dias: Optional[int] = Query(
        None,
        ge=0,
        description="Filtra por dias exactos de retraso. Si no se envia, devuelve todos los VINs",
    ),
    tz: str = "America/Lima",
) -> str:
    """Lista los VIN pendientes de validacion filtrados por dias de retraso."""
    tz_info = ZoneInfo(tz)
    try:
        data = await asyncio.to_thread(get_validacion_dashboard_data, tz_info)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        log.error("[validaciones] Error obteniendo detalle: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Error obteniendo detalle de validaciones") from exc

    vins_con_retraso = data.get("vins_con_retraso", {})
    if dias is None:
        filtro_desc = "Todos los dias"
        pares = sorted(vins_con_retraso.items(), key=lambda item: (-item[1], item[0]))
    else:
        filtro_desc = f"Retraso exacto: {dias} dia{'s' if dias != 1 else ''}"
        pares = sorted(
            ((vin, delay) for vin, delay in vins_con_retraso.items() if delay == dias),
            key=lambda item: item[0],
        )

    items = []
    for vin, delay in pares: 
        entry = {
            "nombre": vin,
            "dias": f"{delay} dia{'s' if delay != 1 else ''}",
            "estado": "Con retraso" if delay > 0 else "Listo hoy",
        }
        items.append(entry)

    info = {
        "Filtro": filtro_desc,
        "Actualizado": data.get("timestamp", datetime.now(tz_info)).strftime("%d/%m/%Y %H:%M"),
    }

    return format_list_message(
        titulo="DETALLE DE VALIDACIONES",
        items=items,
        total=len(pares),
        emoji_titulo="VALID",
        info_adicional=info,
        show_pagination=True,
        mostrando=len(items),
    )

