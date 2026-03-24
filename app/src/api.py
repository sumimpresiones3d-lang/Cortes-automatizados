# api.py
import os, threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.jobstores.base import ConflictingIdError
from pydantic import BaseModel

from .database import (
    init_db, last_reports, latest, latest_by_kind, settings_get, settings_set,
    get_schedules, add_schedule, delete_schedule, toggle_schedule, get_enabled_schedules,
    get_email_recipients, add_email_recipient, delete_email_recipient, toggle_email_recipient, get_enabled_email_recipients,
    # Renovación
    get_renovacion_config, update_renovacion_config, get_renovacion_logs,
    # Automation Status
    get_all_automation_status,
    # Validación
    get_validacion_schedules, add_validacion_schedule, delete_validacion_schedule,
    toggle_validacion_schedule, get_enabled_validacion_schedules,
    get_validacion_emails, add_validacion_email, delete_validacion_email,
    toggle_validacion_email, get_enabled_validacion_emails,
    get_validacion_logs,
    get_validacion_excluded_vins, add_validacion_excluded_vin,
    delete_validacion_excluded_vin, toggle_validacion_excluded_vin,
    get_enabled_validacion_excluded_vins
)
from .selenium_runner import run_all
from .log import setup_logging
import logging

setup_logging(os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("api")
TZ = ZoneInfo(os.getenv("TZ", "America/Lima"))
DOWNLOADS = Path("./downloads"); DOWNLOADS.mkdir(parents=True, exist_ok=True)
scheduler = BackgroundScheduler(timezone=TZ)

# Configuración de reintentos
RETRY_DELAY_MINUTES = int(os.getenv("RETRY_DELAY_MINUTES", "5"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "2"))

class ScheduleIn(BaseModel):
    hours: int

class ScheduleTimeIn(BaseModel):
    hour: int
    minute: int

class EmailRecipientIn(BaseModel):
    email: str
    name: str = None

class ExcludedVinIn(BaseModel):
    vin: str
    reason: Optional[str] = None

class SMTPConfigIn(BaseModel):
    smtp_host: str = None
    smtp_port: int = None
    smtp_username: str = None
    smtp_password: str = None
    smtp_use_tls: bool = None
    smtp_from_email: str = None
    smtp_from_name: str = None

def _setup_scheduled_jobs():
    """Configurar trabajos programados basados en horarios específicos."""
    # Limpiar trabajos existentes
    for job in scheduler.get_jobs():
        scheduler.remove_job(job.id)
    
    # Job incremental de Google Sheets: cada 1 minuto (independiente del flujo principal)
    try:
        from .utils.sheets_incremental_job import run_incremental_update
        scheduler.add_job(
            lambda: run_incremental_update(TZ),
            "interval",
            id="sheets_incremental_job",
            minutes=1,
            timezone=TZ,
            max_instances=1,  # Solo 1 instancia a la vez
            coalesce=True  # Si se acumulan, ejecutar solo una vez
        )
        log.info("Job incremental de Google Sheets configurado: actualiza cada 1 minuto")
    except Exception as e:
        log.warning(f"No se pudo configurar job incremental de Sheets: {e}")
    
    # NOTA: El job de renovación se ha movido a un servicio standalone independiente
    # Ver: renovacion_standalone.py y los scripts renovacion_start.bat, renovacion_stop.bat
    log.info("Renovación de reportes: servicio standalone (renovacion_standalone.py)")
    
    # Obtener horarios habilitados para el flujo principal
    schedules = get_enabled_schedules()
    
    if not schedules:
        # Si no hay horarios, sembrar horarios por defecto y reintentar
        try:
            _seed_default_schedules()
            schedules = get_enabled_schedules()
        except Exception as e:
            log.warning(f"No fue posible sembrar horarios por defecto: {e}")
        if not schedules:
            # Fallback: intervalo legacy
            hours = int(settings_get("interval_hours", os.getenv("SCHEDULE_HOURS", "3")))
            scheduler.add_job(
                lambda: _run_with_retry("all"),
                "interval",
                id="legacy_interval_job",
                hours=hours,
                max_instances=3,  # Permitir hasta 3 instancias concurrentes
                coalesce=True,  # Si se acumulan, ejecutar solo una vez
                misfire_grace_time=900  # 15 min de gracia
            )
            log.info(f"Sin horarios específicos, usando intervalo legacy de {hours} horas (con reintentos)")
    else:
        # Programar trabajos para cada horario específico
        for schedule in schedules:
            job_id = f"schedule_{schedule['id']}"
            scheduler.add_job(
                lambda: _run_with_retry("all"),
                "cron",
                id=job_id,
                hour=schedule['hour'],
                minute=schedule['minute'],
                timezone=TZ,
                max_instances=3,  # Permitir hasta 3 instancias concurrentes
                coalesce=True,  # Si se acumulan, ejecutar solo una vez
                misfire_grace_time=900  # 15 min de gracia para ejecuciones retrasadas
            )
            log.info(f"Programado corte diario a las {schedule['hour']:02d}:{schedule['minute']:02d} (con reintentos)")
    
    try:
        _setup_validacion_jobs()
    except Exception as e:
        log.warning(f"No se pudieron reconfigurar jobs de validacion despues de reiniciar el scheduler: {e}")

def _seed_default_schedules():
    """Crea horarios por defecto si la tabla está vacía.
    Por defecto: 08:00, 11:00, 14:00, 16:30
    """
    schedules = get_schedules()
    if schedules:
        return
    defaults = [(7,55), (10,55), (13,55), (16,25)]
    created = 0
    for h, m in defaults:
        try:
            add_schedule(h, m)
            created += 1
        except Exception:
            pass
    log.info(f"Horarios por defecto sembrados: {created}")

def _seed_default_email_recipients():
    """Crea destinatarios de email por defecto si la tabla está vacía."""
    recipients = get_email_recipients()
    if recipients:
        return
    defaults = [
        ('diegojavier20010@gmail.com', 'Diego Pacheco'),
        ('dpsumvehiculos@gmail.com', 'Sum Vehiculos'),
        ('dpacheco@sum.pe', 'Diego Pacheco SUM'),
        ('hdiaz@sum.pe','Henry Diaz SUM'),
        ('myahuarcani@sum.pe','Michael Yahuarcani SUM'),
        ('fzapana@sum.pe','Fernando Zapana SUM'),
        ('mrodriguez@sum.pe','Matias Rodriguez SUM'),
        ('jflores@sum.pe','Jose Flores SUM'),
    ]
    created = 0
    for email, name in defaults:
        try:
            add_email_recipient(email, name)
            created += 1
        except Exception:
            pass
    log.info(f"Destinatarios de email por defecto sembrados: {created}")

def _seed_default_validacion_schedules():
    """Crea horarios de validación por defecto si la tabla está vacía.
    Por defecto: 09:00, 15:00
    """
    schedules = get_validacion_schedules()
    if schedules:
        return
    defaults = [(9, 0), (15, 0)]
    created = 0
    for h, m in defaults:
        try:
            add_validacion_schedule(h, m)
            created += 1
        except Exception:
            pass
    log.info(f"Horarios de validación por defecto sembrados: {created}")

def _seed_default_validacion_emails():
    """Crea destinatarios de validación por defecto si la tabla está vacía."""
    emails = get_validacion_emails()
    if emails:
        return
    defaults = [
        ('dpacheco@sum.pe', 'Diego Pacheco'),
        ('dpsumvehiculos@gmail.com', 'Sum Vehiculos'),
    ]
    created = 0
    for email, name in defaults:
        try:
            add_validacion_email(email, name)
            created += 1
        except Exception:
            pass
    log.info(f"Destinatarios de validación por defecto sembrados: {created}")

def _setup_validacion_jobs():
    """Configurar trabajos de validación basados en horarios específicos."""
    try:
        from .validacion import run_validacion_panos
        
        removed = 0
        for job in scheduler.get_jobs():
            if job.id and job.id.startswith("validacion_schedule_"):
                scheduler.remove_job(job.id)
                removed += 1
        if removed:
            log.info(f"Jobs de validacion anteriores eliminados: {removed}")
        
        schedules = get_enabled_validacion_schedules()
        
        if not schedules:
            log.info(" No hay horarios de validación habilitados")
            return
        
        # Programar trabajos para cada horario
        for schedule in schedules:
            job_id = f"validacion_schedule_{schedule['id']}"
            scheduler.add_job(
                lambda: threading.Thread(target=run_validacion_panos, args=(TZ,), daemon=True).start(),
                "cron",
                id=job_id,
                hour=schedule['hour'],
                minute=schedule['minute'],
                timezone=TZ,
                max_instances=2,  # Permitir hasta 2 instancias concurrentes
                coalesce=True,  # Si se acumulan, ejecutar solo una vez
                misfire_grace_time=600  # 10 min de gracia para ejecuciones retrasadas
            )
            log.info(f" Validación programada a las {schedule['hour']:02d}:{schedule['minute']:02d}")
    except Exception as e:
        log.warning(f"No se pudo configurar jobs de validación: {e}")

def _run_with_retry(kind: str, attempt: int = 1):
    """Ejecuta run_all con reintentos automáticos en caso de fallo."""
    log.info(f"Ejecutando {kind} - intento {attempt}/{MAX_RETRIES + 1}")
    
    try:
        success = run_all(kind, TZ)
        if success:
            log.info(f"{kind} ejecutado exitosamente en intento {attempt}")
            return True
        else:
            # Obtener información del fallo y archivos limpiados
            last_report = latest_by_kind(kind) if kind != "all" else latest()
            error_msg = last_report.get("error", "Error desconocido") if last_report else "Sin reporte"
            
            # Obtener información de fallback si está disponible
            fallback_info = getattr(run_all, '_fallback_info', {})
            failed_stage = fallback_info.get('failed_stage', kind)
            cleaned_files = fallback_info.get('cleaned_files', [])
            
            log.warning(f"{kind} falló en intento {attempt}: {error_msg}")
            
            # Enviar notificación por email
            if attempt <= MAX_RETRIES:
                retry_time = datetime.now(TZ) + timedelta(minutes=RETRY_DELAY_MINUTES)
                job_id = f"retry_{kind}_{attempt}_{int(datetime.now().timestamp())}"
                
                log.info(f"Programando reintento {attempt + 1} para {retry_time.strftime('%H:%M:%S')}")
                
                # Enviar email de notificación de reintento
                try:
                    import sys
                    sys.path.append(str(Path(__file__).parent.parent.parent))
                    from email_service_gmail import send_error_notification_gmail
                    email_sent = send_error_notification_gmail(
                        stage=failed_stage,
                        error_msg=error_msg,
                        attempt=attempt,
                        max_retries=MAX_RETRIES,
                        retry_time=retry_time.strftime('%H:%M:%S'),
                        files_cleaned=cleaned_files
                    )
                    if email_sent:
                        log.info(f"Notificación de reintento enviada por email para {failed_stage}")
                    else:
                        log.warning(f"No se pudo enviar notificación de reintento por email")
                except Exception as e:
                    log.error(f"Error enviando notificación de reintento: {e}")
                
                scheduler.add_job(
                    lambda: _run_with_retry(kind, attempt + 1),
                    "date",
                    id=job_id,
                    run_date=retry_time,
                    misfire_grace_time=300  # 5 min de gracia si el sistema está ocupado
                )
                return False
            else:
                log.error(f" {kind} falló después de {MAX_RETRIES + 1} intentos. Abandonando.")
                
                # Enviar email de abandono
                try:
                    from email_service_gmail import send_error_notification_gmail
                    email_sent = send_error_notification_gmail(
                        stage=failed_stage,
                        error_msg=error_msg,
                        attempt=attempt,
                        max_retries=MAX_RETRIES,
                        files_cleaned=cleaned_files
                    )
                    if email_sent:
                        log.info(f"Notificación de abandono enviada por email para {failed_stage}")
                    else:
                        log.warning(f"No se pudo enviar notificación de abandono por email")
                except Exception as e:
                    log.error(f"Error enviando notificación de abandono: {e}")
                
                return False
                
    except Exception as e:
        log.error(f"Error crítico ejecutando {kind} intento {attempt}: {e}")
        
        if attempt <= MAX_RETRIES:
            retry_time = datetime.now(TZ) + timedelta(minutes=RETRY_DELAY_MINUTES)
            job_id = f"retry_{kind}_{attempt}_{int(datetime.now().timestamp())}"
            
            log.info(f"Programando reintento {attempt + 1} por error crítico para {retry_time.strftime('%H:%M:%S')}")
            
            # Enviar email de error crítico con reintento
            try:
                from email_service_gmail import send_error_notification_gmail
                email_sent = send_error_notification_gmail(
                    stage=kind,
                    error_msg=str(e),
                    attempt=attempt,
                    max_retries=MAX_RETRIES,
                    next_retry_time=retry_time.strftime('%H:%M:%S')
                )
                if email_sent:
                    log.info(f"Notificación de error crítico enviada por email")
            except Exception as email_error:
                log.error(f"Error enviando notificación de error crítico: {email_error}")
            
            scheduler.add_job(
                lambda: _run_with_retry(kind, attempt + 1),
                "date", 
                id=job_id,
                run_date=retry_time,
                misfire_grace_time=300
            )
        else:
            # Error crítico y sin más reintentos
            try:
                from email_service_gmail import send_error_notification_gmail
                email_sent = send_error_notification_gmail(
                    stage=kind,
                    error_msg=str(e),
                    attempt=attempt,
                    max_retries=MAX_RETRIES
                )
                if email_sent:
                    log.info(f"Notificación final de error crítico enviada por email")
            except Exception as email_error:
                log.error(f"Error enviando notificación final de error crítico: {email_error}")
        
        return False

@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- startup ---
    init_db()
    log.info("API iniciando...")
    log.info(f"Zona horaria: {TZ}")
    log.info(f"Directorio de descargas: {DOWNLOADS.resolve()}")
    # Sembrar horarios por defecto si no hay
    try:
        _seed_default_schedules()
    except Exception as e:
        log.warning(f"No se pudieron sembrar horarios por defecto: {e}")
    # Sembrar destinatarios de email por defecto si no hay
    try:
        _seed_default_email_recipients()
    except Exception as e:
        log.warning(f"No se pudieron sembrar destinatarios por defecto: {e}")
    # Sembrar horarios de validación por defecto si no hay
    try:
        _seed_default_validacion_schedules()
    except Exception as e:
        log.warning(f"No se pudieron sembrar horarios de validación por defecto: {e}")
    # Sembrar destinatarios de validación por defecto si no hay
    try:
        _seed_default_validacion_emails()
    except Exception as e:
        log.warning(f"No se pudieron sembrar destinatarios de validación por defecto: {e}")
    scheduler.start(paused=False)
    _setup_scheduled_jobs()
    # Configurar jobs de validación
    try:
        _setup_validacion_jobs()
    except Exception as e:
        log.warning(f"No se pudieron configurar jobs de validación: {e}")
    # Reportar trabajos activos o intervalo
    jobs = scheduler.get_jobs()
    if jobs:
        for j in jobs:
            log.info(f"Job activo: id={j.id} trigger={j.trigger} next={j.next_run_time}")
    else:
        hours = settings_get("interval_hours", os.getenv("SCHEDULE_HOURS", "3"))
        log.info(f"Sin cron específico, intervalo activo: {hours}h")
    # Mostrar configuración SMTP básica (sin credenciales) si existe
    try:
        from .email_service import get_smtp_config
        cfg = get_smtp_config(); cfg.pop("password", None)
        if cfg.get("host"):
            log.info(f"SMTP configurado: host={cfg.get('host')} user={cfg.get('username')} from={cfg.get('from_email')}")
    except Exception:
        pass
    yield
    # --- shutdown ---
    scheduler.shutdown(wait=False)

api = FastAPI(title="eSUM Minimal", version="1.0", lifespan=lifespan)

# Registrar routers de SUMBOT Tools API
try:
    from .tools.vehiculos import router as vehiculos_router
    from .tools.flujo import router as flujo_router
    from .tools.despachos import router as despachos_router
    from .tools.entregas_zona import router as entregas_zona_router
    from .tools.reportes import router as reportes_router
    from .tools.planificacion import router as planificacion_router
    from .tools.client import router as client_router
    from .tools.validaciones import router as validaciones_router
    from .tools.general import router as general_router
    from .tools.consultas_especificas import router as consultas_router
    
    api.include_router(vehiculos_router)
    api.include_router(flujo_router)
    api.include_router(despachos_router)
    api.include_router(entregas_zona_router)
    api.include_router(reportes_router)
    api.include_router(planificacion_router)
    api.include_router(general_router)
    api.include_router(consultas_router)
    api.include_router(client_router)
    api.include_router(validaciones_router)
    
    log.info("SUMBOT Tools API registrada correctamente")
except Exception as e:
    log.warning(f"No se pudo registrar SUMBOT Tools API: {e}")

@api.get("/health")
def health():
    # Buscar el próximo job (puede ser schedule específico o legacy interval)
    jobs = scheduler.get_jobs()
    next_run = None
    
    if jobs:
        # Encontrar el job con el próximo run_time más cercano
        next_job = min(jobs, key=lambda j: j.next_run_time or datetime.max.replace(tzinfo=TZ))
        if next_job and next_job.next_run_time:
            next_run = next_job.next_run_time.astimezone(TZ).isoformat()
    
    return {
        "status": "ok",
        "next_run": next_run,
        "last_report": latest(),
        "active_jobs": len(jobs),
        "job_details": [{"id": j.id, "next_run": j.next_run_time.astimezone(TZ).isoformat() if j.next_run_time else None} for j in jobs]
    }

@api.get("/reports")
def get_reports(limit: int = 50):
    return {"items": last_reports(limit)}

@api.get("/reports/last/file/{kind}")
def download_last_file(kind: str):
    if kind not in ("flujo", "ubicacion", "pintura", "dashboard"):
        raise HTTPException(400, "kind inválido")
    r = latest_by_kind(kind)
    if not r or not r.get("filename"):
        raise HTTPException(404, "sin reportes")
    # filename puede ser relativo (p.ej., "flujo/REPORTE_FLUJO_...xls")
    p = (DOWNLOADS / r["filename"]).resolve()
    if not p.exists():
        raise HTTPException(404, "archivo no existe")
    ext = p.suffix.lower()
    media = (
        "application/pdf" if (kind == "dashboard" or ext == ".pdf")
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if ext == ".xlsx"
        else "application/vnd.ms-excel"
    )
    return FileResponse(p, media_type=media, filename=p.name)

@api.put("/schedule")
def put_schedule(body: ScheduleIn):
    if body.hours < 1 or body.hours > 168:
        raise HTTPException(400, "intervalo inválido")
    job = scheduler.get_job("job")
    if job:
        scheduler.reschedule_job("job", trigger="interval", hours=body.hours)
    else:
        scheduler.add_job(lambda: run_all("all", TZ), "interval", id="job",
                          hours=body.hours)
    settings_set("interval_hours", body.hours)
    return {"ok": True, "hours": body.hours}

@api.post("/run-now")
def run_now(kind: str = "all"):
    if kind not in ("flujo", "ubicacion", "pintura", "all"):
        raise HTTPException(400, "kind inválido")
    threading.Thread(target=_run_with_retry, kwargs={"kind": kind}, daemon=True).start()
    return {"started": True, "kind": kind, "with_retry": True, "max_retries": MAX_RETRIES, "retry_delay_min": RETRY_DELAY_MINUTES}

# --- Schedules API ---
@api.get("/schedules")
def get_schedules_api():
    """Obtener todos los horarios programados."""
    return {"schedules": get_schedules()}

@api.post("/schedules")
def create_schedule(body: ScheduleTimeIn):
    """Crear un nuevo horario."""
    if not (0 <= body.hour <= 23) or not (0 <= body.minute <= 59):
        raise HTTPException(400, "Hora/minuto inválido (0-23, 0-59)")
    try:
        schedule_id = add_schedule(body.hour, body.minute)
        # Refrescar trabajos programados
        _setup_scheduled_jobs()
        return {"id": schedule_id, "hour": body.hour, "minute": body.minute, "jobs_refreshed": True}
    except Exception as e:
        if "UNIQUE constraint failed" in str(e):
            raise HTTPException(400, "Horario ya existe")
        raise HTTPException(500, f"Error creando horario: {e}")

@api.delete("/schedules/{schedule_id}")
def delete_schedule_api(schedule_id: int):
    """Eliminar un horario."""
    if delete_schedule(schedule_id):
        # Refrescar trabajos programados
        _setup_scheduled_jobs()
        return {"deleted": True, "jobs_refreshed": True}
    raise HTTPException(404, "Horario no encontrado")

@api.put("/schedules/{schedule_id}/toggle")
def toggle_schedule_api(schedule_id: int, enabled: bool = True):
    """Habilitar/deshabilitar un horario."""
    if toggle_schedule(schedule_id, enabled):
        # Refrescar trabajos programados
        _setup_scheduled_jobs()
        return {"toggled": True, "enabled": enabled, "jobs_refreshed": True}
    raise HTTPException(404, "Horario no encontrado")

@api.post("/schedules/refresh")
def refresh_schedules():
    """Refrescar trabajos programados basados en los horarios actuales."""
    _setup_scheduled_jobs()
    schedules = get_enabled_schedules()
    return {
        "refreshed": True, 
        "active_schedules": len(schedules),
        "schedules": schedules
    }

@api.get("/retry-status")
def get_retry_status():
    """Ver trabajos de reintento activos."""
    jobs = scheduler.get_jobs()
    retry_jobs = [j for j in jobs if j.id.startswith("retry_")]
    
    return {
        "retry_jobs": [{
            "id": j.id,
            "next_run": j.next_run_time.astimezone(TZ).isoformat() if j.next_run_time else None,
            "kind": j.id.split("_")[1] if len(j.id.split("_")) > 1 else "unknown",
            "attempt": j.id.split("_")[2] if len(j.id.split("_")) > 2 else "unknown"
        } for j in retry_jobs],
        "total_retry_jobs": len(retry_jobs),
        "retry_config": {
            "max_retries": MAX_RETRIES,
            "delay_minutes": RETRY_DELAY_MINUTES
        }
    }

# --- Email Recipients API ---
@api.get("/email-recipients")
def get_email_recipients_api():
    """Obtener todos los destinatarios de email."""
    return {"recipients": get_email_recipients()}

@api.post("/email-recipients")
def create_email_recipient(body: EmailRecipientIn):
    """Agregar un nuevo destinatario."""
    try:
        recipient_id = add_email_recipient(body.email, body.name)
        return {"id": recipient_id, "email": body.email, "name": body.name}
    except Exception as e:
        if "UNIQUE constraint failed" in str(e):
            raise HTTPException(400, "Email ya existe")
        raise HTTPException(500, f"Error agregando destinatario: {e}")

@api.delete("/email-recipients/{recipient_id}")
def delete_email_recipient_api(recipient_id: int):
    """Eliminar un destinatario."""
    if delete_email_recipient(recipient_id):
        return {"deleted": True}
    raise HTTPException(404, "Destinatario no encontrado")

@api.put("/email-recipients/{recipient_id}/toggle")
def toggle_email_recipient_api(recipient_id: int, enabled: bool = True):
    """Habilitar/deshabilitar un destinatario."""
    if toggle_email_recipient(recipient_id, enabled):
        return {"toggled": True, "enabled": enabled}
    raise HTTPException(404, "Destinatario no encontrado")

# --- Email Configuration API ---
@api.get("/email-config")
def get_email_config():
    """Obtener configuración de email (sin passwords)."""
    from .email_service import get_smtp_config
    config = get_smtp_config()
    # No devolver password por seguridad
    config.pop("password", None)
    return {"config": config}

@api.put("/email-config")
def update_email_config(body: SMTPConfigIn):
    """Actualizar configuración de email."""
    from .email_service import update_smtp_config
    
    # Solo actualizar campos proporcionados
    updates = {}
    for field, value in body.dict().items():
        if value is not None:
            updates[field] = value
    
    if updates:
        update_smtp_config(**updates)
    
    return {"updated": True, "fields": list(updates.keys())}

@api.post("/email-test")
def send_test_email_api(test_email: str):
    """Enviar email de prueba."""
    from .email_service import send_test_email
    
    try:
        success = send_test_email(test_email)
        if success:
            return {"sent": True, "message": "Email de prueba enviado exitosamente"}
        else:
            raise HTTPException(500, "Error enviando email de prueba")
    except Exception as e:
        raise HTTPException(500, f"Error: {str(e)}")

# --- Google Sheets API ---
@api.post("/sheets/force-update")
def force_sheets_update():
    """Forzar actualización completa de todas las tablas del Google Sheet."""
    from .utils.sheets_incremental_job import get_metrics_cache, force_full_update
    
    metrics, last_time = get_metrics_cache()
    
    if metrics is None:
        raise HTTPException(400, "No hay métricas disponibles. Ejecuta un corte primero.")
    
    try:
        # Ejecutar en thread separado para no bloquear la API
        threading.Thread(
            target=force_full_update,
            args=(metrics, TZ),
            daemon=True
        ).start()
        
        return {
            "started": True,
            "message": "Actualización completa de Sheets iniciada",
            "metrics_age": str(datetime.now(TZ) - last_time.replace(tzinfo=TZ)) if last_time else None
        }
    except Exception as e:
        raise HTTPException(500, f"Error: {str(e)}")

@api.post("/sheets/force-update-from-files")
def force_sheets_update_from_files():
    """
    Forzar actualización incremental del Sheet usando los archivos más recientes.
    No envía correos, solo actualiza el Google Sheet con los datos del último corte.
    
    Busca automáticamente:
    - Archivos de flujo más recientes (última hora)
    - Archivo de ubicación más reciente
    - Archivo de pintura más reciente (si existe)
    
    Y genera las métricas para actualizar el Sheet.
    """
    from glob import glob
    from pathlib import Path
    from datetime import timedelta
    
    try:
        # Buscar archivos más recientes
        today = datetime.now(TZ)
        
        # 1. Buscar archivos de flujo de hoy
        flujo_dir = DOWNLOADS / "flujo"
        if not flujo_dir.exists():
            raise HTTPException(404, "Directorio de flujo no encontrado")
        
        # Buscar todos los archivos de hoy
        date_pattern = today.strftime("%Y%m%d")
        flujo_files = sorted(flujo_dir.glob(f"*{date_pattern}*"), key=lambda p: p.stat().st_mtime)
        
        if not flujo_files:
            raise HTTPException(404, f"No se encontraron archivos de flujo para hoy ({date_pattern})")
        
        # Tomar los últimos 10 archivos (última hora aprox)
        flujo_files = flujo_files[-10:] if len(flujo_files) > 10 else flujo_files
        
        # 2. Buscar archivo de ubicación más reciente
        ubicacion_dir = DOWNLOADS / "ubicacion"
        if not ubicacion_dir.exists():
            raise HTTPException(404, "Directorio de ubicación no encontrado")
        
        ubicacion_files = sorted(ubicacion_dir.glob(f"*{date_pattern}*"), key=lambda p: p.stat().st_mtime)
        
        if not ubicacion_files:
            raise HTTPException(404, f"No se encontraron archivos de ubicación para hoy")
        
        ubicacion_file = ubicacion_files[-1]  # Más reciente
        
        # 3. Generar métricas usando la lógica del dashboard
        log.info(f"[sheets_force] Generando métricas desde archivos:")
        log.info(f"  - Flujo: {len(flujo_files)} archivos")
        log.info(f"  - Ubicación: {ubicacion_file.name}")
        
        # Importar funciones necesarias
        from .dashboard.config import DashboardConfig
        from .dashboard.metrics.ubicacion_metrics import parse_ubicacion, build_estado_actual
        from .dashboard.metrics.flujo_metrics import parse_flujo, build_cortes, build_productividad
        from .dashboard.metrics.pintura_metrics import get_pintura_data
        from .dashboard.metrics.despacho_metrics import get_despachos_data
        from .dashboard.metrics.entregas_zona_metrics import get_entregas_zona_data
        from .dashboard.common import norm
        
        # Cargar configuración
        cfg = DashboardConfig.from_env()
        
        # Parsear archivos
        u_df = parse_ubicacion(ubicacion_file, TZ)
        
        # Calcular listos
        listos_count = 0
        if "_PROC" in u_df.columns:
            listos_mask = u_df["_PROC"].map(norm).eq("listos")
            if "_INGRESO" in u_df.columns:
                today_date = datetime.now(TZ).date()
                def _ingreso_es_hoy(val):
                    if val is None:
                        return False
                    try:
                        if hasattr(val, 'astimezone'):
                            return val.astimezone(TZ).date() == today_date
                        return val.date() == today_date
                    except Exception:
                        return False
                ingreso_mask = u_df["_INGRESO"].apply(_ingreso_es_hoy)
                listos_count = int((listos_mask & ingreso_mask).sum())
        
        # Construir métricas
        proc_keys = ["Lavado", "Recepcin", "Proceso Pdi", "Bocamaza", "Glp", "Pintura", 
                     "Repuesto", "Acondicionado", "Control De Calidad", "Listos"]
        
        cortes_df = build_cortes(flujo_files, TZ, proc_keys, listos_count=listos_count, downloads_dir=DOWNLOADS)
        fl_last = parse_flujo(flujo_files[-1], TZ)
        prod_df = build_productividad(fl_last, dur_min_seconds=60, dur_max_minutes=120, proc_keys=proc_keys)
        
        dist_df, waits_df, term_tot, no_listos_tot = build_estado_actual(
            u_df,
            proc_listos={"Listos", "Entregado", "Despachado"},
            proc_wait_prefix="Espera ",
            solicitados_csv_url=cfg.solicitados_csv_url,
        )
        
        pintura = get_pintura_data(DOWNLOADS, TZ)
        despachos = get_despachos_data(TZ)
        entregas_zona = get_entregas_zona_data()
        
        # Planificación
        planificacion = None
        try:
            from .dashboard.planificacion_helper import get_planificacion_matrix
            planificacion, urgentes_planificacion = get_planificacion_matrix(TZ, cfg.planificacion_sheet_url)
        except Exception as e:
            log.warning(f"[sheets_force] Planificación no disponible: {e}")
            planificacion = None
        
        # Calcular plan/term/cumpl
        import pandas as pd
        from .dashboard.solicitados_helper import build_plan_hecho_nuevo
        
        urgentes_df = urgentes_planificacion if isinstance(urgentes_planificacion, pd.DataFrame) else pd.DataFrame()
        matriz_valida = planificacion if planificacion is not None and not planificacion.empty else pd.DataFrame()
        plan_hoy, term_hoy, cumpl = build_plan_hecho_nuevo(matriz_valida, TZ, cfg.solicitados_planif_url)
        
        # Construir diccionario de métricas
        metrics = {
            "cortes_df": cortes_df,
            "prod_df": prod_df,
            "planificacion": planificacion,
            "pintura": pintura,
            "despachos": despachos,
            "entregas_zona": entregas_zona,
            "plan_hoy": plan_hoy,
            "term_hoy": term_hoy,
            "cumpl": cumpl,
            "term_tot": term_tot,
            "no_listos_tot": no_listos_tot,
        }
        
        # Guardar en cache y activar ciclo
        from .utils.sheets_incremental_job import set_metrics_cache
        set_metrics_cache(metrics)
        
        log.info("[sheets_force] ✅ Métricas generadas y ciclo incremental activado")
        
        return {
            "success": True,
            "message": "Métricas generadas desde archivos y ciclo incremental activado",
            "files_used": {
                "flujo_count": len(flujo_files),
                "flujo_latest": flujo_files[-1].name,
                "ubicacion": ubicacion_file.name,
            },
            "metrics_summary": {
                "plan_hoy": plan_hoy,
                "term_hoy": term_hoy,
                "cumplimiento": "N/A" if cumpl is None else f"{cumpl:.1f}%",
                "cortes_count": len(cortes_df) if cortes_df is not None and not cortes_df.empty else 0,
                "despachos_total": despachos.get("total", 0) if despachos else 0,
            },
            "next_update": "El sheet se actualizará en el próximo ciclo (cada 1 minuto)"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"[sheets_force] Error generando métricas: {e}", exc_info=True)
        raise HTTPException(500, f"Error generando métricas: {str(e)}")

@api.get("/sheets/status")
def get_sheets_status():
    """Obtener estado del job incremental de Sheets."""
    from .utils.sheets_incremental_job import get_metrics_cache, get_cycle_status
    
    metrics, last_time = get_metrics_cache()
    cycle_status = get_cycle_status()
    jobs = scheduler.get_jobs()
    sheets_job = next((j for j in jobs if j.id == "sheets_incremental_job"), None)
    
    return {
        "job_active": sheets_job is not None,
        "next_run": sheets_job.next_run_time.astimezone(TZ).isoformat() if sheets_job and sheets_job.next_run_time else None,
        "cycle_active": cycle_status["active"],
        "cycle_start_time": cycle_status["start_time"].isoformat() if cycle_status["start_time"] else None,
        "has_metrics": metrics is not None,
        "metrics_age": str(datetime.now(TZ) - last_time.replace(tzinfo=TZ)) if last_time else None,
        "last_metrics_time": last_time.isoformat() if last_time else None,
        "status_message": "✅ Ciclo activo - actualizando tablas" if cycle_status["active"] else "⏸️ Ciclo pausado - esperando nuevo flujo"
    }

# --- Cleanup API ---
@api.delete("/cleanup/today")
def cleanup_today_reports():
    """
    Limpiar todos los reportes y archivos generados HOY.
    Elimina:
    - Archivos HTML de dashboards de hoy
    - Archivos PDF de dashboards de hoy
    - Archivos de flujo (XLS/XLSX) de hoy
    - Archivos de ubicación de hoy
    - Archivos de pintura de hoy
    """
    from glob import glob
    import os
    
    today = datetime.now(TZ)
    date_pattern = today.strftime("%Y%m%d")
    
    deleted_files = []
    errors = []
    
    # Directorios a limpiar
    cleanup_dirs = [
        (DOWNLOADS / "dashboard_html", f"DASHBOARD_*_{date_pattern}_*.html"),
        (DOWNLOADS / "dashboard_pdf", f"DASHBOARD_*_{date_pattern}_*.pdf"),
        (DOWNLOADS / "flujo", f"*{date_pattern}*"),
        (DOWNLOADS / "ubicacion", f"*{date_pattern}*"),
        (DOWNLOADS / "pintura", f"*{date_pattern}*"),
    ]
    
    try:
        for directory, pattern in cleanup_dirs:
            if directory.exists():
                files = list(directory.glob(pattern))
                for file_path in files:
                    try:
                        if file_path.is_file():
                            file_path.unlink()
                            deleted_files.append(str(file_path.name))
                            log.info(f"[cleanup] Eliminado: {file_path.name}")
                    except Exception as e:
                        error_msg = f"Error eliminando {file_path.name}: {str(e)}"
                        errors.append(error_msg)
                        log.error(f"[cleanup] {error_msg}")
        
        return {
            "success": True,
            "date": today.strftime("%d/%m/%Y"),
            "deleted_count": len(deleted_files),
            "deleted_files": deleted_files[:20],  # Mostrar solo los primeros 20
            "total_deleted": len(deleted_files),
            "errors": errors
        }
    
    except Exception as e:
        log.error(f"[cleanup] Error general en limpieza: {e}")
        raise HTTPException(500, f"Error en limpieza: {str(e)}")

@api.delete("/cleanup/corte/{hour}/{minute}")
def cleanup_specific_corte(hour: int, minute: int):
    """
    Eliminar todos los archivos de un corte específico de HOY.
    
    Parámetros:
    - hour: Hora del corte (0-23)
    - minute: Minuto del corte (0-59)
    
    Elimina:
    - Dashboard HTML del corte
    - Dashboard PDF del corte
    - Archivos de flujo (XLS/XLSX) del corte
    - Archivos de ubicación del corte
    - Archivos de pintura del corte
    """
    from glob import glob
    import os
    
    # Validar parámetros
    if not (0 <= hour <= 23):
        raise HTTPException(400, "Hora inválida (debe estar entre 0 y 23)")
    if not (0 <= minute <= 59):
        raise HTTPException(400, "Minuto inválido (debe estar entre 0 y 59)")
    
    today = datetime.now(TZ)
    date_pattern = today.strftime("%Y%m%d")
    time_pattern = f"{hour:02d}{minute:02d}"
    
    # Patrones combinados: fecha + hora
    corte_pattern = f"{date_pattern}_{time_pattern}"
    
    deleted_files = []
    errors = []
    
    # Directorios a limpiar con patrones específicos
    cleanup_dirs = [
        (DOWNLOADS / "dashboard_html", f"*{corte_pattern}*"),
        (DOWNLOADS / "dashboard_pdf", f"*{corte_pattern}*"),
        (DOWNLOADS / "flujo", f"*{corte_pattern}*"),
        (DOWNLOADS / "ubicacion", f"*{corte_pattern}*"),
        (DOWNLOADS / "pintura", f"*{corte_pattern}*"),
    ]
    
    try:
        for directory, pattern in cleanup_dirs:
            if directory.exists():
                files = list(directory.glob(pattern))
                for file_path in files:
                    try:
                        if file_path.is_file():
                            file_path.unlink()
                            deleted_files.append(str(file_path.name))
                            log.info(f"[cleanup_corte] Eliminado: {file_path.name}")
                    except Exception as e:
                        error_msg = f"Error eliminando {file_path.name}: {str(e)}"
                        errors.append(error_msg)
                        log.error(f"[cleanup_corte] {error_msg}")
        
        return {
            "success": True,
            "date": today.strftime("%d/%m/%Y"),
            "corte_time": f"{hour:02d}:{minute:02d}",
            "deleted_count": len(deleted_files),
            "deleted_files": deleted_files,
            "errors": errors,
            "message": f"Corte de las {hour:02d}:{minute:02d} eliminado exitosamente" if deleted_files else f"No se encontraron archivos del corte {hour:02d}:{minute:02d}"
        }
    
    except Exception as e:
        log.error(f"[cleanup_corte] Error general en limpieza: {e}")
        raise HTTPException(500, f"Error en limpieza de corte: {str(e)}")


# === ENDPOINTS DE RENOVACIÓN ===

@api.get("/renovacion/status")
def get_renovacion_status():
    """Obtener estado de la renovación de reportes."""
    config = get_renovacion_config()
    logs = get_renovacion_logs(limit=10)
    
    return {
        "config": config,
        "recent_logs": logs
    }

@api.put("/renovacion/config")
def update_renovacion_config_endpoint(interval_minutes: int = None, enabled: bool = None):
    """Actualizar configuración de renovación."""
    try:
        update_renovacion_config(interval_minutes=interval_minutes, enabled=enabled)
        
        # Refrescar jobs
        _setup_scheduled_jobs()
        
        return {
            "success": True,
            "interval_minutes": interval_minutes,
            "enabled": enabled,
            "jobs_refreshed": True
        }
    except Exception as e:
        raise HTTPException(500, f"Error actualizando config de renovación: {e}")

@api.get("/renovacion/logs")
def get_renovacion_logs_endpoint(limit: int = 50):
    """Obtener logs de renovación."""
    return {"logs": get_renovacion_logs(limit=limit)}

@api.post("/renovacion/run-now")
def run_renovacion_now():
    """Forzar ejecución inmediata de renovación."""
    from .renovacion import run_renovacion_cycle
    
    threading.Thread(target=run_renovacion_cycle, args=(TZ,), daemon=True).start()
    
    return {
        "started": True,
        "message": "Renovación de reportes iniciada en background"
    }


# === ENDPOINTS DE SINCRONIZACIÓN INDIVIDUAL (para Apps Script) ===
# Estos endpoints son INDEPENDIENTES de cortes - siempre corren en paralelo

@api.post("/sync/flujo")
def sync_flujo_endpoint(target: str = "all"):
    """
    Sincronizar SOLO el reporte de Flujo.
    
    Args:
        target: "principal" o "all" (flujo solo va a principal)
    
    Este endpoint corre EN PARALELO con cortes.
    """
    from .renovacion.renovacion_service import sync_flujo_individual
    
    def _run():
        return sync_flujo_individual(TZ, target)
    
    # Ejecutar en thread separado para no bloquear
    import concurrent.futures
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_run)
    executor.shutdown(wait=False)
    
    return {
        "started": True,
        "report": "flujo",
        "target": target,
        "message": "Sincronización de Flujo iniciada en background"
    }


