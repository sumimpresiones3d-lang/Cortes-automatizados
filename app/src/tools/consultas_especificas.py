# tools/consultas_especificas.py
"""
API para consultas específicas con filtros y paginación
- Retrasados por zona/proceso
- Planificados por fecha y ubicación actual
- VINs con filtros específicos
- SIEMPRE con paginación para evitar sobrecarga
- TIEMPO REAL: Descarga reportes en cada request (temporal)
"""
from pathlib import Path
from typing import Optional, List
from datetime import datetime, date
from zoneinfo import ZoneInfo
import asyncio
import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Response
import os

from app.src.tools.temp_download import get_planificacion_realtime

from ..log import get_logger
from ..dashboard.common import norm
from ..dashboard.metrics.ubicacion_metrics import parse_ubicacion
from .utils_tools import get_renovacion_report_path, add_metadata_footer
from .consultas_especificas_utils import build_vin_detail_message

log = get_logger("tools.consultas")
router = APIRouter(prefix="/tools/consultas", tags=["SUMBOT - Consultas Específicas"])

@router.get("/vin-detalle", response_class=Response)
async def get_vin_detalle(
    vins: List[str] = Query(..., description="Lista de VINs completos o fragmentos"),
    max_matches: Optional[int] = Query(5, ge=1, le=50, description="Limite de coincidencias por busqueda"),
    tz: str = "America/Lima",
) -> str:
    """Retorna un mensaje listo para WhatsApp con la informacion consolidada."""
    try:
        tz_info = ZoneInfo(tz)
    except Exception:
        raise HTTPException(status_code=400, detail="Zona horaria invalida")

    try:
        message = await asyncio.to_thread(build_vin_detail_message, vins, tz_info, max_matches)
    except Exception as exc:
        log.error("Error generando detalle de VIN: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="No se pudo generar el detalle solicitado")

    return message

def _format_whatsapp_message(titulo: str, vehiculos: List[dict], total: int, mostrando: int, info_adicional: dict = None) -> str:
    """
    Formatea un mensaje bonito para WhatsApp con emojis y formato.
    
    Args:
        titulo: Título del mensaje
        vehiculos: Lista de vehículos con sus datos
        total: Total de resultados
        mostrando: Cantidad mostrada
        info_adicional: Información adicional a mostrar (fecha, zona, etc.)
    """
    # Header
    msg = f"🚗 *{titulo}*\n"
    msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    # Información adicional
    if info_adicional:
        for key, value in info_adicional.items():
            if value:
                emoji = "📍" if "zona" in key.lower() or "ubicacion" in key.lower() else "📅" if "fecha" in key.lower() else "🔍"
                msg += f"{emoji} *{key}:* {value}\n"
        msg += "\n"
    
    # Resumen
    msg += f"📊 *Total encontrado:* {total}\n"
    msg += f"👁️ *Mostrando:* {mostrando} de {total}\n"
    msg += "━━━━━━━━━━━━━━━━━━━━\n\n"
    
    # Lista de vehículos
    if not vehiculos:
        msg += "❌ _No hay vehículos para mostrar_\n"
    else:
        for i, v in enumerate(vehiculos, 1):
            msg += f"*{i}.* 🚙 *VIN:* `{v.get('vin', 'N/A')}`\n"
            
            # Marca, Modelo, Color
            marca = v.get('marca', 'N/A')
            modelo = v.get('modelo', 'N/A')
            color = v.get('color', 'N/A')
            msg += f"   🏷️ {marca} {modelo}\n"
            msg += f"   🎨 _Color:_ {color}\n"
            
            # Información específica según el tipo de consulta
            if 'fecha_planificada' in v:
                msg += f"   📅 _Planificado:_ {v['fecha_planificada']}\n"
            
            if 'dias_retraso' in v:
                dias = v['dias_retraso']
                emoji = "🔴" if dias > 5 else "🟡" if dias > 0 else "🟢"
                msg += f"   {emoji} _Retraso:_ *{dias} días*\n"
            
            if 'delta' in v and 'dias_retraso' not in v:
                delta = v['delta']
                if delta > 0:
                    msg += f"   ⏰ _Delta:_ {delta} días\n"
                elif delta < 0:
                    msg += f"   ⏰ _Delta:_ {abs(delta)} días (futuro)\n"
                else:
                    msg += f"   ⏰ _Delta:_ Hoy\n"
            
            if 'ubicacion' in v:
                msg += f"   📍 _Ubicación:_ {v['ubicacion']}\n"
            elif 'ubicacion_actual' in v:
                msg += f"   📍 _Ubicación:_ {v['ubicacion_actual']}\n"
            
            if 'proceso' in v:
                msg += f"   ⚙️ _Proceso:_ {v['proceso']}\n"
            
            if 'tipo' in v:
                tipo = v['tipo']
                emoji = "⚠️" if tipo == "Retraso" else "📋"
                msg += f"   {emoji} _Tipo:_ {tipo}\n"
            
            msg += "\n"
    
    # Footer
    msg += "━━━━━━━━━━━━━━━━━━━━\n"
    
    return msg

async def _get_latest_ubicacion() -> Optional[Path]:
    """Obtener el archivo de ubicación más reciente."""
    downloads = Path("downloads/renovacion_reporte/ubicacion")
    # Buscar archivos .xls, .xlsx y .csv
    candidates = []
    for pattern in ["REPORTE_UBICACION_*.xls", "REPORTE_UBICACION_*.xlsx", "REPORTE_UBICACION_*.csv"]:
        candidates.extend(list(downloads.glob(pattern)))
    files = sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None

def _format_vehiculo(row, columns: List[str]) -> dict:
    """Formatear datos básicos de un vehículo."""
    marca = "N/A" 
    if "_MARCA" in columns:
        marca_val = str(row.get("_MARCA", "N/A")).strip()
        marca = marca_val if marca_val and marca_val != "nan" else "N/A"
    modelo = "N/A"
    if "_MODELO" in columns:
        modelo_val = str(row.get("_MODELO", "N/A")).strip()
        modelo = modelo_val if modelo_val and modelo_val != "nan" else "N/A"
    
    color = "N/A"
    if "_COLOR" in columns:
        color_val = str(row.get("_COLOR", "N/A")).strip()
        color = color_val if color_val and color_val != "nan" else "N/A"
    
    data = {
        "vin": str(row.get("_VIN", "N/A")).strip().upper(),
        "marca": marca,
        "modelo": modelo,
        "color": color
    }
    
    # Agregar campos opcionales
    if "_UBICACION" in columns:
        data["ubicacion"] = str(row.get("_UBICACION", "N/A")).strip()
    if "_PROC" in columns:
        data["proceso"] = str(row.get("_PROC", "N/A")).strip()
    
@router.get("/retrasados-en-zona", response_class=Response)
async def get_retrasados_en_zona(
    zona: str = Query(..., description="Zona/proceso (ej: PINTURA, REPUESTOS)"),
    limit: Optional[int] = Query(20, ge=1, le=100, description="Límite de resultados (max 100, default 20)"),
    offset: Optional[int] = Query(0, ge=0, description="Offset para paginación (default 0)"),
    tz: str = "America/Lima"
) -> str:
    """
    Obtiene vehículos retrasados en una zona específica EN TIEMPO REAL.
    Descarga planificación actualizada y retorna mensaje formateado para WhatsApp.
    
    Args:
        zona: Zona/proceso a consultar
        limit: Máximo de resultados (1-100)
        offset: Offset para paginación
    
    Returns:
        str: Mensaje formateado para WhatsApp
    """
    try:
        tz_info = ZoneInfo(tz)
        
        # TIEMPO REAL: Obtener planificación actualizada desde Google Sheets
        log.info(f"🔄 Consultando retrasados en zona: {zona}")
        plan_rt = get_planificacion_realtime(tz_info)

        urgentes_df = plan_rt.urgentes
        
        if urgentes_df is None or urgentes_df.empty:
            return _format_whatsapp_message(
                titulo=f"VEHÍCULOS RETRASADOS EN {zona.upper()}",
                vehiculos=[],
                total=0,
                mostrando=0,
                info_adicional={"Zona/Proceso": zona}
            )
        
        # Filtrar retrasados
        retrasados = urgentes_df[urgentes_df["Tipo"] == "Retraso"] if "Tipo" in urgentes_df.columns else urgentes_df
        
        if retrasados.empty:
            return _format_whatsapp_message(
                titulo=f"VEHÍCULOS RETRASADOS EN {zona.upper()}",
                vehiculos=[],
                total=0,
                mostrando=0,
                info_adicional={"Zona/Proceso": zona}
            )
        
        # Filtrar por zona (normalizado)
        zona_norm = norm(zona)
        if "Ubicacion" in retrasados.columns:
            # LOG: Debugging del mapeo de ubicaciones
            ubicaciones_unicas = retrasados["Ubicacion"].unique()
            log.info(f"📍 Ubicaciones encontradas en retrasados: {ubicaciones_unicas.tolist()}")
            log.info(f"🔍 Buscando zona normalizada: '{zona_norm}'")
            
            mask = retrasados["Ubicacion"].map(norm).str.contains(zona_norm, na=False)
            retrasados_zona = retrasados[mask]
            
            ubicaciones_matched = retrasados_zona["Ubicacion"].unique()
            log.info(f"✅ Ubicaciones que coinciden con '{zona}': {ubicaciones_matched.tolist()}")
            
            # LOG especial para detectar "nan" que se convierte a "FUERA DEL ESUM"
            for ubic in ubicaciones_unicas:
                ubic_norm = norm(str(ubic))
                if ubic_norm == "fueradelsum":
                    log.info(f"🔄 MAPEO DETECTADO: '{ubic}' → 'FUERA DEL ESUM' (normalizado: '{ubic_norm}')")
        else:
            retrasados_zona = pd.DataFrame()
            log.warning("⚠️ Columna 'Ubicacion' no encontrada en retrasados")
        
        # ORDENAMIENTO: Más recientes primero (menor delta = menos días de retraso)
        if "Delta" in retrasados_zona.columns and not retrasados_zona.empty:
            retrasados_zona = retrasados_zona.sort_values("Delta", ascending=True)
        
        total = len(retrasados_zona)
        log.info(f"📊 Total retrasados en {zona}: {total}")
        
        # Aplicar paginación
        retrasados_paginados = retrasados_zona.iloc[offset:offset+limit]
        
        vehiculos = []
        for _, row in retrasados_paginados.iterrows():
            vehiculo = {
                "vin": str(row.get("VIN", "N/A")),
                "marca": str(row.get("Marca", "N/A")) if "Marca" in retrasados_zona.columns else "N/A",
                "modelo": str(row.get("Modelo", "N/A")) if "Modelo" in retrasados_zona.columns else "N/A",
                "color": str(row.get("Color", "N/A")) if "Color" in retrasados_zona.columns else "N/A",
                "fecha_planificada": str(row.get("Fecha planificacion", "N/A")),
                "dias_retraso": int(row.get("Delta", 0)),
                "ubicacion": str(row.get("Ubicacion", "N/A"))
            }
            vehiculos.append(vehiculo)
        
        mostrando = len(vehiculos)
        
        # Retornar SOLO el mensaje formateado
        return _format_whatsapp_message(
            titulo=f"VEHÍCULOS RETRASADOS EN {zona.upper()}",
            vehiculos=vehiculos,
            total=total,
            mostrando=mostrando,
            info_adicional={"Zona/Proceso": zona}
        )
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f" Error obteniendo retrasados en zona: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/planificados-por-fecha", response_class=Response)
async def get_planificados_por_fecha(
    fecha: Optional[str] = Query(None, description="Fecha en formato DD/MM/YYYY o YYYY-MM-DD (default: hoy)"),
    ubicacion_actual: Optional[str] = Query(None, description="Filtrar por ubicacion actual (opcional)"),
    limit: Optional[int] = Query(20, ge=1, le=100, description="Limite de resultados (default 20)"),
    offset: Optional[int] = Query(0, ge=0, description="Offset para paginacion (default 0)"),
    tz: str = "America/Lima"
) -> str:
    """
    Obtiene vehiculos planificados para una fecha especifica EN TIEMPO REAL.
    Descarga planificacion actualizada y retorna mensaje formateado para WhatsApp.

    Args:
        fecha: Fecha planificada (DD/MM/YYYY o YYYY-MM-DD, default: hoy)
        ubicacion_actual: Ubicacion/proceso actual (opcional)
        limit: Maximo de resultados
        offset: Offset para paginacion

    Returns:
        str: Mensaje formateado para WhatsApp
    """
    try:
        tz_info = ZoneInfo(tz)

        # TIEMPO REAL: Obtener planificacion actualizada desde Google Sheets
        log.info(f"Consultando planificados por fecha: {fecha or 'HOY'}")
        plan_rt = get_planificacion_realtime(tz_info)
        detalle_df = plan_rt.detalle

        # Si no se proporciona fecha, usar hoy
        if not fecha:
            fecha_busqueda = datetime.now(tz_info).date()
            fecha = fecha_busqueda.strftime("%d/%m/%Y")
        else:
            try:
                if "/" in fecha:
                    fecha_busqueda = datetime.strptime(fecha, "%d/%m/%Y").date()
                else:
                    fecha_busqueda = datetime.strptime(fecha, "%Y-%m-%d").date()
            except Exception:
                raise HTTPException(status_code=400, detail="Formato de fecha invalido. Use DD/MM/YYYY o YYYY-MM-DD")

        if detalle_df is None or detalle_df.empty:
            titulo = f"VEHICULOS PLANIFICADOS - {fecha or datetime.now(tz_info).strftime('%d/%m/%Y')}"
            info_adicional = {"Fecha": fecha or "HOY"}
            if ubicacion_actual:
                info_adicional["Ubicacion filtro"] = ubicacion_actual

            return _format_whatsapp_message(
                titulo=titulo,
                vehiculos=[],
                total=0,
                mostrando=0,
                info_adicional=info_adicional
            )

        # Filtrar por fecha planificada
        if "Fecha planificacion" in detalle_df.columns:
            def _fecha_match(valor: str) -> bool:
                try:
                    fecha_row = datetime.strptime(str(valor), "%d/%m/%Y").date()
                    return fecha_row == fecha_busqueda
                except Exception:
                    return False

            planificados_fecha = detalle_df[detalle_df["Fecha planificacion"].apply(_fecha_match)].copy()
        else:
            planificados_fecha = pd.DataFrame()

        # Filtrar por ubicacion actual si se especifica
        if ubicacion_actual and not planificados_fecha.empty:
            if "Ubicacion" in planificados_fecha.columns:
                ubicacion_norm = norm(ubicacion_actual)
                ubicacion_mask = planificados_fecha["Ubicacion"].map(norm).str.contains(ubicacion_norm, na=False)
                planificados_fecha = planificados_fecha[ubicacion_mask]

        # Ordenar por Delta (menor valor absoluto primero)
        if "Delta" in planificados_fecha.columns and not planificados_fecha.empty:
            planificados_fecha = planificados_fecha.sort_values("Delta", ascending=True)

        total = len(planificados_fecha)

        # Aplicar paginacion
        planificados_paginados = planificados_fecha.iloc[offset:offset + limit]

        vehiculos = []
        for _, row in planificados_paginados.iterrows():
            vehiculo = {
                "vin": str(row.get("VIN", "N/A")),
                "marca": str(row.get("Marca", "N/A")) if "Marca" in planificados_fecha.columns else "N/A",
                "modelo": str(row.get("Modelo", "N/A")) if "Modelo" in planificados_fecha.columns else "N/A",
                "color": str(row.get("Color", "N/A")) if "Color" in planificados_fecha.columns else "N/A",
                "fecha_planificada": str(row.get("Fecha planificacion", "N/A")),
                "ubicacion_actual": str(row.get("Ubicacion", "N/A")),
                "tipo": str(row.get("Tipo", "N/A")),
                "delta": int(row.get("Delta", 0) or 0)
            }
            vehiculos.append(vehiculo)

        mostrando = len(vehiculos)
        log.info(f"Total planificados para {fecha}: {total}")

        titulo = f"VEHICULOS PLANIFICADOS - {fecha}"
        info_adicional = {"Fecha": fecha}
        if ubicacion_actual:
            info_adicional["Ubicacion filtro"] = ubicacion_actual

        return _format_whatsapp_message(
            titulo=titulo,
            vehiculos=vehiculos,
            total=total,
            mostrando=mostrando,
            info_adicional=info_adicional
        )

    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error obteniendo planificados por fecha: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/vehiculos-en-proceso", response_class=Response)
