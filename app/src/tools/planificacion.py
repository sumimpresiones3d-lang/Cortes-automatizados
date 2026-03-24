# tools/planificacion.py
"""
API para consultas de planificación
- Vehículos planificados hoy
- Cumplimiento de planificación
- Urgentes y retrasados
- TIEMPO REAL: Siempre descarga datos actualizados desde Google Sheets
"""
from pathlib import Path
from typing import Optional
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import APIRouter, HTTPException, Response
import os

from ..log import get_logger
from ..dashboard.planificacion_helper import get_planificacion_matrix
from ..dashboard.solicitados_helper import build_plan_hecho_nuevo, get_planificadas_hoy
from .whatsapp_formatter import format_stats_message
from .utils_tools import add_metadata_footer
from .temp_download import get_planificacion_realtime
import pandas as pd

log = get_logger("tools.planificacion")
router = APIRouter(prefix="/tools/planificacion", tags=["SUMBOT - Planificación"])

@router.get("/hoy", response_class=Response)
def get_planificacion_hoy(tz: str = "America/Lima") -> str:
    """
    Obtiene la planificación del día actual EN TIEMPO REAL.
    Descarga datos actualizados desde Google Sheets.
    
    Returns:
        str: Mensaje de WhatsApp formateado con planificación de hoy
    """
    try:
        tz_info = ZoneInfo(tz)
        solicitados_url = os.getenv("SOLICITADOS_PLANIF_URL", "")
        
        # TIEMPO REAL: Obtener matriz de planificación actualizada desde Google Sheets
        log.info("🔄 Consultando planificación de HOY en tiempo real...")
        plan_rt = get_planificacion_realtime(tz_info)

        matriz = plan_rt.matriz
        
        if matriz is None or matriz.empty:
            raise HTTPException(status_code=503, detail="No se pudo obtener planificación actualizada")
        
        # Calcular métricas
        plan_hoy, term_hoy, cumpl = build_plan_hecho_nuevo(matriz, tz_info, solicitados_url)
        
        pendientes = max(0, plan_hoy - term_hoy)
        
        # Determinar estado
        if cumpl is None:
            estado = "SIN DATOS"
            emoji_estado = "❓"
        elif cumpl >= 90:
            estado = "EXCELENTE"
            emoji_estado = "🎯"
        elif cumpl >= 70:
            estado = "BUENO"
            emoji_estado = "👍"
        else:
            estado = "CRÍTICO"
            emoji_estado = "⚠️"
        
        # Formatear mensaje para WhatsApp
        cumpl_str = f"{cumpl:.1f}%" if cumpl is not None else "N/A"
        stats = {
            "Planificadas Hoy": plan_hoy,
            "Terminadas": term_hoy,
            "Pendientes": pendientes,
            "Cumplimiento": cumpl_str,
            "Estado": f"{emoji_estado} {estado}"
        }
        
        mensaje_formateado = format_stats_message(
            titulo="PLANIFICACIÓN DE HOY",
            stats=stats,
            emoji_titulo="📅",
            info_adicional={"Fecha": datetime.now(tz_info).strftime("%d/%m/%Y")}
        )
        
        return mensaje_formateado
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error obteniendo planificación de hoy: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/proximos-dias", response_class=Response)
def get_planificacion_proximos_dias(dias: int = 7, tz: str = "America/Lima") -> str:
    """
    Obtiene la planificación para los próximos días EN TIEMPO REAL.
    Descarga datos actualizados desde Google Sheets.
    
    Args:
        dias: Número de días a proyectar (default: 7)
    
    Returns:
        str: Mensaje de WhatsApp formateado con planificación de próximos días
    """
    try:
        tz_info = ZoneInfo(tz)
        
        # TIEMPO REAL: Obtener matriz actualizada desde Google Sheets
        log.info(f"🔄 Consultando planificación para los próximos {dias} días en tiempo real...")
        plan_rt = get_planificacion_realtime(tz_info, horizonte_dias=dias)

        matriz = plan_rt.matriz
        
        if matriz is None or matriz.empty:
            return format_stats_message(
                titulo="PLANIFICACIÓN PRÓXIMOS DÍAS",
                stats={"Estado": "Sin datos disponibles"},
                emoji_titulo="📅"
            )
        
        # Extraer información de las columnas de días (excluyendo RETRASOS, TOTAL, %)
        dias_info = {}
        for col in matriz.columns:
            if col not in ["RETRASOS", "TOTAL", "%"]:
                total_dia = int(matriz[col].sum())
                if total_dia > 0:
                    dias_info[f"{col}"] = total_dia
        
        mensaje_formateado = format_stats_message(
            titulo=f"PLANIFICACIÓN PRÓXIMOS {dias} DÍAS",
            stats=dias_info,
            emoji_titulo="📅"
        )
        
        return mensaje_formateado
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error obteniendo planificación próximos días: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/urgentes", response_class=Response)
def get_urgentes(tz: str = "America/Lima") -> str:
    """
    Obtiene lista de vehículos urgentes (planificados para hoy o retrasados) EN TIEMPO REAL.
    Descarga datos actualizados desde Google Sheets.
    
    Returns:
        str: Mensaje de WhatsApp formateado con vehículos urgentes
    """
    try:
        tz_info = ZoneInfo(tz)
        
        # TIEMPO REAL: Obtener datos actualizados desde Google Sheets
        log.info("🔄 Consultando vehículos URGENTES en tiempo real...")
        plan_rt = get_planificacion_realtime(tz_info)

        urgentes_df = plan_rt.urgentes
        
        if urgentes_df.empty:
            return format_stats_message(
                titulo="VEHÍCULOS URGENTES",
                stats={"Total": 0, "Estado": "No hay vehículos urgentes"},
                emoji_titulo="🚨"
            )
        
        hoy_count = 0
        retrasados_count = 0
        
        for _, row in urgentes_df.iterrows():
            tipo = str(row.get("Tipo", ""))
            if tipo == "Retraso":
                retrasados_count += 1
            else:
                hoy_count += 1
        
        stats = {
            "Total Urgentes": len(urgentes_df),
            "Planificados Hoy": hoy_count,
            "Retrasados": retrasados_count
        }
        
        mensaje_formateado = format_stats_message(
            titulo="VEHÍCULOS URGENTES",
            stats=stats,
            emoji_titulo="🚨"
        )
        
        return mensaje_formateado
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error obteniendo urgentes: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/resumen", response_class=Response)
def get_resumen_planificacion(tz: str = "America/Lima") -> str:
    """
    Obtiene un resumen ejecutivo de la planificación EN TIEMPO REAL (útil para el bot).
    Descarga datos actualizados desde Google Sheets.
    
    Returns:
        str: Mensaje de WhatsApp formateado con resumen de planificación
    """
    try:
        tz_info = ZoneInfo(tz)
        solicitados_url = os.getenv("SOLICITADOS_PLANIF_URL", "")
        
        # TIEMPO REAL: Obtener métricas actualizadas desde Google Sheets
        log.info("🔄 Consultando RESUMEN de planificación en tiempo real...")
        plan_rt = get_planificacion_realtime(tz_info)

        matriz = plan_rt.matriz

        urgentes_df = plan_rt.urgentes
        
        if matriz is None or matriz.empty:
            return format_stats_message(
                titulo="RESUMEN DE PLANIFICACIÓN",
                stats={"Estado": "SIN DATOS"},
                emoji_titulo="📊"
            )
        
        plan_hoy, term_hoy, cumpl = build_plan_hecho_nuevo(matriz, tz_info, solicitados_url)
        
        # Contar retrasados
        retrasados = 0
        if not urgentes_df.empty and "Tipo" in urgentes_df.columns:
            retrasados = len(urgentes_df[urgentes_df["Tipo"] == "Retraso"])
        
        # Determinar estado y emoji
        if cumpl is None or plan_hoy == 0:
            emoji_estado = "❓"
            estado = "SIN DATOS"
        elif cumpl >= 90:
            emoji_estado = "🎯"
            estado = "EXCELENTE"
        elif cumpl >= 70:
            emoji_estado = "👍"
            estado = "BUENO"
        else:
            emoji_estado = "⚠️"
            estado = "CRÍTICO"
        
        pendientes = max(0, plan_hoy - term_hoy)
        cumpl_str = f"{cumpl:.1f}%" if cumpl is not None else "N/A"
        
        stats = {
            "Estado": f"{emoji_estado} {estado}",
            "Planificadas Hoy": plan_hoy,
            "Terminadas": term_hoy,
            "Pendientes": pendientes,
            "Cumplimiento": cumpl_str,
            "Retrasados": retrasados
        }
        
        mensaje_formateado = format_stats_message(
            titulo="RESUMEN DE PLANIFICACIÓN",
            stats=stats,
            emoji_titulo="📊"
        )
        
        return mensaje_formateado
        
    except Exception as e:
        log.error(f"Error generando resumen de planificación: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/retrasos-por-proceso", response_class=Response)
