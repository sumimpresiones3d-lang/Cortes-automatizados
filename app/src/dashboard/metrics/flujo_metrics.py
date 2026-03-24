# dashboard/metrics/flujo_metrics.py
from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional
import logging
import numpy as np
import pandas as pd

from ...dashboard.common import read_any_table, recover_header, norm, parse_date_any, extract_cut_from_filename

log = logging.getLogger("dashboard.metrics.flujo")


def _get_panos_for_vins(vins: list[str], downloads_dir: Path, tz) -> dict[str, float]:
    """
    Obtiene los paños aprobados por VIN desde el reporte de pintura más reciente.
    
    Args:
        vins: Lista de VINs a buscar
        downloads_dir: Directorio de descargas donde está pintura/
        tz: Zona horaria
        
    Returns:
        dict[VIN, paños]: Diccionario con la suma de paños por VIN
    """
    try:
        pintura_dir = downloads_dir / "pintura"
        if not pintura_dir.exists():
            log.warning("[flujo] Directorio pintura/ no existe")
            return {}
        
        # Buscar archivos .xls, .xlsx y .csv
        candidates = []
        for pattern in ["REPORTE_PINTURA_*.xls", "REPORTE_PINTURA_*.xlsx", "REPORTE_PINTURA_*.csv"]:
            candidates.extend(list(pintura_dir.glob(pattern)))
        candidates = sorted(candidates, key=lambda x: x.stat().st_mtime, reverse=True)
        
        if not candidates:
            log.warning("[flujo] No se encontró reporte de pintura")
            return {}
        
        file_path = candidates[0]
        
   
        from datetime import datetime
        file_mtime = datetime.fromtimestamp(file_path.stat().st_mtime, tz=tz)
        today = datetime.now(tz).date()
        
        if file_mtime.date() != today:
            log.warning(f"[flujo] Reporte de pintura más reciente es de {file_mtime.date()}, no de hoy ({today}). Usando sin paños.")
            return {}
        
        log.info(f"[flujo] Leyendo paños desde: {file_path.name} (modificado: {file_mtime.strftime('%Y-%m-%d %H:%M:%S')})")
        
        try:
            df = read_any_table(file_path)
        except Exception as e:
            log.warning(f"[flujo] Error leyendo reporte de pintura: {e}")
            return {}
        
        if df.empty:
            log.warning("[flujo] DataFrame de pintura vacío")
            return {}
        
        vin_col = None
        panos_col = None
        
        for col in df.columns:
            col_lower = str(col).lower()
            if "vin" in col_lower:
                vin_col = col
            # Buscar columnas con: paños, panos, paos (sin ñ por encoding), nm. paos
            if any(k in col_lower for k in ["paños", "panos", "paos", "nm.", "núm"]):
                panos_col = col
        
        if not vin_col or not panos_col:
            log.warning(f"[flujo] Columnas no encontradas. VIN={vin_col}, Paños={panos_col}")
            return {}
        
        log.info(f"[flujo] Usando columnas: VIN='{vin_col}', Paños='{panos_col}'")
        
        df["_VIN_NORM"] = df[vin_col].astype(str).str.strip().str.upper()
        df["_PANOS"] = pd.to_numeric(df[panos_col], errors="coerce").fillna(0)
        
        panos_por_vin = df.groupby("_VIN_NORM")["_PANOS"].sum().to_dict()
        
        vins_norm = [str(v).strip().upper() for v in vins]
        resultado = {}
        for vin in vins_norm:
            if vin in panos_por_vin:
                resultado[vin] = float(panos_por_vin[vin])
                log.debug(f"[flujo]   VIN {vin}: {panos_por_vin[vin]} paños")
        
        log.info(f"[flujo] Encontrados paños para {len(resultado)}/{len(vins_norm)} VINs")
        return resultado
        
    except Exception as e:
        log.error(f"[flujo] Error obteniendo paños: {e}", exc_info=True)
        return {}


