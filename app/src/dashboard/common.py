# dashboard/common.py
from __future__ import annotations

from datetime import datetime, date
from pathlib import Path
from typing import Optional
import io
import logging
import re

import pandas as pd

log = logging.getLogger("dashboard.common")

# --------- helpers de normalización/fechas ----------

def norm(s) -> str:
    if pd.isna(s):
        return ""
    t = str(s).replace("\u00a0", " ")
    t = (t.replace("Á","A").replace("É","E").replace("Í","I").replace("Ó","O").replace("Ú","U")
           .replace("á","a").replace("é","e").replace("í","i").replace("ó","o").replace("ú","u"))
    return " ".join(t.strip().lower().split())

def today_local(tz) -> date:
    now = datetime.now(tz)
    return date(now.year, now.month, now.day)

def parse_date_any(s, tz, fmt: Optional[str] = None):
    if pd.isna(s) or str(s).strip() == "":
        return None
    t = str(s).strip()
    if t in ("0000-00-00 00:00:00", "0000-00-00"):
        return None
    from datetime import datetime as _dt
    if fmt:
        try:
            return _dt.strptime(t, fmt).replace(tzinfo=tz)
        except Exception:
            return None
    for f in ("%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            dt = _dt.strptime(t, f)
            return dt.replace(tzinfo=tz)
        except Exception:
            pass
    try:
        return pd.to_datetime(t, errors="coerce").to_pydatetime().replace(tzinfo=tz)
    except Exception:
        return None

def extract_cut_from_filename(p: Path, tz) -> datetime:
    stem = p.stem
    parts = stem.split("_")
    ymd = None
    hms = None
    for w in parts:
        if len(w) == 8 and w.isdigit():
            ymd = w
        if (len(w) == 6 and w.isdigit()) or (len(w) == 8 and w.count("-") == 2):
            hms = w.replace("-", "")
    from datetime import datetime as _dt
    if ymd:
        try:
            if hms and len(hms) == 6:
                return _dt.strptime(ymd + hms, "%Y%m%d%H%M%S").replace(tzinfo=tz)
            return _dt.strptime(ymd, "%Y%m%d").replace(tzinfo=tz)
        except Exception:
            pass
    try:
        return _dt.fromtimestamp(p.stat().st_mtime, tz=tz)
    except Exception:
        return _dt.now(tz)

# --------- lectura robusta de tabla ----------

def read_any_table(path: Path) -> pd.DataFrame:
    """Lee XLS/XLSX/HTML/CSV en DataFrame de forma robusta."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except Exception:
        head = b""
    head_low = head.lower()
    looks_html = b"<html" in head_low or b"<table" in head_low or b"<!doctype html" in head_low

    if looks_html:
        for enc in ("utf-8", "latin-1"):
            try:
                html = path.read_bytes().decode(enc, errors="ignore")
                tables = pd.read_html(io.StringIO(html), flavor="bs4")
                if tables:
                    log.info(f"[dashboard] read_html (sniff) OK: {path.name} enc={enc}")
                    return tables[0]
            except Exception:
                pass

    try:
        df = pd.read_excel(path)
        log.info(f"[dashboard] read_excel OK: {path.name}")
        return df
    except Exception:
        pass

    try:
        tables = pd.read_html(path, flavor="bs4")
        if tables:
            log.info(f"[dashboard] read_html OK: {path.name}")
            return tables[0]
    except Exception:
        pass

    for enc in ("utf-8", "latin-1"):
        try:
            df = pd.read_csv(path, sep=None, engine="python", encoding=enc, on_bad_lines="skip")
            first_col = str(df.columns[0]).strip().lower()
            if first_col.startswith("<"):
                raise ValueError("HTML detectado como CSV; forzar parser HTML.")
            log.info(f"[dashboard] read_csv autodetect OK ({enc}): {path.name}")
            return df
        except Exception:
            pass

    for enc in ("utf-8", "latin-1"):
        for sep in (";", ",", "\t"):
            try:
                df = pd.read_csv(path, sep=sep, encoding=enc, on_bad_lines="skip")
                first_col = str(df.columns[0]).strip().lower()
                if first_col.startswith("<"):
                    raise ValueError("HTML detectado como CSV; forzar parser HTML.")
                log.info(f"[dashboard] read_csv sep='{sep}' enc='{enc}' OK: {path.name}")
                return df
            except Exception:
                continue

    raise RuntimeError(f"No pude leer la tabla desde: {path.name}")

def recover_header(df: pd.DataFrame) -> pd.DataFrame:
    header_keys = {"taller","proceso","vin","marca","modelo","color","personal","inicio","fin"}
    if isinstance(df.columns, pd.MultiIndex):
        df = df.copy()
        df.columns = [" ".join([str(x) for x in col if str(x) != "nan"]).strip() for col in df.columns]
    if {norm(c) for c in df.columns} & header_keys:
        return df
    limit = min(15, len(df))
    for i in range(limit):
        row = [norm(x) for x in df.iloc[i].tolist()]
        if set(row) & header_keys:
            df2 = df.copy()
            df2.columns = [str(x) for x in df2.iloc[i].tolist()]
            df2 = df2.drop(df2.index[:i+1]).reset_index(drop=True)
            return df2
    return df

def gsheet_export_csv_url(url: str) -> str:
    if not url:
        return ""
    m = re.search(r"/spreadsheets/d/([^/]+)/", url)
    if not m:  # puede ser ya CSV directo
        return url
    file_id = m.group(1)
    gid_m = re.search(r"[?&#]gid=(\d+)", url)
    gid = gid_m.group(1) if gid_m else None
    base = f"https://docs.google.com/spreadsheets/d/{file_id}/export?format=csv"
    return f"{base}&gid={gid}" if gid else base
