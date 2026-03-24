# dashboard/metrics/despacho_metrics.py
from __future__ import annotations

import pandas as pd
from datetime import datetime
from zoneinfo import ZoneInfo
import logging
import gspread
from oauth2client.service_account import ServiceAccountCredentials

log = logging.getLogger("dashboard.metrics.despacho")

SPREADSHEET_ID_DESPACHO = "127m75upB5IPnxQWN7qMqQIJPi-DTQfdjNM66u9NFGfw"
SPREADSHEET_ID_KEVIN = "1I2f9cCtk6n88WMkOoCvZgDjEkGfc43P9cNOmbzuEhq8"
GID_EJECUTADOS = 419068119
GID_PLANIF_LIMA = 0
GID_PLANIF_PROVINCIA = 1311849284
GID_LISTA_KEVIN = 2046865032

_gspread_client = None

def _get_gspread_client(credentials_file: str = "sa.json"):
    """Obtener cliente gspread autenticado (singleton)."""
    global _gspread_client
    if _gspread_client is None:
        try:
            scope = [
                "https://spreadsheets.google.com/feeds",
                "https://www.googleapis.com/auth/drive"
            ]
            creds = ServiceAccountCredentials.from_json_keyfile_name(credentials_file, scope)
            _gspread_client = gspread.authorize(creds)
            log.info("[despacho] Cliente gspread autenticado correctamente")
        except Exception as e:
            log.error(f"[despacho] Error autenticando gspread: {e}")
            raise
    return _gspread_client

def _norm_col(text: str) -> str:
    """Normalizar nombres de columnas para matching flexible."""
    return str(text).lower().strip().replace(" ", "").replace("_", "").replace("ó", "o").replace("í", "i")

def _load_sheet_as_df(spreadsheet_id: str, gid: int) -> pd.DataFrame:
    """Cargar hoja de Google Sheets como DataFrame usando gspread."""
    try:
        client = _get_gspread_client()
        log.info(f"[despacho] Cargando sheet: {spreadsheet_id} (GID: {gid})")
        
        # Abrir spreadsheet y buscar worksheet por GID
        spreadsheet = client.open_by_key(spreadsheet_id)
        
        # Buscar worksheet por GID
        worksheet = None
        for ws in spreadsheet.worksheets():
            if ws.id == gid:
                worksheet = ws
                break
        
        if worksheet is None:
            log.error(f"[despacho] No se encontró worksheet con GID {gid}")
            return pd.DataFrame()
        
        # Obtener todos los valores
        values = worksheet.get_all_values()
        
        if not values:
            log.warning(f"[despacho] Sheet vacía: GID {gid}")
            return pd.DataFrame()
        
        # Convertir a DataFrame (primera fila = headers)
        df = pd.DataFrame(values[1:], columns=values[0])
        log.info(f"[despacho] Sheet cargada: {len(df)} filas, {len(df.columns)} columnas")
        return df
        
    except Exception as e:
        log.error(f"[despacho] Error cargando sheet: {e}")
        return pd.DataFrame()

def _parse_date_flexible(date_val, tz: ZoneInfo):
    """Parse de fecha flexible para diferentes formatos."""
    if pd.isna(date_val) or date_val == "":
        return None
    
    try:
        # Intentar varios formatos comunes
        date_str = str(date_val).strip()
        
        # Formato DD/MM/YYYY HH:MM:SS
        if "/" in date_str and " " in date_str:
            return datetime.strptime(date_str, "%d/%m/%Y %H:%M:%S").replace(tzinfo=tz)
        # Formato DD/MM/YYYY
        elif "/" in date_str:
            return datetime.strptime(date_str, "%d/%m/%Y").replace(tzinfo=tz)
        # Formato YYYY-MM-DD
        elif "-" in date_str and len(date_str) >= 10:
            return datetime.fromisoformat(date_str.replace("Z", "")).replace(tzinfo=tz)
        
        # Intentar pandas
        parsed = pd.to_datetime(date_str, dayfirst=True)
        return parsed.replace(tzinfo=tz)
        
    except Exception as e:
        log.debug(f"[despacho] Error parseando fecha '{date_val}': {e}")
        return None