def parse_flujo(path: Path, tz) -> pd.DataFrame:
    df = read_any_table(path)
    df = recover_header(df)
    log.info(f"[dashboard] flujo columnas {path.name}: {list(df.columns)}")

    cols = {c: norm(c) for c in df.columns}

    def pick(*names):
        nset = {norm(n) for n in names}
        for k, v in cols.items():
            if v in nset:
                return k
        for k, v in cols.items():
            for n in nset:
                if n in v:
                    return k
        return None

    c_proc = pick("proceso")
    c_inicio = pick("inicio")
    c_fin = pick("fin")
    c_taller = pick("taller")
    c_vin = pick("vin")
    c_pers = pick("personal")
    c_marca = pick("marca")
    if c_proc is None:
        raise RuntimeError("Flujo sin columna PROCESO")

    df["_PROC"] = df[c_proc].map(norm)
    df["_INICIO"] = df[c_inicio].map(lambda x: parse_date_any(x, tz)) if c_inicio else None
    df["_FIN"] = df[c_fin].map(lambda x: parse_date_any(x, tz)) if c_fin else None
    if c_taller: df["_TALLER"]=df[c_taller].astype(str)
    if c_vin:    df["_VIN"]   = df[c_vin].astype(str)
    if c_pers:   df["_PERSONAL"]=df[c_pers].astype(str)
    if c_marca:  df["_MARCA"] = df[c_marca].astype(str).map(norm)
    
    # Filtro especial: BOCAMAZA + JETOUR no se consideran (solo pasan al siguiente flujo)
    if c_marca:
        bocamaza_jetour = (df["_PROC"] == "bocamaza") & (df["_MARCA"] == "jetour")
        if bocamaza_jetour.any():
            log.info(f"Excluyendo {bocamaza_jetour.sum()} registros BOCAMAZA+JETOUR (no se trabajan)")
            df = df[~bocamaza_jetour].copy()

    df["_CUT"] = extract_cut_from_filename(path, tz)
    return df

def build_cortes(
    flujo_files: Iterable[Path],
    tz,
    proc_keys: list[str],
    listos_count: Optional[int] = None,
    downloads_dir: Optional[Path] = None,
) -> pd.DataFrame:
    rows = []
    for f in flujo_files:
        try:
            d = parse_flujo(f, tz)
        except Exception as e:
            log.warning(f"[dashboard] skip flujo {f.name}: {e}")
            continue
        cut = d["_CUT"].iloc[0]
        if "_FIN" in d.columns:
            completed = d[(~d["_FIN"].isna()) & (d["_FIN"] <= cut)].copy()
        else:
            completed = d.iloc[0:0].copy()

        log.info(
            "[dashboard] corte %s -> registros totales=%s completados=%s",
            f.name,
            len(d),
            len(completed),
        )

        g = completed.groupby("_PROC", dropna=False).size()
        unique_procs = list(g.keys())
        log.info(f"=== DEBUG ARCHIVO: {f.name} ===")
        log.info(f"Procesos completados unicos: {unique_procs}")
        log.info(f"Cantidad total de procesos completados unicos: {len(unique_procs)}")

        for proc in unique_procs:
            from ..common import norm
            normalized = norm(proc) if proc else "None"
            count = g[proc]
            log.info(f"  Proceso: '{proc}' -> Normalizado: '{normalized}' -> Cantidad: {count}")

        log.info(f"Proc_keys buscados: {proc_keys}")

        row = {"Corte": cut.strftime("%H:%M")}
        total = 0
        for k in proc_keys:
            from ..common import norm
            k_norm = norm(k)
            log.info(f"\n--- Buscando '{k}' (normalizado: '{k_norm}') ---")

            matches = []
            for idx, val in g.items():
                idx_norm = norm(idx) if idx else "None"
                if k_norm == idx_norm:
                    matches.append((idx, val))
                    log.info(f"  MATCH: '{idx}' -> '{idx_norm}' = {val}")
                else:
                    log.debug(f"  No match: '{idx}' -> '{idx_norm}' (buscando '{k_norm}')")

            s = int(sum(val for idx, val in matches))
            log.info(f"Total para '{k}': {s} (de {len(matches)} matches)")
            
            # CASO ESPECIAL: Para PINTURA, mostrar paños/carros
            if k_norm == "pintura" and s > 0 and downloads_dir:
                # Obtener VINs de los carros que completaron pintura
                pintura_vins = completed[completed["_PROC"].map(norm) == "pintura"]["_VIN"].tolist() if "_VIN" in completed.columns else []
                
                if pintura_vins:
                    log.info(f"[flujo] Calculando paños para {len(pintura_vins)} VINs de pintura")
                    panos_dict = _get_panos_for_vins(pintura_vins, downloads_dir, tz)
                    total_panos = sum(panos_dict.values())
                    
                    if total_panos > 0:
                        # Formato: "paños / carros" (ejemplo: "15 / 3")
                        row[k.title()] = f"{int(total_panos)} / {s}"
                        log.info(f"[flujo] Pintura: {int(total_panos)} paños / {s} carros")
                    else:
                        # Sin paños encontrados, mostrar solo carros
                        row[k.title()] = s
                        log.warning(f"[flujo] No se encontraron paños para {s} carros de pintura")
                else:
                    row[k.title()] = s
                    log.warning(f"[flujo] Sin VINs disponibles para buscar paños")
            else:
                row[k.title()] = s
            
            total += s
        # NO agregamos columna Total (eliminado según requerimiento)
        rows.append(row)
    if not rows:
        raise RuntimeError("Sin cortes validos para construir la tabla")
    df = pd.DataFrame(rows).sort_values(by="Corte")

    if listos_count is not None:
        df["Listos"] = int(listos_count)
        # Mover columna Listos al final (ya no hay columna Total)
        cols = list(df.columns)
        if "Listos" in cols:
            cols.remove("Listos")
            cols.append("Listos")
            df = df[cols]

    return df

