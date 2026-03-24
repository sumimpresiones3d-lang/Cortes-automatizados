from __future__ import annotations

import logging
from collections import Counter
from typing import Dict, Tuple
import unicodedata

import pandas as pd
import requests
from io import StringIO

log = logging.getLogger("dashboard.metrics.entregas_zona")

URL_ENTREGAS_ZONA = "https://docs.google.com/spreadsheets/d/1w56CxJlyztpajgfOVDOfu-Fag2lYOBEfWVylVZRddjc/export?format=csv&gid=1001142548"

ESTADOS_VALIDOS = {"aceptado", "rechazado", "pendiente", "no_revisado"}


def _norm_col(value: str) -> str:
    """Normaliza nombres de columnas para matching flexible."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFKD", str(value)).strip().lower()
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.replace(" ", "").replace("_", "")


def _load_csv_from_url(url: str) -> pd.DataFrame:
    """Descarga y carga el CSV desde Google Sheets."""
    try:
        log.info(f"[entregas_zona] Descargando desde: {url[:80]}...")
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        df = pd.read_csv(StringIO(response.text), header=1)
        log.info(f"[entregas_zona] CSV cargado: {len(df)} filas, {len(df.columns)} columnas")
        return df
    except Exception as exc:
        log.error(f"[entregas_zona] Error cargando CSV: {exc}")
        return pd.DataFrame()


def _clasificar_estado(value: str) -> str:
    """Normaliza el valor del campo JOTFORM a un estado canon."""
    if value is None:
        return "no_revisado"

    val = str(value).strip().lower()
    if not val or val in {"nan", "none"}:
        return "no_revisado"
    if "no revisado" in val:
        return "no_revisado"
    if "pendiente" in val:
        return "pendiente"
    if "rechaz" in val:
        return "rechazado"
    if "acept" in val:
        return "aceptado"
    return "desconocido"


def _prepare_entregas_dataframe() -> Tuple[pd.DataFrame, Dict[str, str]]:
    """Descarga el CSV y agrega columnas normalizadas (VIN y estado)."""
    df_raw = _load_csv_from_url(URL_ENTREGAS_ZONA)
    if df_raw.empty:
        return pd.DataFrame(), {}

    norm_map = {_norm_col(col): col for col in df_raw.columns}
    vin_col = norm_map.get("vin")
    jotform_col = next((col for norm, col in norm_map.items() if "jotform" in norm), None)

    if not vin_col or not jotform_col:
        log.warning(f"[entregas_zona] Columnas no encontradas - VIN: {vin_col}, JOTFORM: {jotform_col}")
        return pd.DataFrame(), {}

    df = df_raw.copy()
    df[vin_col] = df[vin_col].fillna("").astype(str).str.strip().str.upper()
    df = df[df[vin_col] != ""]

    if df.empty:
        log.warning("[entregas_zona] No hay filas con VIN valido despues de limpiar")
        return pd.DataFrame(), {}

    estado_col = "_estado_canon"
    df[estado_col] = df[jotform_col].apply(_clasificar_estado)

    column_map = {
        "vin": vin_col,
        "estado": estado_col,
        "modelo": norm_map.get("modelo"),
        "color": norm_map.get("color"),
        "observaciones": norm_map.get("observaciones"),
        "ubicacion": norm_map.get("ubicacionesum") or norm_map.get("ubicacion"),
    }

    return df, column_map


def get_entregas_zona_data() -> dict:
    """Calcula el resumen de entregas a zona segun estado."""
    entregas_df, column_map = _prepare_entregas_dataframe()
    result = {
        "no_revisado": 0,
        "pendiente": 0,
        "rechazado": 0,
        "aceptado": 0,
        "total": 0,
    }

    if entregas_df.empty:
        log.warning("[entregas_zona] CSV de entregas a zona vacio")
        return result

    estado_col = column_map["estado"]
    conteo = Counter(entregas_df[estado_col])
    for estado, cantidad in conteo.items():
        if estado in result:
            result[estado] = int(cantidad)
        elif estado == "desconocido":
            log.info(f"[entregas_zona] Estados desconocidos detectados: {cantidad}")

    result["total"] = result["no_revisado"] + result["pendiente"] + result["rechazado"] + result["aceptado"]

    log.info(
        "[entregas_zona] Total:%s - No Revisado:%s, Pendiente:%s, Rechazado:%s, Aceptado:%s",
        result["total"],
        result["no_revisado"],
        result["pendiente"],
        result["rechazado"],
        result["aceptado"],
    )
    return result


def get_entregas_zona_detalle(estado: str = "all") -> dict:
    """Retorna detalle de VINs por estado."""
    entregas_df, column_map = _prepare_entregas_dataframe()
    if entregas_df.empty:
        return {
            "total": 0,
            "estado": estado,
            "estados_disponibles": sorted(ESTADOS_VALIDOS),
            "items": [],
        }

    estado_alias = {
        "all": "all",
        "todo": "all",
        "todos": "all",
        "aceptada": "aceptado",
        "aceptadas": "aceptado",
        "aceptado": "aceptado",
        "rechazado": "rechazado",
        "rechazados": "rechazado",
        "retrasado": "rechazado",
        "retrasados": "rechazado",
        "pendiente": "pendiente",
        "pendientes": "pendiente",
        "no_revisado": "no_revisado",
        "no-revisado": "no_revisado",
        "norevisado": "no_revisado",
        "no revisado": "no_revisado",
        "desconocido": "desconocido",
    }

    estado_key = estado_alias.get(str(estado).lower().strip(), str(estado).lower().strip())
    estado_col = column_map["estado"]

    if estado_key == "all":
        filtered_df = entregas_df
        estado_display = "Todos"
    else:
        filtered_df = entregas_df[entregas_df[estado_col] == estado_key]
        estado_display = estado_key.replace("_", " ").title()

    vin_col = column_map["vin"]
    modelo_col = column_map.get("modelo")
    color_col = column_map.get("color")
    obs_col = column_map.get("observaciones")
    ubic_col = column_map.get("ubicacion")

    items = []
    for _, row in filtered_df.iterrows():
        item = {
            "vin": row.get(vin_col, ""),
            "modelo": row.get(modelo_col, "N/A") if modelo_col else "N/A",
            "color": row.get(color_col, "N/A") if color_col else "N/A",
            "estado": row.get(estado_col, "N/A").replace("_", " ").title(),
        }
        if obs_col:
            item["observaciones"] = row.get(obs_col, "")
        if ubic_col:
            item["ubicacion"] = row.get(ubic_col, "")
        items.append(item)

    return {
        "total": int(len(filtered_df)),
        "estado": estado_display,
        "estados_disponibles": sorted(ESTADOS_VALIDOS.union({"desconocido"})),
        "items": items,
    }



