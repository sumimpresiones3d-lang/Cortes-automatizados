"""
Servicio de validación de paños.

Detecta carros sin validar en zona de espera PDI y envía correo con
lista de VINs y días de retraso.
"""
from __future__ import annotations

import logging
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Optional, Dict, Any, Tuple, Callable
import re
import unicodedata
import pandas as pd

from app.src.database import (
    is_automation_running,
    set_automation_running,
    insert_validacion_log,
    get_enabled_validacion_emails,
    get_enabled_validacion_excluded_vins,
)

log = logging.getLogger("validacion")

DEBUG_VIN = "LS4ASL2E6TE158439"


def _is_debug_vin(vin: str) -> bool:
    if not vin:
        return False
    return _normalize_base_vin(vin) == DEBUG_VIN


def _log_debug_vin(message: str, *args) -> None:
    try:
        log.info(f"[validacion][debug-vin] {message}", *args)
    except Exception:
        log.info("[validacion][debug-vin] %s", message)

_solicitados_helpers: Optional[Tuple[Callable[[str], str], Callable[[Any], str]]] = None


def _resolve_solicitados_helpers() -> Tuple[Callable[[str], str], Callable[[Any], str]]:
    """
    Asegura que disponemos de helpers para normalizar columnas y construir la URL CSV
    incluso cuando dependencias opcionales (gspread) no están disponibles.
    """
    global _solicitados_helpers
    if _solicitados_helpers is not None:
        return _solicitados_helpers

    try:
        from app.src.dashboard.common import gsheet_export_csv_url, norm  # type: ignore
        _solicitados_helpers = (gsheet_export_csv_url, norm)
        return _solicitados_helpers
    except ModuleNotFoundError as exc:
        if exc.name != "gspread":
            raise
        log.warning("[validacion] gspread no disponible; usando helpers locales para solicitados")

        def _fallback_norm(value: Any) -> str:
            if pd.isna(value):
                return ""
            text = str(value).replace("\u00a0", " ").strip()
            text = unicodedata.normalize("NFKD", text)
            text = "".join(ch for ch in text if not unicodedata.combining(ch))
            return " ".join(text.lower().split())

        def _fallback_gsheet_export_csv_url(url: str) -> str:
            if not url:
                return ""
            if "export" in url and "format=csv" in url:
                return url
            match = re.search(r"/spreadsheets/d/([^/]+)/", url)
            if not match:
                return url
            file_id = match.group(1)
            gid_match = re.search(r"[?&#]gid=(\d+)", url)
            base = f"https://docs.google.com/spreadsheets/d/{file_id}/export?format=csv"
            return f"{base}&gid={gid_match.group(1)}" if gid_match else base

        _solicitados_helpers = (_fallback_gsheet_export_csv_url, _fallback_norm)
        return _solicitados_helpers


VIN_BASE_REGEX = re.compile(r"[^0-9A-Z]")


def _normalize_base_vin(value: Any) -> str:
    """
    Normaliza un VIN a su versión base (17 caracteres alfanuméricos, en mayúsculas).
    Se eliminan espacios y caracteres especiales para permitir coincidencias flexibles.
    """
    if value is None:
        return ""
    text = str(value).strip().upper()
    if not text:
        return ""
    clean = VIN_BASE_REGEX.sub("", text)
    return clean[:17] if len(clean) > 17 else clean


def _load_solicitados_set(url: str) -> Optional[tuple[set[str], dict[str, str]]]:
    """
    Carga los VINs de la hoja de solicitados y sus observaciones.
    Excluye VINs que tengan "SIN PDI" en observaciones.
    
    Args:
        url: URL de Google Sheet con solicitados
    
    Returns:
        Tupla (set de VINs validos, dict {vin_base: observaciones}), o None si falla
    """
    try:
        gsheet_export_csv_url, norm = _resolve_solicitados_helpers()
        
        exp = gsheet_export_csv_url(url)
        if not exp:
            return None
        df = pd.read_csv(exp)
        cols_map = {c: norm(c).replace("\n", " ").strip() for c in df.columns}
        inv = {v: k for k, v in cols_map.items()}
        chasis_col = inv.get("chasis") or inv.get("numero de chasis")
        if not chasis_col:
            return None
        
        # Buscar columna de observaciones
        obs_col = inv.get("observaciones") or inv.get("observacion")
        
        # Crear diccionario con VINs y observaciones
        vin_obs_map: dict[str, str] = {}
        vins_sin_pdi: list[tuple[str, str]] = []  # Para logs: (vin, observacion)
        vin_bases_validos: set[str] = set()
        
        for _, row in df.iterrows():
            vin_raw = str(row.get(chasis_col, "")).strip().upper()
            if not vin_raw:
                continue
            
            vin_base = _normalize_base_vin(vin_raw)
            if not vin_base:
                continue
            
            # Leer observaciones
            obs = ""
            if obs_col and obs_col in row:
                obs_raw = row[obs_col]
                if pd.notna(obs_raw):
                    obs = str(obs_raw).strip()
            
            vin_obs_map[vin_base] = obs
            
            # Filtrar VINs con "SIN PDI" en observaciones
            if obs and "SIN PDI" in obs.upper():
                vins_sin_pdi.append((vin_base, obs))
                continue
            
            vin_bases_validos.add(vin_base)
        
        # Logs de VINs excluidos por "SIN PDI"
        if vins_sin_pdi:
            log.info(f"[validacion] ⚠️  Excluyendo {len(vins_sin_pdi)} VINs con 'SIN PDI' en observaciones")
            # Mostrar primeros 2 ejemplos
            for i, (vin, obs) in enumerate(vins_sin_pdi[:2]):
                log.info(f"[validacion] 🔍 Ejemplo {i+1} - VIN excluido: {vin}")
                log.info(f"[validacion]     Observación: {obs}")
            if len(vins_sin_pdi) > 2:
                log.info(f"[validacion]     ... y {len(vins_sin_pdi) - 2} VINs más con 'SIN PDI'")
        else:
            log.info("[validacion] ✓ No hay VINs con 'SIN PDI' en observaciones")
        
        log.info(f"[validacion] Solicitados válidos (sin 'SIN PDI'): {len(vin_bases_validos)} VINs")
        return (vin_bases_validos, vin_obs_map)
    except Exception as e:
        log.warning(f"[validacion] Error cargando solicitados: {e}")
        return None