@api.post("/sync/ubicacion")
def sync_ubicacion_endpoint(target: str = "all"):
    """
    Sincronizar SOLO el reporte de Ubicación.
    
    Args:
        target: "principal", "reprocesos", "stock" o "all"
    
    Este endpoint corre EN PARALELO con cortes.
    """
    from .renovacion.renovacion_service import sync_ubicacion_individual
    
    def _run():
        return sync_ubicacion_individual(TZ, target)
    
    import concurrent.futures
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_run)
    executor.shutdown(wait=False)
    
    return {
        "started": True,
        "report": "ubicacion",
        "target": target,
        "message": "Sincronización de Ubicación iniciada en background"
    }


@api.post("/sync/pintura")
def sync_pintura_endpoint(target: str = "all"):
    """
    Sincronizar SOLO el reporte de Pintura.
    
    Args:
        target: "principal", "reprocesos" o "all"
    
    Este endpoint corre EN PARALELO con cortes.
    """
    from .renovacion.renovacion_service import sync_pintura_individual
    
    def _run():
        return sync_pintura_individual(TZ, target)
    
    import concurrent.futures
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_run)
    executor.shutdown(wait=False)
    
    return {
        "started": True,
        "report": "pintura",
        "target": target,
        "message": "Sincronización de Pintura iniciada en background"
    }


