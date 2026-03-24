# tools/flujo.py
"""
API para analisis del flujo de produccion
- Estado del flujo por proceso
- Analisis de cortes y productividad
- Metricas de tiempo
- Usa reportes almacenados en downloads/renovacion_reportes
"""
from pathlib import Path
from typing import Optional
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Response

from ..log import get_logger
from ..dashboard.common import norm, extract_cut_from_filename
from ..dashboard.metrics.flujo_metrics import parse_flujo, build_cortes, build_productividad
from ..dashboard.metrics.ubicacion_metrics import parse_ubicacion
from .utils_tools import get_renovacion_report_path
from .whatsapp_formatter import format_stats_message

log = get_logger("tools.flujo")
router = APIRouter(prefix="/tools/flujo", tags=["SUMBOT - Flujo"])


def _require_flujo_report() -> Path:
    """
    Obtiene el reporte de flujo almacenado en downloads/renovacion_reportes.
    Prioriza el corte del día y cae al histórico si es necesario.
    """
    flujo_hoy = get_renovacion_report_path("flujo_hoy")
    if flujo_hoy and flujo_hoy.exists():
        return flujo_hoy

    flujo_hist = get_renovacion_report_path("flujo_2meses")
    if flujo_hist and flujo_hist.exists():
        log.warning("[flujo] REPORTE_FLUJO_HOY no encontrado, usando REPORTE_FLUJO_DOS_MESES.xls")
        return flujo_hist

    raise HTTPException(
        status_code=404,
        detail=(
            "Reporte de flujo no disponible en downloads/renovacion_reportes. "
            "Ejecuta la renovacion para actualizarlo."
        ),
    )


def _get_ubicacion_report() -> Optional[Path]:
    """Retorna el reporte de ubicacion almacenado localmente, si existe."""
    ubic_path = get_renovacion_report_path("ubicacion")
    if ubic_path and ubic_path.exists():
        return ubic_path
    log.warning("[flujo] Reporte de ubicacion no disponible en renovacion_reportes")
    return None



@router.get("/estado", response_class=Response)
def get_estado_flujo(
    proceso: Optional[str] = Query(None, description="Proceso especifico o 'all' para todos"),
    tz: str = "America/Lima"
) -> str:
    """Obtiene el estado del flujo usando los reportes almacenados en renovacion_reportes."""
    try:
        tz_info = ZoneInfo(tz)
        flujo_file = _require_flujo_report()
        log.info("[flujo] Usando reporte de flujo: %s", flujo_file)

        proc_keys = [
            "Lavado",
            "Recepcin",
            "Proceso Pdi",
            "Bocamaza",
            "Glp",
            "Pintura",
            "Repuesto",
            "Acondicionado",
            "Control De Calidad",
            "Listos",
        ]

        ubic_file = _get_ubicacion_report()
        listos_count = 0
        if ubic_file:
            try:
                u_df = parse_ubicacion(ubic_file, tz_info)
                if "_PROC" in u_df.columns and "_INGRESO" in u_df.columns:
                    today_date = datetime.now(tz_info).date()
                    listos_mask = u_df["_PROC"].map(norm).eq("listos")

                    def _ingreso_es_hoy(val):
                        if pd.isna(val):
                            return False
                        if isinstance(val, datetime):
                            return val.date() == today_date
                        return False

                    ingreso_mask = u_df["_INGRESO"].apply(_ingreso_es_hoy)
                    listos_count = int((listos_mask & ingreso_mask).sum())
            except Exception as exc:
                log.warning("[flujo] Error leyendo reporte de ubicacion: %s", exc)
        else:
            log.info("[flujo] No hay reporte de ubicacion disponible; listos_count=0")

        from pathlib import Path
        downloads_dir = Path("downloads")
        cortes_df = build_cortes([flujo_file], tz_info, proc_keys, listos_count=listos_count, downloads_dir=downloads_dir)

        procesos = {}
        if proceso and proceso.lower() != "all":
            proceso_norm = norm(proceso)
            for _, row in cortes_df.iterrows():
                proc_name = str(row.get("_PROC", "")).strip()
                if norm(proc_name) == proceso_norm:
                    procesos[proc_name] = {
                        "actual": int(row.get("_REAL", 0)),
                        "esperado": int(row.get("_ESPERADO", 0)),
                        "diferencia": int(row.get("_DIF", 0)),
                        "porcentaje": float(row.get("_%", 0.0)),
                    }
                    break
            if not procesos:
                raise HTTPException(status_code=404, detail=f"Proceso '{proceso}' no encontrado")
        else:
            for _, row in cortes_df.iterrows():
                proc_name = str(row.get("_PROC", "")).strip()
                procesos[proc_name] = {
                    "actual": int(row.get("_REAL", 0)),
                    "esperado": int(row.get("_ESPERADO", 0)),
                    "diferencia": int(row.get("_DIF", 0)),
                    "porcentaje": float(row.get("_%", 0.0)),
                }

        stats = {}
        for proc, datos in procesos.items():
            estado_tag = "OK" if datos["diferencia"] >= 0 else "ALERTA"
            stats[proc] = f"{datos['actual']}/{datos['esperado']} ({datos['porcentaje']:.1f}%) - {estado_tag}"

        return format_stats_message(
            titulo="ESTADO DE FLUJO",
            stats=stats,
            emoji_titulo="FLUJO",
        )

    except HTTPException:
        raise
    except Exception as exc:
        log.error("Error obteniendo estado de flujo: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Error obteniendo estado de flujo") from exc