def run_validacion_panos(tz: ZoneInfo) -> bool:
    """
    Ejecuta proceso de validación de paños.
    
    1. Verifica que no haya cortes ni renovación activos
    2. Lee ubicación de renovacion_reportes/
    3. Lee pintura de renovacion_reportes/
    4. Lee flujo de renovacion_reportes/ (dos meses)
    5. Detecta carros sin validar en zona PDI
    6. Calcula días de retraso
    7. Genera HTML y envía email
    
    Returns:
        True si fue exitoso, False si falló o se saltó
    """
    ts = datetime.now(tz).isoformat()
    
    # Verificar si hay cortes activos (Cortes tiene prioridad máxima)
    if is_automation_running("cortes"):
        log.info("[validacion] Cortes activo - saltando validación")
        return False
    
    # Renovación y validación pueden correr en paralelo (solo leen archivos)
    
    # Activar flag de validación
    set_automation_running("validacion", True, tz)
    
    try:
        log.info("[validacion] === Iniciando validación de paños ===")
        
        downloads = Path("./downloads")
        renovacion_dir = downloads / "renovacion_reportes"
        
        # Leer archivos de renovación
        ubicacion_path = renovacion_dir / "ubicacion" / "REPORTE_UBICACION_LATEST.xls"
        pintura_path = renovacion_dir / "pintura" / "REPORTE_PINTURA_LATEST.xls"
        flujo_path = renovacion_dir / "flujo" / "REPORTE_FLUJO_DOS_MESES.xls"
        
        if not ubicacion_path.exists():
            log.warning("[validacion]  No se encontró reporte de ubicación")
            insert_validacion_log(ts, 0, False, "Reporte de ubicación no encontrado", False)
            return False
        
        if not pintura_path.exists():
            log.warning("[validacion]  No se encontró reporte de pintura")
            insert_validacion_log(ts, 0, False, "Reporte de pintura no encontrado", False)
            return False
        
        if not flujo_path.exists():
            log.warning("[validacion]  No se encontró reporte de flujo (2 meses)")
            insert_validacion_log(ts, 0, False, "Reporte de flujo no encontrado", False)
            return False
            
        log.info(f"[validacion] Usando reportes: Ubicacion={ubicacion_path.name}, Pintura={pintura_path.name}, Flujo={flujo_path.name}")
        
        # Leer DataFrames usando read_any_table (soporta HTML/CSV/Excel)
        log.info("[validacion] Leyendo reportes...")
        from app.src.dashboard.common import read_any_table, recover_header
        
        df_ubicacion = read_any_table(ubicacion_path)
        df_ubicacion = recover_header(df_ubicacion)
        
        df_pintura = read_any_table(pintura_path)
        df_pintura = recover_header(df_pintura)
        
        df_flujo = read_any_table(flujo_path)
        df_flujo = recover_header(df_flujo)
        
        log.info(f"[validacion] Ubicación: {len(df_ubicacion)} registros")
        log.info(f"[validacion] Pintura: {len(df_pintura)} registros")
        log.info(f"[validacion] Flujo: {len(df_flujo)} registros")
        
        # Detectar carros sin validar
        log.info("[validacion] Detectando carros sin validar...")
        vins_sin_validar = detectar_carros_sin_validar(df_ubicacion, df_pintura)
        
        if not vins_sin_validar:
            log.info("[validacion] ✓ No hay carros sin validar")
            insert_validacion_log(ts, 0, True, None, False)
            return True
        
        log.info(f"[validacion] Encontrados {len(vins_sin_validar)} carros sin validar")
        
        # Calcular días de retraso
        log.info("[validacion] Calculando días de retraso...")
        vins_con_retraso = calcular_dias_retraso(vins_sin_validar, df_flujo, tz)
        
        log.info(f"[validacion] {len(vins_con_retraso)} carros con días de retraso calculados")
        
        # Generar HTML
        html_content = generar_email_validacion(vins_con_retraso, tz)
        
        # Enviar email
        log.info("[validacion] Enviando email...")
        email_sent = enviar_email_validacion(html_content, tz)
        
        if email_sent:
            log.info("[validacion] ✓ Email enviado exitosamente")
        else:
            log.warning("[validacion] No se pudo enviar email")
        
        # Actualizar status en ADMIN
        try:
            from app.src.renovacion.renovacion_service import update_admin_status_sheet
            update_admin_status_sheet(tz)
        except Exception as e:
            log.warning(f"[validacion] Error actualizando ADMIN: {e}")
        
        insert_validacion_log(ts, len(vins_sin_validar), True, None, email_sent)
        log.info("[validacion] === Validación completada ===")
        return True
        
    except Exception as e:
        log.error(f"[validacion] ✗ Error general en validación: {e}", exc_info=True)
        insert_validacion_log(ts, 0, False, str(e), False)
        return False
        
    finally:
        # Desactivar flag de validación
        set_automation_running("validacion", False, tz)