def get_retrasos_por_proceso(tz: str = "America/Lima") -> str:
    """
    Obtiene el conteo de vehículos retrasados agrupados por proceso/zona EN TIEMPO REAL.
    Descarga datos actualizados desde Google Sheets.
    
    Returns:
        str: Mensaje de WhatsApp formateado con retrasos por proceso
    """
    try:
        tz_info = ZoneInfo(tz)
        
        # TIEMPO REAL: Obtener matriz actualizada desde Google Sheets
        log.info("🔄 Consultando RETRASOS POR PROCESO en tiempo real...")
        plan_rt = get_planificacion_realtime(tz_info)

        matriz = plan_rt.matriz

        urgentes_df = plan_rt.urgentes
        
        if matriz is None or matriz.empty or "RETRASOS" not in matriz.columns:
            log.warning("⚠️ Matriz vacía o sin columna RETRASOS")
            return {"total_retrasados": 0, "por_proceso": {}}
        
        # LOG DETALLADO: Mostrar estructura de la matriz
        log.info("=" * 80)
        log.info("📊 ANÁLISIS DETALLADO DE RETRASOS POR PROCESO")
        log.info("=" * 80)
        log.info(f"📋 Índices (procesos) en la matriz: {matriz.index.tolist()}")
        log.info(f"📋 Columnas en la matriz: {matriz.columns.tolist()}")
        log.info("\n🔍 Valores en columna RETRASOS:")
        
        por_proceso = {}
        total_calculado_manual = 0
        total_desde_matriz = 0
        
        for proceso, valor in matriz["RETRASOS"].items():
            proceso_str = str(proceso)
            valor_int = int(valor)
            
            # Detectar si es la fila TOTAL
            if proceso_str == "TOTAL":
                total_desde_matriz = valor_int
                log.info(f"  • {proceso_str:30s} = {valor_int:3d} (⚠️ FILA DE TOTALES)")
                continue  # NO agregar al diccionario ni sumar manualmente
            
            # LOG: Cada proceso con su valor
            if valor_int > 0:
                log.info(f"  • {proceso_str:30s} = {valor_int:3d} retrasados")
                por_proceso[proceso_str] = valor_int
                total_calculado_manual += valor_int
            else:
                log.info(f"  • {proceso_str:30s} = {valor_int:3d} (sin retrasos)")
        
        log.info("-" * 80)
        log.info(f"📊 TOTAL CALCULADO (suma manual de procesos): {total_calculado_manual}")
        log.info(f"📊 TOTAL desde fila TOTAL de matriz:          {total_desde_matriz}")
        
        # Verificación de consistencia
        if total_desde_matriz > 0 and total_calculado_manual != total_desde_matriz:
            log.warning(f"⚠️ INCONSISTENCIA: La fila TOTAL ({total_desde_matriz}) no coincide con la suma manual ({total_calculado_manual})")
        
        # Contar retrasados desde el DataFrame de urgentes (fuente de verdad)
        total_real_desde_urgentes = 0
        if urgentes_df is not None and not urgentes_df.empty:
            if "Tipo" in urgentes_df.columns:
                retrasados_reales = urgentes_df[urgentes_df["Tipo"] == "Retraso"]
                total_real_desde_urgentes = len(retrasados_reales)
                log.info(f"✅ TOTAL REAL desde urgentes_df: {total_real_desde_urgentes} vehículos retrasados")
                
                # Desglose por ubicación desde urgentes
                if "Ubicacion" in retrasados_reales.columns:
                    log.info("\n📍 Desglose REAL por ubicación (desde urgentes_df):")
                    desglose_real = retrasados_reales["Ubicacion"].value_counts().to_dict()
                    for ubic, count in sorted(desglose_real.items()):
                        log.info(f"  • {str(ubic):30s} = {count:3d} retrasados")
            else:
                log.warning("⚠️ urgentes_df no tiene columna 'Tipo'")
        else:
            log.warning("⚠️ urgentes_df está vacío o es None")
        
        log.info("=" * 80)
        log.info(f"📌 RESUMEN:")
        log.info(f"   Total calculado manual (sin fila TOTAL): {total_calculado_manual}")
        log.info(f"   Total desde fila TOTAL de matriz:       {total_desde_matriz}")
        log.info(f"   Total real (desde urgentes_df):         {total_real_desde_urgentes}")
        log.info(f"   Diferencia (manual vs urgentes):        {total_calculado_manual - total_real_desde_urgentes}")
        log.info("=" * 80)
        
        # Decidir cuál total usar (priorizar el que coincida)
        if total_calculado_manual == total_real_desde_urgentes:
            total_final = total_calculado_manual
            log.info(f"✅ USANDO: Total calculado manual = {total_final} (coincide con urgentes_df)")
        elif total_desde_matriz == total_real_desde_urgentes:
            total_final = total_desde_matriz
            log.info(f"✅ USANDO: Total desde matriz = {total_final} (coincide con urgentes_df)")
        else:
            total_final = total_real_desde_urgentes
            log.warning(f"⚠️ USANDO: Total desde urgentes_df = {total_final} (fuente de verdad)")
        
        # Formatear mensaje para WhatsApp
        stats = {"Total Retrasados": total_final}
        stats.update(por_proceso)
        
        mensaje_formateado = format_stats_message(
            titulo="RETRASOS POR PROCESO",
            stats=stats,
            emoji_titulo="⏰"
        )
        
        return mensaje_formateado
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error obteniendo retrasos por proceso: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