@api.post("/sync/repuestos")
def sync_repuestos_endpoint(target: str = "all"):
    """
    Sincronizar SOLO el reporte de Repuestos.
    
    Args:
        target: "principal", "reprocesos" o "all"
    
    Este endpoint corre EN PARALELO con cortes.
    """
    from .renovacion.renovacion_service import sync_repuestos_individual
    
    def _run():
        return sync_repuestos_individual(TZ, target)
    
    import concurrent.futures
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_run)
    executor.shutdown(wait=False)
    
    return {
        "started": True,
        "report": "repuestos",
        "target": target,
        "message": "Sincronización de Repuestos iniciada en background"
    }


@api.post("/sync/entregas")
def sync_entregas_endpoint():
    """
    Sincronizar SOLO Entregas VARI (desde Sheet Origen a Destino).
    
    Este endpoint corre EN PARALELO con cortes.
    """
    from .renovacion.renovacion_service import sync_entregas_individual
    
    def _run():
        return sync_entregas_individual(TZ)
    
    import concurrent.futures
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_run)
    executor.shutdown(wait=False)
    
    return {
        "started": True,
        "report": "entregas",
        "message": "Sincronización de Entregas VARI iniciada en background"
    }


@api.post("/sync/all")
def sync_all_endpoint(target: str = "all"):
    """
    Sincronizar TODOS los reportes a un Sheet específico.
    
    Args:
        target: "principal", "reprocesos", "stock" o "all"
    
    Este endpoint corre EN PARALELO con cortes.
    """
    from .renovacion.renovacion_service import sync_all_to_sheet
    
    def _run():
        return sync_all_to_sheet(TZ, target)
    
    import concurrent.futures
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(_run)
    executor.shutdown(wait=False)
    
    return {
        "started": True,
        "target": target,
        "message": f"Sincronización de TODOS los reportes hacia {target} iniciada en background"
    }