def get_despachos_lima(tz: ZoneInfo) -> tuple[int, int]:
    """
    Calcular ejecutados/planificados para Lima.
    Returns: (ejecutados, planificados)
    """
    today = datetime.now(tz).date()
    
    # EJECUTADOS LIMA
    ejecutados_df = _load_sheet_as_df(SPREADSHEET_ID_DESPACHO, GID_EJECUTADOS)
    ejecutados_lima = 0
    
    if not ejecutados_df.empty:
        # DEBUG TEMPORAL: Mostrar todas las columnas y un valor de ejemplo
        log.info(f"[despacho] DEBUG - Columnas disponibles en ejecutados: {list(ejecutados_df.columns)}")
        if len(ejecutados_df) > 0:
            log.info(f"[despacho] DEBUG - Primera fila de ejemplo: {ejecutados_df.iloc[0].to_dict()}")
        
        # Buscar columnas flexiblemente
        cols_norm = {col: _norm_col(col) for col in ejecutados_df.columns}
        
        fecha_col = None
        destino_col = None
        proveedor_col = None
        
        for col, norm_col in cols_norm.items():
            # IGNORAR columnas que contienen "image" o extensiones de archivo
            if "image" in norm_col or any(ext in str(col).lower() for ext in [".jpg", ".png", ".jpeg", "foto", "odometro"]):
                log.debug(f"[despacho] Columna IGNORADA (imagen): '{col}'")
                continue
            
            # Buscar "FECHA DE DESPACHO" (debe contener AMBOS: fecha Y despacho)
            if "fecha" in norm_col and "despacho" in norm_col:
                fecha_col = col
                log.info(f"[despacho] ✓ Columna fecha encontrada: '{col}'")
            elif "destino" in norm_col:
                destino_col = col
                log.info(f"[despacho] ✓ Columna destino encontrada: '{col}'")
            elif "proveedor" in norm_col or "provedor" in norm_col:
                proveedor_col = col
                log.info(f"[despacho] ✓ Columna proveedor encontrada: '{col}'")
        
        if fecha_col and destino_col and proveedor_col:
            log.info(f"[despacho] Procesando ejecutados Lima con columna: '{fecha_col}'")
            
            # Filtrar filas donde la columna de fecha NO contiene rutas de imagen
            # (algunas filas tienen valores incorrectos mezclados)
            def is_valid_date_value(val):
                """Verificar si el valor parece una fecha y no una ruta de imagen."""
                if pd.isna(val) or val == "":
                    return False
                val_str = str(val).lower()
                # Rechazar si contiene indicadores de ruta de imagen (pero NO rechazar '/' que es válido en fechas)
                if any(x in val_str for x in ["image", ".jpg", ".png", ".jpeg", "foto", "odometro", "_images/"]):
                    return False
                # Aceptar si parece una fecha (DD/MM/YYYY o YYYY-MM-DD)
                # Debe tener números y separadores de fecha, y longitud mínima
                has_date_separator = "/" in val_str or "-" in val_str
                has_reasonable_length = 8 <= len(val_str) <= 25
                return has_date_separator and has_reasonable_length
            
            # Crear columna de validación
            ejecutados_df["_is_valid_date"] = ejecutados_df[fecha_col].apply(is_valid_date_value)
            ejecutados_df["_fecha_parsed"] = ejecutados_df[fecha_col].apply(lambda x: _parse_date_flexible(x, tz))
            
            # Filtrar: validez + fecha = hoy + destino = LIMA + proveedor ≠ SUM
            mask_valid = ejecutados_df["_is_valid_date"] == True
            mask_fecha = ejecutados_df["_fecha_parsed"].apply(lambda x: x.date() == today if x else False)
            mask_lima = ejecutados_df[destino_col].astype(str).str.upper().str.contains("LIMA", na=False)
            mask_no_sum = ~ejecutados_df[proveedor_col].astype(str).str.upper().str.contains("SUM", na=False)
            
            ejecutados_lima = len(ejecutados_df[mask_valid & mask_fecha & mask_lima & mask_no_sum])
            log.info(f"[despacho] Filas válidas: {mask_valid.sum()}/{len(ejecutados_df)}, Lima ejecutados: {ejecutados_lima}")
    
    # PLANIFICADOS LIMA
    planif_df = _load_sheet_as_df(SPREADSHEET_ID_DESPACHO, GID_PLANIF_LIMA)
    planificados_lima = 0
    
    if not planif_df.empty:
        cols_norm = {col: _norm_col(col) for col in planif_df.columns}
        
        fecha_col = None
        proveedor_col = None
        
        for col, norm_col in cols_norm.items():
            # IGNORAR columnas que contienen "image" o extensiones de archivo
            if "image" in norm_col or any(ext in str(col).lower() for ext in [".jpg", ".png", ".jpeg", "foto", "odometro"]):
                continue
            
            # Buscar "FECHA DE DESPACHO" (debe contener AMBOS: fecha Y despacho)
            if "fecha" in norm_col and "despacho" in norm_col:
                fecha_col = col
            elif "proveedor" in norm_col or "provedor" in norm_col:
                proveedor_col = col
        
        if fecha_col and proveedor_col:
            # Filtrar: fecha = hoy + proveedor ≠ SUM
            planif_df["_fecha_parsed"] = planif_df[fecha_col].apply(lambda x: _parse_date_flexible(x, tz))
            mask_fecha = planif_df["_fecha_parsed"].apply(lambda x: x.date() == today if x else False)
            mask_no_sum = ~planif_df[proveedor_col].astype(str).str.upper().str.contains("SUM", na=False)
            
            planificados_lima = len(planif_df[mask_fecha & mask_no_sum])
    
    log.info(f"[despacho] Lima: {ejecutados_lima} ejecutados / {planificados_lima} planificados")
    return ejecutados_lima, planificados_lima

