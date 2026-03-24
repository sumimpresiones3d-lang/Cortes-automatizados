# utils/sheets_service.py
"""
Go# Definición de tablas y sus rangos (filas aproximadas)
TABLES = {
    "bloque1": {"name": "[*] Bloque 1: Resumen + Paños", "max_writes": 18},
    "cortes": {"name": "[>] Producción por Corte", "max_writes": 15},
    "planificacion": {"name": "[+] Planificación", "max_writes": 20},
    "despachos_entregas": {"name": "[#] Despachos y Entregas", "max_writes": 15},
    "productividad": {"name": "[^] Productividad del Día", "max_writes": 15},
}ets integration INCREMENTAL para Dashboard SUM Vehículos.
Actualiza UNA tabla por minuto para respetar límites de API (60 write requests/min).
"""
from __future__ import annotations

import logging
from typing import Dict, Any, Optional
from zoneinfo import ZoneInfo
from datetime import datetime
import gspread
from oauth2client.service_account import ServiceAccountCredentials
import pandas as pd
import os

log = logging.getLogger("sheets_service")

# Configuración del Sheet Principal
SPREADSHEET_ID = "15nEl-SJ1K6WqgPZikTLwQVaahTTEErZw_V13aLtBB9E"
WORKSHEET_NAME = "DASHBOARD"

# Sheet de Reprocesos (AppSheet) - duplica datos de renovación
SPREADSHEET_ID_REPROCESOS = "1Gc68Jsqag-wK6xaV_KB98Ax5rHo5c2nLuzCmDsZRsIc"

# Sheet de Stock (tercer sheet para ubicación)
SPREADSHEET_ID_STOCK = os.getenv("GOOGLE_SHEET_ID_STOCK", "17SwdRJCZpzKapM1TstuR9rtz-ZrgYa4vTQ5p0yfDxgU")
SHEET_STOCK_UBICACION_TAB = os.getenv("GOOGLE_SHEET_STOCK_UBICACION_TAB", "UBICACION ESUM")
SHEET_STOCK_ADMIN_TAB = os.getenv("GOOGLE_SHEET_STOCK_ADMIN_TAB", "ADMIN")

# Entregas VARI - Origen
SPREADSHEET_ID_ENTREGAS_ORIGEN = os.getenv("GOOGLE_SHEET_ID_ENTREGAS_ORIGEN", "17CmqG1qglz2E4n5P9VKQc9R6m5RC4XAqpEAoeLpaLXg")
SHEET_ENTREGAS_ORIGEN_TAB = os.getenv("GOOGLE_SHEET_ENTREGAS_ORIGEN_TAB", "Unidades solicitadas")
ENTREGAS_MESES_ATRAS = int(os.getenv("GOOGLE_SHEET_ENTREGAS_MESES_ATRAS", "3"))

# Entregas VARI - Destino
SPREADSHEET_ID_ENTREGAS_DESTINO = os.getenv("GOOGLE_SHEET_ID_ENTREGAS_DESTINO", "1Mw60WyRLuQJk_vyADni6dhdTIM4aAxgzuXcfREixgaU")
SHEET_ENTREGAS_DESTINO_TAB = os.getenv("GOOGLE_SHEET_ENTREGAS_DESTINO_TAB", "ENTREGAS_VARI_AUTO")
SHEET_ENTREGAS_ADMIN_TAB = os.getenv("GOOGLE_SHEET_ENTREGAS_ADMIN_TAB", "ADMIN")

# Cooldown antes de entregas (segundos)
ENTREGAS_COOLDOWN_SECONDS = int(os.getenv("ENTREGAS_COOLDOWN_SECONDS", "60"))

# Colores profesionales
COLORS = {
    "header": {"red": 0.26, "green": 0.52, "blue": 0.96},  # Azul profesional
    "subheader": {"red": 0.4, "green": 0.65, "blue": 0.98},  # Azul claro
    "success": {"red": 0.72, "green": 0.88, "blue": 0.8},    # Verde suave
    "warning": {"red": 1.0, "green": 0.95, "blue": 0.8},     # Amarillo suave
    "danger": {"red": 0.96, "green": 0.8, "blue": 0.8},      # Rojo suave
    "white": {"red": 1.0, "green": 1.0, "blue": 1.0},
    "light_gray": {"red": 0.95, "green": 0.95, "blue": 0.95},
    "status_ok": {"red": 0.85, "green": 0.92, "blue": 0.83},  # Verde muy claro
    "status_pending": {"red": 0.98, "green": 0.98, "blue": 0.82},  # Amarillo muy claro
}

