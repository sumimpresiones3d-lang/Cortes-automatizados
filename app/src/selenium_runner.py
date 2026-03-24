import time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
# Ya NO usamos Selenium - ahora requests directos
from .log import get_logger
from .database import insert_report, set_automation_running
from .stage1 import FlujoConfig, generate_flujo_report, FlujoError
from .stage2 import UbicacionConfig, generate_ubicacion_report, UbicacionError
from .stage3 import PinturaConfig, generate_pintura_report, PinturaError
from dotenv import load_dotenv
from .dashboard.config import DashboardConfig
from .dashboard.service import generate_dashboard_pdf, DashboardInputs
import os

load_dotenv()

log = get_logger("runner")
def _is_same_day(ts: datetime, tz: ZoneInfo) -> bool:
    now = datetime.now(tz)
    return ts.date() == now.date()
def _collect_flujo_files_today(downloads: Path, tz: ZoneInfo) -> list[Path]:
    files = []
    # Buscar .xls, .xlsx y .csv
    for pattern in ["REPORTE_FLUJO_*.xls", "REPORTE_FLUJO_*.xlsx", "REPORTE_FLUJO_*.csv"]:
        for p in (downloads / "flujo").glob(pattern):
            # inferir timestamp desde el nombre: REPORTE_FLUJO_YYYYmmdd_HHMMSS.xls
            stem = p.stem  # REPORTE_FLUJO_YYYYmmdd_HHMMSS
            parts = stem.split("_")
            ts = None
            if len(parts) >= 3:
                ymd = parts[-2]
                hms = parts[-1]
                if len(ymd) == 8 and len(hms) == 6 and ymd.isdigit() and hms.isdigit():
                    ts = datetime.strptime(ymd + hms, "%Y%m%d%H%M%S").replace(tzinfo=tz)
            if ts is None:
                # fallback mtime
                ts = datetime.fromtimestamp(p.stat().st_mtime, tz)
            if _is_same_day(ts, tz):
                files.append(p)
    files.sort(key=lambda x: x.stat().st_mtime)
    return files

def _latest_ubicacion(downloads: Path) -> Path | None:
    # Buscar archivos .xls, .xlsx y .csv
    candidates = []
    for pattern in ["REPORTE_UBICACION_*.xls", "REPORTE_UBICACION_*.xlsx", "REPORTE_UBICACION_*.csv"]:
        candidates.extend(list((downloads / "ubicacion").glob(pattern)))
    
    if not candidates:
        return None
    
    # Ordenar por fecha de modificación (más reciente primero)
    candidates.sort(key=lambda x: x.stat().st_mtime, reverse=True)
    return candidates[0]

def _try_build_dashboard(downloads: Path, tz: ZoneInfo) -> tuple[Path | None, dict | None]:
    """
    Genera dashboard, envía email y retorna métricas para actualizar Sheets.
    
    Returns:
        tuple: (html_path, metrics_dict) donde metrics_dict contiene las métricas del dashboard
    """
    flujo_files = _collect_flujo_files_today(downloads, tz)
    ubic = _latest_ubicacion(downloads)
    if not flujo_files or not ubic:
        log.info("Dashboard: faltan insumos (flujo_files_today or ubicacion).")
        return None, None

    # Config del dashboard (lee envs y defaults sensatos)
    cfg = DashboardConfig(
        tz=tz,
        downloads=downloads,
        dur_min_seconds=float(os.getenv("DUR_MIN_SECONDS", "1")),
        dur_max_minutes=float(os.getenv("DUR_MAX_MINUTES", "90")),
        solicitados_csv_url=os.getenv("SOLICITADOS_CSV_URL", "").strip(),
        planificacion_sheet_url=os.getenv("PLANIFICACION_SHEET_URL", "").strip(),
    )

    inputs = DashboardInputs(flujo_files=flujo_files, ubicacion_file=ubic)
    
    # Generar dashboard y capturar métricas
    try:
        html_path, metrics = generate_dashboard_pdf(inputs, cfg)  # Retorna (path, metrics)
        log.info(f"Dashboard HTML generado: {html_path}")
    except TypeError:
        # Backward compatibility: si aún retorna solo Path
        html_path = generate_dashboard_pdf(inputs, cfg)
        metrics = None
        log.warning("generate_dashboard_pdf no retorna métricas (formato antiguo)")
    
    # Enviar por email automáticamente con Gmail API OAuth2
    try:
        import sys
        sys.path.append(str(Path(__file__).parent.parent.parent))
        from email_service_gmail import send_dashboard_email
        result = send_dashboard_email(str(html_path))
        if result.get('success'):
            log.info(f"Email enviado: {result.get('total_sent')} destinatarios, archivo {html_path.name}")
        else:
            log.warning(f"Error en envío de email: {result.get('errors', [])}")
    except Exception as e:
        log.error(f"Error enviando email: {e}")
    
    return html_path, metrics