def get_despachos_provincia(tz: ZoneInfo) -> tuple[int, int]:
    """
    Calcular ejecutados/planificados para Provincia.
    Returns: (ejecutados, planificados)
    """
    today = datetime.now(tz).date()
    
    # EJECUTADOS PROVINCIA
    ejecutados_df = _load_sheet_as_df(SPREADSHEET_ID_DESPACHO, GID_EJECUTADOS)
    ejecutados_prov = 0
    
    if not ejecutados_df.empty:
        log.info(f"[despacho] Provincia - Usando mismo CSV de ejecutados")
        
        cols_norm = {col: _norm_col(col) for col in ejecutados_df.columns}
        
        fecha_col = None
        destino_col = None
        proveedor_col = None
        
        for col, norm_col in cols_norm.items():
            # IGNORAR columnas que contienen "image" o extensiones de archivo
            if "image" in norm_col or any(ext in str(col).lower() for ext in [".jpg", ".png", ".jpeg", "foto", "odometro"]):
                continue
            
            # Buscar "FECHA DE DESPACHO" (debe contener AMBOS: fecha Y despacho)
            if "fecha" in norm_col and "despacho" in norm_col:
                fecha_col = col
            elif "destino" in norm_col:
                destino_col = col
            elif "proveedor" in norm_col or "provedor" in norm_col:
                proveedor_col = col
        
        if fecha_col and destino_col and proveedor_col:
            log.info(f"[despacho] Procesando ejecutados Provincia con columna: '{fecha_col}'")
            
            # Filtrar filas donde la columna de fecha NO contiene rutas de imagen
            def is_valid_date_value(val):
                """Verificar si el valor parece una fecha y no una ruta de imagen."""
                if pd.isna(val) or val == "":
                    return False
                val_str = str(val).lower()
                # Rechazar si contiene indicadores de ruta de imagen (pero NO rechazar '/' que es válido en fechas)
                if any(x in val_str for x in ["image", ".jpg", ".png", ".jpeg", "foto", "odometro", "_images/"]):
                    return False
                # Aceptar si parece una fecha (DD/MM/YYYY o YYYY-MM-DD)
                # Debe tener números y separadores de fecha, y longitud mínima
                has_date_separator = "/" in val_str or "-" in val_str
                has_reasonable_length = 8 <= len(val_str) <= 25
                return has_date_separator and has_reasonable_length
            
            # Crear columna de validación
            ejecutados_df["_is_valid_date"] = ejecutados_df[fecha_col].apply(is_valid_date_value)
            ejecutados_df["_fecha_parsed"] = ejecutados_df[fecha_col].apply(lambda x: _parse_date_flexible(x, tz))
            
            # Filtrar: validez + fecha = hoy + destino = PROVINCIA + proveedor ≠ SUM
            mask_valid = ejecutados_df["_is_valid_date"] == True
            mask_fecha = ejecutados_df["_fecha_parsed"].apply(lambda x: x.date() == today if x else False)
            mask_prov = ejecutados_df[destino_col].astype(str).str.upper().str.contains("PROVINCIA", na=False)
            mask_no_sum = ~ejecutados_df[proveedor_col].astype(str).str.upper().str.contains("SUM", na=False)
            
            ejecutados_prov = len(ejecutados_df[mask_valid & mask_fecha & mask_prov & mask_no_sum])
            log.info(f"[despacho] Filas válidas: {mask_valid.sum()}/{len(ejecutados_df)}, Provincia ejecutados: {ejecutados_prov}")
    
    # PLANIFICADOS PROVINCIA
    planif_df = _load_sheet_as_df(SPREADSHEET_ID_DESPACHO, GID_PLANIF_PROVINCIA)
    planificados_prov = 0
    
    if not planif_df.empty:
        cols_norm = {col: _norm_col(col) for col in planif_df.columns}
        
        fecha_col = None
        proveedor_col = None
        
        for col, norm_col in cols_norm.items():
            # IGNORAR columnas que contienen "image" o extensiones de archivo
            if "image" in norm_col or any(ext in str(col).lower() for ext in [".jpg", ".png", ".jpeg", "foto", "odometro"]):
                continue
            
            # Buscar "FECHA DE DESPACHO" (debe contener AMBOS: fecha Y despacho)
            if "fecha" in norm_col and "despacho" in norm_col:
                fecha_col = col
            elif "proveedor" in norm_col or "provedor" in norm_col:
                proveedor_col = col
        
        if fecha_col and proveedor_col:
            # Filtrar: fecha = hoy + proveedor ≠ SUM
            planif_df["_fecha_parsed"] = planif_df[fecha_col].apply(lambda x: _parse_date_flexible(x, tz))
            mask_fecha = planif_df["_fecha_parsed"].apply(lambda x: x.date() == today if x else False)
            mask_no_sum = ~planif_df[proveedor_col].astype(str).str.upper().str.contains("SUM", na=False)
            
            planificados_prov = len(planif_df[mask_fecha & mask_no_sum])
    
    log.info(f"[despacho] Provincia: {ejecutados_prov} ejecutados / {planificados_prov} planificados")
    return ejecutados_prov, planificados_prov