def build_productividad(flujo_last: pd.DataFrame, dur_min_seconds: float, dur_max_minutes: float, proc_keys: list[str]) -> pd.DataFrame:
    d = flujo_last.copy()

    if "_FIN" in d.columns:
        cut_ts = None
        if "_CUT" in d.columns and not d["_CUT"].empty:
            cut_ts = d["_CUT"].iloc[0]
        completed_mask = ~d["_FIN"].isna()
        if cut_ts is not None:
            completed_mask &= d["_FIN"] <= cut_ts
        d = d[completed_mask].copy()
    else:
        d = d.iloc[0:0].copy()

    d["_DUR"] = np.nan
    dur_min = float(dur_min_seconds)
    dur_max = float(dur_max_minutes) * 60.0

    if "_INICIO" in d.columns and "_FIN" in d.columns:
        valid = d[~d["_INICIO"].isna() & ~d["_FIN"].isna()].copy()
        if not valid.empty:
            valid["_DUR"] = (valid["_FIN"] - valid["_INICIO"]).dt.total_seconds()
            valid["_DUR"] = valid["_DUR"].where((valid["_DUR"] >= dur_min) & (valid["_DUR"] <= dur_max))
            means = valid.groupby("_PROC")["_DUR"].mean()
        else:
            means = pd.Series(dtype=float)

        d["_DUR"] = d.apply(
            lambda r: ((r["_FIN"]-r["_INICIO"]).total_seconds()) if (pd.notna(r.get("_INICIO")) and pd.notna(r.get("_FIN"))) else np.nan,
            axis=1
        )
        d["_DUR"] = d["_DUR"].where((d["_DUR"] >= dur_min) & (d["_DUR"] <= dur_max))
        d["_DUR"] = d.apply(lambda r: means.get(r["_PROC"], np.nan) if pd.isna(r["_DUR"]) else r["_DUR"], axis=1)

    rows = []
    for proc, grp in d.groupby("_PROC"):
        dur_sec = grp["_DUR"] if "_DUR" in grp else pd.Series(dtype=float)
        dur_min_series = dur_sec / 60.0
        
        # Verificar que hay datos vÃ¡lidos antes de calcular estadÃ­sticas
        if len(dur_min_series) > 0 and not dur_min_series.isna().all():
            mean = float(np.nanmean(dur_min_series.values))
            mn = float(np.nanmin(dur_min_series.values))
            mx = float(np.nanmax(dur_min_series.values))
        else:
            mean = np.nan
            mn = np.nan
            mx = np.nan
        rows.append({
            "Proceso": proc.title(),
            "Cantidad": len(grp),
            "Tiempo prom. (min)": None if np.isnan(mean) else round(mean,2),
            "T. min. (min)": None if np.isnan(mn) else round(mn,2),
            "T. max. (min)": None if np.isnan(mx) else round(mx,2)
        })
    out = pd.DataFrame(rows)
    if out.empty:
        out = pd.DataFrame(columns=["Proceso", "Cantidad", "Tiempo prom. (min)", "T. min. (min)", "T. max. (min)"])
    proc_order = [k.title() for k in proc_keys]
    out["orden"]=out["Proceso"].apply(lambda x: proc_order.index(x) if x in proc_order else 999)
    out = out.sort_values(["orden","Proceso"]).drop(columns=["orden"])
    return out