# Definición de tablas y sus rangos (filas aproximadas)
TABLES = {
    "bloque1": {"name": "◈ Bloque 1: Resumen + Paños", "max_writes": 18},
    "cortes": {"name": "◈ Producción por Corte", "max_writes": 15},
    "planificacion": {"name": "◈ Planificación", "max_writes": 20},
    "despachos_entregas": {"name": "◈ Despachos y Entregas", "max_writes": 15},
    "productividad": {"name": "◈ Productividad del Día", "max_writes": 15},
}


def get_client(credentials_file: str = "sa.json"):
    """
    Obtener cliente autenticado de gspread.
    
    Args:
        credentials_file: Ruta al archivo de credenciales
    
    Returns:
        Cliente gspread autenticado
    """
    scope = [
        "https://spreadsheets.google.com/feeds",
        "https://www.googleapis.com/auth/drive"
    ]
    creds = ServiceAccountCredentials.from_json_keyfile_name(credentials_file, scope)
    return gspread.authorize(creds)

# Orden de actualización: 5 bloques (despachos y entregas juntos, productividad al final)
TABLE_ORDER = ["bloque1", "cortes", "planificacion", "despachos_entregas", "productividad"]


class BatchSheetWriter:
    """
    Wrapper que captura operaciones de escritura y las ejecuta en batch.
    Reemplaza ws.update(), ws.format(), ws.merge_cells() por operaciones diferidas.
    """
    def __init__(self, worksheet, sheet_id):
        self.worksheet = worksheet
        self.sheet_id = sheet_id
        self.requests = []
        self.data_cache = {}  # {range_a1: data}
        
    def update(self, range_a1: str, values: list, value_input_option: str = "RAW"):
        """Capturar update para ejecutar después en batch"""
        self.data_cache[range_a1] = values
        
    def format(self, range_a1: str, format_dict: dict):
        """Capturar formato para ejecutar después en batch"""
        # Convertir rango A1 a indices
        range_parts = self._parse_a1_range(range_a1)
        if not range_parts:
            return
            
        self.requests.append({
            "repeatCell": {
                "range": {
                    "sheetId": self.sheet_id,
                    **range_parts
                },
                "cell": {
                    "userEnteredFormat": format_dict
                },
                "fields": "userEnteredFormat"
            }
        })
    
    def merge_cells(self, range_a1: str):
        """Capturar merge para ejecutar después en batch"""
        range_parts = self._parse_a1_range(range_a1)
        if not range_parts:
            return
            
        self.requests.append({
            "mergeCells": {
                "range": {
                    "sheetId": self.sheet_id,
                    **range_parts
                },
                "mergeType": "MERGE_ALL"
            }
        })
    
    def _parse_a1_range(self, range_a1: str) -> dict:
        """Convertir rango A1 (ej: 'A1:B5') a índices de API"""
        import re
        match = re.match(r'([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?', range_a1)
        if not match:
            return {}
        
        start_col, start_row, end_col, end_row = match.groups()
        
        # Convertir letras de columna a índice (A=0, B=1, etc.)
        def col_to_index(col):
            result = 0
            for char in col:
                result = result * 26 + (ord(char) - ord('A') + 1)
            return result - 1
        
        start_col_idx = col_to_index(start_col)
        start_row_idx = int(start_row) - 1
        
        if end_col and end_row:
            end_col_idx = col_to_index(end_col) + 1
            end_row_idx = int(end_row)
        else:
            end_col_idx = start_col_idx + 1
            end_row_idx = start_row_idx + 1
        
        return {
            "startRowIndex": start_row_idx,
            "endRowIndex": end_row_idx,
            "startColumnIndex": start_col_idx,
            "endColumnIndex": end_col_idx
        }
    
    def batch_clear(self, ranges: list):
        """Limpiar rangos"""
        pass  # Ya limpiamos la hoja completa
    
    @property
    def id(self):
        return self.sheet_id
    
    @property
    def spreadsheet(self):
        return self.worksheet.spreadsheet
    
    def execute_batch(self):
        """Ejecutar todas las operaciones acumuladas en una sola llamada"""
        all_requests = []
        
        # 1. Subir todos los datos primero
        for range_a1, values in self.data_cache.items():
            range_parts = self._parse_a1_range(range_a1)
            if not range_parts:
                continue
                
            # Convertir valores a formato API
            rows_data = []
            for row in values:
                cells = []
                for cell_value in row:
                    # Manejar diferentes tipos de valores
                    if cell_value is None or cell_value == "":
                        cells.append({"userEnteredValue": {"stringValue": ""}})
                    elif isinstance(cell_value, bool):
                        cells.append({"userEnteredValue": {"boolValue": cell_value}})
                    elif isinstance(cell_value, int):
                        cells.append({"userEnteredValue": {"numberValue": float(cell_value)}})
                    elif isinstance(cell_value, float):
                        cells.append({"userEnteredValue": {"numberValue": cell_value}})
                    else:
                        # Convertir todo lo demás a string
                        cells.append({"userEnteredValue": {"stringValue": str(cell_value)}})
                rows_data.append({"values": cells})
            
            all_requests.append({
                "updateCells": {
                    "range": {
                        "sheetId": self.sheet_id,
                        **range_parts
                    },
                    "rows": rows_data,
                    "fields": "userEnteredValue"
                }
            })
        
        # 2. Agregar formatos y merges
        all_requests.extend(self.requests)
        
        return all_requests