# === ENDPOINTS DE VALIDACIÓN ===

@api.get("/validacion/schedules")
def get_validacion_schedules_api():
    """Obtener todos los horarios de validación."""
    return {"schedules": get_validacion_schedules()}

@api.post("/validacion/schedules")
def create_validacion_schedule(body: ScheduleTimeIn):
    """Crear un nuevo horario de validación."""
    if not (0 <= body.hour <= 23) or not (0 <= body.minute <= 59):
        raise HTTPException(400, "Hora/minuto inválido (0-23, 0-59)")
    try:
        schedule_id = add_validacion_schedule(body.hour, body.minute)
        # Refrescar jobs
        _setup_validacion_jobs()
        return {"id": schedule_id, "hour": body.hour, "minute": body.minute, "jobs_refreshed": True}
    except Exception as e:
        if "UNIQUE constraint failed" in str(e):
            raise HTTPException(400, "Horario ya existe")
        raise HTTPException(500, f"Error creando horario: {e}")

@api.delete("/validacion/schedules/{schedule_id}")
def delete_validacion_schedule_api(schedule_id: int):
    """Eliminar un horario de validación."""
    if delete_validacion_schedule(schedule_id):
        _setup_validacion_jobs()
        return {"deleted": True, "jobs_refreshed": True}
    raise HTTPException(404, "Horario no encontrado")

