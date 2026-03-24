# tools/general.py
"""
API para consultas generales y resúmenes
- Resumen ejecutivo completo
- Estado general del sistema
- Métricas consolidadas
"""
from pathlib import Path
from typing import Optional
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import APIRouter, HTTPException, Response
import os

from ..log import get_logger
from .whatsapp_formatter import format_stats_message

log = get_logger("tools.general")
router = APIRouter(prefix="/tools", tags=["SUMBOT - General"])

@router.get("/resumen-ejecutivo", response_class=Response)
async def get_resumen_ejecutivo(tz: str = "America/Lima") -> str:
    """
    Obtiene un resumen ejecutivo completo del sistema formateado para WhatsApp.
    Ideal para respuesta rápida del bot a preguntas generales como "¿Cómo va todo?"
    
    Returns:
        str: Mensaje formateado para WhatsApp con el estado completo del sistema
    """
    try:
        log.info("=" * 80)
        log.info("📊 GENERANDO RESUMEN EJECUTIVO")
        log.info("=" * 80)
        tz_info = ZoneInfo(tz)
        
        # Importar funciones de datos internas (no los endpoints)
        from ..dashboard.metrics.flujo_metrics import parse_flujo, build_cortes
        from ..dashboard.metrics.ubicacion_metrics import parse_ubicacion
        from ..dashboard.common import norm
        from .utils_tools import get_renovacion_report_path, add_metadata_footer
        from .temp_download import get_planificacion_realtime
        from ..dashboard.solicitados_helper import build_plan_hecho_nuevo
        from ..dashboard.metrics.despacho_metrics import get_despachos_data
        from datetime import datetime
        import pandas as pd
        import os
        
        stats_modulos = {}
        
        # ========== MÓDULO FLUJO ==========
        log.info("🔄 Consultando módulo de FLUJO...")
        try:
            # Usar archivos de renovación en lugar de descargar
            flujo_file = get_renovacion_report_path("flujo_hoy")
            ubic_file = get_renovacion_report_path("ubicacion")
            
            if flujo_file and flujo_file.exists() and ubic_file and ubic_file.exists():
                # Calcular listos_count
                u_df = parse_ubicacion(ubic_file, tz_info)
                today_date = datetime.now(tz_info).date()
                listos_count = 0
                
                if "_PROC" in u_df.columns and "_INGRESO" in u_df.columns:
                    listos_mask = u_df["_PROC"].map(norm).eq("listos")
                    def _ingreso_es_hoy(val):
                        if pd.isna(val):
                            return False
                        try:
                            if isinstance(val, datetime):
                                return val.date() == today_date
                            return False
                        except:
                            return False
                    ingreso_mask = u_df["_INGRESO"].apply(_ingreso_es_hoy)
                    listos_count = int((listos_mask & ingreso_mask).sum())
                
                # Construir cortes
                proc_keys = ["Lavado", "Recepcin", "Proceso Pdi", "Bocamaza", "Glp", "Pintura", 
                             "Repuesto", "Acondicionado", "Control De Calidad", "Listos"]
                from pathlib import Path
                downloads_dir = Path("downloads")
                cortes_df = build_cortes([flujo_file], tz_info, proc_keys, listos_count=listos_count, downloads_dir=downloads_dir)
                
                # Encontrar proceso más retrasado
                if not cortes_df.empty and "_DIF" in cortes_df.columns:
                    proceso_critico_row = cortes_df.loc[cortes_df["_DIF"].idxmin()]
                    diferencia_critica = int(proceso_critico_row.get("_DIF", 0))
                else:
                    diferencia_critica = 0
                
                stats_modulos["Flujo - Listos Hoy"] = listos_count
                if diferencia_critica < 0:
                    stats_modulos["Flujo - Estado"] = f"⚠️ Retraso de {abs(diferencia_critica)} unidades"
                else:
                    stats_modulos["Flujo - Estado"] = "✅ Normal"
            else:
                stats_modulos["Flujo"] = "SIN DATOS"
        except Exception as e:
            log.error(f"❌ Error en módulo FLUJO: {e}")
            stats_modulos["Flujo"] = "ERROR"
        
        # ========== MÓDULO PLANIFICACIÓN ==========
        log.info("🔄 Consultando módulo de PLANIFICACIÓN...")
        try:
            solicitados_url = os.getenv("SOLICITADOS_PLANIF_URL", "")
            plan_rt = get_planificacion_realtime(tz_info)

            matriz = plan_rt.matriz

            urgentes_df = plan_rt.urgentes
            
            if matriz is not None and not matriz.empty:
                plan_hoy, term_hoy, cumpl = build_plan_hecho_nuevo(matriz, tz_info, solicitados_url)
                
                # Contar retrasados
                retrasados = 0
                if not urgentes_df.empty and "Tipo" in urgentes_df.columns:
                    retrasados = len(urgentes_df[urgentes_df["Tipo"] == "Retraso"])
                
                stats_modulos["Planificación - Cumplimiento"] = f"{cumpl:.1f}%" if cumpl is not None else "N/A"
                stats_modulos["Planificación - Terminadas"] = f"{term_hoy}/{plan_hoy}"
                stats_modulos["Planificación - Retrasados"] = retrasados
            else:
                stats_modulos["Planificación"] = "SIN DATOS"
        except Exception as e:
            log.error(f"❌ Error en módulo PLANIFICACIÓN: {e}")
            stats_modulos["Planificación"] = "ERROR"
        
        # ========== MÓDULO DESPACHOS ==========
        log.info("🔄 Consultando módulo de DESPACHOS...")
        try:
            despachos = get_despachos_data(tz_info)
            
            total_ejecutados = sum(d.get("ejecutados", 0) for d in despachos.values() if isinstance(d, dict))
            total_planificados = sum(d.get("planificados", 0) for d in despachos.values() if isinstance(d, dict))
            
            cumplimiento = 0.0
            if total_planificados > 0:
                cumplimiento = (total_ejecutados / total_planificados) * 100
            
            stats_modulos["Despachos - Cumplimiento"] = f"{cumplimiento:.1f}%"
            stats_modulos["Despachos - Ejecutados"] = f"{total_ejecutados}/{total_planificados}"
        except Exception as e:
            log.error(f"❌ Error en módulo DESPACHOS: {e}")
            stats_modulos["Despachos"] = "ERROR"
        
        # Formatear mensaje para WhatsApp
        mensaje_formateado = format_stats_message(
            titulo="RESUMEN EJECUTIVO ESUM",
            stats=stats_modulos,
            emoji_titulo="📊"
        )
        
        log.info("=" * 80)
        log.info("✅ RESUMEN EJECUTIVO GENERADO")
        log.info("=" * 80)
        
        # Agregar metadata de validez
        mensaje_final = add_metadata_footer(mensaje_formateado, flujo_file, tz_info)
        
        # Retornar SOLO el mensaje formateado (no el JSON)
        return mensaje_final
        
    except Exception as e:
        log.error(f"Error generando resumen ejecutivo: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/salud")
def health_check():
    """
    Endpoint de salud para verificar que el sistema esté disponible.
    
    Returns:
        {
            "status": "ok",
            "timestamp": str,
            "version": str
        }
    """
    return {
        "status": "ok",
        "timestamp": datetime.now().isoformat(),
        "version": "1.0.0",
        "service": "SUMBOT Tools API"
    }