def update_dashboard_incremental(
    metrics: Dict[str, Any],
    tz: ZoneInfo,
    credentials_file: str = "sa.json",
    force_table: Optional[str] = None
) -> str:
    """
    Actualizar TODO el dashboard en UNA SOLA operación batch.
    
    Usa un BatchSheetWriter que captura todas las operaciones (update, format, merge)
    y las ejecuta todas juntas en una sola llamada batch_update().
    
    Args:
        metrics: Diccionario con todas las métricas y DataFrames
        tz: Zona horaria para timestamps
        credentials_file: Ruta al archivo de credenciales de Service Account
        force_table: (Obsoleto, se mantiene por compatibilidad)
        
    Returns:
        str: "complete" indicando actualización completa
    """
    try:
        log.info("[sheets] Iniciando actualización COMPLETA del dashboard en modo BATCH...")
        
        # Autenticación
        scope = [
            "https://spreadsheets.google.com/feeds",
            "https://www.googleapis.com/auth/drive"
        ]
        creds = ServiceAccountCredentials.from_json_keyfile_name(credentials_file, scope)
        client = gspread.authorize(creds)
        
        # Abrir worksheet
        spreadsheet = client.open_by_key(SPREADSHEET_ID)
        ws_real = spreadsheet.worksheet(WORKSHEET_NAME)
        
        # Crear wrapper batch que captura operaciones
        log.info("[sheets] Preparando operaciones batch...")
        batch_writer = BatchSheetWriter(ws_real, ws_real.id)
        
        # Ejecutar TODAS las funciones de escritura con el wrapper
        # Estas funciones escribirán a batch_writer en lugar de directamente al sheet
        current_row = 1
        
        # 1. Bloque 1: Header + Resumen + Paños
        log.info("[sheets]   - Preparando Bloque 1 (Header + Resumen + Paños)...")
        _write_bloque1_resumen_panos(batch_writer, current_row, metrics, tz)
        current_row = 21
        
        # 2. Producción por Corte
        log.info("[sheets]   - Preparando Producción por Corte...")
        _write_cortes(batch_writer, current_row, metrics, tz)
        current_row = 41
        
        # 3. Planificación
        log.info("[sheets]   - Preparando Planificación...")
        _write_planificacion(batch_writer, current_row, metrics, tz)
        current_row = 63
        
        # 4. Despachos y Entregas
        log.info("[sheets]   - Preparando Despachos y Entregas...")
        _write_despachos_y_entregas(batch_writer, current_row, metrics, tz)
        current_row = 78
        
        # 5. Productividad
        log.info("[sheets]   - Preparando Productividad...")
        _write_productividad(batch_writer, current_row, metrics, tz)
        
        # Obtener todas las requests acumuladas
        all_requests = batch_writer.execute_batch()
        
        # PASO 1: Deshacer TODOS los merges existentes primero (evita conflictos)
        # Obtener información de la hoja para encontrar merges
        try:
            sheet_metadata = spreadsheet.fetch_sheet_metadata()
            merges_to_unmerge = []
            for sheet in sheet_metadata.get('sheets', []):
                if sheet['properties']['sheetId'] == ws_real.id:
                    merges = sheet.get('merges', [])
                    for merge in merges:
                        merges_to_unmerge.append({
                            "unmergeCells": {
                                "range": {
                                    "sheetId": ws_real.id,
                                    "startRowIndex": merge.get('startRowIndex', 0),
                                    "endRowIndex": merge.get('endRowIndex', 1),
                                    "startColumnIndex": merge.get('startColumnIndex', 0),
                                    "endColumnIndex": merge.get('endColumnIndex', 1)
                                }
                            }
                        })
            
            # Insertar unmerges al inicio si hay alguno
            if merges_to_unmerge:
                log.info(f"[sheets] Deshaciendo {len(merges_to_unmerge)} merges existentes...")
                all_requests = merges_to_unmerge + all_requests
        except Exception as unmerge_error:
            log.warning(f"[sheets] No se pudieron obtener merges existentes (continuando): {unmerge_error}")
        
        # PASO 2: Limpiar contenido y formato de la hoja
        all_requests.insert(0, {
            "updateCells": {
                "range": {
                    "sheetId": ws_real.id
                },
                "fields": "userEnteredValue,userEnteredFormat"
            }
        })
        
        # PASO 3: Agregar ajustes de ancho de columnas
        for i in range(14):  # A-N
            all_requests.append({
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": ws_real.id,
                        "dimension": "COLUMNS",
                        "startIndex": i,
                        "endIndex": i + 1
                    },
                    "properties": {
                        "pixelSize": 120 if i < 2 else 100
                    },
                    "fields": "pixelSize"
                }
            })
        
        # PASO 4: EJECUTAR TODO EN UNA SOLA LLAMADA
        log.info(f"[sheets]  Ejecutando UNA SOLA batch_update con {len(all_requests)} operaciones...")
        spreadsheet.batch_update({"requests": all_requests})
        
        log.info("[sheets] Dashboard actualizado completamente en UNA SOLA operación batch")
        return "complete"
        
    except Exception as e:
        log.error(f"[sheets] ✗ Error en actualización del dashboard: {e}", exc_info=True)
        raise

