# dashboard/metrics/ubicacion_metrics.py
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional
import logging
import pandas as pd

from ...dashboard.common import read_any_table, norm, parse_date_any, today_local, gsheet_export_csv_url

log = logging.getLogger("dashboard.metrics.ubicacion")

def parse_ubicacion(path: Path, tz) -> pd.DataFrame:
    df = read_any_table(path)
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

    c_proc   = pick("proceso")
    c_plan   = pick("fecha planificada")
    c_fing   = pick("fecha de ingreso a flujo", "fecha ingreso a flujo")
    c_modelo = pick("modelo")
    c_marca  = pick("marca")
    c_color  = pick("color")
    c_cons   = pick("concesionario")
    c_taller = pick("taller")
    c_vin    = pick("vin")

    if c_proc is None:
        raise RuntimeError("Ubicación sin columna PROCESO")

    df["_PROC"]    = df[c_proc].map(norm)
    df["_UBICACION"] = df[c_proc].astype(str)  # En los reportes, UBICACION = PROCESO
    df["_PLAN"]    = df[c_plan].map(lambda x: parse_date_any(x, tz)) if c_plan else None
    df["_INGRESO"] = df[c_fing].map(lambda x: parse_date_any(x, tz)) if c_fing else None
    if c_taller: df["_TALLER"]=df[c_taller].astype(str)
    if c_vin:    
        df["_VIN"] = df[c_vin].astype(str).str.strip().str.upper()
        # Usar VIN como índice para búsquedas rápidas
        df = df.set_index("_VIN", drop=False)
    if c_modelo: df["_MODELO"]=df[c_modelo].astype(str).str.strip()
    if c_marca:  df["_MARCA"] =df[c_marca].astype(str).str.strip()
    if c_color:  df["_COLOR"] =df[c_color].astype(str).str.strip()
    if c_cons:   df["_CONCESIONARIO"] = df[c_cons].astype(str).str.strip()
    
    return df

def _load_solicitados_set(url: str) -> Optional[set[str]]:
    try:
        exp = gsheet_export_csv_url(url)
        if not exp:
            return None
        df = pd.read_csv(exp)
        cols_map = {c: norm(c).replace("\n", " ").strip() for c in df.columns}
        inv = {v: k for k, v in cols_map.items()}
        chasis_col = inv.get("chasis") or inv.get("numero de chasis")
        if not chasis_col:
            return None
        vin_series = df[chasis_col].dropna().astype(str).map(lambda s: s.strip().upper())
        return set(v for v in vin_series if v)
    except Exception:
        return None

def build_estado_actual(ubic_last: pd.DataFrame, proc_listos: set[str], proc_wait_prefix: str,
                        solicitados_csv_url: str | None = ""):
    d = ubic_last.copy()

    def is_listo(proc: str) -> bool:
        n = norm(proc)
        return any(k in n for k in proc_listos)

    def is_wait(proc: str) -> bool:
        return norm(proc).startswith(proc_wait_prefix)

    d["_LISTO"] = d["_PROC"].apply(is_listo)
    base = d[~d["_LISTO"]].copy()

    # Filtro opcional chasis 'p' (ZE + PDI) con hoja "solicitados"
    try:
        if solicitados_csv_url and "_VIN" in base.columns:
            solicitados = _load_solicitados_set(solicitados_csv_url) or set()
            mask_wait = base["_PROC"].str.contains(r"\bzona\s+de\s+espera\b", case=False, na=False)
            mask_pdi  = base["_PROC"].str.contains("pdi", case=False, na=False)
            vin_ser   = base["_VIN"].astype(str)
            mask_vin_p = vin_ser.str.strip().str.lower().str.endswith("p")
            target_mask = mask_wait & mask_pdi & mask_vin_p
            if solicitados and bool(target_mask.any()):
                mask_in_sheet = vin_ser.str.strip().str.upper().isin(solicitados)
                base = base[~(target_mask & ~mask_in_sheet)].copy()
    except Exception as e:
        log.warning(f"[dashboard] Filtro chasis 'p' falló: {e}")

    g = base.groupby("_PROC").size().reset_index(name="Cantidad")
    total = int(base.shape[0])
    g["% sobre no listos"] = g["Cantidad"].apply(lambda x: round(100.0*x/total,2) if total>0 else 0.0)
    g = g.sort_values("Cantidad", ascending=False)

    waits = base[base["_PROC"].apply(is_wait)]
    gw = waits.groupby("_PROC").size().reset_index(name="Cantidad").sort_values("Cantidad", ascending=False)

    term = int(d["_LISTO"].sum())

    # Vistas amigables
    def _abbr_text(s: str) -> str:
        import re
        t = str(s)
        # Normalización de zonas
        t = re.sub(r'(?i)\bzona\s+de\s+espera\b', 'Z.E', t)
        t = re.sub(r'(?i)\bzona\s+de\s+ingreso\b', 'Z.E Ingreso', t)
        
        # Normalización de procesos
        t = re.sub(r'(?i)\bproceso\s+pdi\b', 'PDI', t)
        t = re.sub(r'(?i)\bcontrol\s+de\s+calidad\b', 'Ctrl. Calidad', t)
        t = re.sub(r'(?i)\bacondicionado\b', 'Acond.', t)
        t = re.sub(r'(?i)\bglp\b', 'GLP', t)
        t = re.sub(r'(?i)\brecepcion\b', 'Recepción', t)
        t = re.sub(r'(?i)\bpintura\b', 'Pintura', t)
        t = re.sub(r'(?i)\blavado\b', 'Lavado', t)
        t = re.sub(r'(?i)\bbocamaza\b', 'Bocamaza', t)
        t = re.sub(r'(?i)\brepuestos\b', 'Repuestos', t)
        t = re.sub(r'(?i)\blistos\b', 'Listos', t)
        
        return t

    dist_show = g.copy()
    dist_show["Proceso actual"] = dist_show["_PROC"].astype(str).map(_abbr_text)
    dist_show = dist_show[["Proceso actual", "Cantidad", "% sobre no listos"]]

    waits_show = gw.copy()
    if not waits_show.empty:
        waits_show["Zona de espera"] = waits_show["_PROC"].astype(str).map(_abbr_text)
        waits_show = waits_show[["Zona de espera", "Cantidad"]]
    else:
        waits_show = pd.DataFrame({"Zona de espera": [], "Cantidad": []})

    return dist_show, waits_show, term, total

def build_plan_hecho(ubic_last: pd.DataFrame, tz) -> tuple[int, int, float|None]:
    d = ubic_last.copy()
    today = today_local(tz)
    d["_PLAN_DATE"] = d["_PLAN"].apply(lambda x: x.date() if isinstance(x, datetime) else None)
    mask_today = d["_PLAN_DATE"].apply(lambda x: x == today)
    plan = int(mask_today.sum())
    term_hoy = int(d[mask_today & d["_PROC"].apply(lambda p: "listos" in norm(p))].shape[0])
    cumpl = None if plan == 0 else round(100.0*term_hoy/plan, 2)
    return plan, term_hoy, cumpl
