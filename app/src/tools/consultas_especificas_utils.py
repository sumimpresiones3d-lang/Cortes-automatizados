"""
Utilidades para las consultas específicas de VIN.
Se encarga de preparar datasets, mantener copias en CSV y construir mensajes.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Dict, Tuple, Any
from zoneinfo import ZoneInfo
from datetime import datetime
import pandas as pd
import time
import os
import re

from ..log import get_logger
from ..dashboard.metrics.ubicacion_metrics import parse_ubicacion
from ..dashboard.metrics.flujo_metrics import parse_flujo
from ..dashboard.metrics.despacho_metrics import (
    SPREADSHEET_ID_DESPACHO,
    GID_PLANIF_LIMA,
    GID_PLANIF_PROVINCIA,
    GID_EJECUTADOS,
    _load_sheet_as_df,
)
from ..dashboard.common import norm
from .utils_tools import get_renovacion_report_path

log = get_logger("tools.consultas.utils")

CACHE_DIR = Path("downloads/renovacion_automatica")
CACHE_DIR.mkdir(parents=True, exist_ok=True)

PLAN_CACHE_PATH = CACHE_DIR / "planificados_cache.csv"
DESP_CACHE_PATH = CACHE_DIR / "despachos_cache.csv"
UBIC_CACHE_PATH = CACHE_DIR / "ubicacion_cache.csv"
FLUJO_CACHE_PATH = CACHE_DIR / "flujo_cache.csv"

PLAN_CACHE_TTL = int(os.getenv("TOOLS_PLAN_CACHE_TTL", "600"))
DESP_CACHE_TTL = int(os.getenv("TOOLS_DESPACHO_CACHE_TTL", "600"))

PLAN_DATETIME_COLS = ["fecha_planificacion_ts", "fecha_solicitud_ts", "fecha_llegada_ts"]
UBIC_DATETIME_COLS = ["_PLAN", "_INGRESO"]
FLUJO_DATETIME_COLS = ["_INICIO_TS", "_FIN_TS", "_CUT"]
DESP_DATETIME_COLS = ["fecha_despacho_ts"]


def _get_env_value(key: str) -> Optional[str]:
    value = os.getenv(key)
    if value:
        return value
    env_path = Path(".env")
    if not env_path.exists():
        return None
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v.strip()
    except Exception as exc:
        log.debug("[consultas.utils] No se pudo leer .env: %s", exc)
    return None


def _serialize_datetimes(df: pd.DataFrame, columns: List[str]) -> pd.DataFrame:
    out = df.copy()
    for col in columns:
        if col in out.columns:
            out[col] = out[col].apply(
                lambda val: val.isoformat() if isinstance(val, (datetime, pd.Timestamp)) and pd.notna(val) else ""
            )
    return out


def _deserialize_datetimes(df: pd.DataFrame, columns: List[str], tz: ZoneInfo) -> None:
    for col in columns:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
            df[col] = df[col].apply(
                lambda val: val.tz_localize(tz) if isinstance(val, pd.Timestamp) and val.tzinfo is None else val
            )


def _sanitize_vin(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().upper()


def sanitize_vin_inputs(vins: List[str]) -> List[str]:
    cleaned: List[str] = []
    seen = set()
    for raw in vins:
        if raw is None:
            continue
        vin = str(raw).strip().upper()
        if not vin:
            continue
        if vin in seen:
            continue
        seen.add(vin)
        cleaned.append(vin)
    return cleaned


def _rename_columns(df: pd.DataFrame, mapping: Dict[str, str]) -> pd.DataFrame:
    rename: Dict[str, str] = {}
    for col in df.columns:
        normalized = norm(col)
        target = mapping.get(normalized)
        if target:
            rename[col] = target
    return df.rename(columns=rename)


def _prepare_planificados(df: pd.DataFrame, tz: ZoneInfo) -> pd.DataFrame:
    mapping = {
        "vin": "vin",
        "modelo": "modelo",
        "color": "color",
        "concesionario": "concesionario",
        "observaciones": "observaciones",
        "fecha planificacion": "fecha_planificacion",
        "fecha de planificacion": "fecha_planificacion",
        "fecha solicitud": "fecha_solicitud",
        "fecha de solicitud": "fecha_solicitud",
        "fecha llegada": "fecha_llegada",
        "fecha de llegada": "fecha_llegada",
        "ubicacion esum": "ubicacion_esum",
        "ubicacion": "ubicacion_esum",
        "tipo": "tipo_plan",
        "dias de retraso": "dias_retraso",
    }
    df = _rename_columns(df, mapping)
    for col in mapping.values():
        if col not in df.columns:
            df[col] = pd.NA

    df["vin_norm"] = df["vin"].map(_sanitize_vin)

    df["fecha_planificacion_ts"] = pd.to_datetime(df["fecha_planificacion"], errors="coerce", dayfirst=True)
    df["fecha_solicitud_ts"] = pd.to_datetime(df["fecha_solicitud"], errors="coerce", dayfirst=True)
    df["fecha_llegada_ts"] = pd.to_datetime(df["fecha_llegada"], errors="coerce", dayfirst=True)

    for col in PLAN_DATETIME_COLS:
        if col in df.columns:
            df[col] = df[col].apply(
                lambda val: val.tz_localize(tz) if isinstance(val, pd.Timestamp) and val.tzinfo is None else val
            )

    df["dias_retraso"] = pd.to_numeric(df["dias_retraso"], errors="coerce")
    return df


def _prepare_despachos(df: pd.DataFrame, tz: ZoneInfo) -> pd.DataFrame:
    if df.empty:
        return df
    mapping = {
        "vin": "vin",
        "modelo": "modelo",
        "color": "color",
        "dealer": "dealer",
        "cliente final": "cliente_final",
        "provedor": "proveedor",
        "proveedor": "proveedor",
        "ubicacion esum": "ubicacion_esum",
        "destino": "destino",
        "fecha de despacho": "fecha_despacho",
        "fecha": "fecha_registro",
        "observaciones": "observaciones",
    }
    df = _rename_columns(df, mapping)
    for col in mapping.values():
        if col not in df.columns:
            df[col] = pd.NA

    df["vin_norm"] = df["vin"].map(_sanitize_vin)
    df["fecha_despacho_ts"] = pd.to_datetime(df["fecha_despacho"], errors="coerce", dayfirst=True)
    df["fecha_despacho_ts"] = df["fecha_despacho_ts"].apply(
        lambda val: val.tz_localize(tz) if isinstance(val, pd.Timestamp) and val.tzinfo is None else val
    )
    return df


def _prepare_ubicacion(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.reset_index(drop=True).copy()
    vin_col = "_VIN" if "_VIN" in df.columns else "VIN"
    df["vin_norm"] = df[vin_col].map(_sanitize_vin)
    return df


def _prepare_flujo(df: pd.DataFrame, tz: ZoneInfo) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.reset_index(drop=True).copy()
    df["vin_norm"] = df["_VIN"].map(_sanitize_vin) if "_VIN" in df.columns else df["VIN"].map(_sanitize_vin)
    df["_INICIO_TS"] = pd.to_datetime(df.get("_INICIO"), errors="coerce")
    df["_FIN_TS"] = pd.to_datetime(df.get("_FIN"), errors="coerce")
    df["_CUT"] = pd.to_datetime(df.get("_CUT"), errors="coerce")
    for col in ["_INICIO_TS", "_FIN_TS", "_CUT"]:
        if col in df.columns:
            df[col] = df[col].apply(
                lambda val: val.tz_localize(tz) if isinstance(val, pd.Timestamp) and val.tzinfo is None else val
            )
    return df


def _load_csv_with_fallback(path: Path, datetime_cols: List[str], tz: ZoneInfo) -> Optional[pd.DataFrame]:
    if not path.exists():
        return None
    try:
        df = pd.read_csv(path, encoding="utf-8")
        _deserialize_datetimes(df, datetime_cols, tz)
        return df
    except Exception as exc:
        log.warning("[consultas.utils] No se pudo leer cache %s: %s", path.name, exc)
        return None


def load_planificados_df(tz: ZoneInfo) -> pd.DataFrame:
    cache = None
    if PLAN_CACHE_PATH.exists():
        age = time.time() - PLAN_CACHE_PATH.stat().st_mtime
        if age < PLAN_CACHE_TTL:
            cache = _load_csv_with_fallback(PLAN_CACHE_PATH, PLAN_DATETIME_COLS, tz)
    if cache is not None:
        return cache

    url = _get_env_value("PLANIFICACION_SHEET_URL") or ""
    if not url:
        log.warning("[consultas.utils] PLANIFICACION_SHEET_URL no configurada")
        cached = _load_csv_with_fallback(PLAN_CACHE_PATH, PLAN_DATETIME_COLS, tz)
        if cached is not None:
            return cached
        return pd.DataFrame()

    try:
        df_raw = pd.read_csv(url, encoding="utf-8")
    except Exception as exc:
        log.error("[consultas.utils] Error descargando planificados: %s", exc, exc_info=True)
        cached = _load_csv_with_fallback(PLAN_CACHE_PATH, PLAN_DATETIME_COLS, tz)
        if cached is not None:
            return cached
        return pd.DataFrame()

    df_norm = _prepare_planificados(df_raw, tz)
    to_write = _serialize_datetimes(df_norm, PLAN_DATETIME_COLS)
    to_write.to_csv(PLAN_CACHE_PATH, index=False, encoding="utf-8")
    return df_norm


def load_despachos_df(tz: ZoneInfo) -> pd.DataFrame:
    cache = None
    if DESP_CACHE_PATH.exists():
        age = time.time() - DESP_CACHE_PATH.stat().st_mtime
        if age < DESP_CACHE_TTL:
            cache = _load_csv_with_fallback(DESP_CACHE_PATH, DESP_DATETIME_COLS, tz)
    if cache is not None:
        return cache

    frames: List[pd.DataFrame] = []
    for gid in (GID_PLANIF_LIMA, GID_PLANIF_PROVINCIA, GID_EJECUTADOS):
        try:
            df = _load_sheet_as_df(SPREADSHEET_ID_DESPACHO, gid)
        except Exception as exc:
            log.error("[consultas.utils] Error leyendo sheet despachos %s: %s", gid, exc, exc_info=True)
            continue
        if df is not None and not df.empty:
            frames.append(df)

    if not frames:
        cached = _load_csv_with_fallback(DESP_CACHE_PATH, DESP_DATETIME_COLS, tz)
        if cached is not None:
            return cached
        return pd.DataFrame()

    merged = pd.concat(frames, ignore_index=True)
    df_norm = _prepare_despachos(merged, tz)
    to_write = _serialize_datetimes(df_norm, DESP_DATETIME_COLS)
    to_write.to_csv(DESP_CACHE_PATH, index=False, encoding="utf-8")
    return df_norm


def load_ubicacion_df(tz: ZoneInfo) -> pd.DataFrame:
    source = get_renovacion_report_path("ubicacion")
    if not source or not source.exists():
        raise FileNotFoundError("No se encontró el archivo de ubicación")

    cache_mtime = UBIC_CACHE_PATH.stat().st_mtime if UBIC_CACHE_PATH.exists() else 0
    if cache_mtime >= source.stat().st_mtime:
        cached = _load_csv_with_fallback(UBIC_CACHE_PATH, UBIC_DATETIME_COLS, tz)
        if cached is not None:
            return _prepare_ubicacion(cached)

    df_raw = parse_ubicacion(source, tz)
    df_norm = _prepare_ubicacion(df_raw)
    to_write = _serialize_datetimes(df_norm, UBIC_DATETIME_COLS)
    to_write.to_csv(UBIC_CACHE_PATH, index=False, encoding="utf-8")
    return df_norm


def load_flujo_df(tz: ZoneInfo) -> pd.DataFrame:
    source = get_renovacion_report_path("flujo_2meses")
    if not source or not source.exists():
        raise FileNotFoundError("No se encontró el reporte de flujo")

    cache_mtime = FLUJO_CACHE_PATH.stat().st_mtime if FLUJO_CACHE_PATH.exists() else 0
    if cache_mtime >= source.stat().st_mtime:
        cached = _load_csv_with_fallback(FLUJO_CACHE_PATH, FLUJO_DATETIME_COLS, tz)
        if cached is not None:
            return cached

    df_raw = parse_flujo(source, tz)
    df_norm = _prepare_flujo(df_raw, tz)
    to_write = _serialize_datetimes(df_norm, FLUJO_DATETIME_COLS)
    to_write.to_csv(FLUJO_CACHE_PATH, index=False, encoding="utf-8")
    return df_norm


def _collect_matching_vins(fragment: str, datasets: List[Tuple[pd.DataFrame, str]]) -> List[str]:
    if not fragment:
        return []
    pattern = re.escape(fragment)
    matches: set[str] = set()
    for df, column in datasets:
        if df is None or df.empty or column not in df.columns:
            continue
        series = df[column].fillna("").astype(str).str.strip().str.upper()
        mask = series.str.contains(pattern, regex=True, na=False)
        if mask.any():
            matches.update(series[mask].tolist())
    return sorted(matches)


def _format_datetime(val: Any, include_time: bool = True) -> Optional[str]:
    if isinstance(val, pd.Timestamp):
        if pd.isna(val):
            return None
        fmt = "%d/%m/%Y %H:%M" if include_time else "%d/%m/%Y"
        return val.tz_convert("America/Lima").strftime(fmt) if val.tzinfo else val.strftime(fmt)
    if isinstance(val, datetime):
        fmt = "%d/%m/%Y %H:%M" if include_time else "%d/%m/%Y"
        return val.strftime(fmt)
    if val in (None, "", pd.NA):
        return None
    try:
        parsed = pd.to_datetime(val, errors="coerce", dayfirst=True)
    except Exception:
        return None
    if pd.isna(parsed):
        return None
    fmt = "%d/%m/%Y %H:%M" if include_time else "%d/%m/%Y"
    return parsed.strftime(fmt)


def _extract_text(row: pd.Series, candidates: List[str]) -> Optional[str]:
    for col in candidates:
        if col not in row.index or pd.isna(row[col]):
            continue
        text = str(row[col]).strip()
        if text and text.lower() != "nan":
            return text
    return None


def _build_vin_summary(
    vin: str,
    ubic_df: pd.DataFrame,
    flujo_df: pd.DataFrame,
    plan_df: pd.DataFrame,
    desp_df: pd.DataFrame,
) -> List[str]:
    lines: List[str] = [f"VIN: {vin}"]
    plan_rows = plan_df[plan_df["vin_norm"] == vin] if not plan_df.empty and "vin_norm" in plan_df.columns else pd.DataFrame()
    ubic_rows = ubic_df[ubic_df["vin_norm"] == vin] if not ubic_df.empty and "vin_norm" in ubic_df.columns else pd.DataFrame()
    flujo_rows = flujo_df[flujo_df["vin_norm"] == vin] if not flujo_df.empty and "vin_norm" in flujo_df.columns else pd.DataFrame()
    desp_rows = desp_df[desp_df["vin_norm"] == vin] if not desp_df.empty and "vin_norm" in desp_df.columns else pd.DataFrame()

    marca = modelo = color = concesionario = None
    if not plan_rows.empty:
        plan_sorted = plan_rows.sort_values(by=["fecha_planificacion_ts"], ascending=False, na_position="last")
        plan_entry = plan_sorted.iloc[0]
        marca = _extract_text(plan_entry, ["marca"])
        modelo = _extract_text(plan_entry, ["modelo"])
        color = _extract_text(plan_entry, ["color"])
        concesionario = _extract_text(plan_entry, ["concesionario"])
    if not ubic_rows.empty:
        ubic_entry = ubic_rows.iloc[0]
        marca = marca or _extract_text(ubic_entry, ["_MARCA", "MARCA"])
        modelo = modelo or _extract_text(ubic_entry, ["_MODELO", "MODELO"])
        color = color or _extract_text(ubic_entry, ["_COLOR", "COLOR"])
        concesionario = concesionario or _extract_text(ubic_entry, ["_CONCESIONARIO", "CONCESIONARIO"])
    if not desp_rows.empty:
        desp_entry_aux = desp_rows.iloc[0]
        modelo = modelo or _extract_text(desp_entry_aux, ["modelo", "MODELO"])
        color = color or _extract_text(desp_entry_aux, ["color", "COLOR"])

    general: List[str] = []
    if marca:
        general.append(f"- Marca: {marca}")
    if modelo:
        general.append(f"- Modelo: {modelo}")
    if color:
        general.append(f"- Color: {color}")
    if concesionario:
        general.append(f"- Concesionario: {concesionario}")
    lines.extend(general)

    if not plan_rows.empty:
        plan_entry = plan_rows.sort_values(by=["fecha_planificacion_ts"], ascending=False, na_position="last").iloc[0]
        section: List[str] = []
        fecha_plan = _format_datetime(plan_entry.get("fecha_planificacion_ts"), include_time=False)
        if fecha_plan:
            section.append(f"  • Fecha planificada: {fecha_plan}")
        tipo = _extract_text(plan_entry, ["tipo_plan"])
        if tipo:
            section.append(f"  • Tipo: {tipo}")
        dias = plan_entry.get("dias_retraso")
        if pd.notna(dias):
            section.append(f"  • Días de retraso: {int(dias)}")
        ubic_plan = _extract_text(plan_entry, ["ubicacion_esum"])
        if ubic_plan:
            section.append(f"  • Ubicación planificada: {ubic_plan}")
        fecha_sol = _format_datetime(plan_entry.get("fecha_solicitud_ts"), include_time=False)
        if fecha_sol:
            section.append(f"  • Solicitud: {fecha_sol}")
        fecha_llegada = _format_datetime(plan_entry.get("fecha_llegada_ts"), include_time=False)
        if fecha_llegada:
            section.append(f"  • Llegada: {fecha_llegada}")
        obs = _extract_text(plan_entry, ["observaciones"])
        if obs:
            section.append(f"  • Observaciones: {obs}")
        if section:
            lines.append("Planificación:")
            lines.extend(section)

    if not ubic_rows.empty:
        ubic_entry = ubic_rows.iloc[0]
        section = []
        proceso = _extract_text(ubic_entry, ["_UBICACION", "_PROC", "PROCESO"])
        if proceso:
            section.append(f"  • Proceso: {proceso}")
        estado = _extract_text(ubic_entry, ["ESTADO"])
        if estado:
            section.append(f"  • Estado: {estado}")
        taller = _extract_text(ubic_entry, ["_TALLER", "TALLER"])
        if taller:
            section.append(f"  • Taller: {taller}")
        plan_dt = _format_datetime(ubic_entry.get("_PLAN"), include_time=False)
        if plan_dt:
            section.append(f"  • Fecha planificada (ubicación): {plan_dt}")
        ingreso_dt = _format_datetime(ubic_entry.get("_INGRESO"), include_time=False)
        if ingreso_dt:
            section.append(f"  • Ingreso a flujo: {ingreso_dt}")
        obs = _extract_text(ubic_entry, ["OBSERVACIONES"])
        if obs:
            section.append(f"  • Observaciones: {obs}")
        if section:
            lines.append("Ubicación actual:")
            lines.extend(section)

    if not flujo_rows.empty:
        flujo_tmp = flujo_rows.copy()
        flujo_tmp["_ORDER"] = flujo_tmp["_FIN_TS"]
        flujo_tmp.loc[flujo_tmp["_ORDER"].isna(), "_ORDER"] = flujo_tmp["_INICIO_TS"]
        flujo_tmp = flujo_tmp.sort_values(by=["_ORDER"], ascending=False, na_position="last")
        flujo_entry = flujo_tmp.iloc[0]
        section = []
        proceso = _extract_text(flujo_entry, ["PROCESO"])
        if proceso:
            section.append(f"  • Proceso: {proceso}")
        inicio = _format_datetime(flujo_entry.get("_INICIO_TS"))
        if inicio:
            section.append(f"  • Inicio: {inicio}")
        fin = _format_datetime(flujo_entry.get("_FIN_TS"))
        if fin:
            section.append(f"  • Fin: {fin}")
        personal = _extract_text(flujo_entry, ["_PERSONAL", "PERSONAL"])
        if personal:
            section.append(f"  • Personal: {personal}")
        tiempo = _extract_text(flujo_entry, ["TIEMPO"])
        if tiempo:
            section.append(f"  • Duración: {tiempo}")
        if section:
            lines.append("Flujo (último registro):")
            lines.extend(section)

    if not desp_rows.empty:
        desp_tmp = desp_rows.copy()
        if "fecha_despacho_ts" in desp_tmp.columns:
            desp_tmp = desp_tmp.sort_values(by=["fecha_despacho_ts"], ascending=False, na_position="last")
        desp_entry = desp_tmp.iloc[0]
        section = []
        fecha_despacho = _format_datetime(desp_entry.get("fecha_despacho_ts"))
        if fecha_despacho:
            section.append(f"  • Fecha despacho: {fecha_despacho}")
        destino = _extract_text(desp_entry, ["destino"])
        if destino:
            section.append(f"  • Destino: {destino}")
        dealer = _extract_text(desp_entry, ["dealer"])
        if dealer:
            section.append(f"  • Dealer: {dealer}")
        cliente = _extract_text(desp_entry, ["cliente_final"])
        if cliente:
            section.append(f"  • Cliente final: {cliente}")
        proveedor = _extract_text(desp_entry, ["proveedor"])
        if proveedor:
            section.append(f"  • Proveedor: {proveedor}")
        ubic = _extract_text(desp_entry, ["ubicacion_esum"])
        if ubic:
            section.append(f"  • Ubicación despacho: {ubic}")
        obs = _extract_text(desp_entry, ["observaciones"])
        if obs:
            section.append(f"  • Observaciones: {obs}")
        if section:
            lines.append("Despacho:")
            lines.extend(section)

    if len(lines) == 1:
        lines.append("- Sin información disponible.")
    return lines


def build_vin_detail_message(
    vins: List[str],
    tz: ZoneInfo,
    max_matches: Optional[int] = None,
) -> str:
    queries = sanitize_vin_inputs(vins)
    if not queries:
        return "❌ Debes proporcionar al menos un VIN válido."

    try:
        ubic_df = load_ubicacion_df(tz)
    except FileNotFoundError:
        log.warning("[consultas.utils] Reporte de ubicación no disponible.")
        ubic_df = pd.DataFrame()
    except Exception as exc:
        log.error("[consultas.utils] Error cargando ubicación: %s", exc, exc_info=True)
        ubic_df = pd.DataFrame()

    try:
        flujo_df = load_flujo_df(tz)
    except FileNotFoundError:
        log.warning("[consultas.utils] Reporte de flujo no disponible.")
        flujo_df = pd.DataFrame()
    except Exception as exc:
        log.error("[consultas.utils] Error cargando flujo: %s", exc, exc_info=True)
        flujo_df = pd.DataFrame()

    plan_df = load_planificados_df(tz)
    desp_df = load_despachos_df(tz)

    datasets = [
        (plan_df, "vin_norm"),
        (ubic_df, "vin_norm"),
        (flujo_df, "vin_norm"),
        (desp_df, "vin_norm"),
    ]

    lines: List[str] = []
    lines.append(f"DETALLE DE VIN - {len(queries)} término(s)")
    lines.append("=" * 60)
    lines.append("")

    total_matches = 0
    for query in queries:
        matches = _collect_matching_vins(query, datasets)
        truncated = False
        if max_matches is not None and len(matches) > max_matches:
            matches = matches[:max_matches]
            truncated = True

        lines.append(f"[Consulta] {query}")
        lines.append("-" * 40)

        if not matches:
            lines.append("Sin coincidencias encontradas.")
            lines.append("")
            continue

        lines.append(f"Coincidencias: {len(matches)}")
        if truncated:
            lines.append(f"Mostrando las primeras {len(matches)} (límite configurado).")
        lines.append("")

        for idx, vin in enumerate(matches, start=1):
            lines.append(f"Resultado {idx} de {len(matches)}")
            summary = _build_vin_summary(vin, ubic_df, flujo_df, plan_df, desp_df)
            lines.extend(summary)
            lines.append("")
            total_matches += 1

        lines.append("=" * 60)
        lines.append("")

    if total_matches == 0:
        lines.append("No se encontraron coincidencias para los VINs proporcionados.")
    else:
        lines.append(f"Total de coincidencias entregadas: {total_matches}")

    return "\n".join(lines).strip()
