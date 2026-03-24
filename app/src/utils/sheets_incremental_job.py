# utils/sheets_incremental_job.py
"""
Job independiente para actualización incremental de Google Sheets.
Se ejecuta cada 1 minuto, independiente del flujo principal.
El ciclo se pausa al completarse y se reactiva cuando el flujo genera nuevas métricas.
"""
from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import json

log = logging.getLogger("sheets_incremental_job")

# Cache de últimas métricas conocidas
_last_metrics = None
_last_update_time = None
_cycle_active = False
_cycle_start_time = None
_cycle_retry_count = 0  # Contador de reintentos del ciclo
_max_cycle_retries = 3  # Máximo de reintentos antes de enviar email

def set_metrics_cache(metrics: dict) -> None:
    """
    Guardar métricas en cache para uso del job incremental.
    Llamar desde selenium_runner después de generar dashboard.
    IMPORTANTE: Esto REACTIVA el ciclo de actualización Y RESETEA A TABLA 1.
    """
    global _last_metrics, _last_update_time, _cycle_active, _cycle_start_time, _cycle_retry_count
    _last_metrics = metrics
    _last_update_time = datetime.now()
    _cycle_active = True  # REACTIVAR ciclo
    _cycle_start_time = datetime.now()
    _cycle_retry_count = 0  # Reset reintentos al iniciar nuevo ciclo
    
    # IMPORTANTE: Resetear tabla de sincronización a tabla 1
    try:
        from .sheets_service import reset_sync_table_to_start
        reset_sync_table_to_start()
        log.info(f"[sheets_job]  Cache actualizado - CICLO REACTIVADO desde TABLA 1 a {_last_update_time.strftime('%H:%M:%S')}")
    except Exception as e:
        log.warning(f"[sheets_job] No se pudo resetear tabla de sync: {e}")
        log.info(f"[sheets_job]  Cache de métricas actualizado - CICLO REACTIVADO a {_last_update_time.strftime('%H:%M:%S')}")


def get_metrics_cache() -> tuple[dict | None, datetime | None]:
    """Obtener métricas cacheadas y tiempo de última actualización."""
    return _last_metrics, _last_update_time


def get_cycle_status() -> dict:
    """Obtener estado del ciclo de actualización."""
    return {
        "active": _cycle_active,
        "start_time": _cycle_start_time,
        "has_metrics": _last_metrics is not None,
        "last_update": _last_update_time
    }


