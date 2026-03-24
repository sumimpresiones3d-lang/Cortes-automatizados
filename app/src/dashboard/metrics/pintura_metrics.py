# dashboard/metrics/pintura_metrics.py
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict
import numpy as np
import pandas as pd

def get_pintura_data(downloads_dir: Path, tz) -> Dict[str, float]:
    """
    Devuelve {"total_mes": x, "total_hoy": y} leyendo el archivo más reciente
    REPORTE_PINTURA_*.xls/xlsx.
    
    NOTA: El archivo contiene 2 meses de datos (para validación y otros usos)
    - total_mes: suma solo de paños del MES ACTUAL (desde inicio del mes hasta hoy)
    - total_hoy: suma solo de paños de HOY
    """
    try:
        pintura_dir = downloads_dir / "pintura"
        # Buscar archivos .xls, .xlsx y .csv
        candidates = []
        for pattern in ["REPORTE_PINTURA_*.xls", "REPORTE_PINTURA_*.xlsx", "REPORTE_PINTURA_*.csv"]:
            candidates.extend(list(pintura_dir.glob(pattern)))
        candidates = sorted(candidates, key=lambda x: x.stat().st_mtime, reverse=True)
        if not candidates:
            return {"total_mes": 0.0, "total_hoy": 0.0}

        file_path = candidates[0]
        if not file_path.exists() or file_path.stat().st_size == 0:
            return {"total_mes": 0.0, "total_hoy": 0.0}

        # Lectura robusta independiente de la extensión
        from ..common import read_any_table
        try:
            df = read_any_table(file_path)
        except Exception as e:
            log.warning(f"[pintura] Error leyendo reporte de pintura: {e}")
            return {"total_mes": 0.0, "total_hoy": 0.0}

        if df.empty:
            return {"total_mes": 0.0, "total_hoy": 0.0}

        panos_col = None
        for col in df.columns:
            cl = str(col).lower()
            # Buscar columnas con: paños, panos, paos (sin ñ por encoding), nm. paos, total
            if any(k in cl for k in ["paños", "panos", "paos", "nm."]):
                panos_col = col
                break
        if panos_col is None:
            return {"total_mes": 0.0, "total_hoy": 0.0}

        # Estructura propia (legacy)
        if "Paños del Mes" in df.columns and "Paños de Hoy" in df.columns:
            total_mes = float(pd.to_numeric(df["Paños del Mes"], errors="coerce").sum())
            total_hoy = float(pd.to_numeric(df["Paños de Hoy"], errors="coerce").sum())
            return {"total_mes": total_mes, "total_hoy": total_hoy}

        # Estructura del sistema
        fecha_col = None
        for col in df.columns:
            if "fecha" in str(col).lower():
                fecha_col = col
                break

        if fecha_col:
            df[panos_col] = pd.to_numeric(df[panos_col], errors="coerce")
            df["fecha_parsed"] = pd.to_datetime(df[fecha_col], errors="coerce")
            df_valid = df.dropna(subset=["fecha_parsed", panos_col])

            now = datetime.now(tz)
            hoy = now.date()
            inicio_mes = now.replace(day=1).date()

            # total_mes: solo paños del MES ACTUAL (desde inicio del mes hasta hoy)
            df_mes = df_valid[df_valid["fecha_parsed"].dt.date >= inicio_mes]
            total_mes = float(df_mes[panos_col].sum())

            # total_hoy: solo paños de hoy
            df_hoy = df_valid[df_valid["fecha_parsed"].dt.date == hoy]
            total_hoy = float(df_hoy[panos_col].sum())
        else:
            # Si no hay columna de fecha, sumar todos (asumiendo mes actual)
            total_mes = float(pd.to_numeric(df[panos_col], errors="coerce").sum())
            total_hoy = 0.0

        return {
            "total_mes": total_mes if not np.isnan(total_mes) else 0.0,
            "total_hoy": total_hoy if not np.isnan(total_hoy) else 0.0,
        }
    except Exception:
        return {"total_mes": 0.0, "total_hoy": 0.0}