def reset_sync_table_to_start(credentials_file: str = "sa.json") -> None:
    """
    Resetear la tabla de sincronización para iniciar desde la TABLA 1.
    Esta función se llama cuando:
    1. Hay nuevas métricas (set_metrics_cache)
    2. Hay un error y queremos reintentar el ciclo completo
    
    Marca todas las tablas como "Pendiente" para que el ciclo comience desde el principio.
    """
    try:
        log.info("[sheets]  Reseteando tabla de sincronización a estado inicial...")
        
        # Autenticación
        scope = [
            "https://spreadsheets.google.com/feeds",
            "https://www.googleapis.com/auth/drive"
        ]
        creds = ServiceAccountCredentials.from_json_keyfile_name(credentials_file, scope)
        client = gspread.authorize(creds)
        
        # Abrir worksheet
        spreadsheet = client.open_by_key(SPREADSHEET_ID)
        ws = spreadsheet.worksheet(WORKSHEET_NAME)
        
        # Ubicación de la tabla de estado: P21:S30
        status_start_row = 21
        header_row = status_start_row + 2  # P23
        
        # Resetear cada tabla a "Pendiente"
        for i, table in enumerate(TABLE_ORDER):
            row = header_row + 1 + i
            table_info = TABLES[table]
            
            ws.update(f"P{row}:S{row}", [[
                table_info["name"],
                "[...] Pendiente",
                "Pendiente",
                ""
            ]])
            ws.format(f"P{row}:S{row}", {
                "backgroundColor": COLORS["status_pending"],
                "textFormat": {"fontSize": 9}
            })
        
        log.info("[sheets]  Tabla de sincronización reseteada correctamente")
        
    except Exception as e:
        log.error(f"[sheets]  Error reseteando tabla de sincronización: {e}", exc_info=True)
        raise


# ============================================================
# FUNCIONES DE ESCRITURA DE CADA TABLA
# ============================================================

def _write_bloque1_resumen_panos(ws, start_row: int, metrics: Dict, tz: ZoneInfo) -> int:
    """
    Escribir BLOQUE 1: Header + Resumen Ejecutivo + Paños Aprobados.
    Este bloque se escribe en columnas L-M, al lado derecho de la tabla de cortes.
    """
    now = datetime.now(tz)
    
    # ===== HEADER ===== (en columnas A-M)
    # Título principal (merge A1:M1)
    ws.update(f"A{start_row}:M{start_row}", [["[*] DASHBOARD PRODUCCION SUM VEHICULOS - VARI OVALO"]])
    ws.format(f"A{start_row}:M{start_row}", {
        "backgroundColor": COLORS["header"],
        "textFormat": {
            "bold": True,
            "fontSize": 14,
            "foregroundColor": COLORS["white"]
        },
        "horizontalAlignment": "CENTER",
        "verticalAlignment": "MIDDLE"
    })
    ws.merge_cells(f"A{start_row}:M{start_row}")
    

    start_row += 3  # Estamos en fila 4 ahora
    resumen_row = start_row
    
    # ===== RESUMEN EJECUTIVO ===== (columnas L-M)
    # Extraer valores
    plan_hoy = metrics.get("plan_hoy", 0)
    term_hoy = metrics.get("term_hoy", 0)
    cumpl = metrics.get("cumpl", None)  
    pintura = metrics.get("pintura", {})
    
    if isinstance(pintura, dict):
        panos_mes = pintura.get("total_mes", 0)
        panos_hoy = pintura.get("total_hoy", 0)
    else:
        panos_mes = 0
        panos_hoy = pintura if isinstance(pintura, (int, float)) else 0
    
    # Título del resumen
    ws.update(f"L{resumen_row}:M{resumen_row}", [["RESUMEN EJECUTIVO"]])
    ws.format(f"L{resumen_row}:M{resumen_row}", {
        "backgroundColor": COLORS["subheader"],
        "textFormat": {"bold": True, "fontSize": 11},
        "horizontalAlignment": "CENTER"
    })
    ws.merge_cells(f"L{resumen_row}:M{resumen_row}")
    resumen_row += 1
    
    # Estructura correcta del resumen ejecutivo
    cumpl_str = "N/A" if cumpl is None else f"{cumpl:.0f}%"
    data = [
        ["Planificadas hoy:", plan_hoy],
        ["Terminadas hoy:", term_hoy],
        ["Cumplimiento:", cumpl_str],
        ["", ""],  # Espacio
        ["Paños aprobados hoy:", panos_hoy],
        ["Paños desde inicio mes:", panos_mes],
    ]
    
    ws.update(f"L{resumen_row}:M{resumen_row + len(data) - 1}", data)
    
    # Formato
    ws.format(f"L{resumen_row}:M{resumen_row + len(data) - 1}", {
        "textFormat": {"fontSize": 10},
        "borders": {
            "top": {"style": "SOLID"},
            "bottom": {"style": "SOLID"},
            "left": {"style": "SOLID"},
            "right": {"style": "SOLID"}
        }
    })
    
    # Formato especial para cumplimiento
    cumpl_row = resumen_row + 2
    if cumpl is None or cumpl == 0:
        cumpl_color = COLORS["danger"]
    elif cumpl >= 90:
        cumpl_color = COLORS["success"]
    elif cumpl >= 70:
        cumpl_color = COLORS["warning"]
    else:
        cumpl_color = COLORS["danger"]
    
    ws.format(f"L{cumpl_row}:M{cumpl_row}", {
        "backgroundColor": cumpl_color,
        "textFormat": {"bold": True}
    })
    
    return resumen_row + len(data)