def get_validacion_dashboard_data(tz: ZoneInfo) -> Dict[str, Any]:
    """
    Obtiene la data necesaria para armar el resumen/detalle de validaciones.
    No dispara correos ni modifica banderas.
    """
    downloads = Path("./downloads")
    renovacion_dir = downloads / "renovacion_reportes"

    ubicacion_path = renovacion_dir / "ubicacion" / "REPORTE_UBICACION_LATEST.xls"
    pintura_path = renovacion_dir / "pintura" / "REPORTE_PINTURA_LATEST.xls"
    flujo_path = renovacion_dir / "flujo" / "REPORTE_FLUJO_DOS_MESES.xls"

    for path_obj, label in (
        (ubicacion_path, "ubicacion"),
        (pintura_path, "pintura"),
        (flujo_path, "flujo"),
    ):
        if not path_obj.exists():
            raise FileNotFoundError(f"Reporte de {label} no encontrado")

    from app.src.dashboard.common import read_any_table, recover_header

    df_ubicacion = recover_header(read_any_table(ubicacion_path))
    df_pintura = recover_header(read_any_table(pintura_path))
    df_flujo = recover_header(read_any_table(flujo_path))

    vins_sin_validar = detectar_carros_sin_validar(df_ubicacion, df_pintura)
    if not vins_sin_validar:
        return {
            "total": 0,
            "pendientes_hoy": 0,
            "vins_con_retraso": {},
            "conteo_por_dia": Counter(),
            "max_retraso": 0,
            "timestamp": datetime.now(tz),
        }

    vins_con_retraso = calcular_dias_retraso(vins_sin_validar, df_flujo, tz)
    conteo_por_dia = Counter(dias for dias in vins_con_retraso.values() if dias > 0)
    pendientes_hoy = sum(1 for dias in vins_con_retraso.values() if dias == 0)
    max_retraso = max(vins_con_retraso.values(), default=0)

    return {
        "total": len(vins_con_retraso),
        "pendientes_hoy": pendientes_hoy,
        "vins_con_retraso": vins_con_retraso,
        "conteo_por_dia": conteo_por_dia,
        "max_retraso": max_retraso,
        "timestamp": datetime.now(tz),
    }