@api.put("/validacion/schedules/{schedule_id}/toggle")
def toggle_validacion_schedule_api(schedule_id: int, enabled: bool = True):
    """Habilitar/deshabilitar un horario de validación."""
    if toggle_validacion_schedule(schedule_id, enabled):
        _setup_validacion_jobs()
        return {"toggled": True, "enabled": enabled, "jobs_refreshed": True}
    raise HTTPException(404, "Horario no encontrado")

@api.get("/validacion/emails")
def get_validacion_emails_api():
    """Obtener todos los destinatarios de validación."""
    return {"emails": get_validacion_emails()}

@api.post("/validacion/emails")
def create_validacion_email(body: EmailRecipientIn):
    """Agregar un nuevo destinatario de validación."""
    try:
        email_id = add_validacion_email(body.email, body.name)
        return {"id": email_id, "email": body.email, "name": body.name}
    except Exception as e:
        if "UNIQUE constraint failed" in str(e):
            raise HTTPException(400, "Email ya existe")
        raise HTTPException(500, f"Error agregando destinatario: {e}")

@api.delete("/validacion/emails/{email_id}")
def delete_validacion_email_api(email_id: int):
    """Eliminar un destinatario de validación."""
    if delete_validacion_email(email_id):
        return {"deleted": True}
    raise HTTPException(404, "Destinatario no encontrado")