def _write_cortes(ws, start_row: int, metrics: Dict, tz: ZoneInfo) -> int:
    """
    Escribir tabla de cortes TRANSPUESTA (solo columnas necesarias):
    - Headers: horas de corte (columnas dinámicas)
    - Rows: nombres de procesos (filas)
    - Posición: columnas A-K máximo (1 columna proceso + N columnas cortes)
    - Limpia toda el área antes de escribir
    """
    now = datetime.now(tz)
    
    # Obtener DataFrame de cortes
    cortes_df = metrics.get("cortes_df")
    if cortes_df is None or cortes_df.empty:
        # Si no hay cortes, limpiar área completa y mostrar mensaje
        ws.batch_clear(["A4:K18"])
        ws.update(f"A{start_row}", [[f"[>] FLUJO: Sin cortes disponibles - {now.strftime('%d/%m/%Y %H:%M')}"]])
        ws.format(f"A{start_row}", {
            "backgroundColor": COLORS["subheader"],
            "textFormat": {"bold": True, "fontSize": 11},
            "horizontalAlignment": "CENTER"
        })
        return start_row + 1
    
    # QUITAR columna TOTAL si existe
    if "TOTAL" in cortes_df.columns:
        cortes_df = cortes_df.drop(columns=["TOTAL"])
    
    # Extraer nombres de procesos (resto de columnas)
    proceso_cols = [col for col in cortes_df.columns if col != "Corte"]
    
    # Corregir "Recepcin" a "Recepción"
    proceso_cols_display = []
    for col in proceso_cols:
        if col.lower() == "recepcin":
            proceso_cols_display.append("Recepción")
        else:
            proceso_cols_display.append(col)
    
    # Construir filas de datos DIRECTAMENTE del DataFrame sin índices
    import numpy as np
    import pandas as pd
    
    log.info(f"[sheets] Construyendo tabla transpuesta con {len(proceso_cols)} procesos y {len(cortes_df)} cortes")
    log.info(f"[sheets] Columnas del DataFrame: {cortes_df.columns.tolist()}")
    log.info(f"[sheets] Primeras filas del DataFrame:\n{cortes_df.head()}")
    
    # Construir headers: Proceso + horas de corte (convertidas a string)
    horas_corte = cortes_df["Corte"].astype(str).tolist()
    headers = ["Proceso"] + horas_corte
    
    # Mapear nombres de columnas (proceso_cols tiene los nombres ORIGINALES del DataFrame)
    log.info(f"[sheets] Procesos extraídos: {proceso_cols}")
    
    data_rows = []
    for i, proceso in enumerate(proceso_cols):
        row = [proceso_cols_display[i]]  # Nombre del proceso corregido para display
        
        # Verificar que la columna existe en el DataFrame
        if proceso not in cortes_df.columns:
            log.error(f"[sheets] ERROR: Columna '{proceso}' NO encontrada. Disponibles: {cortes_df.columns.tolist()}")
            # Llenar con ceros
            row.extend([0] * len(cortes_df))
        else:
            log.info(f"[sheets] Procesando columna '{proceso}', valores: {cortes_df[proceso].tolist()}")
            # Agregar valores de cada fila (corte) para este proceso
            for idx_row in cortes_df.index:
                val = cortes_df.at[idx_row, proceso]  # .at es más rápido para acceso escalar
                
                # Logging detallado del valor y tipo
                log.info(f"[sheets]   Fila {idx_row}, col '{proceso}': val={val}, tipo={type(val).__name__}, isinstance(str)={isinstance(val, str)}, pd.isna={pd.isna(val)}")
                
                # Convertir numpy types a Python nativos
                try:
                    # Si es un tipo numpy, convertir a Python nativo
                    if hasattr(val, 'item'):
                        val = val.item()
                        log.info(f"[sheets]     Convertido de numpy a Python: {val} (tipo: {type(val).__name__})")
                except:
                    pass
                
                # Si es string, mantenerlo (puede ser "15 / 3" para paños)
                if isinstance(val, str):
                    # Si contiene "/", es formato paños, mantener el string
                    if "/" in val:
                        row.append(val)
                    else:
                        # Intentar convertir a número
                        try:
                            row.append(int(float(val)) if val else 0)
                        except:
                            row.append(0)
                # Si es NaN, usar 0
                elif pd.isna(val):
                    row.append(0)
                # Si es número (int o float), convertir a int
                else:
                    try:
                        row.append(int(val))
                    except:
                        row.append(0)
        
        log.info(f"[sheets] Fila completa {proceso}: {row}")
        data_rows.append(row)
    
    num_cortes = len(horas_corte)
    
    # Combinar headers + datos
    data = [headers] + data_rows
    
    # PRIMERO: Limpiar TODA el área posible (A4:K18) - datos Y formatos
    ws.batch_clear(["A4:K18"])
    
    # Resetear formato de toda el área para eliminar colores/bordes de ciclos anteriores
    ws.format("A4:K18", {
        "backgroundColor": {"red": 1, "green": 1, "blue": 1},  # Blanco
        "textFormat": {"bold": False, "fontSize": 10},
        "borders": {
            "top": {"style": "NONE"},
            "bottom": {"style": "NONE"},
            "left": {"style": "NONE"},
            "right": {"style": "NONE"}
        }
    })
    
    # Calcular rango dinámico (A4 hasta la columna necesaria)
    num_cols = num_cortes + 1  # +1 por columna "Proceso"
    end_col_letter = chr(64 + num_cols)  # A=65, B=66, etc. (64+1=A, 64+2=B)
    
    ws.update(f"A{start_row}:{end_col_letter}{start_row}", [[f"[>] FLUJO: CORTES POR HORA - {now.strftime('%d/%m/%Y %H:%M')}"]])
    ws.format(f"A{start_row}:{end_col_letter}{start_row}", {
        "backgroundColor": COLORS["subheader"],
        "textFormat": {"bold": True, "fontSize": 11},
        "horizontalAlignment": "CENTER"
    })
    ws.merge_cells(f"A{start_row}:{end_col_letter}{start_row}")
    
    start_row += 1
    header_row = start_row
    
    # Escribir datos SOLO en el rango dinámico necesario
    end_row = header_row + len(data) - 1
    ws.update(f"A{header_row}:{end_col_letter}{end_row}", data)
    
    # Formato header - SOLO hasta la columna necesaria
    ws.format(f"A{header_row}:{end_col_letter}{header_row}", {
        "backgroundColor": COLORS["header"],
        "textFormat": {"bold": True, "foregroundColor": COLORS["white"]},
        "horizontalAlignment": "CENTER"
    })
    
    # Formato primera columna (Proceso) en negrita
    ws.format(f"A{header_row + 1}:A{end_row}", {
        "textFormat": {"bold": True},
        "horizontalAlignment": "LEFT"
    })
    
    # Bordes - SOLO en el área con datos reales
    ws.format(f"A{header_row}:{end_col_letter}{end_row}", {
        "borders": {
            "top": {"style": "SOLID"},
            "bottom": {"style": "SOLID"},
            "left": {"style": "SOLID"},
            "right": {"style": "SOLID"}
        }
    })
    
    return end_row