def detectar_carros_sin_validar(df_ubicacion: pd.DataFrame, df_pintura: pd.DataFrame) -> list[str]:
    """
    Detecta carros en zona de espera PDI que no aparecen en el reporte de pintura.
    
    Aplica el mismo filtro que los cortes automatizados:
    - Excluye VINs terminados en 'p' que NO están en la hoja de solicitados
    
    Args:
        df_ubicacion: DataFrame con ubicaciones actuales
        df_pintura: DataFrame con registros de pintura (paños)
    
    Returns:
        Lista de VINs sin validar
    """
    import os
    
    # Buscar columna de proceso en ubicación
    proceso_col = None
    for col in df_ubicacion.columns:
        if "proceso" in str(col).lower() or "ubicacion" in str(col).lower():
            proceso_col = col
            break
    
    if proceso_col is None:
        log.warning("[validacion] No se encontró columna de proceso en ubicación")
        return []
    
    # Buscar columna de VIN en ubicación
    vin_col_ubic = None
    for col in df_ubicacion.columns:
        if "vin" in str(col).lower() or "chasis" in str(col).lower():
            vin_col_ubic = col
            break
    
    if vin_col_ubic is None:
        log.warning("[validacion] No se encontró columna de VIN en ubicación")
        return []
    
    # Filtrar carros en zona de espera PDI
    df_ubicacion[proceso_col] = df_ubicacion[proceso_col].fillna("").astype(str)
    df_ubicacion[vin_col_ubic] = df_ubicacion[vin_col_ubic].fillna("").astype(str)
    df_ubicacion["_validacion_vin_base"] = (
        df_ubicacion[vin_col_ubic].fillna("").astype(str).map(_normalize_base_vin)
    )

    proc_norm_col = "_validacion_proc_norm"
    df_ubicacion[proc_norm_col] = (
        df_ubicacion[proceso_col]
        .astype(str)
        .str.lower()
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
    )

    objetivos_regex = (
        r"(?:\bzona\s+de\s+espera\s+pdi\b"
        r"|\bproceso\s+pdi\b"
        r"|\bpdi\b"
        r"|\bzona\s+de\s+espera\s+(?:de\s+)?bocamaza\b"
        r"|\bbocamaza\b"
        r"|\bzona\s+de\s+espera\s+(?:de\s+)?pintura\b)"
    )
    mask_zona_objetivo = df_ubicacion[proc_norm_col].str.contains(objetivos_regex, regex=True, na=False)
    df_ubicacion["_validacion_zona_obj"] = mask_zona_objetivo

    df_zona_pdi = df_ubicacion[mask_zona_objetivo].copy()
    df_zona_pdi.drop(columns=[proc_norm_col], inplace=True, errors="ignore")
    df_ubicacion.drop(columns=[proc_norm_col], inplace=True, errors="ignore")

    log.info(f"[validacion] Carros en zonas objetivo (antes de filtro): {len(df_zona_pdi)}")
    
    vin_ser = df_zona_pdi[vin_col_ubic].fillna("").astype(str)
    vin_upper = vin_ser.str.strip().str.upper()
    vin_base_ser = vin_ser.map(_normalize_base_vin)

    if DEBUG_VIN:
        mask_debug = vin_base_ser == DEBUG_VIN
        if bool(mask_debug.any()):
            for _, row in df_zona_pdi[mask_debug].iterrows():
                _log_debug_vin(
                    "VIN detectado en zona objetivo antes de filtros. Proceso=%s VIN=%s",
                    row.get(proceso_col, ""),
                    row.get(vin_col_ubic, ""),
                )
    

    # FILTRO: Excluir VINs que no estén en solicitados (mantiene lógica previo para chasis 'p')
    try:
        solicitados_csv_url = os.getenv("SOLICITADOS_CSV_URL", "").strip()
        if solicitados_csv_url:
            log.info(f"[validacion] Cargando solicitados desde: {solicitados_csv_url}")
            solicitados_result = _load_solicitados_set(solicitados_csv_url)
            
            if solicitados_result:
                solicitados, vin_obs_map = solicitados_result
                log.info(f"[validacion] Solicitados cargados: {len(solicitados)} VINs (ya excluidos 'SIN PDI')")
                
                # Identificar VINs terminados en 'p'
                mask_vin_p = vin_upper.str.endswith("P")
                vins_p_count = int(mask_vin_p.sum())
                
                if vins_p_count > 0:
                    log.info(f"[validacion] VINs terminados en 'p': {vins_p_count}")
                    
                    # Filtrar: solo conservar VINs 'p' que SI estan en solicitados
                    mask_in_sheet = vin_base_ser.isin(solicitados)
                    mask_excluir = mask_vin_p & ~mask_in_sheet
                    excluidos = int(mask_excluir.sum())
                    
                    if excluidos > 0:
                        log.info(f"[validacion] Excluyendo {excluidos} VINs 'p' que NO estan en solicitados")
                        if DEBUG_VIN and bool((mask_excluir & (vin_base_ser == DEBUG_VIN)).any()):
                            _log_debug_vin("VIN removido por filtro especial 'p' sin estar en solicitados")
                        df_zona_pdi = df_zona_pdi[~mask_excluir].copy()
                        vin_ser = df_zona_pdi[vin_col_ubic].fillna("").astype(str)
                        vin_upper = vin_ser.str.strip().str.upper()
                        vin_base_ser = vin_ser.map(_normalize_base_vin)
                    else:
                        log.info("[validacion] Todos los VINs con sufijo 'p' estan en solicitados")
                else:
                    log.info("[validacion] No hay VINs terminados en 'p'")

                # Filtro general: conservar unicamente VINs presentes en solicitados
                mask_in_solicitados = vin_base_ser.isin(solicitados)
                excluidos_generales = int((~mask_in_solicitados).sum())
                if excluidos_generales > 0:
                    log.info(f"[validacion] Excluyendo {excluidos_generales} VINs fuera de hoja solicitados")
                    muestra_excluidos = vin_upper[~mask_in_solicitados].head(10).tolist()
                    log.debug(f"[validacion] Muestra VINs fuera de solicitados: {muestra_excluidos}")
                    if DEBUG_VIN and bool(((~mask_in_solicitados) & (vin_base_ser == DEBUG_VIN)).any()):
                        _log_debug_vin("VIN removido por no estar en solicitados")
                    df_zona_pdi = df_zona_pdi[mask_in_solicitados].copy()
                    vin_ser = df_zona_pdi[vin_col_ubic].fillna("").astype(str)
                    vin_upper = vin_ser.str.strip().str.upper()
                    vin_base_ser = vin_ser.map(_normalize_base_vin)
                else:
                    log.info("[validacion] Todos los VINs en zonas objetivo estan en solicitados")
            else:
                log.warning("[validacion] No se pudieron cargar solicitados")
        else:
            log.info("[validacion] URL de solicitados no configurada, sin filtro por hoja solicitados")
    except Exception as e:
        log.warning(f"[validacion] Error aplicando filtro de solicitados: {e}")

    vin_ser = df_zona_pdi[vin_col_ubic].fillna('').astype(str)
    vin_series_pdi = vin_ser.str.strip()
    vin_base_ser = vin_ser.map(_normalize_base_vin)

    if DEBUG_VIN:
        mask_debug = vin_base_ser == DEBUG_VIN
        if bool(mask_debug.any()):
            for _, row in df_zona_pdi[mask_debug].iterrows():
                _log_debug_vin(
                    "VIN presente tras filtros de solicitados. Proceso=%s VIN=%s",
                    row.get(proceso_col, ""),
                    row.get(vin_col_ubic, ""),
                )

    bases_pdi = {base for base in vin_base_ser.tolist() if base}
    conflict_bases: set[str] = set()
    for base in bases_pdi:
        registros_vin = df_ubicacion[df_ubicacion['_validacion_vin_base'] == base]
        if len(registros_vin) > 1:
            zonas_validas = registros_vin['_validacion_zona_obj'].fillna(False)
            if not zonas_validas.all():
                if DEBUG_VIN and base == DEBUG_VIN:
                    _log_debug_vin(
                        "VIN tiene ubicaciones mixtas. Zonas=%s",
                        registros_vin[proceso_col].tolist(),
                    )
                conflict_bases.add(base)

    if conflict_bases:
        ejemplos_conflicto = list(sorted(conflict_bases))[:5]
        log.info(
            "[validacion] Excluyendo %s VINs con ubicaciones mixtas fuera de zonas objetivo. Ejemplos: %s",
            len(conflict_bases),
            ejemplos_conflicto,
        )
        mask_conflict = vin_base_ser.isin(conflict_bases)
        removidos = int(mask_conflict.sum())
        if removidos > 0:
            df_zona_pdi = df_zona_pdi[~mask_conflict].copy()
            vin_ser = df_zona_pdi[vin_col_ubic].fillna('').astype(str)
            vin_series_pdi = vin_ser.str.strip()
            vin_base_ser = vin_ser.map(_normalize_base_vin)
            log.info(f"[validacion] Removidos {removidos} registros por ubicaciones mixtas")
            if DEBUG_VIN and DEBUG_VIN in conflict_bases:
                _log_debug_vin("VIN excluido por ubicaciones mixtas")
        else:
            log.debug("[validacion] No se removieron filas pese a conflict_bases detectados")

    base_to_original: dict[str, str] = {}
    for original, base in zip(vin_series_pdi.tolist(), vin_base_ser.tolist()):
        if not original or not base:
            continue
        base_to_original.setdefault(base, original)

    try:
        excl_entries = get_enabled_validacion_excluded_vins()
        excl_set = {
            (item.get('vin') or '').strip().upper()
            for item in excl_entries
            if item.get('vin')
        }
        if excl_set:
            antes = len(base_to_original)
            base_to_original = {
                base: original
                for base, original in base_to_original.items()
                if original.strip().upper() not in excl_set
            }
            removidos = antes - len(base_to_original)
            if removidos > 0:
                log.info(
                    f"[validacion] Excluyendo {removidos} VINs por tabla validacion_excluded_vins"
                )
    except Exception as e:
        log.warning(f"[validacion] Error aplicando filtro de VINs excluidos: {e}")

    carros_pdi = list(base_to_original.values())
    log.info(f"[validacion] Carros en zona PDI (despues de filtro): {len(carros_pdi)}")

    # Buscar columna de VIN en pintura
    vin_col_pint = None
    for col in df_pintura.columns:
        if "vin" in str(col).lower() or "chasis" in str(col).lower():
            vin_col_pint = col
            break
    
    if vin_col_pint is None:
        log.warning("[validacion] No se encontró columna de VIN en pintura")
        return carros_pdi  # Todos los carros PDI sin validar
    
    df_pintura[vin_col_pint] = df_pintura[vin_col_pint].fillna("").astype(str)
    pintura_base = {
        _normalize_base_vin(v) for v in df_pintura[vin_col_pint].tolist() if _normalize_base_vin(v)
    }
    
    # Carros en PDI que NO están en pintura
    vins_sin_validar: list[str] = []
    base_notificados: set[str] = set()
    for base, original in base_to_original.items():
        if base in base_notificados:
            continue
        if base not in pintura_base:
            vins_sin_validar.append(base)
            base_notificados.add(base)
            if DEBUG_VIN and base == DEBUG_VIN:
                _log_debug_vin("VIN no encontrado en pintura; queda pendiente (usando base)")

    df_ubicacion.drop(columns=['_validacion_vin_base', '_validacion_zona_obj'], inplace=True, errors='ignore')

    if DEBUG_VIN and any(_is_debug_vin(v) for v in vins_sin_validar):
        _log_debug_vin("VIN permanece en lista final de pendientes")

    return vins_sin_validar