def get_despachos_kevin(tz: ZoneInfo) -> tuple[int, int]:
    """
    Calcular ejecutados/planificados para Lista Kevin.
    Returns: (ejecutados, planificados)
    """
    today = datetime.now(tz).date()
    
    kevin_df = _load_sheet_as_df(SPREADSHEET_ID_KEVIN, GID_LISTA_KEVIN)
    ejecutados_kevin = 0
    planificados_kevin = 0
    
    if not kevin_df.empty:
        cols_norm = {col: _norm_col(col) for col in kevin_df.columns}
        
        fecha_col = None
        cliente_col = None
        
        for col, norm_col in cols_norm.items():
            if "fecha" in norm_col and "despacho" not in norm_col:  # FECHA, no FECHA DE DESPACHO
                fecha_col = col
            elif "clientefinal" in norm_col or "cliente" in norm_col:
                cliente_col = col
        
        if fecha_col and cliente_col:
            log.info(f"[despacho] Kevin - Columnas encontradas: fecha='{fecha_col}', cliente='{cliente_col}'")
            
            # Parse fechas
            kevin_df["_fecha_parsed"] = kevin_df[fecha_col].apply(lambda x: _parse_date_flexible(x, tz))
            
            # Filtros base: fecha = hoy + cliente = EUROSHOP o REVOSHOP
            mask_fecha = kevin_df["_fecha_parsed"].apply(lambda x: x.date() == today if x else False)
            
            # Validar que la columna de cliente tiene valores antes de aplicar .str
            cliente_series = kevin_df[cliente_col]
            if cliente_series is not None and hasattr(cliente_series, 'astype'):
                mask_euro = cliente_series.astype(str).str.upper().str.contains("EUROSHOP", na=False)
                mask_revo = cliente_series.astype(str).str.upper().str.contains("REVOSHOP", na=False)
                mask_cliente = mask_euro | mask_revo
                
                # PLANIFICADOS: solo los filtros base
                planificados_kevin = len(kevin_df[mask_fecha & mask_cliente])
                
                # EJECUTADOS: filtros base + columna J = "LISTO PARA TRASLADO"
                if len(kevin_df.columns) > 9:  # Columna J es índice 9
                    # Usar iloc para acceder por posición (más seguro que por nombre)
                    col_j_series = kevin_df.iloc[:, 9]  # Columna J (índice 9)
                    if col_j_series is not None:
                        mask_listo = col_j_series.astype(str).str.upper().str.contains("LISTO PARA TRASLADO", na=False)
                        ejecutados_kevin = len(kevin_df[mask_fecha & mask_cliente & mask_listo])
            else:
                log.warning(f"[despacho] Kevin - No se pudo procesar columna cliente: {cliente_col}")
        else:
            log.warning(f"[despacho] Kevin - No se encontraron columnas requeridas (fecha={fecha_col}, cliente={cliente_col})")
    
    log.info(f"[despacho] Kevin: {ejecutados_kevin} ejecutados / {planificados_kevin} planificados")
    return ejecutados_kevin, planificados_kevin