@api.put("/validacion/emails/{email_id}/toggle")
def toggle_validacion_email_api(email_id: int, enabled: bool = True):
    """Habilitar/deshabilitar un destinatario de validación."""
    if toggle_validacion_email(email_id, enabled):
        return {"toggled": True, "enabled": enabled}
    raise HTTPException(404, "Destinatario no encontrado")

@api.get("/validacion/excluded-vins")
def get_validacion_excluded_vins_api(only_enabled: bool = False):
    """Obtener VINs excluidos del reporte de validacion."""
    vins = (
        get_enabled_validacion_excluded_vins()
        if only_enabled
        else get_validacion_excluded_vins()
    )
    return {"vins": vins}

@api.post("/validacion/excluded-vins")
def create_validacion_excluded_vin(body: ExcludedVinIn):
    """Agregar un VIN a la lista de excluidos."""
    try:
        vin_id = add_validacion_excluded_vin(body.vin, body.reason)
        return {
            "id": vin_id,
            "vin": (body.vin or "").strip().upper(),
            "reason": (body.reason or "").strip() or None,
        }
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        if "UNIQUE constraint failed" in str(e):
            raise HTTPException(400, "VIN ya existe")
        raise HTTPException(500, f"Error agregando VIN excluido: {e}")

@api.delete("/validacion/excluded-vins/{excluded_id}")
def delete_validacion_excluded_vin_api(excluded_id: int):
    """Eliminar un VIN excluido."""
    if delete_validacion_excluded_vin(excluded_id):
        return {"deleted": True}
    raise HTTPException(404, "VIN excluido no encontrado")

