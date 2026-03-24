"""
Módulo para calcular planificadas y terminadas hoy desde Google Sheets.
"""
import pandas as pd
import requests
from datetime import datetime
from zoneinfo import ZoneInfo
from io import StringIO
import logging
import os

log = logging.getLogger("dashboard.solicitados")

def _norm_col(text: str) -> str:
    """Normalizar nombres de columnas para matching flexible."""
    return str(text).lower().strip().replace(" ", "").replace("ó", "o").replace("í", "i")

def get_planificadas_hoy(url: str, tz: ZoneInfo) -> int:
    """
    Lee el Google Sheets de solicitados y cuenta cuántos vehículos
    tienen fecha de planificación = hoy.
    
    Args:
        url: URL del Google Sheets de planificación
        tz: Zona horaria
        
    Returns:
        int: Número de vehículos planificados para hoy
    """
    log.info(f"[solicitados] DEBUG - URL recibida: {len(url)} chars, URL: '{url[:50]}...' ")
    if not url:
        log.warning("[solicitados] URL de planificación no configurada")
        return 0
    
    try:
        log.info(f"[solicitados] Descargando planificación desde: {url[:80]}...")
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        
        # Leer CSV
        df = pd.read_csv(StringIO(response.text))
        
        if df.empty:
            log.warning("[solicitados] CSV vacío")
            return 0
            
        # Buscar columna de fecha planificación (flexible)
        fecha_col = None
        cols_norm = {col: _norm_col(col) for col in df.columns}
        
        for col, norm in cols_norm.items():
            if "fechaplanificacion" in norm or "planificacion" in norm:
                fecha_col = col
                break
                
        if not fecha_col:
            log.warning(f"[solicitados] No se encontró columna de fecha planificación. Columnas: {list(df.columns)}")
            return 0
            
        log.info(f"[solicitados] Usando columna: '{fecha_col}'")
        
        # Convertir fechas y filtrar por hoy
        df['_fecha_planif'] = pd.to_datetime(df[fecha_col], errors='coerce', dayfirst=True)
        df_valid = df[df['_fecha_planif'].notna()]
        
        hoy = datetime.now(tz).date()
        mask_hoy = df_valid['_fecha_planif'].dt.date == hoy
        
        planificadas_hoy = int(mask_hoy.sum())
        
        log.info(f"[solicitados] Planificadas hoy: {planificadas_hoy}")
        return planificadas_hoy
        
    except Exception as e:
        log.error(f"[solicitados] Error obteniendo planificadas hoy: {e}")
        return 0

def calcular_terminadas_hoy(planificadas_hoy: int, matriz_planificacion: pd.DataFrame, tz: ZoneInfo) -> int:
    """
    Calcula terminadas hoy = planificadas hoy - total del día de hoy en la matriz.
    
    Args:
        planificadas_hoy: Número de vehículos planificados para hoy
        matriz_planificacion: DataFrame con la matriz de planificación
        tz: Zona horaria
        
    Returns:
        int: Número de vehículos terminados hoy
    """
    try:
        if matriz_planificacion.empty:
            log.warning("[solicitados] Matriz de planificación vacía")
            return planificadas_hoy  # Si no hay matriz, asumimos que todos se terminaron
            
        # Buscar columna del día de hoy en la matriz
        hoy = datetime.now(tz)
        dia_hoy_str = f"{_weekday_es(hoy)}, {hoy.day:02d}"
        
        if dia_hoy_str not in matriz_planificacion.columns:
            log.warning(f"[solicitados] Columna '{dia_hoy_str}' no encontrada en matriz")
            return planificadas_hoy  # Si no hay columna de hoy, asumimos terminados
            
        # Sumar total del día de hoy (excluyendo fila TOTAL si existe)
        matriz_sin_total = matriz_planificacion.drop(index="TOTAL", errors='ignore')
        total_dia_hoy = int(matriz_sin_total[dia_hoy_str].sum())
        
        # Terminadas = Planificadas - Las que siguen pendientes
        terminadas_hoy = max(0, planificadas_hoy - total_dia_hoy)
        
        log.info(f"[solicitados] Planificadas hoy: {planificadas_hoy}, Pendientes hoy: {total_dia_hoy}, Terminadas: {terminadas_hoy}")
        return terminadas_hoy
        
    except Exception as e:
        log.error(f"[solicitados] Error calculando terminadas hoy: {e}")
        return 0

def _weekday_es(dt: datetime) -> str:
    """Nombres de días en español."""
    nombres = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    return nombres[dt.weekday()]

def build_plan_hecho_nuevo(matriz_planificacion: pd.DataFrame, tz: ZoneInfo, solicitados_url: str = "") -> tuple[int, int, float|None]:
    """
    Nueva implementación que calcula planificadas y terminadas desde Google Sheets.
    
    Args:
        matriz_planificacion: DataFrame con la matriz de planificación 
        tz: Zona horaria
        solicitados_url: URL del Google Sheets de planificación
        
    Returns:
        tuple[int, int, float|None]: (planificadas_hoy, terminadas_hoy, cumplimiento_%)
    """
    # Obtener planificadas hoy desde Google Sheets
    planificadas_hoy = get_planificadas_hoy(solicitados_url, tz)
    
    # Calcular terminadas hoy usando la matriz
    terminadas_hoy = calcular_terminadas_hoy(planificadas_hoy, matriz_planificacion, tz)
    
    # Calcular cumplimiento
    if planificadas_hoy == 0:
        cumplimiento = None
    else:
        cumplimiento = round(100.0 * terminadas_hoy / planificadas_hoy, 2)
    
    return planificadas_hoy, terminadas_hoy, cumplimiento