def _write_productividad(ws, start_row: int, metrics: Dict, tz: ZoneInfo) -> int:
    """Escribir tabla de productividad del día."""
    ws.update(f"A{start_row}:E{start_row}", [["PRODUCTIVIDAD DEL DÍA (FLUJO)"]])
    ws.format(f"A{start_row}:E{start_row}", {
        "backgroundColor": COLORS["subheader"],
        "textFormat": {"bold": True, "fontSize": 12},
        "horizontalAlignment": "CENTER"
    })
    ws.merge_cells(f"A{start_row}:E{start_row}")
    
    start_row += 1
    
    # Obtener DataFrame de productividad
    prod_df = metrics.get("prod_df")
    if prod_df is None or prod_df.empty:
        ws.update(f"A{start_row}", [["Sin datos de productividad disponibles"]])
        return start_row + 1
    
    # Limpiar valores NaN/Infinity antes de convertir a lista
    import numpy as np
    prod_df = prod_df.replace([np.inf, -np.inf], 0)  # Reemplazar infinitos con 0
    prod_df = prod_df.fillna(0)  # Reemplazar NaN con 0
    
    # Convertir DataFrame a lista
    data = [prod_df.columns.tolist()] + prod_df.values.tolist()
    
    # Escribir datos
    ws.update(f"A{start_row}:E{start_row + len(data) - 1}", data)
    
    # Formato header
    ws.format(f"A{start_row}:E{start_row}", {
        "backgroundColor": COLORS["header"],
        "textFormat": {"bold": True, "foregroundColor": COLORS["white"]},
        "horizontalAlignment": "CENTER"
    })
    
    # Bordes
    ws.format(f"A{start_row}:E{start_row + len(data) - 1}", {
        "borders": {
            "top": {"style": "SOLID"},
            "bottom": {"style": "SOLID"},
            "left": {"style": "SOLID"},
            "right": {"style": "SOLID"}
        }
    })
    
    return start_row + len(data)