def get_despachos_data(tz: ZoneInfo) -> dict:
    """
    Obtener todos los datos de despachos.
    Returns: dict con estructura para la tabla
    
    Nota: Si una sección falla, devuelve 0 solo para esa sección,
    manteniendo los datos válidos de las otras secciones.
    """
    # Valores por defecto
    lima_ej, lima_pl = 0, 0
    prov_ej, prov_pl = 0, 0
    kevin_ej, kevin_pl = 0, 0
    
    # Obtener Lima (con manejo de error individual)
    try:
        lima_ej, lima_pl = get_despachos_lima(tz)
    except Exception as e:
        log.error(f"[despacho] Error obteniendo datos de LIMA: {e}", exc_info=True)
    
    # Obtener Provincia (con manejo de error individual)
    try:
        prov_ej, prov_pl = get_despachos_provincia(tz)
    except Exception as e:
        log.error(f"[despacho] Error obteniendo datos de PROVINCIA: {e}", exc_info=True)
    
    # Obtener Kevin (con manejo de error individual)
    try:
        kevin_ej, kevin_pl = get_despachos_kevin(tz)
    except Exception as e:
        log.error(f"[despacho] Error obteniendo datos de KEVIN: {e}", exc_info=True)
    
    # Calcular totales con los valores que sí se obtuvieron
    total_ej = lima_ej + prov_ej + kevin_ej
    total_pl = lima_pl + prov_pl + kevin_pl
    
    log.info(f"[despacho] Resumen final - Total: {total_ej}/{total_pl} | Lima: {lima_ej}/{lima_pl} | Provincia: {prov_ej}/{prov_pl} | Kevin: {kevin_ej}/{kevin_pl}")
    
    return {
        "lima": {"ejecutados": lima_ej, "planificados": lima_pl},
        "provincia": {"ejecutados": prov_ej, "planificados": prov_pl},
        "kevin": {"ejecutados": kevin_ej, "planificados": kevin_pl},
        "total": total_ej
    }