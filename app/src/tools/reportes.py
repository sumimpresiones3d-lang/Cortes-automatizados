# tools/reportes.py
"""
API para descarga y gestión de reportes
- Descargar último reporte HTML/PDF
- Listar reportes disponibles
- Obtener estadísticas de reportes
"""
from pathlib import Path
from typing import Optional, List
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
import os

from ..log import get_logger

log = get_logger("tools.reportes")
router = APIRouter(prefix="/tools/reportes", tags=["SUMBOT - Reportes"])

def _get_latest_file(folder: str, pattern: str) -> Optional[Path]:
    """Obtener el archivo más reciente de una carpeta."""
    downloads = Path(f"downloads/{folder}")
    if not downloads.exists():
        return None
    
    files = sorted(downloads.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None

def _get_files_today(folder: str, pattern: str, tz: ZoneInfo) -> List[Path]:
    """Obtener archivos del día de una carpeta."""
    downloads = Path(f"downloads/{folder}")
    if not downloads.exists():
        return []
    
    today_date = datetime.now(tz).date()
    files = []
    
    for p in downloads.glob(pattern):
        file_date = datetime.fromtimestamp(p.stat().st_mtime, tz).date()
        if file_date == today_date:
            files.append(p)
    
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)

@router.get("/dashboard/ultimo")
def get_ultimo_dashboard(formato: str = "html"):
    """
    Descarga el último dashboard generado.
    
    Args:
        formato: "html" o "pdf"
    
    Returns:
        Archivo HTML o PDF
    """
    try:
        if formato.lower() == "pdf":
            folder = "dashboard_pdf"
            pattern = "DASHBOARD_*.pdf"
        else:
            folder = "dashboard_html"
            pattern = "DASHBOARD_*.html"
        
        archivo = _get_latest_file(folder, pattern)
        
        if not archivo or not archivo.exists():
            raise HTTPException(status_code=404, detail=f"No hay dashboard {formato.upper()} disponible")
        
        return FileResponse(
            path=str(archivo),
            media_type="application/pdf" if formato.lower() == "pdf" else "text/html",
            filename=archivo.name
        )
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error descargando dashboard: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/dashboard/info")
def get_info_ultimo_dashboard(tz: str = "America/Lima"):
    """
    Obtiene información del último dashboard sin descargarlo.
    
    Returns:
        {
            "existe": bool,
            "nombre": str,
            "fecha_generacion": str,
            "tamano_kb": float,
            "url_descarga": str
        }
    """
    try:
        tz_info = ZoneInfo(tz)
        archivo = _get_latest_file("dashboard_html", "DASHBOARD_*.html")
        
        if not archivo or not archivo.exists():
            return {"existe": False}
        
        stat = archivo.stat()
        fecha_gen = datetime.fromtimestamp(stat.st_mtime, tz_info)
        
        return {
            "existe": True,
            "nombre": archivo.name,
            "fecha_generacion": fecha_gen.strftime("%Y-%m-%d %H:%M:%S"),
            "tamano_kb": round(stat.st_size / 1024, 2),
            "url_descarga": f"/tools/reportes/dashboard/ultimo?formato=html"
        }
        
    except Exception as e:
        log.error(f"Error obteniendo info de dashboard: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/flujo/ultimo")