def calcular_dias_retraso(vins_sin_validar: list[str], df_flujo: pd.DataFrame, tz: ZoneInfo) -> dict[str, int]:
    """
    Calcula días de retraso para cada VIN.
    
    Busca cuando cada VIN terminó el proceso de "Recepción" en el flujo
    y calcula: días_retraso = hoy - fecha_fin_recepcion
    
    Args:
        vins_sin_validar: Lista de VINs
        df_flujo: DataFrame con flujo de operaciones (2 meses)
        tz: Zona horaria
    
    Returns:
        Dict {VIN: dias_retraso}
    """
    # Buscar columnas relevantes
    log.info(f"[validacion] Columnas disponibles en flujo: {list(df_flujo.columns)}")
    
    vin_col = None
    proceso_col = None
    fin_col = None
    inicio_col = None
    
    for col in df_flujo.columns:
        col_lower = str(col).lower()
        if "vin" in col_lower or "chasis" in col_lower:
            vin_col = col
            log.info(f"[validacion] Columna VIN encontrada: {col}")
        elif "proceso" in col_lower or "flujo" in col_lower:
            proceso_col = col
            log.info(f"[validacion] Columna Proceso encontrada: {col}")
        elif "fin" in col_lower or "termino" in col_lower:
            fin_col = col
            log.info(f"[validacion] Columna Fin encontrada: {col}")
        elif "inicio" in col_lower or "start" in col_lower:
            inicio_col = col
            log.info(f"[validacion] Columna Inicio encontrada: {col}")
    
    if not all([vin_col, proceso_col, (fin_col or inicio_col)]):
        log.warning(
            f"[validacion] Columnas faltantes - VIN: {vin_col}, Proceso: {proceso_col}, "
            f"Fin: {fin_col}, Inicio: {inicio_col}"
        )
        # Retornar todos con retraso desconocido (0)
        return {vin: 0 for vin in vins_sin_validar}
    
    # Preparar DataFrames
    df_flujo[vin_col] = df_flujo[vin_col].fillna("").astype(str)
    df_flujo[proceso_col] = df_flujo[proceso_col].fillna("").astype(str)
    vin_norm_col = "_validacion_vin_base"
    df_flujo[vin_norm_col] = df_flujo[vin_col].map(_normalize_base_vin)
    if fin_col:
        df_flujo[fin_col] = pd.to_datetime(df_flujo[fin_col], errors="coerce")
    if inicio_col:
        df_flujo[inicio_col] = pd.to_datetime(df_flujo[inicio_col], errors="coerce")
    
    # Filtrar solo proceso "Recepción"
    mask_recepcion = df_flujo[proceso_col].str.lower().str.contains("recep", na=False)
    df_recepcion = df_flujo[mask_recepcion].copy()
    
    log.info(f"[validacion] Total registros en flujo: {len(df_flujo)}")
    log.info(f"[validacion] Registros de Recepción encontrados: {len(df_recepcion)}")
    
    if len(df_recepcion) > 0:
        log.info(f"[validacion] Muestra de procesos en recepción: {df_recepcion[proceso_col].head(5).tolist()}")
        log.info(f"[validacion] Muestra de VINs en recepción: {df_recepcion[vin_col].head(5).tolist()}")
        if fin_col:
            log.info(f"[validacion] Muestra de fechas fin: {df_recepcion[fin_col].head(5).tolist()}")
        if inicio_col:
            log.info(f"[validacion] Muestra de fechas inicio: {df_recepcion[inicio_col].head(5).tolist()}")
    
    hoy = datetime.now(tz).date()
    resultado: dict[str, int] = {}
    vins_sin_recepcion: list[str] = []
    
    # Log de los primeros 3 VINs para debug
    vins_sample = vins_sin_validar[:3] if len(vins_sin_validar) > 3 else vins_sin_validar
    log.info(f"[validacion] Procesando {len(vins_sin_validar)} VINs, muestra: {vins_sample}")
    
    for idx, vin in enumerate(vins_sin_validar):
        if not vin:
            continue
        
        # Buscar registros de este VIN en recepción
        vin_base = _normalize_base_vin(vin)
        debug_vin = _is_debug_vin(vin)
        if not vin_base:
            if idx < 3:
                log.warning(f"[validacion] VIN {vin}: no se pudo normalizar VIN base")
            continue

        mask_vin = df_recepcion[vin_norm_col] == vin_base
        registros_vin = df_recepcion[mask_vin]
        
        # Log detallado para los primeros 3 VINs
        if idx < 3:
            log.info(f"[validacion] VIN {vin}: encontrados {len(registros_vin)} registros de recepción")
        if debug_vin:
            _log_debug_vin("Registros de recepcion encontrados=%s", len(registros_vin))
        
        if registros_vin.empty:
            vins_sin_recepcion.append(vin)
            if idx < 3:
                log.warning(f"[validacion] VIN {vin}: NO encontrado en recepción")
            if debug_vin:
                _log_debug_vin("VIN sin registros de recepcion; se excluye del correo")
            continue
        
        # Tomar el registro más reciente con fecha fin válida
        fecha_fin_recepcion = None
        if fin_col:
            registros_validos = registros_vin[registros_vin[fin_col].notna()]
            if idx < 3:
                log.info(f"[validacion] VIN {vin}: {len(registros_validos)} registros con fecha fin válida")
            if not registros_validos.empty:
                fecha_fin_recepcion = registros_validos[fin_col].max()
            if debug_vin:
                _log_debug_vin("Fechas fin validas encontradas=%s", len(registros_validos))
        
        if (fecha_fin_recepcion is None or pd.isna(fecha_fin_recepcion)) and inicio_col:
            registros_inicio = registros_vin[registros_vin[inicio_col].notna()] if inicio_col else None
            if registros_inicio is not None and not registros_inicio.empty:
                fecha_fin_recepcion = registros_inicio[inicio_col].max()
                if idx < 3:
                    log.info(f"[validacion] VIN {vin}: usando fecha inicio {fecha_fin_recepcion} como referencia")
                if debug_vin:
                    _log_debug_vin("Usando fecha inicio como referencia: %s", fecha_fin_recepcion)
        
        if fecha_fin_recepcion is None or pd.isna(fecha_fin_recepcion):
            resultado[vin] = 0
            if idx < 3:
                log.warning(f"[validacion] VIN {vin}: sin fecha válida para calcular retraso")
            if debug_vin:
                _log_debug_vin("Sin fecha valida para calcular dias de retraso")
            continue
        
        # Calcular días de retraso
        fecha_fin_date = fecha_fin_recepcion.date()
        dias_retraso = (hoy - fecha_fin_date).days
        if dias_retraso < 0:
            dias_retraso = 0
        
        if idx < 3:
            log.info(f"[validacion] VIN {vin}: Fecha fin recepción: {fecha_fin_date}, Hoy: {hoy}, Días: {dias_retraso}")
        if debug_vin:
            _log_debug_vin("Fecha fin=%s dias_retraso=%s", fecha_fin_date, dias_retraso)
        
        resultado[vin] = max(0, dias_retraso)  # No negativos
    
    if vins_sin_recepcion:
        muestra_sin_recepcion = vins_sin_recepcion[:5]
        log.info(
            "[validacion] Excluidos %s VINs sin registros de recepción del correo. Ejemplos: %s",
            len(vins_sin_recepcion),
            muestra_sin_recepcion,
        )

    df_flujo.drop(columns=[vin_norm_col], inplace=True, errors="ignore")

    # Log de resultados
    total_con_dias = sum(1 for dias in resultado.values() if dias > 0)
    total_sin_dias = sum(1 for dias in resultado.values() if dias == 0)
    log.info(f"[validacion] Resultados: {total_con_dias} VINs con días > 0, {total_sin_dias} VINs con 0 días")
    
    if total_con_dias > 0:
        # Mostrar algunos ejemplos con días
        ejemplos = [(vin, dias) for vin, dias in resultado.items() if dias > 0][:5]
        log.info(f"[validacion] Ejemplos con días: {ejemplos}")
    
    return resultado


