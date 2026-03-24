"""
Servicio de renovación automática de reportes.

Descarga flujo (hoy y 2 meses), ubicación, pintura y repuestos (ultimo mes) cada cierto intervalo
y los sube a Google Sheets en hojas dedicadas.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd

from app.src.database import (
    is_automation_running,
    set_automation_running,
    insert_renovacion_log,
    update_renovacion_last_run,
)
from app.src.stage1.flujo_requests import generate_flujo_report, FlujoConfig
from app.src.stage2.ubicacion_requests import generate_ubicacion_report, UbicacionConfig
from app.src.stage3.pintura_requests import generate_pintura_report, PinturaConfig
from app.src.stage4.repuestos_requests import generate_repuestos_report, RepuestosConfig

log = logging.getLogger("renovacion")


def _merge_ubicacion_with_planificados(ubicacion_path: Path, tz: ZoneInfo) -> Path:
    """
    Merge quirúrgico: reemplaza CONCESIONARIO y OBSERVACIONES del archivo de ubicación
    con los valores del sheet de planificados para los VINs que coincidan.
    
    Args:
        ubicacion_path: Path al archivo de ubicación temporal
        tz: Zona horaria
        
    Returns:
        Path al archivo modificado (mismo archivo, sobrescrito)
    """
    from app.src.dashboard.common import read_any_table, norm
    
    log.info("[renovacion]  Iniciando merge de ubicación con planificados...")
    
    # Obtener URL de planificados
    planif_url = os.getenv("PLANIFICACION_SHEET_URL", "").strip()
    if not planif_url:
        log.warning("[renovacion]  PLANIFICACION_SHEET_URL no configurada, saltando merge")
        return ubicacion_path
    
    try:
        # Leer archivo de ubicación
        df_ubic = read_any_table(ubicacion_path)
        log.info(f"[renovacion] Ubicación cargada: {len(df_ubic)} registros, columnas: {list(df_ubic.columns)}")
        
        # Leer sheet de planificados
        df_plan = pd.read_csv(planif_url, encoding="utf-8")
        log.info(f"[renovacion] Planificados cargado: {len(df_plan)} registros, columnas: {list(df_plan.columns)}")
        
        # Normalizar nombres de columnas para encontrar VIN, CONCESIONARIO y OBSERVACIONES
        def find_column(df: pd.DataFrame, *names) -> str | None:
            """Busca columna por nombre normalizado"""
            nset = {norm(n) for n in names}
            for col in df.columns:
                if norm(col) in nset:
                    return col
            return None
        
        # Encontrar columnas en ubicación
        ubic_vin_col = find_column(df_ubic, "vin")
        ubic_conc_col = find_column(df_ubic, "concesionario")
        ubic_obs_col = find_column(df_ubic, "observaciones", "observacion")
        
        # Encontrar columnas en planificados
        plan_vin_col = find_column(df_plan, "vin")
        plan_conc_col = find_column(df_plan, "concesionario")
        plan_obs_col = find_column(df_plan, "observaciones", "observacion")
        
        log.info(f"[renovacion] Columnas ubicación: VIN={ubic_vin_col}, CONC={ubic_conc_col}, OBS={ubic_obs_col}")
        log.info(f"[renovacion] Columnas planificados: VIN={plan_vin_col}, CONC={plan_conc_col}, OBS={plan_obs_col}")
        
        if not ubic_vin_col or not plan_vin_col:
            log.warning("[renovacion]  No se encontró columna VIN, saltando merge")
            return ubicacion_path
        
        # Crear diccionario de planificados: VIN (17 chars) -> (concesionario, observaciones)
        # VINs estándar tienen 17 caracteres, planificados no tiene sufijo
        plan_dict = {}
        for _, row in df_plan.iterrows():
            vin_raw = str(row.get(plan_vin_col, "")).strip().upper()
            if not vin_raw:
                continue
            # Usar primeros 17 caracteres (VIN estándar)
            vin = vin_raw[:17]
            conc = str(row.get(plan_conc_col, "")).strip() if plan_conc_col else ""
            obs = str(row.get(plan_obs_col, "")).strip() if plan_obs_col else ""
            plan_dict[vin] = (conc, obs)
        
        log.info(f"[renovacion] Diccionario planificados: {len(plan_dict)} VINs únicos (17 chars)")
        
        # Aplicar merge
        # VINs de ubicación tienen sufijo (ej: "JTFSS226105012345P"), solo usar primeros 17
        merged_count = 0
        for idx, row in df_ubic.iterrows():
            vin_raw = str(row.get(ubic_vin_col, "")).strip().upper()
            vin = vin_raw[:17]  # Solo primeros 17 caracteres para buscar
            if vin in plan_dict:
                conc, obs = plan_dict[vin]
                if ubic_conc_col and conc:
                    df_ubic.at[idx, ubic_conc_col] = conc
                if ubic_obs_col and obs:
                    df_ubic.at[idx, ubic_obs_col] = obs
                merged_count += 1
        
        log.info(f"[renovacion]  Merge completado: {merged_count} VINs actualizados")
        
        # Guardar archivo modificado
        # Detectar formato original y guardar en el mismo formato
        if str(ubicacion_path).endswith('.csv'):
            df_ubic.to_csv(ubicacion_path, index=False, encoding="utf-8")
        else:
            # Para XLS/XLSX usar xlwt o openpyxl
            try:
                df_ubic.to_excel(ubicacion_path, index=False, engine='openpyxl')
            except Exception:
                # Fallback a CSV si falla Excel
                csv_path = ubicacion_path.with_suffix('.csv')
                df_ubic.to_csv(csv_path, index=False, encoding="utf-8")
                ubicacion_path = csv_path
                log.info(f"[renovacion] Archivo guardado como CSV: {ubicacion_path}")
        
        log.info(f"[renovacion]  Archivo de ubicación actualizado: {ubicacion_path}")
        return ubicacion_path
        
    except Exception as e:
        log.error(f"[renovacion]  Error en merge con planificados: {e}", exc_info=True)
        # En caso de error, retornar el archivo original sin modificar
        return ubicacion_path


def run_renovacion_cycle(tz: ZoneInfo) -> bool:
    """
    Ejecuta un ciclo completo de renovación de reportes.
    
    1. Verifica que no haya cortes activos
    2. Descarga flujo (hoy y 2 meses), ubicación, pintura
    3. Guarda en renovacion_reportes/ sobrescribiendo archivos
    4. Sube a Google Sheets (3 hojas: REPORTE_FLUJO_AUTO, etc.)
    5. Actualiza hoja ADMIN con status
    
    Returns:
        True si fue exitoso, False si falló o se saltó
    """
    ts = datetime.now(tz).isoformat()
    
    # Verificar si hay cortes activos (Cortes tiene prioridad máxima)
    if is_automation_running("cortes"):
        log.info("[renovacion] Cortes activo - saltando renovación")
        # Programar reintento en 15 minutos
        try:
            from apscheduler.schedulers.base import BaseScheduler
            import asyncio
            
            # Obtener el scheduler desde api.py
            scheduler_instance = None
            try:
                from app.src.api import scheduler
                scheduler_instance = scheduler
            except:
                pass
            
            if scheduler_instance:
                run_time = datetime.now(tz) + timedelta(minutes=15)
                scheduler_instance.add_job(
                    lambda: run_renovacion_cycle(tz),
                    'date',
                    run_date=run_time,
                    id=f'renovacion_retry_{run_time.strftime("%Y%m%d_%H%M%S")}',
                    replace_existing=False,
                    misfire_grace_time=300
                )
                log.info(f"[renovacion] Reintento programado para {run_time.strftime('%H:%M:%S')}")
        except Exception as e:
            log.warning(f"[renovacion] No se pudo programar reintento: {e}")
        return False
    
    # Renovación y validación pueden correr en paralelo (no interfieren)
    
    # Activar flag de renovación
    set_automation_running("renovacion", True, tz)
    
    try:
        log.info("[renovacion] === Iniciando ciclo de renovación ===")
        
        downloads = Path("./downloads")
        renovacion_dir = downloads / "renovacion_reportes"
        renovacion_dir.mkdir(parents=True, exist_ok=True)
        
        # Crear subdirectorios
        for subdir in ["flujo", "ubicacion", "pintura", "repuestos"]:
            (renovacion_dir / subdir).mkdir(parents=True, exist_ok=True)
        
        # Configuraciones
        base_url = os.getenv("ESUM_BASE_URL", "https://esum.red.pe")
        user = os.getenv("ESUM_USER", "72444207")
        hashed_password = os.getenv("ESUM_PASS_HASHED", "")
        taller_id = os.getenv("ESUM_TALLER_VALUES", "3").split(",")[0]
        timeout = int(os.getenv("DOWNLOAD_TIMEOUT", "180"))
        
        # === Crear directorio temporal para descargas de renovación ===
        temp_dir = downloads / "temp_renovacion"
        temp_dir.mkdir(exist_ok=True)
        
        # === Descargar Flujo HOY ===
        log.info("[renovacion] Descargando flujo (hoy)...")
        try:
            flujo_cfg = FlujoConfig(
                base_url=base_url,
                user=user,
                hashed_password=hashed_password,
                tz=tz,
                taller_id=taller_id,
                request_timeout=timeout
            )
            # Descargar a directorio temporal
            flujo_temp = generate_flujo_report(temp_dir, flujo_cfg)
            
            # Mover a renovacion_reportes con nombre fijo (.xls forzado)
            flujo_dest = renovacion_dir / "flujo" / "REPORTE_FLUJO_HOY.xls"
            flujo_dest.write_bytes(flujo_temp.read_bytes())
            flujo_temp.unlink()  # Eliminar temporal
            
            insert_renovacion_log(ts, "flujo_hoy", True, None, str(flujo_dest.name))
            log.info(f"[renovacion] ✓ Flujo hoy guardado: {flujo_dest}")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error descargando flujo hoy: {e}")
            insert_renovacion_log(ts, "flujo_hoy", False, str(e), None)
        
        # === Descargar Flujo 2 MESES ===
        log.info("[renovacion] Descargando flujo (2 meses)...")
        try:
            # Configuración para flujo de 2 meses atrás
            flujo_cfg_2m = FlujoConfig(
                base_url=base_url,
                user=user,
                hashed_password=hashed_password,
                tz=tz,
                taller_id=taller_id,
                months_back=1,  # 1 meses atrás
                request_timeout=timeout
            )
            # Descargar a directorio temporal
            flujo_temp_2m = generate_flujo_report(temp_dir, flujo_cfg_2m)
            
            flujo_dest_2m = renovacion_dir / "flujo" / "REPORTE_FLUJO_DOS_MESES.xls"
            flujo_dest_2m.write_bytes(flujo_temp_2m.read_bytes())
            flujo_temp_2m.unlink()
            
            insert_renovacion_log(ts, "flujo_2meses", True, None, str(flujo_dest_2m.name))
            log.info(f"[renovacion] ✓ Flujo 2 meses guardado: {flujo_dest_2m}")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error descargando flujo 2 meses: {e}")
            insert_renovacion_log(ts, "flujo_2meses", False, str(e), None)
        
        # === Descargar Ubicación ===
        log.info("[renovacion] Descargando ubicación...")
        try:
            ubic_cfg = UbicacionConfig(
                base_url=base_url,
                user=user,
                hashed_password=hashed_password,
                tz=tz,
                taller_id=taller_id,
                request_timeout=timeout
            )
            # Descargar a directorio temporal
            ubic_temp = generate_ubicacion_report(temp_dir, ubic_cfg)
            
            # === MERGE: Actualizar CONCESIONARIO y OBSERVACIONES desde planificados ===
            ubic_temp = _merge_ubicacion_with_planificados(ubic_temp, tz)
            
            # Mover a renovacion_reportes con nombre fijo (.xls forzado)
            ubic_dest = renovacion_dir / "ubicacion" / "REPORTE_UBICACION_LATEST.xls"
            ubic_dest.write_bytes(ubic_temp.read_bytes())
            ubic_temp.unlink()
            
            insert_renovacion_log(ts, "ubicacion", True, None, str(ubic_dest.name))
            log.info(f"[renovacion] ✓ Ubicación guardada (con merge de planificados): {ubic_dest}")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error descargando ubicación: {e}")
            insert_renovacion_log(ts, "ubicacion", False, str(e), None)
        
        log.info("[renovacion] Descargando repuestos (ultimo mes)...")
        repuestos_dest = renovacion_dir / "repuestos" / "REPORTE_REPUESTOS_LATEST.xls"
        try:
            rep_cfg = RepuestosConfig(
                base_url=base_url,
                user=user,
                hashed_password=hashed_password,
                tz=tz,
                months_back=1,
                taller=os.getenv("ESUM_REPUESTOS_TALLER", "0"),
                inventario=os.getenv("ESUM_REPUESTOS_INVENTARIO", "0"),
                request_timeout=timeout,
            )
            rep_temp = generate_repuestos_report(temp_dir, rep_cfg)
            repuestos_dest.write_bytes(rep_temp.read_bytes())
            rep_temp.unlink()
            insert_renovacion_log(ts, "repuestos", True, None, str(repuestos_dest.name))
            log.info(f"[renovacion] Repuestos guardado: {repuestos_dest}")
        except Exception as e:
            log.error(f"[renovacion] Error descargando repuestos: {e}")
            insert_renovacion_log(ts, "repuestos", False, str(e), None)

        log.info("[renovacion] Descargando pintura (2 meses)...")
        try:
            pintura_cfg = PinturaConfig(
                base_url=base_url,
                user=user,
                hashed_password=hashed_password,
                usuario_id=os.getenv("ESUM_USUARIO_ID", "303"),
                tz=tz,
                months_back=1,  # 1 mes atrás
                request_timeout=int(os.getenv("DOWNLOAD_TIMEOUT", "300"))
            )
            # Descargar a directorio temporal
            pintura_temp = generate_pintura_report(temp_dir, pintura_cfg)
            
            # Mover a renovacion_reportes con nombre fijo
            pintura_dest = renovacion_dir / "pintura" / "REPORTE_PINTURA_LATEST.xls"
            pintura_dest.write_bytes(pintura_temp.read_bytes())
            pintura_temp.unlink()
            
            insert_renovacion_log(ts, "pintura", True, None, str(pintura_dest.name))
            log.info(f"[renovacion] ✓ Pintura guardada: {pintura_dest}")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error descargando pintura: {e}")
            insert_renovacion_log(ts, "pintura", False, str(e), None)
        
        # === Limpiar directorio temporal ===
        try:
            if temp_dir.exists():
                import shutil
                shutil.rmtree(temp_dir)
                log.info("[renovacion] ✓ Directorio temporal eliminado")
        except Exception as e:
            log.warning(f"[renovacion] No se pudo eliminar temp_renovacion: {e}")
        
        # === Subir a Google Sheets (Principal) ===
        log.info("[renovacion] Subiendo reportes a Google Sheets...")
        try:
            upload_to_sheets_renovacion(
                flujo_dest if "flujo_dest" in locals() and flujo_dest.exists() else None,
                ubic_dest if "ubic_dest" in locals() and ubic_dest.exists() else None,
                pintura_dest if "pintura_dest" in locals() and pintura_dest.exists() else None,
                repuestos_dest if repuestos_dest.exists() else None,
                tz,
                sheet_id=None,  # Usa SPREADSHEET_ID principal
                sheet_name="principal"
            )
            insert_renovacion_log(ts, "sheets", True, None, None)
            log.info("[renovacion] ✓ Reportes subidos a Google Sheets (principal)")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error subiendo a Sheets principal: {e}")
            insert_renovacion_log(ts, "sheets", False, str(e), None)
        
        # === Subir a Google Sheets (Reprocesos - AppSheet) ===
        # Duplica ubicación, pintura y repuestos (sin flujo)
        try:
            from app.src.utils.sheets_service import SPREADSHEET_ID_REPROCESOS
            log.info("[renovacion] Subiendo reportes a Sheet de Reprocesos...")
            upload_to_sheets_renovacion(
                flujo_path=None,  # No subir flujo a reprocesos
                ubicacion_path=ubic_dest if "ubic_dest" in locals() and ubic_dest.exists() else None,
                pintura_path=pintura_dest if "pintura_dest" in locals() and pintura_dest.exists() else None,
                repuestos_path=repuestos_dest if repuestos_dest.exists() else None,
                tz=tz,
                sheet_id=SPREADSHEET_ID_REPROCESOS,
                sheet_name="reprocesos"
            )
            log.info("[renovacion] ✓ Reportes subidos a Sheet de Reprocesos")
        except Exception as e:
            log.warning(f"[renovacion] ⚠️ Error subiendo a Sheet de Reprocesos: {e}")
            # No es crítico, solo warning
        
        # === Subir ubicación a Sheet de Stock + Entregas VARI (con cooldown) ===
        try:
            from app.src.renovacion.stock_entregas_service import run_stock_entregas_cycle
            log.info("[renovacion] Iniciando ciclo de Stock y Entregas VARI...")
            # Ejecutar en thread separado para no bloquear
            import threading
            ubicacion_for_stock = ubic_dest if "ubic_dest" in locals() and ubic_dest.exists() else None
            stock_thread = threading.Thread(
                target=run_stock_entregas_cycle, 
                args=(ubicacion_for_stock, tz),
                daemon=True
            )
            stock_thread.start()
            log.info("[renovacion] ✓ Ciclo de Stock y Entregas VARI iniciado en background")
        except Exception as e:
            log.warning(f"[renovacion] ⚠️ Error iniciando ciclo de Stock/Entregas: {e}")
        
        # === Actualizar status en ADMIN ===
        log.info("[renovacion] Actualizando status en hoja ADMIN...")
        try:
            update_admin_status_sheet(tz)
            log.info("[renovacion] ✓ Status actualizado en ADMIN")
        except Exception as e:
            log.warning(f"[renovacion] ⚠️ Error actualizando ADMIN: {e}")
        
        update_renovacion_last_run(success=True)
        log.info("[renovacion] === Ciclo de renovación completado ===")
        return True
        
    except Exception as e:
        log.error(f"[renovacion] ✗ Error general en renovación: {e}", exc_info=True)
        update_renovacion_last_run(success=False)
        insert_renovacion_log(ts, "general", False, str(e), None)
        return False
        
    finally:
        # Desactivar flag de renovación
        set_automation_running("renovacion", False, tz)


def _apply_flujo_mappings(df: pd.DataFrame) -> pd.DataFrame:
    """
    Aplica mapeos de datos para el reporte de Flujo:
    - En columna PROCESO: RECEPCIN → RECEPCIÓN
    - En headers: Corrige PROCEDENCIA si está mal escrito
    
    Args:
        df: DataFrame de flujo
        
    Returns:
        DataFrame con mapeos aplicados
    """
    # Mapear nombres de columnas (headers)
    # Buscar variaciones de PROCEDENCIA mal escritas
    column_mappings = {}
    for col in df.columns:
        col_upper = str(col).upper().strip()
        # Si encuentra PROCEENCIA, PROCEDNCIA, etc. → PROCEDENCIA
        if 'PROCE' in col_upper and 'NCIA' in col_upper and col_upper != 'PROCEDENCIA':
            column_mappings[col] = 'PROCEDENCIA'
            log.info(f"[renovacion] Mapeando header Flujo: '{col}' → 'PROCEDENCIA'")
    
    if column_mappings:
        df = df.rename(columns=column_mappings)
    
    # Mapear valores en columna PROCESO
    if 'PROCESO' in df.columns:
        # Reemplazar RECEPCIN por RECEPCIÓN (case-insensitive)
        mask = df['PROCESO'].astype(str).str.upper().str.strip() == 'RECEPCIN'
        if mask.any():
            count = mask.sum()
            df.loc[mask, 'PROCESO'] = 'RECEPCIÓN'
            log.info(f"[renovacion] Mapeado {count} registros: RECEPCIN → RECEPCIÓN en PROCESO")
    
    return df


def _fix_pintura_encoding(text: str) -> str:
    """
    Corrige caracteres mal codificados en reporte de Pintura.
    
    Corrige dos tipos de problemas:
    1. � reemplazado por nada (Secci�n → Sección, RECEPCIN → RECEPCIÓN)
    2. Caracteres especiales con � (si existen)
    """
    if pd.isna(text):
        return text
    
    text_str = str(text)
    
    # Mapeo de correcciones conocidas (orden importa: más específico primero)
    replacements = {
        # Headers - versión SIN caracteres especiales
        "Nm. Paos": "Núm. Paños",
        "N�m. Pa�os": "Núm. Paños",
        "Seccion": "Sección",
        "Secci�n": "Sección",
        "SECCION": "SECCIÓN",
        "Validacion": "Validación",
        "Validaci�n": "Validación",
        "VALIDACION": "VALIDACIÓN",
        
        # Valores - versión SIN caracteres especiales (más común)
        "RECEPCIN": "RECEPCIÓN",
        "Recepcin": "Recepción",
        "recepcin": "recepción",
        
        "PAOS": "PAÑOS",
        "Paos": "Paños",
        "paos": "paños",
        
        # Valores - versión CON � (por si acaso)
        "RECEPCI�N": "RECEPCIÓN",
        "Recepci�n": "Recepción",
        "PA�OS": "PAÑOS",
        "Pa�os": "Paños",
        "pa�os": "paños",
    }
    
    for old, new in replacements.items():
        text_str = text_str.replace(old, new)
    
    return text_str


def _apply_pintura_mappings(df: pd.DataFrame) -> pd.DataFrame:
    """
    Aplica mapeos de datos para el reporte de Pintura:
    - Corrige encoding mal codificado (� → caracteres correctos)
    - En headers: Corrige PROCEDENCIA, Sección, Validación, Núm. Paños
    - Detecta columna de número de paños y la estandariza a NUM_PAÑOS (convertida a numérico)
    - Corrige valores en columnas de texto (RECEPCIÓN, PAÑOS, etc.)
    
    Args:
        df: DataFrame de pintura
        
    Returns:
        DataFrame con mapeos aplicados
    """
    # PASO 1: Corregir encoding en nombres de columnas
    log.info(f"[renovacion] Headers originales: {list(df.columns)}")
    df.columns = [_fix_pintura_encoding(col) for col in df.columns]
    log.info(f"[renovacion] Headers corregidos: {list(df.columns)}")
    
    # PASO 2: Mapear nombres de columnas (headers)
    column_mappings = {}
    panos_col_original = None
    procedencia_col = None
    validacion_col = None
    
    for col in df.columns:
        col_upper = str(col).upper().strip()
        col_lower = str(col).lower().strip()
        # Normalizar: quitar puntos, espacios, tildes y eñes para facilitar matching
        col_normalized = (col_lower.replace('.', '').replace(' ', '').replace(',', '')
                         .replace('ñ', 'n').replace('á', 'a').replace('é', 'e')
                         .replace('í', 'i').replace('ó', 'o').replace('ú', 'u'))
        
        # Detectar columna Sección
        if 'secci' in col_lower and 'n' in col_lower:
            column_mappings[col] = 'SECCIÓN'
            log.info(f"[renovacion] Mapeando header Pintura: '{col}' → 'SECCIÓN'")
        
        # Detectar columna Validación
        if 'validaci' in col_lower and 'n' in col_lower:
            column_mappings[col] = 'VALIDACIÓN'
            validacion_col = col
            log.info(f"[renovacion] Mapeando header Pintura: '{col}' → 'VALIDACIÓN'")
        
        # Corregir PROCEDENCIA
        if 'proce' in col_lower and ('ncia' in col_lower or 'dencia' in col_lower):
            column_mappings[col] = 'PROCEDENCIA'
            procedencia_col = col
            log.info(f"[renovacion] Mapeando header Pintura: '{col}' → 'PROCEDENCIA'")
        
        # Detectar columna de paños (ej: "Núm. Paños", "Nm. Paos", "Num. Paños", etc.)
        # Buscar: (núm/num/nm) + (paños/paos/panos)
        has_num = any(x in col_normalized for x in ['num', 'nm'])
        has_pano = any(x in col_normalized for x in ['pano', 'pañ'])  # Cambiado: pañ en lugar de paño
        
        if has_num and has_pano and panos_col_original is None:
            column_mappings[col] = 'NUM_PAÑOS'
            panos_col_original = col
            log.info(f"[renovacion] Mapeando header Pintura: '{col}' (normalizado: '{col_normalized}') → 'NUM_PAÑOS'")
    
    if column_mappings:
        df = df.rename(columns=column_mappings)
    
    # PASO 3: Corregir valores en columnas de texto
    for col in df.columns:
        if df[col].dtype == object:  # Solo columnas de texto
            df[col] = df[col].apply(_fix_pintura_encoding)
    
    log.info(f"[renovacion] Valores corregidos en columnas de texto")
    
    # PASO 4: Convertir NUM_PAÑOS a numérico FLOAT si existe (valores como 0.5, 1.5, etc.)
    if 'NUM_PAÑOS' in df.columns:
        df['NUM_PAÑOS'] = pd.to_numeric(df['NUM_PAÑOS'], errors='coerce').fillna(0.0)
        log.info(f"[renovacion] Columna NUM_PAÑOS convertida a tipo numérico float")
    
    return df


def upload_to_sheets_renovacion(flujo_path: Path | None, ubicacion_path: Path | None, 
                                pintura_path: Path | None, repuestos_path: Path | None, tz: ZoneInfo,
                                sheet_id: str | None = None, sheet_name: str = "principal"):
    """
    Sube los reportes a Google Sheets en las hojas usando UNA SOLA LLAMADA batch_update.
    - REPORTE_FLUJO_AUTO (solo en sheet principal)
    - REPORTE_UBICACION_AUTO
    - REPORTE_PINTURA_AUTO
    - REPORTE_REPUESTOS_AUTO
    
    Optimización máxima: prepara todos los datos y sube todo en una operación.
    
    Args:
        flujo_path: Ruta al archivo de flujo
        ubicacion_path: Ruta al archivo de ubicación
        pintura_path: Ruta al archivo de pintura
        repuestos_path: Ruta al archivo de repuestos
        tz: Zona horaria
        sheet_id: ID del spreadsheet (si None, usa el principal)
        sheet_name: Nombre para logs ("principal" o "reprocesos")
    """
    import pandas as pd
    from app.src.utils.sheets_service import get_client, SPREADSHEET_ID, COLORS
    from app.src.dashboard.common import read_any_table, recover_header
    
    client = get_client()
    target_sheet_id = sheet_id if sheet_id else SPREADSHEET_ID
    spreadsheet = client.open_by_key(target_sheet_id)
    
    log.info(f"[renovacion] 🚀 Preparando subida batch a sheet {sheet_name}...")
    
    # Colección de datos a subir
    sheets_to_update = []
    batch_requests = []
    
    # === Preparar Flujo (solo en sheet principal) ===
    if sheet_name == "principal" and flujo_path and flujo_path.exists():
        try:
            log.info(f"[renovacion] Preparando datos de Flujo...")
            df_flujo = read_any_table(flujo_path)
            df_flujo = recover_header(df_flujo)
            df_flujo = _apply_flujo_mappings(df_flujo)
            
            try:
                ws_flujo = spreadsheet.worksheet("REPORTE_FLUJO_AUTO")
            except:
                ws_flujo = spreadsheet.add_worksheet("REPORTE_FLUJO_AUTO", rows=30000, cols=26)
            
            sheets_to_update.append({
                'worksheet': ws_flujo,
                'df': df_flujo,
                'nombre': 'Flujo'
            })
        except Exception as e:
            log.error(f"[renovacion] ✗ Error preparando flujo: {e}")
    
    # === Preparar Ubicación ===
    if ubicacion_path and ubicacion_path.exists():
        try:
            log.info(f"[renovacion] Preparando datos de Ubicación...")
            df_ubic = read_any_table(ubicacion_path)
            df_ubic = recover_header(df_ubic)
            
            try:
                ws_ubic = spreadsheet.worksheet("REPORTE_UBICACION_AUTO")
            except:
                ws_ubic = spreadsheet.add_worksheet("REPORTE_UBICACION_AUTO", rows=30000, cols=26)
            
            sheets_to_update.append({
                'worksheet': ws_ubic,
                'df': df_ubic,
                'nombre': 'Ubicación'
            })
        except Exception as e:
            log.error(f"[renovacion] ✗ Error preparando ubicación: {e}")
    
    # === Preparar Repuestos ===
    if repuestos_path and repuestos_path.exists():
        try:
            log.info(f"[renovacion] Preparando datos de Repuestos...")
            df_rep = read_any_table(repuestos_path)
            df_rep = recover_header(df_rep)

            try:
                ws_rep = spreadsheet.worksheet("REPORTE_REPUESTOS_AUTO")
            except:
                ws_rep = spreadsheet.add_worksheet("REPORTE_REPUESTOS_AUTO", rows=30000, cols=26)

            sheets_to_update.append({
                'worksheet': ws_rep,
                'df': df_rep,
                'nombre': 'Repuestos'
            })
        except Exception as e:
            log.error(f"[renovacion] Error preparando repuestos: {e}")

    # === Preparar Pintura ===
    if pintura_path and pintura_path.exists():
        try:
            log.info(f"[renovacion] Preparando datos de Pintura...")
            df_pint = read_any_table(pintura_path)
            df_pint = recover_header(df_pint)
            df_pint = _apply_pintura_mappings(df_pint)
            
            try:
                ws_pint = spreadsheet.worksheet("REPORTE_PINTURA_AUTO")
            except:
                ws_pint = spreadsheet.add_worksheet("REPORTE_PINTURA_AUTO", rows=30000, cols=26)
            
            sheets_to_update.append({
                'worksheet': ws_pint,
                'df': df_pint,
                'nombre': 'Pintura'
            })
        except Exception as e:
            log.error(f"[renovacion] ✗ Error preparando pintura: {e}")
    
    # === Construir requests batch para TODAS las hojas ===
    if not sheets_to_update:
        log.warning("[renovacion] No hay datos para subir")
        return
    
    log.info(f"[renovacion] Construyendo batch update para {len(sheets_to_update)} hojas...")
    
    for sheet_info in sheets_to_update:
        ws = sheet_info['worksheet']
        df = sheet_info['df']
        nombre = sheet_info['nombre']
        total_rows = len(df)
        
        log.info(f"[renovacion]   - {nombre}: {total_rows:,} registros")
        
        # Preparar datos
        headers = df.columns.tolist()
        timestamp_header = f"Actualizado: {datetime.now(tz).strftime('%d/%m/%Y %H:%M:%S')}"
        
        # Detectar si hay columna NUM_PAÑOS (solo en Pintura)
        panos_col_idx = None
        if nombre == 'Pintura' and 'NUM_PAÑOS' in headers:
            panos_col_idx = headers.index('NUM_PAÑOS')
        
        # Construir filas con tipo correcto (string o number según columna)
        def build_cell_value(value, col_idx):
            """Construye el valor de celda apropiado según el tipo de columna"""
            if col_idx == panos_col_idx:
                # Columna NUM_PAÑOS: usar numberValue
                try:
                    num_val = float(value) if pd.notna(value) else 0.0
                    return {"userEnteredValue": {"numberValue": num_val}}
                except (ValueError, TypeError):
                    return {"userEnteredValue": {"numberValue": 0.0}}
            else:
                # Otras columnas: usar stringValue
                str_val = str(value) if pd.notna(value) else ""
                return {"userEnteredValue": {"stringValue": str_val}}
        
        # Construir rows con tipos apropiados
        data_rows = []
        for _, row in df.iterrows():
            cells = [build_cell_value(row[col], idx) for idx, col in enumerate(headers)]
            data_rows.append({"values": cells})
        
        # Filas de encabezado (siempre string)
        header_rows = [
            {"values": [{"userEnteredValue": {"stringValue": f"Reporte de {nombre} - {total_rows:,} registros totales"}}]},
            {"values": [{"userEnteredValue": {"stringValue": timestamp_header}}]},
            {"values": [{"userEnteredValue": {"stringValue": ""}}]},  # Fila vacía
            {"values": [{"userEnteredValue": {"stringValue": str(h)}} for h in headers]},  # Headers
        ]
        
        all_rows = header_rows + data_rows
        
        # Request para limpiar hoja (solo las columnas que se van a escribir)
        # Esto evita borrar columnas manuales que están después de los headers
        num_cols_to_clear = len(headers)
        batch_requests.append({
            "updateCells": {
                "range": {
                    "sheetId": ws.id,
                    "startRowIndex": 0,
                    "startColumnIndex": 0,
                    "endColumnIndex": num_cols_to_clear  # Solo limpiar hasta donde están los headers
                },
                "fields": "userEnteredValue"
            }
        })
        
        # Request para subir datos
        batch_requests.append({
            "updateCells": {
                "range": {
                    "sheetId": ws.id,
                    "startRowIndex": 0,
                    "startColumnIndex": 0
                },
                "rows": all_rows,
                "fields": "userEnteredValue"
            }
        })
        
        # Request para formatear headers (fila 4)
        batch_requests.append({
            "repeatCell": {
                "range": {
                    "sheetId": ws.id,
                    "startRowIndex": 3,
                    "endRowIndex": 4,
                    "startColumnIndex": 0,
                    "endColumnIndex": min(len(headers), 26)
                },
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": COLORS["header"],
                        "textFormat": {
                            "bold": True,
                            "fontSize": 10,
                            "foregroundColor": {"red": 1, "green": 1, "blue": 1}
                        },
                        "horizontalAlignment": "CENTER"
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment)"
            }
        })
        
        # Request para formatear título (fila 1)
        batch_requests.append({
            "repeatCell": {
                "range": {
                    "sheetId": ws.id,
                    "startRowIndex": 0,
                    "endRowIndex": 1,
                    "startColumnIndex": 0,
                    "endColumnIndex": 1
                },
                "cell": {
                    "userEnteredFormat": {
                        "textFormat": {
                            "bold": True,
                            "fontSize": 12
                        }
                    }
                },
                "fields": "userEnteredFormat.textFormat"
            }
        })
        
        # Requests para ajustar ancho de columnas
        for i in range(min(len(headers), 26)):
            batch_requests.append({
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": ws.id,
                        "dimension": "COLUMNS",
                        "startIndex": i,
                        "endIndex": i + 1
                    },
                    "properties": {
                        "pixelSize": 150
                    },
                    "fields": "pixelSize"
                }
            })
        
        # Si detectamos NUM_PAÑOS, aplicar formato de número con separador de miles
        if panos_col_idx is not None:
            batch_requests.append({
                "repeatCell": {
                    "range": {
                        "sheetId": ws.id,
                        "startRowIndex": 4,  # Fila 5 (después del header en fila 4)
                        "endRowIndex": 4 + total_rows,  # Hasta el final de los datos
                        "startColumnIndex": panos_col_idx,
                        "endColumnIndex": panos_col_idx + 1
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "numberFormat": {
                                "type": "NUMBER",
                                "pattern": "#,##0.##"
                            }
                        }
                    },
                    "fields": "userEnteredFormat.numberFormat"
                }
            })
            log.info(f"[renovacion] Formato NUMBER con separador de miles aplicado a columna NUM_PAÑOS")
    
    # === EJECUTAR UNA SOLA LLAMADA BATCH PARA TODO ===
    try:
        log.info(f"[renovacion] 🚀 Ejecutando batch update ({sheet_name}) con {len(batch_requests)} operaciones...")
        spreadsheet.batch_update({"requests": batch_requests})
        log.info(f"[renovacion] ✅ Reportes subidos a sheet {sheet_name} exitosamente")
        
        # Log individual de éxito
        for sheet_info in sheets_to_update:
            log.info(f"[renovacion] ✓ {sheet_info['nombre']} subido a REPORTE_{sheet_info['nombre'].upper()}_AUTO ({sheet_name})")
            
    except Exception as e:
        log.error(f"[renovacion] ✗ Error en batch update ({sheet_name}): {e}")
        raise


def update_admin_status_sheet(tz: ZoneInfo):
    """
    Actualiza la hoja ADMIN con el status de las 3 automatizaciones.
    
    Desde fila 10, columna A:
    
    | Automatización | Health | Último Intento | Último Éxito |
    |----------------|--------|----------------|--------------|
    | Cortes         | OK     | 14/10 10:00    | 14/10 10:00  |
    | Renovación     | OK     | 14/10 10:15    | 14/10 10:15  |
    | Validación     | OK     | 14/10 09:00    | 14/10 09:00  |
    """
    from app.src.utils.sheets_service import get_client, SPREADSHEET_ID, COLORS
    from app.src.database import get_all_automation_status, get_renovacion_config
    from app.src.database import get_validacion_logs
    
    client = get_client()
    spreadsheet = client.open_by_key(SPREADSHEET_ID)
    
    try:
        ws_admin = spreadsheet.worksheet("Admin")
    except:
        log.warning("[renovacion] Hoja ADMIN no encontrada")
        return
    
    # Obtener status de automatizaciones
    auto_statuses = get_all_automation_status()
    renovacion_cfg = get_renovacion_config()
    validacion_logs = get_validacion_logs(limit=1)
    
    # Construir datos
    now = datetime.now(tz)
    
    # Headers
    headers = ["Automatización", "Health", "Último Intento", "Último Éxito"]
    
    # Datos
    rows = []
    
    # Cortes
    cortes_status = next((s for s in auto_statuses if s["automation_type"] == "cortes"), None)
    cortes_health = "🔄 Running" if (cortes_status and cortes_status["is_running"]) else "✅ OK"
    cortes_intento = cortes_status["last_update"] if cortes_status else "N/A"
    rows.append(["Cortes Automatizados", cortes_health, cortes_intento, cortes_intento])
    
    # Renovación
    renov_health = "✅ OK" if renovacion_cfg["enabled"] else "⏸️ Disabled"
    renov_intento = renovacion_cfg.get("last_run", "N/A")
    renov_exito = renovacion_cfg.get("last_success", "N/A")
    rows.append(["Renovación Reportes", renov_health, renov_intento, renov_exito])
    
    # Validación
    valid_health = "✅ OK"
    valid_intento = validacion_logs[0]["ts"] if validacion_logs else "N/A"
    valid_exito = valid_intento if (validacion_logs and validacion_logs[0]["success"]) else "N/A"
    rows.append(["Validación Paños", valid_health, valid_intento, valid_exito])
    
    # Subir datos desde fila 10
    start_row = 10
    all_data = [
        [f"STATUS AUTOMATIZACIONES - {now.strftime('%d/%m/%Y %H:%M')}"],
        [],
        headers
    ] + rows
    
    ws_admin.update(f"A{start_row}", all_data, value_input_option="RAW")
    
    # Formatear headers
    ws_admin.format(f"A{start_row+2}:D{start_row+2}", {
        "backgroundColor": COLORS["header"],
        "textFormat": {"bold": True, "fontSize": 10, "foregroundColor": {"red": 1, "green": 1, "blue": 1}},
        "horizontalAlignment": "CENTER"
    })
    
    # Formatear título
    ws_admin.format(f"A{start_row}", {
        "textFormat": {"bold": True, "fontSize": 12},
    })


def update_sheet_admin_status(tz: ZoneInfo, target_sheet: str, status: str = "running", last_success: str = None):
    """
    Actualiza el Admin del Sheet específico (Principal, Reprocesos o Stock).
    
    - Principal/Reprocesos: Fila 14, columnas B (Health), C (Último Intento), D (Último Éxito)
    - Stock: Celdas B3 (Último Intento), B4 (Último Éxito)
    
    Args:
        tz: Zona horaria
        target_sheet: "principal", "reprocesos", "stock"
        status: "running" o "ok"
        last_success: Si se proporciona, actualiza el último éxito
    """
    from app.src.utils.sheets_service import (
        get_client, 
        SPREADSHEET_ID, 
        SPREADSHEET_ID_REPROCESOS, 
        SPREADSHEET_ID_STOCK,
        SHEET_STOCK_ADMIN_TAB
    )
    from app.src.database import update_renovacion_last_run
    
    try:
        client = get_client()
        now = datetime.now(tz).strftime("%d/%m/%Y %H:%M")
        
        # Actualizar DB solo cuando hay last_success (al completar)
        if last_success:
            update_renovacion_last_run(success=True)
        
        # Actualizar Sheet específico
        if target_sheet == "stock":
            # Stock usa: B2=Health, B3=Último intento, B4=Último éxito
            spreadsheet = client.open_by_key(SPREADSHEET_ID_STOCK)
            ws_admin = spreadsheet.worksheet(SHEET_STOCK_ADMIN_TAB)
            
            if status == "running":
                # Marcar como running cuando inicia
                ws_admin.update_acell('B2', "FORCED_RUNNING")
                ws_admin.update_acell('B3', now)
            elif last_success:
                # Volver a OK cuando completa
                ws_admin.update_acell('B2', "OK")
                ws_admin.update_acell('B3', now)
                ws_admin.update_acell('B4', now)
                
        else:
            # Principal y Reprocesos usan fila 14
            sheet_id = SPREADSHEET_ID_REPROCESOS if target_sheet == "reprocesos" else SPREADSHEET_ID
            spreadsheet = client.open_by_key(sheet_id)
            ws_admin = spreadsheet.worksheet("Admin")
            
            renov_row = 14  # Fila de Renovación
            
            if status == "running":
                health = "FORCED_RUNNING"
                ws_admin.update(f"B{renov_row}:C{renov_row}", [[health, now]], value_input_option="RAW")
            elif last_success:
                health = "OK"
                ws_admin.update(f"B{renov_row}:D{renov_row}", [[health, now, now]], value_input_option="RAW")
                
        log.info(f"[renovacion] ✓ Admin de {target_sheet} actualizado: {status}")
        
    except Exception as e:
        log.warning(f"[renovacion] ⚠️ Error actualizando Admin de {target_sheet}: {e}")


def run_renovacion_cycle_standalone(tz: ZoneInfo) -> bool:
    """
    Ejecuta un ciclo completo de renovación de reportes de forma TOTALMENTE INDEPENDIENTE.
    
    No verifica si hay cortes activos ni ninguna otra automatización.
    Solo descarga y sube a Google Sheets.
    
    1. Descarga flujo (hoy y 2 meses), ubicación, pintura y repuestos
    2. Guarda en renovacion_reportes/ sobrescribiendo archivos
    3. Sube a Google Sheets (hojas dedicadas)
    4. Actualiza hoja ADMIN con status
    
    Returns:
        True si fue exitoso, False si falló
    """
    ts = datetime.now(tz).isoformat()
    
    try:
        log.info("[renovacion] === Iniciando ciclo STANDALONE de renovación ===")
        
        downloads = Path("./downloads")
        renovacion_dir = downloads / "renovacion_reportes"
        renovacion_dir.mkdir(parents=True, exist_ok=True)
        
        # Crear subdirectorios
        for subdir in ["flujo", "ubicacion", "pintura", "repuestos"]:
            (renovacion_dir / subdir).mkdir(parents=True, exist_ok=True)
        
        # Configuraciones
        base_url = os.getenv("ESUM_BASE_URL", "https://esum.red.pe")
        user = os.getenv("ESUM_USER", "72444207")
        hashed_password = os.getenv("ESUM_PASS_HASHED", "")
        taller_id = os.getenv("ESUM_TALLER_VALUES", "3").split(",")[0]
        timeout = int(os.getenv("DOWNLOAD_TIMEOUT", "180"))
        
        # === Crear directorio temporal para descargas de renovación ===
        temp_dir = downloads / "temp_renovacion"
        temp_dir.mkdir(exist_ok=True)
        
        flujo_dest = None
        flujo_dest_2m = None
        ubic_dest = None
        pintura_dest = None
        repuestos_dest = None
        
        # === Descargar Flujo HOY ===
        log.info("[renovacion] Descargando flujo (hoy)...")
        try:
            flujo_cfg = FlujoConfig(
                base_url=base_url,
                user=user,
                hashed_password=hashed_password,
                tz=tz,
                taller_id=taller_id,
                request_timeout=timeout
            )
            flujo_temp = generate_flujo_report(temp_dir, flujo_cfg)
            
            flujo_dest = renovacion_dir / "flujo" / "REPORTE_FLUJO_HOY.xls"
            flujo_dest.write_bytes(flujo_temp.read_bytes())
            flujo_temp.unlink()
            
            insert_renovacion_log(ts, "flujo_hoy", True, None, str(flujo_dest.name))
            log.info(f"[renovacion] ✓ Flujo hoy guardado: {flujo_dest}")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error descargando flujo hoy: {e}")
            insert_renovacion_log(ts, "flujo_hoy", False, str(e), None)
        
        # === Descargar Flujo 2 MESES ===
        log.info("[renovacion] Descargando flujo (2 meses)...")
        try:
            flujo_cfg_2m = FlujoConfig(
                base_url=base_url,
                user=user,
                hashed_password=hashed_password,
                tz=tz,
                taller_id=taller_id,
                months_back=1,
                request_timeout=timeout
            )
            flujo_temp_2m = generate_flujo_report(temp_dir, flujo_cfg_2m)
            
            flujo_dest_2m = renovacion_dir / "flujo" / "REPORTE_FLUJO_DOS_MESES.xls"
            flujo_dest_2m.write_bytes(flujo_temp_2m.read_bytes())
            flujo_temp_2m.unlink()
            
            insert_renovacion_log(ts, "flujo_2meses", True, None, str(flujo_dest_2m.name))
            log.info(f"[renovacion] ✓ Flujo 2 meses guardado: {flujo_dest_2m}")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error descargando flujo 2 meses: {e}")
            insert_renovacion_log(ts, "flujo_2meses", False, str(e), None)
        
        # === Descargar Ubicación ===
        log.info("[renovacion] Descargando ubicación...")
        try:
            ubic_cfg = UbicacionConfig(
                base_url=base_url,
                user=user,
                hashed_password=hashed_password,
                tz=tz,
                taller_id=taller_id,
                request_timeout=timeout
            )
            ubic_temp = generate_ubicacion_report(temp_dir, ubic_cfg)
            
            # === MERGE: Actualizar CONCESIONARIO y OBSERVACIONES desde planificados ===
            ubic_temp = _merge_ubicacion_with_planificados(ubic_temp, tz)
            
            ubic_dest = renovacion_dir / "ubicacion" / "REPORTE_UBICACION_LATEST.xls"
            ubic_dest.write_bytes(ubic_temp.read_bytes())
            ubic_temp.unlink()
            
            insert_renovacion_log(ts, "ubicacion", True, None, str(ubic_dest.name))
            log.info(f"[renovacion] ✓ Ubicación guardada: {ubic_dest}")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error descargando ubicación: {e}")
            insert_renovacion_log(ts, "ubicacion", False, str(e), None)
        
        # === Descargar Repuestos ===
        log.info("[renovacion] Descargando repuestos (ultimo mes)...")
        try:
            rep_cfg = RepuestosConfig(
                base_url=base_url,
                user=user,
                hashed_password=hashed_password,
                tz=tz,
                months_back=1,
                taller=os.getenv("ESUM_REPUESTOS_TALLER", "0"),
                inventario=os.getenv("ESUM_REPUESTOS_INVENTARIO", "0"),
                request_timeout=timeout,
            )
            rep_temp = generate_repuestos_report(temp_dir, rep_cfg)
            repuestos_dest = renovacion_dir / "repuestos" / "REPORTE_REPUESTOS_LATEST.xls"
            repuestos_dest.write_bytes(rep_temp.read_bytes())
            rep_temp.unlink()
            insert_renovacion_log(ts, "repuestos", True, None, str(repuestos_dest.name))
            log.info(f"[renovacion] ✓ Repuestos guardado: {repuestos_dest}")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error descargando repuestos: {e}")
            insert_renovacion_log(ts, "repuestos", False, str(e), None)

        # === Descargar Pintura ===
        log.info("[renovacion] Descargando pintura (2 meses)...")
        try:
            pintura_cfg = PinturaConfig(
                base_url=base_url,
                user=user,
                hashed_password=hashed_password,
                usuario_id=os.getenv("ESUM_USUARIO_ID", "303"),
                tz=tz,
                months_back=1,
                request_timeout=int(os.getenv("DOWNLOAD_TIMEOUT", "300"))
            )
            pintura_temp = generate_pintura_report(temp_dir, pintura_cfg)
            
            pintura_dest = renovacion_dir / "pintura" / "REPORTE_PINTURA_LATEST.xls"
            pintura_dest.write_bytes(pintura_temp.read_bytes())
            pintura_temp.unlink()
            
            insert_renovacion_log(ts, "pintura", True, None, str(pintura_dest.name))
            log.info(f"[renovacion] ✓ Pintura guardada: {pintura_dest}")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error descargando pintura: {e}")
            insert_renovacion_log(ts, "pintura", False, str(e), None)
        
        # === Limpiar directorio temporal ===
        try:
            if temp_dir.exists():
                import shutil
                shutil.rmtree(temp_dir)
                log.info("[renovacion] ✓ Directorio temporal eliminado")
        except Exception as e:
            log.warning(f"[renovacion] No se pudo eliminar temp_renovacion: {e}")
        
        # === Subir a Google Sheets (Principal) ===
        log.info("[renovacion] Subiendo reportes a Google Sheets...")
        try:
            upload_to_sheets_renovacion(
                flujo_dest if flujo_dest and flujo_dest.exists() else None,
                ubic_dest if ubic_dest and ubic_dest.exists() else None,
                pintura_dest if pintura_dest and pintura_dest.exists() else None,
                repuestos_dest if repuestos_dest and repuestos_dest.exists() else None,
                tz,
                sheet_id=None,
                sheet_name="principal"
            )
            insert_renovacion_log(ts, "sheets", True, None, None)
            log.info("[renovacion] ✓ Reportes subidos a Google Sheets (principal)")
        except Exception as e:
            log.error(f"[renovacion] ✗ Error subiendo a Sheets principal: {e}")
            insert_renovacion_log(ts, "sheets", False, str(e), None)
        
        # === Subir a Google Sheets (Reprocesos - AppSheet) ===
        try:
            from app.src.utils.sheets_service import SPREADSHEET_ID_REPROCESOS
            log.info("[renovacion] Subiendo reportes a Sheet de Reprocesos...")
            upload_to_sheets_renovacion(
                flujo_path=None,
                ubicacion_path=ubic_dest if ubic_dest and ubic_dest.exists() else None,
                pintura_path=pintura_dest if pintura_dest and pintura_dest.exists() else None,
                repuestos_path=repuestos_dest if repuestos_dest and repuestos_dest.exists() else None,
                tz=tz,
                sheet_id=SPREADSHEET_ID_REPROCESOS,
                sheet_name="reprocesos"
            )
            log.info("[renovacion] ✓ Reportes subidos a Sheet de Reprocesos")
        except Exception as e:
            log.warning(f"[renovacion] ⚠️ Error subiendo a Sheet de Reprocesos: {e}")
        
        # === Subir ubicación a Sheet de Stock + Entregas VARI ===
        try:
            from app.src.renovacion.stock_entregas_service import run_stock_entregas_cycle
            log.info("[renovacion] Iniciando ciclo de Stock y Entregas VARI...")
            if ubic_dest and ubic_dest.exists():
                run_stock_entregas_cycle(ubic_dest, tz)
                log.info("[renovacion] ✓ Ciclo de Stock y Entregas VARI completado")
        except Exception as e:
            log.warning(f"[renovacion] ⚠️ Error en ciclo de Stock/Entregas: {e}")
        
        # === Actualizar status en ADMIN ===
        log.info("[renovacion] Actualizando status en hoja ADMIN...")
        try:
            update_admin_status_sheet(tz)
            log.info("[renovacion] ✓ Status actualizado en ADMIN")
        except Exception as e:
            log.warning(f"[renovacion] ⚠️ Error actualizando ADMIN: {e}")
        
        update_renovacion_last_run(success=True)
        log.info("[renovacion] === Ciclo STANDALONE de renovación completado ===")
        return True
        
    except Exception as e:
        log.error(f"[renovacion] ✗ Error general en renovación standalone: {e}", exc_info=True)
        update_renovacion_last_run(success=False)
        insert_renovacion_log(ts, "general", False, str(e), None)
        return False


# =============================================================================
# SINCRONIZACIÓN INDIVIDUAL DE REPORTES (para llamadas desde Apps Script)
# Estos endpoints son TOTALMENTE INDEPENDIENTES de cortes - siempre corren
# =============================================================================

def sync_flujo_individual(tz: ZoneInfo, target_sheet: str = "all") -> dict:
    """
    Descarga y sincroniza SOLO el reporte de Flujo.
    
    Args:
        tz: Zona horaria
        target_sheet: "principal", "all" (solo principal tiene flujo)
    
    Returns:
        dict con resultado de la operación
    """
    ts = datetime.now(tz).isoformat()
    result = {"success": False, "report": "flujo", "target": target_sheet, "error": None}
    
    try:
        # Marcar como running en Admin Principal (flujo solo va ahí)
        update_sheet_admin_status(tz, "principal", status="running")
        
        log.info(f"[sync_individual] 🔄 Sincronizando FLUJO hacia {target_sheet}...")
        
        downloads = Path("./downloads")
        renovacion_dir = downloads / "renovacion_reportes"
        renovacion_dir.mkdir(parents=True, exist_ok=True)
        (renovacion_dir / "flujo").mkdir(parents=True, exist_ok=True)
        
        temp_dir = downloads / "temp_sync"
        temp_dir.mkdir(exist_ok=True)
        
        # Configuraciones
        base_url = os.getenv("ESUM_BASE_URL", "https://esum.red.pe")
        user = os.getenv("ESUM_USER", "72444207")
        hashed_password = os.getenv("ESUM_PASS_HASHED", "")
        taller_id = os.getenv("ESUM_TALLER_VALUES", "3").split(",")[0]
        timeout = int(os.getenv("DOWNLOAD_TIMEOUT", "180"))
        
        # Descargar flujo HOY
        flujo_cfg = FlujoConfig(
            base_url=base_url,
            user=user,
            hashed_password=hashed_password,
            tz=tz,
            taller_id=taller_id,
            request_timeout=timeout
        )
        flujo_temp = generate_flujo_report(temp_dir, flujo_cfg)
        
        flujo_dest = renovacion_dir / "flujo" / "REPORTE_FLUJO_HOY.xls"
        flujo_dest.write_bytes(flujo_temp.read_bytes())
        flujo_temp.unlink()
        
        log.info(f"[sync_individual] ✓ Flujo descargado: {flujo_dest}")
        
        # Subir a Sheet Principal (flujo solo va ahí)
        if target_sheet in ["principal", "all"]:
            upload_to_sheets_renovacion(
                flujo_path=flujo_dest,
                ubicacion_path=None,
                pintura_path=None,
                repuestos_path=None,
                tz=tz,
                sheet_id=None,
                sheet_name="principal"
            )
            log.info("[sync_individual] ✓ Flujo subido a Sheet Principal")
        
        # Limpiar temp
        try:
            import shutil
            shutil.rmtree(temp_dir)
        except:
            pass
        
        insert_renovacion_log(ts, "sync_flujo", True, None, str(flujo_dest.name))
        result["success"] = True
        result["file"] = str(flujo_dest.name)
        
        # Actualizar Admin Principal con último éxito
        update_sheet_admin_status(tz, "principal", status="ok", last_success=datetime.now(tz).strftime("%d/%m/%Y %H:%M"))
        
        log.info("[sync_individual] ✅ Sincronización de FLUJO completada")
        
    except Exception as e:
        log.error(f"[sync_individual] ✗ Error sincronizando flujo: {e}", exc_info=True)
        insert_renovacion_log(ts, "sync_flujo", False, str(e), None)
        result["error"] = str(e)
    
    return result


def sync_ubicacion_individual(tz: ZoneInfo, target_sheet: str = "all") -> dict:
    """
    Descarga y sincroniza SOLO el reporte de Ubicación.
    
    Args:
        tz: Zona horaria
        target_sheet: "principal", "reprocesos", "stock", "all"
    
    Returns:
        dict con resultado de la operación
    """
    ts = datetime.now(tz).isoformat()
    result = {"success": False, "report": "ubicacion", "target": target_sheet, "error": None, "synced_to": []}
    
    try:
        # Marcar como running en Admin de cada Sheet destino
        if target_sheet in ["principal", "all"]:
            update_sheet_admin_status(tz, "principal", status="running")
        if target_sheet in ["reprocesos", "all"]:
            update_sheet_admin_status(tz, "reprocesos", status="running")
        if target_sheet in ["stock", "all"]:
            update_sheet_admin_status(tz, "stock", status="running")
        
        log.info(f"[sync_individual] 🔄 Sincronizando UBICACIÓN hacia {target_sheet}...")
        
        downloads = Path("./downloads")
        renovacion_dir = downloads / "renovacion_reportes"
        renovacion_dir.mkdir(parents=True, exist_ok=True)
        (renovacion_dir / "ubicacion").mkdir(parents=True, exist_ok=True)
        
        temp_dir = downloads / "temp_sync"
        temp_dir.mkdir(exist_ok=True)
        
        # Configuraciones
        base_url = os.getenv("ESUM_BASE_URL", "https://esum.red.pe")
        user = os.getenv("ESUM_USER", "72444207")
        hashed_password = os.getenv("ESUM_PASS_HASHED", "")
        taller_id = os.getenv("ESUM_TALLER_VALUES", "3").split(",")[0]
        timeout = int(os.getenv("DOWNLOAD_TIMEOUT", "180"))
        
        # Descargar ubicación
        ubic_cfg = UbicacionConfig(
            base_url=base_url,
            user=user,
            hashed_password=hashed_password,
            tz=tz,
            taller_id=taller_id,
            request_timeout=timeout
        )
        ubic_temp = generate_ubicacion_report(temp_dir, ubic_cfg)
        
        # Merge con planificados
        ubic_temp = _merge_ubicacion_with_planificados(ubic_temp, tz)
        
        ubic_dest = renovacion_dir / "ubicacion" / "REPORTE_UBICACION_LATEST.xls"
        ubic_dest.write_bytes(ubic_temp.read_bytes())
        ubic_temp.unlink()
        
        log.info(f"[sync_individual] ✓ Ubicación descargada: {ubic_dest}")
        
        # Subir a Sheet Principal
        if target_sheet in ["principal", "all"]:
            upload_to_sheets_renovacion(
                flujo_path=None,
                ubicacion_path=ubic_dest,
                pintura_path=None,
                repuestos_path=None,
                tz=tz,
                sheet_id=None,
                sheet_name="principal"
            )
            result["synced_to"].append("principal")
            log.info("[sync_individual] ✓ Ubicación subida a Sheet Principal")
        
        # Subir a Sheet Reprocesos
        if target_sheet in ["reprocesos", "all"]:
            from app.src.utils.sheets_service import SPREADSHEET_ID_REPROCESOS
            upload_to_sheets_renovacion(
                flujo_path=None,
                ubicacion_path=ubic_dest,
                pintura_path=None,
                repuestos_path=None,
                tz=tz,
                sheet_id=SPREADSHEET_ID_REPROCESOS,
                sheet_name="reprocesos"
            )
            result["synced_to"].append("reprocesos")
            log.info("[sync_individual] ✓ Ubicación subida a Sheet Reprocesos")
        
        # Subir a Sheet Stock
        if target_sheet in ["stock", "all"]:
            from app.src.renovacion.stock_entregas_service import upload_ubicacion_to_stock
            upload_ubicacion_to_stock(ubic_dest, tz)
            result["synced_to"].append("stock")
            log.info("[sync_individual] ✓ Ubicación subida a Sheet Stock")
        
        # Limpiar temp
        try:
            import shutil
            shutil.rmtree(temp_dir)
        except:
            pass
        
        insert_renovacion_log(ts, "sync_ubicacion", True, None, str(ubic_dest.name))
        result["success"] = True
        result["file"] = str(ubic_dest.name)
        
        # Actualizar Admin de cada Sheet con último éxito
        now_str = datetime.now(tz).strftime("%d/%m/%Y %H:%M")
        for sheet in result["synced_to"]:
            update_sheet_admin_status(tz, sheet, status="ok", last_success=now_str)
        
        log.info("[sync_individual] ✅ Sincronización de UBICACIÓN completada")
        
    except Exception as e:
        log.error(f"[sync_individual] ✗ Error sincronizando ubicación: {e}", exc_info=True)
        insert_renovacion_log(ts, "sync_ubicacion", False, str(e), None)
        result["error"] = str(e)
    
    return result


def sync_pintura_individual(tz: ZoneInfo, target_sheet: str = "all") -> dict:
    """
    Descarga y sincroniza SOLO el reporte de Pintura.
    
    Args:
        tz: Zona horaria
        target_sheet: "principal", "reprocesos", "all"
    
    Returns:
        dict con resultado de la operación
    """
    ts = datetime.now(tz).isoformat()
    result = {"success": False, "report": "pintura", "target": target_sheet, "error": None, "synced_to": []}
    
    try:
        # Marcar como running en Admin de Principal y/o Reprocesos
        if target_sheet in ["principal", "all"]:
            update_sheet_admin_status(tz, "principal", status="running")
        if target_sheet in ["reprocesos", "all"]:
            update_sheet_admin_status(tz, "reprocesos", status="running")
        
        log.info(f"[sync_individual] 🔄 Sincronizando PINTURA hacia {target_sheet}...")
        
        downloads = Path("./downloads")
        renovacion_dir = downloads / "renovacion_reportes"
        renovacion_dir.mkdir(parents=True, exist_ok=True)
        (renovacion_dir / "pintura").mkdir(parents=True, exist_ok=True)
        
        temp_dir = downloads / "temp_sync"
        temp_dir.mkdir(exist_ok=True)
        
        # Configuraciones
        base_url = os.getenv("ESUM_BASE_URL", "https://esum.red.pe")
        user = os.getenv("ESUM_USER", "72444207")
        hashed_password = os.getenv("ESUM_PASS_HASHED", "")
        timeout = int(os.getenv("DOWNLOAD_TIMEOUT", "300"))
        
        # Descargar pintura (2 meses)
        pintura_cfg = PinturaConfig(
            base_url=base_url,
            user=user,
            hashed_password=hashed_password,
            usuario_id=os.getenv("ESUM_USUARIO_ID", "303"),
            tz=tz,
            months_back=1,
            request_timeout=timeout
        )
        pintura_temp = generate_pintura_report(temp_dir, pintura_cfg)
        
        pintura_dest = renovacion_dir / "pintura" / "REPORTE_PINTURA_LATEST.xls"
        pintura_dest.write_bytes(pintura_temp.read_bytes())
        pintura_temp.unlink()
        
        log.info(f"[sync_individual] ✓ Pintura descargada: {pintura_dest}")
        
        # Subir a Sheet Principal
        if target_sheet in ["principal", "all"]:
            upload_to_sheets_renovacion(
                flujo_path=None,
                ubicacion_path=None,
                pintura_path=pintura_dest,
                repuestos_path=None,
                tz=tz,
                sheet_id=None,
                sheet_name="principal"
            )
            result["synced_to"].append("principal")
            log.info("[sync_individual] ✓ Pintura subida a Sheet Principal")
        
        # Subir a Sheet Reprocesos
        if target_sheet in ["reprocesos", "all"]:
            from app.src.utils.sheets_service import SPREADSHEET_ID_REPROCESOS
            upload_to_sheets_renovacion(
                flujo_path=None,
                ubicacion_path=None,
                pintura_path=pintura_dest,
                repuestos_path=None,
                tz=tz,
                sheet_id=SPREADSHEET_ID_REPROCESOS,
                sheet_name="reprocesos"
            )
            result["synced_to"].append("reprocesos")
            log.info("[sync_individual] ✓ Pintura subida a Sheet Reprocesos")
        
        # Limpiar temp
        try:
            import shutil
            shutil.rmtree(temp_dir)
        except:
            pass
        
        insert_renovacion_log(ts, "sync_pintura", True, None, str(pintura_dest.name))
        result["success"] = True
        result["file"] = str(pintura_dest.name)
        
        # Actualizar Admin de cada Sheet con último éxito
        now_str = datetime.now(tz).strftime("%d/%m/%Y %H:%M")
        for sheet in result["synced_to"]:
            update_sheet_admin_status(tz, sheet, status="ok", last_success=now_str)
        
        log.info("[sync_individual] ✅ Sincronización de PINTURA completada")
        
    except Exception as e:
        log.error(f"[sync_individual] ✗ Error sincronizando pintura: {e}", exc_info=True)
        insert_renovacion_log(ts, "sync_pintura", False, str(e), None)
        result["error"] = str(e)
    
    return result


def sync_repuestos_individual(tz: ZoneInfo, target_sheet: str = "all") -> dict:
    """
    Descarga y sincroniza SOLO el reporte de Repuestos.
    
    Args:
        tz: Zona horaria
        target_sheet: "principal", "reprocesos", "all"
    
    Returns:
        dict con resultado de la operación
    """
    ts = datetime.now(tz).isoformat()
    result = {"success": False, "report": "repuestos", "target": target_sheet, "error": None, "synced_to": []}
    
    try:
        # Marcar como running en Admin de Principal y/o Reprocesos
        if target_sheet in ["principal", "all"]:
            update_sheet_admin_status(tz, "principal", status="running")
        if target_sheet in ["reprocesos", "all"]:
            update_sheet_admin_status(tz, "reprocesos", status="running")
        
        log.info(f"[sync_individual] 🔄 Sincronizando REPUESTOS hacia {target_sheet}...")
        
        downloads = Path("./downloads")
        renovacion_dir = downloads / "renovacion_reportes"
        renovacion_dir.mkdir(parents=True, exist_ok=True)
        (renovacion_dir / "repuestos").mkdir(parents=True, exist_ok=True)
        
        temp_dir = downloads / "temp_sync"
        temp_dir.mkdir(exist_ok=True)
        
        # Configuraciones
        base_url = os.getenv("ESUM_BASE_URL", "https://esum.red.pe")
        user = os.getenv("ESUM_USER", "72444207")
        hashed_password = os.getenv("ESUM_PASS_HASHED", "")
        timeout = int(os.getenv("DOWNLOAD_TIMEOUT", "180"))
        
        # Descargar repuestos (ultimo mes)
        rep_cfg = RepuestosConfig(
            base_url=base_url,
            user=user,
            hashed_password=hashed_password,
            tz=tz,
            months_back=1,
            taller=os.getenv("ESUM_REPUESTOS_TALLER", "0"),
            inventario=os.getenv("ESUM_REPUESTOS_INVENTARIO", "0"),
            request_timeout=timeout,
        )
        rep_temp = generate_repuestos_report(temp_dir, rep_cfg)
        
        repuestos_dest = renovacion_dir / "repuestos" / "REPORTE_REPUESTOS_LATEST.xls"
        repuestos_dest.write_bytes(rep_temp.read_bytes())
        rep_temp.unlink()
        
        log.info(f"[sync_individual] ✓ Repuestos descargado: {repuestos_dest}")
        
        # Subir a Sheet Principal
        if target_sheet in ["principal", "all"]:
            upload_to_sheets_renovacion(
                flujo_path=None,
                ubicacion_path=None,
                pintura_path=None,
                repuestos_path=repuestos_dest,
                tz=tz,
                sheet_id=None,
                sheet_name="principal"
            )
            result["synced_to"].append("principal")
            log.info("[sync_individual] ✓ Repuestos subido a Sheet Principal")
        
        # Subir a Sheet Reprocesos
        if target_sheet in ["reprocesos", "all"]:
            from app.src.utils.sheets_service import SPREADSHEET_ID_REPROCESOS
            upload_to_sheets_renovacion(
                flujo_path=None,
                ubicacion_path=None,
                pintura_path=None,
                repuestos_path=repuestos_dest,
                tz=tz,
                sheet_id=SPREADSHEET_ID_REPROCESOS,
                sheet_name="reprocesos"
            )
            result["synced_to"].append("reprocesos")
            log.info("[sync_individual] ✓ Repuestos subido a Sheet Reprocesos")
        
        # Limpiar temp
        try:
            import shutil
            shutil.rmtree(temp_dir)
        except:
            pass
        
        insert_renovacion_log(ts, "sync_repuestos", True, None, str(repuestos_dest.name))
        result["success"] = True
        result["file"] = str(repuestos_dest.name)
        
        # Actualizar Admin de cada Sheet con último éxito
        now_str = datetime.now(tz).strftime("%d/%m/%Y %H:%M")
        for sheet in result["synced_to"]:
            update_sheet_admin_status(tz, sheet, status="ok", last_success=now_str)
        
        log.info("[sync_individual] ✅ Sincronización de REPUESTOS completada")
        
    except Exception as e:
        log.error(f"[sync_individual] ✗ Error sincronizando repuestos: {e}", exc_info=True)
        insert_renovacion_log(ts, "sync_repuestos", False, str(e), None)
        result["error"] = str(e)
    
    return result


def sync_entregas_individual(tz: ZoneInfo) -> dict:
    """
    Sincroniza SOLO Entregas VARI (desde Sheet Origen a Destino).
    
    Returns:
        dict con resultado de la operación
    """
    ts = datetime.now(tz).isoformat()
    result = {"success": False, "report": "entregas", "error": None}
    
    try:
        log.info("[sync_individual] 🔄 Sincronizando ENTREGAS VARI...")
        
        from app.src.renovacion.stock_entregas_service import run_entregas_vari_sync
        run_entregas_vari_sync(tz)
        
        insert_renovacion_log(ts, "sync_entregas", True, None, None)
        result["success"] = True
        log.info("[sync_individual] ✅ Sincronización de ENTREGAS completada")
        
    except Exception as e:
        log.error(f"[sync_individual] ✗ Error sincronizando entregas: {e}", exc_info=True)
        insert_renovacion_log(ts, "sync_entregas", False, str(e), None)
        result["error"] = str(e)
    
    return result


def sync_all_to_sheet(tz: ZoneInfo, target_sheet: str) -> dict:
    """
    Sincroniza TODOS los reportes a un Sheet específico.
    
    Args:
        tz: Zona horaria
        target_sheet: "principal", "reprocesos", "stock"
    
    Returns:
        dict con resultados de cada sincronización
    """
    log.info(f"[sync_individual] 🔄 Sincronizando TODOS los reportes hacia {target_sheet}...")
    
    results = {
        "target_sheet": target_sheet,
        "reports": {}
    }
    
    # Flujo solo va a principal
    if target_sheet in ["principal", "all"]:
        results["reports"]["flujo"] = sync_flujo_individual(tz, target_sheet)
    
    # Ubicación va a todos
    results["reports"]["ubicacion"] = sync_ubicacion_individual(tz, target_sheet)
    
    # Pintura va a principal y reprocesos
    if target_sheet in ["principal", "reprocesos", "all"]:
        results["reports"]["pintura"] = sync_pintura_individual(tz, target_sheet)
    
    # Repuestos va a principal y reprocesos
    if target_sheet in ["principal", "reprocesos", "all"]:
        results["reports"]["repuestos"] = sync_repuestos_individual(tz, target_sheet)
    
    # Contar éxitos
    success_count = sum(1 for r in results["reports"].values() if r.get("success"))
    total_count = len(results["reports"])
    
    results["success"] = success_count == total_count
    results["summary"] = f"{success_count}/{total_count} reportes sincronizados"
    
    log.info(f"[sync_individual] ✅ Sincronización completa: {results['summary']}")
    
    return results