# Ya NO necesitamos build_driver - usamos requests directos

def _cleanup_current_run_files(downloads: Path, generated_files: list, tz: ZoneInfo) -> list:
    """
    Elimina archivos generados en el run actual cuando hay un fallo.
    
    Args:
        downloads: Directorio base de descargas
        generated_files: Lista de paths de archivos generados exitosamente
        tz: Zona horaria
    
    Returns:
        list: Lista de nombres de archivos eliminados
    """
    cleaned_files = []
    
    for file_path in generated_files:
        try:
            if file_path and file_path.exists():
                file_name = str(file_path.relative_to(downloads))
                file_path.unlink()  # Eliminar archivo
                cleaned_files.append(file_name)
                log.info(f"Archivo eliminado por fallback: {file_name}")
        except Exception as e:
            log.warning(f"No se pudo eliminar archivo {file_path}: {e}")
    
    return cleaned_files

def _run_one(kind: str, fn, cfg, downloads: Path, tz: ZoneInfo):
    """
    Ejecuta una etapa de descarga (flujo/ubicacion/pintura) usando requests.
    Ya NO usa Selenium - descarga directa via HTTP.
    """
    log.info(f"Iniciando etapa: {kind}")
    t0 = time.time()
    ts = datetime.now(tz).isoformat()
    filename, size, success, err = None, 0, False, None
    created_file = None
    
    try:
        # Llamar directamente al generador (ya NO necesita driver)
        p = fn(downloads, cfg)  # devuelve Path dentro de subcarpeta
        size, success = p.stat().st_size, True
        created_file = p
        log.info(f"{kind.upper()} descargado: {p} ({size} bytes)")
    except Exception as e:
        err = str(e)
        log.error(f"{kind.upper()} error: {e}")
    finally:
        log.info(f"Finalizó etapa: {kind} (duración {time.time()-t0:.1f}s)")
    
    # Guardar ruta relativa desde downloads para servir desde API
    rel_name = None
    try:
        if success and created_file:
            rel_name = str(Path(created_file).resolve().relative_to(downloads.resolve()))
    except Exception:
        rel_name = Path(created_file).name if created_file else None
    
    insert_report(ts, rel_name, size, success, int((time.time()-t0)*1000), err, kind)
    
    if success:
        try:
            from .utils.retention import enforce_retention
            enforce_retention(downloads, tz)
        except Exception as e:
            log.warning(f"Retention no aplicada: {e}")
    
    return success, created_file