def run_incremental_update(tz: ZoneInfo) -> None:
    """
    Ejecutar actualización COMPLETA del dashboard.
    Esta función se ejecuta cada 1 minuto por el scheduler.
    
    Ahora actualiza TODO el dashboard en una sola operación batch,
    y se pausa hasta que el flujo principal genere nuevas métricas.
    """
    global _cycle_active, _cycle_retry_count, _max_cycle_retries
    
    try:
        # Verificar si el ciclo está activo
        if not _cycle_active:
            log.debug("[sheets_job]  Ciclo pausado, esperando nuevas métricas del flujo...")
            return
        
        metrics, last_time = get_metrics_cache()
        
        if metrics is None:
            log.debug("[sheets_job]  Sin métricas disponibles, esperando primer run...")
            _cycle_active = False
            return
        
        # Verificar que las métricas no sean muy antiguas (más de 2 horas)
        now = datetime.now(tz)
        if last_time and (now - last_time.replace(tzinfo=tz)).total_seconds() > 7200:
            log.warning(f"[sheets_job]  Métricas antiguas ({last_time}), pausando ciclo...")
            _cycle_active = False
            return
        
        # Importar función de actualización
        from .sheets_service import update_dashboard_incremental
        
        # Actualizar TODO el dashboard (ya no es incremental, actualiza todo de una vez)
        result = update_dashboard_incremental(metrics, tz)
        
        log.info(f"[sheets_job]  Dashboard actualizado: {result}")
        
        # Como ahora actualizamos TODO de una vez, siempre desactivamos el ciclo
        _cycle_active = False
        _cycle_retry_count = 0  # Resetear contador de reintentos
        elapsed = (datetime.now(tz) - _cycle_start_time.replace(tzinfo=tz)).total_seconds()
        log.info(f"[sheets_job] ACTUALIZACIÓN COMPLETA en {elapsed:.1f} segundos - Pausando hasta próximo flujo")
        
    except Exception as e:
        _cycle_retry_count += 1
        log.error(f"[sheets_job]  Error en actualización incremental (intento {_cycle_retry_count}/{_max_cycle_retries}): {e}", exc_info=True)
        
        if _cycle_retry_count < _max_cycle_retries:
            # Aún hay reintentos disponibles, reiniciar ciclo completo
            log.warning(f"[sheets_job]  Reintentando ciclo completo (intento {_cycle_retry_count + 1}/{_max_cycle_retries})...")
            try:
                from .sheets_service import reset_sync_table_to_start
                reset_sync_table_to_start()
                log.info("[sheets_job]  Tabla de sync reseteada, el ciclo se reintentará en el próximo tick")
            except Exception as reset_error:
                log.error(f"[sheets_job]  Error reseteando tabla de sync: {reset_error}")
        else:
            # Máximo de reintentos alcanzado, enviar email y pausar ciclo
            log.error(f"[sheets_job]  Máximo de reintentos ({_max_cycle_retries}) alcanzado. Pausando ciclo y enviando notificación.")
            _cycle_active = False
            _cycle_retry_count = 0
            
            # Enviar email a d.pacheco@sum.pe
            try:
                import sys
                from pathlib import Path
                sys.path.append(str(Path(__file__).parent.parent.parent))
                from email_service_gmail import send_sheets_error_notification
                
                email_sent = send_sheets_error_notification(
                    error_msg=str(e),
                    retry_count=_max_cycle_retries,
                    recipient="dpacheco@sum.pe"
                )
                
                if email_sent:
                    log.info("[sheets_job] ✅ Notificación de error enviada a dpacheco@sum.pe")
                else:
                    log.warning("[sheets_job] ⚠️ No se pudo enviar notificación de error")
            except Exception as email_error:
                log.error(f"[sheets_job] ❌ Error enviando notificación: {email_error}")


def force_full_update(metrics: dict, tz: ZoneInfo) -> None:
    """
    Forzar actualización completa de todas las tablas.
    Útil para sincronización inicial o recuperación de errores.
    También REACTIVA el ciclo al terminar.
    """
    global _cycle_active, _cycle_start_time
    
    try:
        from .sheets_service import update_dashboard_incremental, TABLE_ORDER
        
        log.info("[sheets_job]  Iniciando actualización completa FORZADA de todas las tablas...")
        
        for table_key in TABLE_ORDER:
            try:
                update_dashboard_incremental(metrics, tz, force_table=table_key)
                log.info(f"[sheets_job]  Tabla '{table_key}' actualizada")
            except Exception as e:
                log.error(f"[sheets_job]  Error actualizando tabla '{table_key}': {e}")
        
        # Al completar la actualización forzada, PAUSAR el ciclo
        _cycle_active = False
        log.info("[sheets_job]  Actualización completa terminada - Ciclo pausado")
        
    except Exception as e:
        log.error(f"[sheets_job]  Error en actualización completa: {e}", exc_info=True)


def wait_for_cycle_completion(timeout: int = 300) -> bool:
    """
    Espera a que el ciclo incremental de Sheets termine (cycle_active = False).
    
    Args:
        timeout: Tiempo máximo de espera en segundos (default 5 minutos)
    
    Returns:
        True si el ciclo terminó, False si timeout
    """
    import time
    
    if not _cycle_active:
        # Ya está pausado, no hay que esperar
        return True
    
    log.info(f"[sheets_job] Esperando a que termine el ciclo incremental (timeout={timeout}s)...")
    
    start_time = time.time()
    check_interval = 2  # Verificar cada 2 segundos
    
    while _cycle_active:
        elapsed = time.time() - start_time
        
        if elapsed >= timeout:
            log.warning(f"[sheets_job] Timeout esperando ciclo incremental ({timeout}s)")
            return False
        
        time.sleep(check_interval)
    
    log.info(f"[sheets_job] Ciclo incremental completado (esperó {time.time() - start_time:.1f}s)")
    return True