async def get_vehiculos_en_proceso(
    proceso: str = Query(..., description="Proceso/zona (ej: ACONDICIONADO, PINTURA)"),
    limit: Optional[int] = Query(20, ge=1, le=100, description="Límite de resultados (default 20)"),
    offset: Optional[int] = Query(0, ge=0, description="Offset para paginación (default 0)"),
    tz: str = "America/Lima"
) -> str:
    """
    Obtiene vehículos actualmente en un proceso/zona específica.
    
    Args:
        proceso: Nombre del proceso o zona
        limit: Máximo de resultados
        offset: Offset para paginación
    
    Returns:
        {
            "proceso": str,
            "total": int,
            "vehiculos": [
                {
                    "vin": str,
                    "modelo": str,
                    "ubicacion": str
                }
            ]
        }
    """
    try:
        ubic_file = _get_latest_ubicacion()
        if not ubic_file:
            raise HTTPException(status_code=404, detail="No hay archivo de ubicación disponible")
        
        tz_info = ZoneInfo(tz)
        df = parse_ubicacion(ubic_file, tz_info)
        
        # Buscar en proceso y ubicación
        proceso_norm = norm(proceso)
        mask = pd.Series(False, index=df.index)
        
        if "_PROC" in df.columns:
            mask |= df["_PROC"].map(norm).str.contains(proceso_norm, na=False)
        if "_UBICACION" in df.columns:
            mask |= df["_UBICACION"].map(norm).str.contains(proceso_norm, na=False)
        
        vehiculos_proceso = df[mask]
        total = len(vehiculos_proceso)
        
        # Aplicar paginación
        vehiculos_paginados = vehiculos_proceso.iloc[offset:offset+limit]
        
        vehiculos = []
        for _, row in vehiculos_paginados.iterrows():
            vehiculos.append(_format_vehiculo(row, df.columns))
        
        mostrando = len(vehiculos)
        
        # Formatear mensaje para WhatsApp con paginación
        inicio = offset + 1
        fin = offset + mostrando
        tiene_mas = (offset + limit) < total
        
        mensaje_formateado = _format_whatsapp_message(
            titulo=f"VEHÍCULOS EN PROCESO: {proceso.upper()}",
            vehiculos=vehiculos,
            total=total,
            mostrando=mostrando,
            info_adicional={
                "Proceso/Zona": proceso,
                "Mostrando": f"{inicio}-{fin} de {total}",
                "Hay más resultados": "Sí" if tiene_mas else "No"
            }
        )
        
        return mensaje_formateado
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error obteniendo vehículos en proceso: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/planificados-en-ubicacion", response_class=Response)
async def get_planificados_en_ubicacion(
    fecha: str = Query(..., description="Fecha planificada (DD/MM/YYYY)"),
    ubicacion: str = Query(..., description="Ubicación actual del vehículo"),
    limit: Optional[int] = Query(20, ge=1, le=100, description="Límite de resultados (default 20)"),
    offset: Optional[int] = Query(0, ge=0, description="Offset para paginación (default 0)"),
    tz: str = "America/Lima"
) -> str:
    """
    Consulta combinada: Vehículos planificados para una fecha que están en una ubicación específica.
    
    Ejemplo: "¿Cuántos planificados para el 14 de octubre están en ACONDICIONADO?"
    
    Returns:
        {
            "fecha": str,
            "ubicacion": str,
            "total": int,
            "vehiculos": [...]
        }
    """
    try:
        # Obtener planificados para esa fecha
        planificados = get_planificados_por_fecha(
            fecha=fecha,
            ubicacion_actual=ubicacion,
            limit=limit,
            offset=offset,
            tz=tz
        )
        
        return planificados
        
    except Exception as e:
        log.error(f"Error en consulta combinada: {e}")
        raise HTTPException(status_code=500, detail=str(e))