def generar_email_validacion(vins_con_retraso: dict[str, int], tz: ZoneInfo) -> str:
    """
    Genera HTML para el email de validacion.

    Args:
        vins_con_retraso: Dict {VIN: dias_retraso}
        tz: Zona horaria

    Returns:
        HTML string
    """
    now = datetime.now(tz)
    fecha_str = now.strftime("%d/%m/%Y %H:%M")

    total_unidades = len(vins_con_retraso)
    retrasos_positivos = [dias for dias in vins_con_retraso.values() if dias > 0]
    conteo_por_dia = Counter(retrasos_positivos)
    max_retraso = max(retrasos_positivos, default=0)
    
    def _formatear_dias(valor: int) -> str:
        if valor == 1:
            return "1 dia"
        return f"{valor} dias"
    
    dias_ordenados = sorted(conteo_por_dia.keys(), reverse=True)
    filas_resumen: list[str] = []
    if conteo_por_dia:
        for dias in dias_ordenados:
            filas_resumen.append(
                f"""
                <tr>
                    <td>{_formatear_dias(dias)}</td>
                    <td>{conteo_por_dia[dias]}</td>
                </tr>
                """
            )
        
        filas_resumen.append(
            f"""
            <tr class="summary-total">
                <td>Total con retraso</td>
                <td>{sum(conteo_por_dia.values())}</td>
            </tr>
            """
        )
    else:
        filas_resumen.append(
            """
            <tr>
                <td colspan="2">Sin unidades con retraso</td>
            </tr>
            """
        )
    
    resumen_html = "".join(filas_resumen)
    
    vins_ordenados = sorted(vins_con_retraso.items(), key=lambda x: x[1], reverse=True)
    filas_detalle: list[str] = []
    for vin, dias in vins_ordenados:
        if dias > 0:
            etiqueta = _formatear_dias(dias)
        else:
            etiqueta = "Listo para validar hoy (sin retraso)"
        filas_detalle.append(
            f"""
            <tr>
                <td>{vin}</td>
                <td class="delay-cell">{etiqueta}</td>
            </tr>
            """
        )

    filas_detalle_html = "".join(filas_detalle)

    if total_unidades == 0:
        texto_retraso = "No se registran unidades pendientes de validar."
    elif max_retraso > 0:
        texto_retraso = f"Hay {sum(conteo_por_dia.values())} unidades con retraso, siendo el máximo: {max_retraso} días."
    else:
        texto_retraso = (
            "Todas las unidades requieren validacion hoy, sin dias de retraso registrados."
        )

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{
                font-family: 'Calibri', Arial, sans-serif;
                background-color: #ffffff;
                color: #1f1f1f;
                margin: 0;
                padding: 24px;
            }}
            .email-body {{
                max-width: 880px;
                margin: 0 auto;
                line-height: 1.45;
            }}
            p {{
                font-size: 15px;
                margin: 0 0 12px 0;
            }}
            .greeting {{
                margin-bottom: 14px;
            }}
            .generated {{
                font-size: 13px;
                color: #5a6475;
                margin-bottom: 18px;
            }}
            .summary-table,
            .detail-table {{
                width: 100%;
                border-collapse: collapse;
                margin: 16px 0 24px 0;
                font-size: 14px;
            }}
            .summary-table th,
            .summary-table td,
            .detail-table th,
            .detail-table td {{
                border: 1px solid #7d8695;
                padding: 8px 12px;
                text-align: center;
            }}
            .summary-table thead th {{
                background-color: #d9dee7;
                color: #1f1f1f;
                font-weight: 600;
            }}
            .summary-total td {{
                background-color: #c3c9d5;
                font-weight: 600;
            }}
            .detail-table thead th {{
                background-color: #4b5f7f;
                color: #ffffff;
                font-weight: 600;
            }}
            .detail-table tbody tr:nth-child(even) {{
                background-color: #f1f4f9;
            }}
            .delay-cell {{
                font-weight: 600;
            }}
            .closing {{
                margin-top: 20px;
            }}
        </style>
    </head>
    <body>
        <div class="email-body">
            <p class="greeting">Buenos días Srs. ADI,</p>
            <p>Al día de hoy contamos con {total_unidades} unidades sin validar. {texto_retraso}</p>
            <p>Su apoyo para que el día de hoy se puedan realizar las validaciones faltantes.</p>
            <p>Estas unidades retrasan los trabajos y generan saturación en las áreas de espera.</p>

            <table class="summary-table">
                <thead>
                    <tr>
                        <th>Retraso</th>
                        <th>Cantidad de unidades</th>
                    </tr>
                </thead>
                <tbody>
                    {resumen_html}
                </tbody>
            </table>

            <p>Detalle de VINs pendientes:</p>
            <table class="detail-table">
                <thead>
                    <tr>
                        <th>VIN</th>
                        <th>Retraso</th>
                    </tr>
                </thead>
                <tbody>
                    {filas_detalle_html}
                </tbody>
            </table>

            <p class="closing">El día de hoy estamos planificando horas extra con el área de pintura, por lo que necesitamos que todas las unidades estén validadas.</p>
            <p>Quedamos atentos.</p>
        </div>
    </body>
    </html>
    """

    return html


def enviar_email_validacion(html_content: str, tz: ZoneInfo) -> bool:
    """
    Envía el email de validación a los destinatarios configurados.
    
    Args:
        html_content: HTML del email
        tz: Zona horaria
    
    Returns:
        True si se envió exitosamente
    """
    try:
        import sys
        from pathlib import Path
        sys.path.append(str(Path(__file__).parent.parent.parent))
        from email_service_gmail import send_validacion_email
        
        # Obtener destinatarios
        recipients = get_enabled_validacion_emails()
        
        if not recipients:
            log.warning("[validacion] No hay destinatarios configurados")
            return False
        
        emails = [r["email"] for r in recipients]
        
        log.info(f"[validacion] Enviando a {len(emails)} destinatarios: {emails}")
        
        # Enviar email
        success = send_validacion_email(html_content, emails, tz)
        
        return success
        
    except Exception as e:
        log.error(f"[validacion] Error enviando email: {e}", exc_info=True)
        return False