def run_all(kind: str = "all", tz: ZoneInfo = ZoneInfo("America/Lima")):
    # Activar flag de cortes al inicio
    set_automation_running("cortes", True, tz)
    
    downloads = Path("./downloads"); downloads.mkdir(parents=True, exist_ok=True)
    # Asegurar subcarpetas
    for sub in ("flujo", "ubicacion", "pintura", "dashboard_html", "dashboard_pdf"):
        (downloads / sub).mkdir(parents=True, exist_ok=True)
    log.info(f"Iniciando run_all(kind={kind})")
    
    # Track de archivos generados en este run para posible limpieza
    generated_files = []
    
    flujo_ok = True
    ubic_ok = True
    pintura_ok = True
    flujo_file = None
    ubic_file = None
    pintura_file = None

    if kind in ("flujo","all"):
        cfg = FlujoConfig(
            base_url=os.getenv("ESUM_BASE_URL","https://esum.red.pe"),
            user=os.getenv("ESUM_USER","72444207"), 
            hashed_password=os.getenv("ESUM_PASS_HASHED",""),
            tz=tz,
            taller_id=os.getenv("ESUM_TALLER_VALUES", "3").split(",")[0],
            request_timeout=int(os.getenv("DOWNLOAD_TIMEOUT", "180"))
        )
        flujo_ok, flujo_file = _run_one("flujo", generate_flujo_report, cfg, downloads, tz)
        if flujo_file:
            generated_files.append(flujo_file)

    if kind in ("ubicacion","all"):
        cfg = UbicacionConfig(
            base_url=os.getenv("ESUM_BASE_URL","https://esum.red.pe"),
            user=os.getenv("ESUM_USER","72444207"),
            hashed_password=os.getenv("ESUM_PASS_HASHED",""),
            tz=tz,
            taller_id=os.getenv("ESUM_TALLER_VALUES", "3").split(",")[0],
            request_timeout=int(os.getenv("DOWNLOAD_TIMEOUT", "180"))
        )
        ubic_ok, ubic_file = _run_one("ubicacion", generate_ubicacion_report, cfg, downloads, tz)
        if ubic_file:
            generated_files.append(ubic_file)

    if kind in ("pintura","all"):
        cfg = PinturaConfig(
            base_url=os.getenv("ESUM_BASE_URL","https://esum.red.pe"),
            user=os.getenv("ESUM_USER","72444207"),
            hashed_password=os.getenv("ESUM_PASS_HASHED",""),
            usuario_id=os.getenv("ESUM_USUARIO_ID","303"),
            tz=tz,
            months_back=1,  # Pintura desde 1 meses atrás
            request_timeout=int(os.getenv("DOWNLOAD_TIMEOUT", "300"))
        )
        pintura_ok, pintura_file = _run_one("pintura", generate_pintura_report, cfg, downloads, tz)
        if pintura_file:
            generated_files.append(pintura_file)

    # FALLBACK TOTAL: Si falla cualquier stage, limpiar archivos y fallar completamente
    all_stages_ok = True
    failed_stage = None
    
    if kind in ("flujo", "all") and not flujo_ok:
        all_stages_ok = False
        failed_stage = "flujo"
    elif kind in ("ubicacion", "all") and not ubic_ok:
        all_stages_ok = False
        failed_stage = "ubicacion"
    elif kind in ("pintura", "all") and not pintura_ok:
        all_stages_ok = False
        failed_stage = "pintura"
    
    # Si hay algún fallo, aplicar fallback total
    if not all_stages_ok:
        log.error(f"FALLBACK TOTAL: {failed_stage} falló, eliminando archivos generados en este run")
        cleaned_files = _cleanup_current_run_files(downloads, generated_files, tz)
        log.info(f"Archivos eliminados por fallback: {cleaned_files}")
        
        # Almacenar info del fallback para el retry system
        if hasattr(run_all, '_fallback_info'):
            run_all._fallback_info = {
                'failed_stage': failed_stage,
                'cleaned_files': cleaned_files
            }
        else:
            setattr(run_all, '_fallback_info', {
                'failed_stage': failed_stage,
                'cleaned_files': cleaned_files
            })
            
            # Desactivar flag de cortes en caso de fallo
            set_automation_running("cortes", False, tz)
            log.info("✓ Flag de cortes desactivado (fallo)")
            
            return False

    # construir dashboard solo si TODOS los stages están OK
    if kind in ("all",) and all_stages_ok:
        try:
            html_path, metrics = _try_build_dashboard(downloads, tz)
            if html_path:
                # registra en BD como "dashboard"
                # Guardar HTML como ruta relativa dentro de downloads
                try:
                    rel_html = str(html_path.resolve().relative_to(downloads.resolve()))
                except Exception:
                    rel_html = html_path.name
                insert_report(datetime.now(tz).isoformat(),
                              rel_html, html_path.stat().st_size,
                              True, 0, None, "dashboard")
                try:
                    from .utils.retention import enforce_retention
                    enforce_retention(downloads, tz)
                except Exception as e:
                    log.warning(f"Retention no aplicada: {e}")
                
                # Email ya se envía automáticamente en _try_build_dashboard
                
                # Guardar métricas en cache para el job incremental de Sheets
                if metrics:
                    try:
                        from .utils.sheets_incremental_job import set_metrics_cache
                        set_metrics_cache(metrics)
                        log.info("✓ Métricas cacheadas para actualización incremental de Sheets")
                    except Exception as e:
                        log.error(f"Error cacheando métricas (no crítico): {e}")
                
        except Exception as e:
            log.error(f"DASHBOARD ERROR: {e}")
            insert_report(datetime.now(tz).isoformat(),
                          None, 0, False, 0, str(e), "dashboard")
            
            # Si falla el dashboard, también aplicar fallback
            log.error("FALLBACK TOTAL: Dashboard falló, eliminando archivos del run")
            cleaned_files = _cleanup_current_run_files(downloads, generated_files, tz)
            
            setattr(run_all, '_fallback_info', {
                'failed_stage': 'dashboard',
                'cleaned_files': cleaned_files
            })
            
            # Desactivar flag de cortes en caso de fallo
            set_automation_running("cortes", False, tz)
            log.info("✓ Flag de cortes desactivado (fallo dashboard)")
            
            return False

    log.info(f"run_all terminado exitosamente: flujo={flujo_ok}, ubicacion={ubic_ok}, pintura={pintura_ok}")
    
    # Esperar a que termine el ciclo incremental de Sheets antes de desactivar flag
    try:
        from .utils.sheets_incremental_job import wait_for_cycle_completion
        log.info("Esperando a que termine el ciclo incremental de Sheets...")
        wait_for_cycle_completion(timeout=300)  # Esperar máximo 5 minutos
        log.info("✓ Ciclo incremental completado")
    except Exception as e:
        log.warning(f"No se pudo esperar al ciclo incremental: {e}")
    
    # Desactivar flag de cortes
    set_automation_running("cortes", False, tz)
    log.info("✓ Flag de cortes desactivado - otras automatizaciones pueden ejecutarse")
    
    return True