@api.put("/validacion/excluded-vins/{excluded_id}/toggle")
def toggle_validacion_excluded_vin_api(excluded_id: int, enabled: bool = True):
    """Habilitar/deshabilitar un VIN excluido."""
    if toggle_validacion_excluded_vin(excluded_id, enabled):
        return {"toggled": True, "enabled": enabled}
    raise HTTPException(404, "VIN excluido no encontrado")


@api.get("/validacion/logs")
def get_validacion_logs_api(limit: int = 50):
    """Obtener logs de validación."""
    return {"logs": get_validacion_logs(limit=limit)}

@api.post("/validacion/run-now")
def run_validacion_now():
    """Forzar ejecución inmediata de validación de paños."""
    from .validacion import run_validacion_panos
    
    threading.Thread(target=run_validacion_panos, args=(TZ,), daemon=True).start()
    
    return {
        "started": True,
        "message": "Validación de paños iniciada en background"
    }


# === ENDPOINT DE AUTOMATION STATUS ===

@api.get("/automation/status")
def get_automation_status():
    """Obtener status de todas las automatizaciones."""
    return {"automations": get_all_automation_status()}


@api.post("/automation/reset-all")
def reset_all_automation_flags():
    """
    Resetear todos los flags de automation_status a False.
    
    Útil cuando el sistema se queda bloqueado porque algún flag quedó en True
    (por ejemplo, si el proceso se interrumpió abruptamente).
    """
    from app.src.database.db import _conn
    
    try:
        with _conn() as conn:
            c = conn.cursor()
            
            # Obtener todos los tipos de automatización
            c.execute("SELECT automation_type FROM automation_status")
            automation_types = [row[0] for row in c.fetchall()]
            
            # Resetear todos a False
            c.execute("""
                UPDATE automation_status 
                SET is_running = 0,
                    last_update = CURRENT_TIMESTAMP
            """)
            conn.commit()
        
        log.info(f"[api] ✓ Todos los flags de automatización reseteados: {automation_types}")
        
        return {
            "success": True,
            "message": "Todos los flags de automatización han sido reseteados a False",
            "reset_count": len(automation_types),
            "automation_types": automation_types
        }
    except Exception as e:
        log.error(f"[api] ✗ Error reseteando flags de automatización: {e}")
        return {
            "success": False,
            "error": str(e)
        }