def get_ultimo_flujo():
    """
    Descarga el último reporte de flujo.
    
    Returns:
        Archivo XLS
    """
    try:
        archivo = _get_latest_file("flujo", "REPORTE_FLUJO_*.xls")
        
        if not archivo or not archivo.exists():
            raise HTTPException(status_code=404, detail="No hay reporte de flujo disponible")
        
        return FileResponse(
            path=str(archivo),
            media_type="application/vnd.ms-excel",
            filename=archivo.name
        )
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error descargando flujo: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/ubicacion/ultimo")
def get_ultima_ubicacion():
    """
    Descarga el último reporte de ubicación.
    
    Returns:
        Archivo XLS/XLSX
    """
    try:
        archivo = _get_latest_file("ubicacion", "REPORTE_UBICACION_*.xls*")
        
        if not archivo or not archivo.exists():
            raise HTTPException(status_code=404, detail="No hay reporte de ubicación disponible")
        
        return FileResponse(
            path=str(archivo),
            media_type="application/vnd.ms-excel",
            filename=archivo.name
        )
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error descargando ubicación: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/pintura/ultimo")
def get_ultimo_pintura():
    """
    Descarga el último reporte de pintura.
    
    Returns:
        Archivo XLS/XLSX
    """
    try:
        archivo = _get_latest_file("pintura", "REPORTE_PINTURA_*.xls*")
        
        if not archivo or not archivo.exists():
            raise HTTPException(status_code=404, detail="No hay reporte de pintura disponible")
        
        return FileResponse(
            path=str(archivo),
            media_type="application/vnd.ms-excel",
            filename=archivo.name
        )
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error descargando pintura: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/listar")
def listar_reportes_hoy(tz: str = "America/Lima"):
    """
    Lista todos los reportes generados hoy.
    
    Returns:
        {
            "flujo": [...],
            "ubicacion": [...],
            "pintura": [...],
            "dashboard": [...]
        }
    """
    try:
        tz_info = ZoneInfo(tz)
        
        def format_file_info(file: Path) -> dict:
            stat = file.stat()
            fecha = datetime.fromtimestamp(stat.st_mtime, tz_info)
            return {
                "nombre": file.name,
                "fecha": fecha.strftime("%Y-%m-%d %H:%M:%S"),
                "tamano_kb": round(stat.st_size / 1024, 2)
            }
        
        flujo_files = _get_files_today("flujo", "REPORTE_FLUJO_*.xls", tz_info)
        ubic_files = _get_files_today("ubicacion", "REPORTE_UBICACION_*.xls*", tz_info)
        pint_files = _get_files_today("pintura", "REPORTE_PINTURA_*.xls*", tz_info)
        dash_files = _get_files_today("dashboard_html", "DASHBOARD_*.html", tz_info)
        
        return {
            "flujo": [format_file_info(f) for f in flujo_files],
            "ubicacion": [format_file_info(f) for f in ubic_files],
            "pintura": [format_file_info(f) for f in pint_files],
            "dashboard": [format_file_info(f) for f in dash_files]
        }
        
    except Exception as e:
        log.error(f"Error listando reportes: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/estadisticas")
def get_estadisticas_reportes(tz: str = "America/Lima"):
    """
    Obtiene estadísticas de reportes generados.
    
    Returns:
        {
            "hoy": {
                "total": int,
                "por_tipo": {...}
            },
            "ultimo_corte": str,
            "proximo_corte_estimado": str
        }
    """
    try:
        tz_info = ZoneInfo(tz)
        
        flujo_hoy = len(_get_files_today("flujo", "REPORTE_FLUJO_*.xls", tz_info))
        ubic_hoy = len(_get_files_today("ubicacion", "REPORTE_UBICACION_*.xls*", tz_info))
        pint_hoy = len(_get_files_today("pintura", "REPORTE_PINTURA_*.xls*", tz_info))
        dash_hoy = len(_get_files_today("dashboard_html", "DASHBOARD_*.html", tz_info))
        
        # Obtener hora del último corte
        ultimo_flujo = _get_latest_file("flujo", "REPORTE_FLUJO_*.xls")
        ultimo_corte = "N/A"
        if ultimo_flujo:
            fecha = datetime.fromtimestamp(ultimo_flujo.stat().st_mtime, tz_info)
            ultimo_corte = fecha.strftime("%H:%M:%S")
        
        return {
            "hoy": {
                "total": flujo_hoy + ubic_hoy + pint_hoy + dash_hoy,
                "por_tipo": {
                    "flujo": flujo_hoy,
                    "ubicacion": ubic_hoy,
                    "pintura": pint_hoy,
                    "dashboard": dash_hoy
                }
            },
            "ultimo_corte": ultimo_corte,
            "mensaje": f"Se han generado {flujo_hoy} cortes hoy. Último corte a las {ultimo_corte}."
        }
        
    except Exception as e:
        log.error(f"Error obteniendo estadísticas: {e}")
        raise HTTPException(status_code=500, detail=str(e))