def _write_despachos_y_entregas(ws, start_row: int, metrics: Dict, tz: ZoneInfo) -> int:
    """
    Escribir DESPACHOS TOTALES y ENTREGAS A ZONA lado a lado.
    - Despachos: columnas A-D
    - Entregas: columnas F-H (1 columna de separación)
    """
    # ===== DESPACHOS TOTALES (Columnas A-D) =====
    despachos = metrics.get("despachos", {})
    despachos_total = despachos.get("total", 0)
    
    ws.update(f"A{start_row}:D{start_row}", [[f"DESPACHOS TOTALES: {despachos_total}"]])
    ws.format(f"A{start_row}:D{start_row}", {
        "backgroundColor": COLORS["subheader"],
        "textFormat": {"bold": True, "fontSize": 11},
        "horizontalAlignment": "CENTER"
    })
    ws.merge_cells(f"A{start_row}:D{start_row}")
    
    # Tabla de despachos
    lima = despachos.get("lima", {})
    provincia = despachos.get("provincia", {})
    kevin = despachos.get("kevin", {})
    
    data_despachos = [
        ["Destino", "Ejecutados", "Planificados", "% Cumpl."],
        ["LIMA", lima.get("ejecutados", 0), lima.get("planificados", 0), 
         f"{(lima.get('ejecutados', 0) / lima.get('planificados', 1) * 100) if lima.get('planificados', 0) > 0 else 0:.0f}%"],
        ["PROVINCIA", provincia.get("ejecutados", 0), provincia.get("planificados", 0),
         f"{(provincia.get('ejecutados', 0) / provincia.get('planificados', 1) * 100) if provincia.get('planificados', 0) > 0 else 0:.0f}%"],
        ["KEVIN", kevin.get("ejecutados", 0), kevin.get("planificados", 0),
         f"{(kevin.get('ejecutados', 0) / kevin.get('planificados', 1) * 100) if kevin.get('planificados', 0) > 0 else 0:.0f}%"],
    ]
    
    ws.update(f"A{start_row + 1}:D{start_row + len(data_despachos)}", data_despachos)
    
    # Formato despachos
    ws.format(f"A{start_row + 1}:D{start_row + 1}", {
        "backgroundColor": COLORS["header"],
        "textFormat": {"bold": True, "foregroundColor": COLORS["white"]},
        "horizontalAlignment": "CENTER"
    })
    
    ws.format(f"A{start_row + 1}:D{start_row + len(data_despachos)}", {
        "borders": {
            "top": {"style": "SOLID"},
            "bottom": {"style": "SOLID"},
            "left": {"style": "SOLID"},
            "right": {"style": "SOLID"}
        }
    })
    
    # ===== ENTREGAS A ZONA (Columnas F-H) =====
    entregas_zona = metrics.get("entregas_zona", {})
    total_entregas = entregas_zona.get("total", 0)
    
    ws.update(f"F{start_row}:H{start_row}", [[f"ENTREGAS A ZONA: {total_entregas}"]])
    ws.format(f"F{start_row}:H{start_row}", {
        "backgroundColor": COLORS["subheader"],
        "textFormat": {"bold": True, "fontSize": 11},
        "horizontalAlignment": "CENTER"
    })
    ws.merge_cells(f"F{start_row}:H{start_row}")
    
    # Corregir nombres de claves según la función get_entregas_zona_data
    pendientes = entregas_zona.get("pendiente", 0)  # Sin 's'
    aceptadas = entregas_zona.get("aceptado", 0)     # Sin 's' 
    rechazadas = entregas_zona.get("rechazado", 0)   # Sin 's'
    no_revisadas = entregas_zona.get("no_revisado", 0)  # Sin 's'
    
    total = pendientes + aceptadas + rechazadas + no_revisadas
    
    data_entregas = [
        ["Estado", "Cantidad", "% del Total"],
        ["PENDIENTES", pendientes, f"{(pendientes / total * 100) if total > 0 else 0:.0f}%"],
        ["ACEPTADAS", aceptadas, f"{(aceptadas / total * 100) if total > 0 else 0:.0f}%"],
        ["RECHAZADAS", rechazadas, f"{(rechazadas / total * 100) if total > 0 else 0:.0f}%"],
        ["NO REVISADAS", no_revisadas, f"{(no_revisadas / total * 100) if total > 0 else 0:.0f}%"],
    ]
    
    ws.update(f"F{start_row + 1}:H{start_row + len(data_entregas)}", data_entregas)
    
    # Formato entregas
    ws.format(f"F{start_row + 1}:H{start_row + 1}", {
        "backgroundColor": COLORS["header"],
        "textFormat": {"bold": True, "foregroundColor": COLORS["white"]},
        "horizontalAlignment": "CENTER"
    })
    
    ws.format(f"F{start_row + 1}:H{start_row + len(data_entregas)}", {
        "borders": {
            "top": {"style": "SOLID"},
            "bottom": {"style": "SOLID"},
            "left": {"style": "SOLID"},
            "right": {"style": "SOLID"}
        }
    })
    
    # Retornar la fila más baja de ambas tablas
    max_rows = max(len(data_despachos), len(data_entregas))
    return start_row + max_rows + 1


