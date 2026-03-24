"""
Servicio para sincronización de Stock y Entregas VARI.

1. Sube ubicación al sheet de Stock (desde B2, sin headers)
2. Actualiza ADMIN en sheet de Stock (B3=último intento, B4=último éxito)
3. Descarga y filtra Entregas VARI (últimos 2 meses)
4. Sube a ENTREGAS_VARI_AUTO (desde A2, sin headers)
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
import time

log = logging.getLogger("stock_entregas")


def upload_ubicacion_to_stock(ubicacion_path: Path | None, tz: ZoneInfo) -> bool:
    """
    Sube el reporte de ubicación al sheet de Stock.
    - Hoja: UBICACION ESUM
    - Desde B2 (columna A queda vacía para array formula)
    - Sin headers (solo datos)
    - Actualiza ADMIN: B3=último intento, B4=último éxito
    
    Args:
        ubicacion_path: Ruta al archivo de ubicación
        tz: Zona horaria
        
    Returns:
        True si fue exitoso
    """
    from app.src.utils.sheets_service import (
        get_client, 
        SPREADSHEET_ID_STOCK, 
        SHEET_STOCK_UBICACION_TAB,
        SHEET_STOCK_ADMIN_TAB
    )
    from app.src.dashboard.common import read_any_table, recover_header
    
    now = datetime.now(tz)
    timestamp_str = now.strftime('%Y-%m-%d %H:%M:%S')
    
    # Actualizar Health=FORCED_RUNNING y último intento en ADMIN
    try:
        client = get_client()
        spreadsheet = client.open_by_key(SPREADSHEET_ID_STOCK)
        
        try:
            ws_admin = spreadsheet.worksheet(SHEET_STOCK_ADMIN_TAB)
            ws_admin.update_acell('B2', 'FORCED_RUNNING')  # Health
            ws_admin.update_acell('B3', timestamp_str)     # Último intento
            log.info(f"[stock] ✓ ADMIN actualizado: FORCED_RUNNING, {timestamp_str}")
        except Exception as e:
            log.warning(f"[stock] ⚠️ No se pudo actualizar ADMIN: {e}")
    except Exception as e:
        log.error(f"[stock] ✗ Error conectando a sheet de Stock: {e}")
        return False
    
    if not ubicacion_path or not ubicacion_path.exists():
        log.warning("[stock] No hay archivo de ubicación para subir")
        return False
    
    try:
        log.info(f"[stock] Preparando datos de ubicación para sheet de Stock...")
        
        # Leer datos
        df = read_any_table(ubicacion_path)
        df = recover_header(df)
        
        total_rows = len(df)
        log.info(f"[stock] Ubicación tiene {total_rows:,} registros originales")
        
        # === SELECCIONAR SOLO COLUMNAS ESPECÍFICAS EN ORDEN ===
        # Orden destino: B=VIN, C=COLOR, D=FECHA PLANIFICADA, E=FECHA DE INGRESO A FLUJO, 
        #                F=DÍAS TRANSCURRIDOS, G=MODELO, H=MARCA, I=PROCESO
        columnas_requeridas = ['VIN', 'COLOR', 'FECHA PLANIFICADA', 'FECHA DE INGRESO A FLUJO', 
                               'DÍAS TRANSCURRIDOS', 'MODELO', 'MARCA', 'PROCESO']
        
        # Buscar columnas (case-insensitive y con variaciones)
        columnas_encontradas = []
        for col_req in columnas_requeridas:
            encontrada = None
            for col_df in df.columns:
                col_df_upper = str(col_df).upper().strip()
                col_req_upper = col_req.upper().strip()
                if col_df_upper == col_req_upper or col_req_upper in col_df_upper:
                    encontrada = col_df
                    break
            if encontrada:
                columnas_encontradas.append(encontrada)
            else:
                log.warning(f"[stock] ⚠️ Columna '{col_req}' no encontrada en ubicación")
                columnas_encontradas.append(None)
        
        # Filtrar solo columnas encontradas
        columnas_validas = [c for c in columnas_encontradas if c is not None]
        if not columnas_validas:
            log.error("[stock] ✗ No se encontraron columnas requeridas")
            return False
        
        # Crear DataFrame con solo las columnas seleccionadas (en orden)
        df_filtrado = df[[c for c in columnas_encontradas if c is not None]].copy()
        
        # Rellenar columnas faltantes con vacío
        for i, col in enumerate(columnas_encontradas):
            if col is None:
                df_filtrado.insert(i, f'_EMPTY_{i}', '')
        
        log.info(f"[stock] Columnas seleccionadas: {columnas_validas}")
        
        # Obtener o crear hoja
        try:
            ws_ubicacion = spreadsheet.worksheet(SHEET_STOCK_UBICACION_TAB)
        except:
            ws_ubicacion = spreadsheet.add_worksheet(SHEET_STOCK_UBICACION_TAB, rows=30000, cols=30)
            log.info(f"[stock] Hoja '{SHEET_STOCK_UBICACION_TAB}' creada")
        
        # Preparar datos (sin headers, solo valores)
        data_values = df_filtrado.fillna('').astype(str).values.tolist()
        
        # Solo 8 columnas (B a I)
        num_cols = 8
        
        # Usar batch_update para eficiencia
        batch_requests = []
        
        # Request para limpiar datos existentes desde B2 hasta I
        batch_requests.append({
            "updateCells": {
                "range": {
                    "sheetId": ws_ubicacion.id,
                    "startRowIndex": 1,  # Fila 2 (0-indexed)
                    "startColumnIndex": 1,  # Columna B (0-indexed)
                    "endColumnIndex": 1 + num_cols  # Hasta columna H (índice 8)
                },
                "fields": "userEnteredValue"
            }
        })
        
        # Construir filas de datos
        data_rows = []
        for row in data_values:
            # Asegurar que solo tomamos 7 columnas
            row_limited = row[:num_cols]
            cells = [{"userEnteredValue": {"stringValue": str(cell)}} for cell in row_limited]
            data_rows.append({"values": cells})
        
        # Request para subir datos desde B2
        batch_requests.append({
            "updateCells": {
                "range": {
                    "sheetId": ws_ubicacion.id,
                    "startRowIndex": 1,  # Fila 2 (0-indexed)
                    "startColumnIndex": 1  # Columna B (0-indexed)
                },
                "rows": data_rows,
                "fields": "userEnteredValue"
            }
        })
        
        # Ejecutar batch
        log.info(f"[stock] 🚀 Subiendo {total_rows:,} registros a '{SHEET_STOCK_UBICACION_TAB}'...")
        spreadsheet.batch_update({"requests": batch_requests})
        log.info(f"[stock] ✅ Ubicación subida exitosamente a sheet de Stock")
        
        # Actualizar Health=OK y último éxito en ADMIN
        try:
            ws_admin = spreadsheet.worksheet(SHEET_STOCK_ADMIN_TAB)
            ws_admin.update_acell('B2', 'OK')              # Health
            ws_admin.update_acell('B4', timestamp_str)     # Último éxito
            log.info(f"[stock] ✓ ADMIN actualizado: OK, {timestamp_str}")
        except Exception as e:
            log.warning(f"[stock] ⚠️ No se pudo actualizar ADMIN: {e}")
        
        return True
        
    except Exception as e:
        log.error(f"[stock] ✗ Error subiendo ubicación a Stock: {e}")
        return False


def run_entregas_vari_sync(tz: ZoneInfo) -> bool:
    """
    Descarga Entregas VARI desde sheet origen, filtra últimos 2 meses,
    y sube a sheet destino.
    
    1. Descarga hoja "Unidades solicitadas"
    2. Filtra por columna L (FECHA SOLICITUD VARI) <= 2 meses atrás
    3. Sube a ENTREGAS_VARI_AUTO desde A2 (sin headers)
    4. Actualiza ADMIN: B3=último intento, B4=último éxito
    
    Args:
        tz: Zona horaria
        
    Returns:
        True si fue exitoso
    """
    from app.src.utils.sheets_service import (
        get_client,
        SPREADSHEET_ID_ENTREGAS_ORIGEN,
        SHEET_ENTREGAS_ORIGEN_TAB,
        ENTREGAS_MESES_ATRAS,
        SPREADSHEET_ID_ENTREGAS_DESTINO,
        SHEET_ENTREGAS_DESTINO_TAB,
        SHEET_ENTREGAS_ADMIN_TAB
    )
    
    log.info("[entregas] === Iniciando sincronización de Entregas VARI ===")
    
    now = datetime.now(tz)
    timestamp_str = now.strftime('%Y-%m-%d %H:%M:%S')
    
    # Actualizar Health=FORCED_RUNNING y último intento en ADMIN
    try:
        client = get_client()
        spreadsheet_destino = client.open_by_key(SPREADSHEET_ID_ENTREGAS_DESTINO)
        
        try:
            ws_admin = spreadsheet_destino.worksheet(SHEET_ENTREGAS_ADMIN_TAB)
            ws_admin.update_acell('B2', 'FORCED_RUNNING')  # Health
            ws_admin.update_acell('B3', timestamp_str)     # Último intento
            log.info(f"[entregas] ✓ ADMIN actualizado: FORCED_RUNNING, {timestamp_str}")
        except Exception as e:
            log.warning(f"[entregas] ⚠️ No se pudo actualizar ADMIN: {e}")
    except Exception as e:
        log.error(f"[entregas] ✗ Error conectando a sheet de Entregas: {e}")
        return False
    
    try:
        # === PASO 1: Descargar datos origen via CSV export ===
        log.info(f"[entregas] Descargando hoja '{SHEET_ENTREGAS_ORIGEN_TAB}' via CSV export...")
        
        import requests
        import io
        
        # GID de la hoja "Unidades solicitadas" = 31100026
        gid = "31100026"
        csv_url = f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID_ENTREGAS_ORIGEN}/export?format=csv&gid={gid}"
        
        response = requests.get(csv_url, timeout=120)
        response.raise_for_status()
        
        # Leer CSV a DataFrame
        df_origen = pd.read_csv(io.StringIO(response.text))
        
        if df_origen.empty:
            log.warning("[entregas] Hoja origen vacía o sin datos")
            return False
        
        headers = df_origen.columns.tolist()
        log.info(f"[entregas] Descargados {len(df_origen):,} registros via CSV")
        
        # === PASO 2: Filtrar por fecha ===
        # Buscar columna "FECHA SOLICITUD VARI"
        fecha_col = None
        for col in df_origen.columns:
            if "FECHA SOLICITUD VARI" in str(col).upper():
                fecha_col = col
                break
        
        if fecha_col is None:
            # Intentar columna L (índice 11)
            if len(df_origen.columns) > 11:
                fecha_col = df_origen.columns[11]
                log.warning(f"[entregas] No se encontró header 'FECHA SOLICITUD VARI', usando columna índice 11: '{fecha_col}'")
            else:
                log.error("[entregas] ✗ No se puede determinar columna de fecha")
                return False
        else:
            log.info(f"[entregas] Columna 'FECHA SOLICITUD VARI' encontrada: '{fecha_col}'")
        
        # Calcular fecha límite (2 meses atrás)
        now = datetime.now(tz)
        fecha_limite = now - timedelta(days=ENTREGAS_MESES_ATRAS * 30)
        log.info(f"[entregas] Filtrando registros desde {fecha_limite.strftime('%d/%m/%Y')}")
        
        # Convertir columna de fecha a datetime
        def parse_fecha(fecha_str):
            if pd.isna(fecha_str) or not str(fecha_str).strip():
                return None
            try:
                return datetime.strptime(str(fecha_str).strip(), '%d/%m/%Y')
            except ValueError:
                return None
        
        df_origen['_fecha_parsed'] = df_origen[fecha_col].apply(parse_fecha)
        
        # Filtrar por fecha
        df_filtrado = df_origen[df_origen['_fecha_parsed'].notna() & 
                                (df_origen['_fecha_parsed'] >= fecha_limite.replace(tzinfo=None))].copy()
        
        # Eliminar columna temporal
        df_filtrado = df_filtrado.drop(columns=['_fecha_parsed'])
        
        log.info(f"[entregas] {len(df_filtrado):,} registros después del filtro de fecha")
        
        if df_filtrado.empty:
            log.warning("[entregas] No hay registros después del filtro")
            return True  # No es error, simplemente no hay datos
        
        # === PASO 3: Subir a destino ===
        log.info(f"[entregas] Subiendo a '{SHEET_ENTREGAS_DESTINO_TAB}'...")
        
        # Reusar spreadsheet_destino que ya abrimos para ADMIN
        try:
            ws_destino = spreadsheet_destino.worksheet(SHEET_ENTREGAS_DESTINO_TAB)
        except:
            ws_destino = spreadsheet_destino.add_worksheet(SHEET_ENTREGAS_DESTINO_TAB, rows=30000, cols=30)
            log.info(f"[entregas] Hoja '{SHEET_ENTREGAS_DESTINO_TAB}' creada")
        
        # Preparar batch requests
        num_cols = len(df_filtrado.columns)
        batch_requests = []
        
        # Limpiar desde A2 hacia abajo (fila 1 tiene headers manuales)
        batch_requests.append({
            "updateCells": {
                "range": {
                    "sheetId": ws_destino.id,
                    "startRowIndex": 1,  # Fila 2 (0-indexed)
                    "startColumnIndex": 0,  # Columna A
                    "endColumnIndex": num_cols
                },
                "fields": "userEnteredValue"
            }
        })
        
        # Convertir DataFrame a lista de listas
        data_values = df_filtrado.fillna('').astype(str).values.tolist()
        
        # Construir filas de datos
        data_rows_batch = []
        for row in data_values:
            cells = [{"userEnteredValue": {"stringValue": str(cell)}} for cell in row]
            data_rows_batch.append({"values": cells})
        
        # Subir datos desde A2
        batch_requests.append({
            "updateCells": {
                "range": {
                    "sheetId": ws_destino.id,
                    "startRowIndex": 1,  # Fila 2 (0-indexed)
                    "startColumnIndex": 0  # Columna A
                },
                "rows": data_rows_batch,
                "fields": "userEnteredValue"
            }
        })
        
        # Ejecutar batch
        log.info(f"[entregas] 🚀 Subiendo {len(df_filtrado):,} registros...")
        spreadsheet_destino.batch_update({"requests": batch_requests})
        log.info(f"[entregas] ✅ Entregas VARI sincronizadas exitosamente")
        
        # Actualizar Health=OK y último éxito en ADMIN
        try:
            ws_admin = spreadsheet_destino.worksheet(SHEET_ENTREGAS_ADMIN_TAB)
            ws_admin.update_acell('B2', 'OK')              # Health
            ws_admin.update_acell('B4', timestamp_str)     # Último éxito
            log.info(f"[entregas] ✓ ADMIN actualizado: OK, {timestamp_str}")
        except Exception as e:
            log.warning(f"[entregas] ⚠️ No se pudo actualizar ADMIN: {e}")
        
        return True
        
    except Exception as e:
        log.error(f"[entregas] ✗ Error en sincronización de Entregas VARI: {e}", exc_info=True)
        return False


def run_stock_entregas_cycle(ubicacion_path: Path | None, tz: ZoneInfo):
    """
    Ejecuta el ciclo completo de Stock y Entregas VARI.
    
    1. Sube ubicación a sheet de Stock
    2. Espera cooldown (60 segundos por defecto)
    3. Sincroniza Entregas VARI
    
    Args:
        ubicacion_path: Ruta al archivo de ubicación
        tz: Zona horaria
    """
    from app.src.utils.sheets_service import ENTREGAS_COOLDOWN_SECONDS
    
    log.info("[stock_entregas] === Iniciando ciclo de Stock y Entregas ===")
    
    # === PASO 1: Subir ubicación a Stock ===
    try:
        upload_ubicacion_to_stock(ubicacion_path, tz)
    except Exception as e:
        log.error(f"[stock_entregas] Error subiendo ubicación a Stock: {e}")
    
    # === PASO 2: Cooldown ===
    log.info(f"[stock_entregas] ⏳ Esperando {ENTREGAS_COOLDOWN_SECONDS} segundos (cooldown API)...")
    time.sleep(ENTREGAS_COOLDOWN_SECONDS)
    
    # === PASO 3: Sincronizar Entregas VARI ===
    try:
        run_entregas_vari_sync(tz)
    except Exception as e:
        log.error(f"[stock_entregas] Error sincronizando Entregas VARI: {e}")
    
    log.info("[stock_entregas] === Ciclo de Stock y Entregas completado ===")
