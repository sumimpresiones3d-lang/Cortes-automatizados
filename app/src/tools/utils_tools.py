"""
Utilidades compartidas para los endpoints de tools.
"""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo


def get_renovacion_report_path(kind: str) -> Path:
    """
    Obtiene la ruta del reporte de renovación según el tipo.
    
    Args:
        kind: 'flujo_hoy', 'flujo_2meses', 'ubicacion', 'pintura'
    
    Returns:
        Path al archivo
    """
    base = Path("./downloads/renovacion_reportes")
    
    # Para ubicación, buscar cualquier extensión disponible
    if kind == "ubicacion":
        ubic_dir = base / "ubicacion"
        if ubic_dir.exists():
            # Buscar en orden de preferencia: .xls, .xlsx, .csv
            for ext in [".xls", ".xlsx", ".csv"]:
                candidate = ubic_dir / f"REPORTE_UBICACION_LATEST{ext}"
                if candidate.exists():
                    return candidate
        # Fallback al nombre original
        return ubic_dir / "REPORTE_UBICACION_LATEST.xls"
    
    paths = {
        "flujo_hoy": base / "flujo" / "REPORTE_FLUJO_HOY.xls",
        "flujo_2meses": base / "flujo" / "REPORTE_FLUJO_DOS_MESES.xls",
        "pintura": base / "pintura" / "REPORTE_PINTURA_LATEST.xls",
    }
    
    return paths.get(kind)


def add_metadata_footer(text: str, report_path: Path = None, tz: ZoneInfo = None) -> str:
    """
    Agrega footer con metadata de última actualización del reporte.
    
    Args:
        text: Texto original de la respuesta
        report_path: Ruta al archivo de reporte (opcional)
        tz: Zona horaria
    
    Returns:
        Texto con footer agregado
    """
    if tz is None:
        tz = ZoneInfo("America/Lima")
    
    if report_path and report_path.exists():
        # Obtener fecha de última modificación del archivo
        mtime = report_path.stat().st_mtime
        fecha_mod = datetime.fromtimestamp(mtime, tz)
        fecha_str = fecha_mod.strftime("%d/%m/%Y %H:%M:%S")
        
        footer = f"\n\n---\nEsta información es válida hasta: {fecha_str}"
    else:
        footer = "\n\n---\nEsta información es válida hasta: datos no disponibles"
    
    return text + footer