def _write_planificacion(ws, start_row: int, metrics: Dict, tz: ZoneInfo) -> int:
    """Escribir tabla de planificación (hoy + 8 días)."""
    now = datetime.now(tz)
    
    ws.update(f"A{start_row}:M{start_row}", [[f"PLANIFICACIÓN (hoy + 8 días) – {now.strftime('%d/%m/%Y %H:%M')}"]])
    ws.format(f"A{start_row}:M{start_row}", {
        "backgroundColor": COLORS["subheader"],
        "textFormat": {"bold": True, "fontSize": 12},
        "horizontalAlignment": "CENTER"
    })
    ws.merge_cells(f"A{start_row}:M{start_row}")
    
    start_row += 1
    
    # Obtener DataFrame de planificación del dashboard
    planificacion = metrics.get("planificacion")
    if planificacion is None or (hasattr(planificacion, 'empty') and planificacion.empty):
        ws.update(f"A{start_row}", [["Sin datos de planificación disponibles"]])
        return start_row + 1
    
    # Convertir DataFrame a lista
    import pandas as pd
    import numpy as np
    if isinstance(planificacion, pd.DataFrame):
        # Resetear índice para incluir los nombres de procesos como primera columna
        plan_df = planificacion.reset_index()
        
        # Limpiar valores NaN/Infinity antes de convertir a lista
        plan_df = plan_df.replace([np.inf, -np.inf], 0)  # Reemplazar infinitos con 0
        plan_df = plan_df.fillna(0)  # Reemplazar NaN con 0
        
        data = [plan_df.columns.tolist()] + plan_df.values.tolist()
    else:
        ws.update(f"A{start_row}", [["Formato de planificación no soportado"]])
        return start_row + 1
    
    # Calcular número de columnas
    num_cols = len(data[0]) if data else 0
    if num_cols == 0:
        ws.update(f"A{start_row}", [["Sin datos de planificación disponibles"]])
        return start_row + 1
    
    end_col = chr(ord('A') + min(num_cols - 1, 25))  # Máx hasta Z
    
    # Escribir datos
    ws.update(f"A{start_row}:{end_col}{start_row + len(data) - 1}", data)
    
    # Formato header
    ws.format(f"A{start_row}:{end_col}{start_row}", {
        "backgroundColor": COLORS["header"],
        "textFormat": {"bold": True, "foregroundColor": COLORS["white"]},
        "horizontalAlignment": "CENTER"
    })
    
    # Bordes
    ws.format(f"A{start_row}:{end_col}{start_row + len(data) - 1}", {
        "borders": {
            "top": {"style": "SOLID"},
            "bottom": {"style": "SOLID"},
            "left": {"style": "SOLID"},
            "right": {"style": "SOLID"}
        }
    })
    
    return start_row + len(data)