# =============================================================================
# AUTENTICACIÓN GMAIL (no-bloqueante para otros endpoints)
# =============================================================================

@api.get("/auth/gmail/status")
def gmail_auth_status():
    """Verifica si Gmail está autenticado correctamente y devuelve información detallada."""
    import os
    import json
    from datetime import datetime, timedelta
    from google.oauth2.credentials import Credentials
    
    SCOPES = ['https://www.googleapis.com/auth/gmail.send']
    
    if not os.path.exists('token.json'):
        return {
            "authenticated": False,
            "status": "no_token",
            "message": "No existe token.json. Usa el botón 'Autenticar Gmail' para conectar.",
            "needs_auth": True,
            "note": "Primera vez o token fue eliminado"
        }
    
    try:
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
        
        if creds and creds.valid:
            # Token access válido - mientras haya refresh_token, la auth es permanente
            return {
                "authenticated": True,
                "status": "valid",
                "message": "✅ Token válido y funcionando correctamente",
                "needs_auth": False,
                "has_refresh_token": bool(creds.refresh_token),
                "note": "Mientras exista refresh_token, la autenticación es permanente"
            }
        elif creds and creds.expired and creds.refresh_token:
            # Access token expiró pero hay refresh token - intentar refrescar
            from google.auth.transport.requests import Request
            try:
                creds.refresh(Request())
                with open('token.json', 'w') as token:
                    token.write(creds.to_json())
                
                return {
                    "authenticated": True,
                    "status": "refreshed",
                    "message": "✅ Token refrescado automáticamente (esto es normal cada hora)",
                    "needs_auth": False,
                    "has_refresh_token": True,
                    "note": "El access token expira cada hora, pero el refresh token dura meses"
                }
            except Exception as e:
                # Refresh token también falló - ESTO sí requiere re-autenticación
                return {
                    "authenticated": False,
                    "status": "refresh_failed",
                    "message": f"⚠️ Refresh token expiró. Se requiere re-autenticación.",
                    "needs_auth": True,
                    "error": str(e)[:200],
                    "note": "El refresh token expiró (esto pasa después de meses de inactividad)"
                }
        else:
            return {
                "authenticated": False,
                "status": "invalid",
                "message": "❌ Token inválido. Usa el botón 'Autenticar Gmail'.",
                "needs_auth": True,
                "note": "Token corrupto o malformado"
            }
    except Exception as e:
        return {
            "authenticated": False,
            "status": "error",
            "message": f"❌ Error verificando token: {str(e)[:100]}",
            "needs_auth": True,
            "error": str(e)
        }


@api.post("/auth/gmail")
def gmail_auth_interactive():
    """
    Inicia autenticación interactiva de Gmail.
    NOTA: Esto BLOQUEARÁ este endpoint hasta que el usuario complete la autenticación.
    Pero NO bloquea otros endpoints porque se ejecuta en un thread del pool.
    """
    try:
        from email_service_gmail import authenticate_gmail
        
        log.info("[api] Iniciando autenticación interactiva de Gmail...")
        service = authenticate_gmail(allow_interactive=True)
        
        if service:
            log.info("[api] ✓ Autenticación de Gmail completada")
            return {
                "success": True,
                "message": "Gmail autenticado exitosamente"
            }
        else:
            return {
                "success": False,
                "message": "No se pudo autenticar"
            }
    except Exception as e:
        log.error(f"[api] ✗ Error en autenticación de Gmail: {e}")
        return {
            "success": False,
            "error": str(e)
        }