@router.get("/productividad", response_class=Response)
def get_productividad(tz: str = "America/Lima") -> str:
    """Calcula la productividad del dia con el reporte almacenado de flujo."""
    try:
        tz_info = ZoneInfo(tz)
        flujo_file = _require_flujo_report()
        log.info("[flujo] Calculando productividad usando %s", flujo_file)

        ultimo_flujo = parse_flujo(flujo_file, tz_info)
        proc_keys = [
            "Lavado",
            "Recepcin",
            "Proceso Pdi",
            "Bocamaza",
            "Glp",
            "Pintura",
            "Repuesto",
            "Acondicionado",
            "Control De Calidad",
            "Listos",
        ]

        prod_df = build_productividad(
            ultimo_flujo,
            dur_min_seconds=60,
            dur_max_minutes=120,
            proc_keys=proc_keys,
        )

        stats = {}
        for _, row in prod_df.iterrows():
            proceso = str(row.get("_PROC", "N/A"))
            cantidad = int(row.get("_CANT", 0))
            dur_avg = float(row.get("_DUR_AVG", 0.0))
            dur_tot = float(row.get("_DUR_TOT", 0.0))
            stats[proceso] = (
                f"{cantidad} unidades | Promedio {dur_avg:.1f} min | Total {dur_tot:.1f} h"
            )

        return format_stats_message(
            titulo="PRODUCTIVIDAD DEL DIA",
            stats=stats,
            emoji_titulo="FLUJO",
        )

    except HTTPException:
        raise
    except Exception as exc:
        log.error("Error obteniendo productividad: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Error obteniendo productividad") from exc

@router.get("/historico-cortes", response_class=Response)
def get_historico_cortes(tz: str = "America/Lima") -> str:
    """Muestra la metadata del ultimo corte de flujo disponible."""
    try:
        tz_info = ZoneInfo(tz)
        flujo_file = _require_flujo_report()
        corte_dt = extract_cut_from_filename(flujo_file, tz_info)

        timestamp_str = corte_dt.strftime("%d/%m/%Y %H:%M:%S") if corte_dt else "N/A"
        hora_str = corte_dt.strftime("%H:%M:%S") if corte_dt else "N/A"

        stats = {
            "Archivo": flujo_file.name,
            "Fecha y hora del corte": timestamp_str,
            "Hora": hora_str,
        }

        return format_stats_message(
            titulo="ULTIMO CORTE DE FLUJO",
            stats=stats,
            emoji_titulo="FLUJO",
        )

    except HTTPException:
        raise
    except Exception as exc:
        log.error("Error leyendo historico de cortes: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Error obteniendo historico de cortes") from exc

@router.get("/resumen", response_class=Response)
def get_resumen_flujo(tz: str = "America/Lima") -> str:
    """Entrega un resumen ejecutivo del flujo usando reportes almacenados."""
    try:
        tz_info = ZoneInfo(tz)
        flujo_file = _require_flujo_report()
        ubic_file = _get_ubicacion_report()
        log.info("[flujo] Generando resumen con reporte %s", flujo_file)

        proc_keys = [
            "Lavado",
            "Recepcin",
            "Proceso Pdi",
            "Bocamaza",
            "Glp",
            "Pintura",
            "Repuesto",
            "Acondicionado",
            "Control De Calidad",
            "Listos",
        ]

        listos_count = 0
        total_vehiculos = 0
        if ubic_file:
            try:
                u_df = parse_ubicacion(ubic_file, tz_info)
                total_vehiculos = len(u_df)
                if "_PROC" in u_df.columns and "_INGRESO" in u_df.columns:
                    today_date = datetime.now(tz_info).date()
                    listos_mask = u_df["_PROC"].map(norm).eq("listos")

                    def _ingreso_es_hoy(val):
                        if pd.isna(val):
                            return False
                        if isinstance(val, datetime):
                            return val.date() == today_date
                        return False

                    ingreso_mask = u_df["_INGRESO"].apply(_ingreso_es_hoy)
                    listos_count = int((listos_mask & ingreso_mask).sum())
            except Exception as exc:
                log.warning("[flujo] Error leyendo reporte de ubicacion: %s", exc)
        else:
            log.info("[flujo] No hay reporte de ubicacion disponible; total_vehiculos=0")

        from pathlib import Path
        downloads_dir = Path("downloads")
        cortes_df = build_cortes([flujo_file], tz_info, proc_keys, listos_count=listos_count, downloads_dir=downloads_dir)

        proceso_critico = "Ninguno"
        diferencia_critica = 0
        if not cortes_df.empty and "_DIF" in cortes_df.columns:
            row = cortes_df.loc[cortes_df["_DIF"].idxmin()]
            diferencia_critica = int(row.get("_DIF", 0))
            if diferencia_critica < 0:
                proceso_critico = str(row.get("_PROC", "N/A"))

        if diferencia_critica < -10:
            estado_general = "Critico"
        elif diferencia_critica < -5:
            estado_general = "Atencion"
        else:
            estado_general = "Normal"

        stats = {
            "Estado": estado_general,
            "Total de vehiculos": total_vehiculos,
            "Proceso critico": proceso_critico,
            "Retraso": f"{abs(diferencia_critica)} unidades" if diferencia_critica < 0 else "Sin retraso",
        }

        return format_stats_message(
            titulo="RESUMEN DEL FLUJO",
            stats=stats,
            emoji_titulo="FLUJO",
        )

    except HTTPException:
        raise
    except Exception as exc:
        log.error("Error generando resumen del flujo: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Error generando resumen del flujo") from exc



