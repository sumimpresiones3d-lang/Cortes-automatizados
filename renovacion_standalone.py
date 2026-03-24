"""
Servicio standalone de renovación de reportes.

Ejecuta el ciclo de renovación como un servicio TOTALMENTE INDEPENDIENTE.
No verifica cortes ni ningún otro proceso. Solo descarga y sube a Sheets.

Uso:
    python renovacion_standalone.py          # Con consola
    pythonw renovacion_standalone.py         # Sin consola (Windows)
    
    O usar los scripts .bat:
    renovacion_start.bat    # Inicia (mata proceso anterior si existe)
    renovacion_stop.bat     # Detiene el servicio
    renovacion_logs.bat     # Ver logs en tiempo real
    
Configuración via .env o variables de entorno:
    RENOVACION_INTERVAL_MINUTES=15   # Intervalo entre ciclos (default: 15)
    TZ=America/Lima                  # Zona horaria
"""
from __future__ import annotations

import os
import sys
import time
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

# Asegurar que el directorio raíz esté en el path
ROOT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(ROOT_DIR))

# Cargar variables de entorno
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env")
except ImportError: 
    pass

# Configuración
TZ = ZoneInfo(os.getenv("TZ", "America/Lima"))
INTERVAL_MINUTES = 8
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
PID_FILE = ROOT_DIR / "renovacion_service.pid"
LOG_FILE = ROOT_DIR / "renovacion_standalone.log"
MAX_LOG_SIZE = 5 * 1024 * 1024  # 5MB
LOG_BACKUP_COUNT = 2  # Mantener 2 backups


def setup_logging():
    """Configurar logging con rotación de archivos (max 5MB)."""
    # Handler de archivo con rotación
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=MAX_LOG_SIZE,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8"
    )
    
    handlers = [
        logging.StreamHandler(sys.stdout),
        file_handler,
    ]
    
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
    )
    
    # Reducir ruido de bibliotecas
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def write_pid():
    """Escribir PID al archivo para control del servicio."""
    PID_FILE.write_text(str(os.getpid()))


def remove_pid():
    """Eliminar archivo PID."""
    try:
        PID_FILE.unlink()
    except FileNotFoundError:
        pass


def run_cycle(log: logging.Logger) -> bool:
    """
    Ejecuta un ciclo de renovación (totalmente independiente).
    
    Returns:
        True si fue exitoso, False si falló
    """
    ts_start = datetime.now(TZ)
    
    try:
        from app.src.renovacion.renovacion_service import run_renovacion_cycle_standalone
        
        log.info("=" * 60)
        log.info(f"[renovacion] Iniciando ciclo a las {ts_start.strftime('%H:%M:%S')}")
        log.info("=" * 60)
        
        result = run_renovacion_cycle_standalone(TZ)
        
        ts_end = datetime.now(TZ)
        duration = (ts_end - ts_start).total_seconds()
        
        if result:
            log.info(f"[renovacion] ✓ Ciclo completado en {duration:.1f}s")
        else:
            log.warning(f"[renovacion] ⚠️ Ciclo terminó con errores ({duration:.1f}s)")
        
        return result
        
    except Exception as e:
        log.error(f"[renovacion] ✗ Error en ciclo: {e}", exc_info=True)
        return False


def main():
    """Loop principal del servicio."""
    setup_logging()
    log = logging.getLogger("renovacion_standalone")
    
    # Escribir PID
    write_pid()
    log.info(f"[renovacion] Servicio iniciado (PID: {os.getpid()})")
    log.info(f"[renovacion] Intervalo: {INTERVAL_MINUTES} minutos")
    log.info(f"[renovacion] Zona horaria: {TZ}")
    log.info(f"[renovacion] Log file: {LOG_FILE} (max {MAX_LOG_SIZE // 1024 // 1024}MB)")
    
    # Inicializar base de datos (con reintentos)
    db_initialized = False
    for attempt in range(3):
        try:
            from app.src.database import init_db
            init_db()
            log.info("[renovacion] Base de datos inicializada")
            db_initialized = True
            break
        except Exception as e:
            log.error(f"[renovacion] Error inicializando DB (intento {attempt + 1}/3): {e}")
            if attempt < 2:
                time.sleep(5)
    
    if not db_initialized:
        log.warning("[renovacion] Base de datos no inicializada, pero continuando de todas formas...")
    
    try:
        # Loop principal - NUNCA debe detenerse por errores internos
        cycle_count = 0
        consecutive_errors = 0
        
        while True:
            cycle_count += 1
            
            try:
                # Ejecutar ciclo
                log.info(f"[renovacion] === Ciclo #{cycle_count} ===")
                success = run_cycle(log)
                
                if success:
                    consecutive_errors = 0  # Reset contador de errores
                else:
                    consecutive_errors += 1
                    log.warning(f"[renovacion] Errores consecutivos: {consecutive_errors}")
                
                # Si hay muchos errores consecutivos, aumentar el tiempo de espera
                wait_time = INTERVAL_MINUTES
                if consecutive_errors >= 3:
                    wait_time = INTERVAL_MINUTES * 2
                    log.warning(f"[renovacion] Demasiados errores consecutivos, esperando {wait_time} minutos")
                elif consecutive_errors >= 5:
                    wait_time = INTERVAL_MINUTES * 3
                    log.warning(f"[renovacion] Muchos errores consecutivos, esperando {wait_time} minutos")
                
                # Esperar hasta el próximo ciclo
                next_time = datetime.now(TZ).replace(second=0, microsecond=0) + timedelta(minutes=wait_time)
                log.info(f"[renovacion] Próximo ciclo en {wait_time} minutos ({next_time.strftime('%H:%M')})")
                log.info("-" * 60)
                
                # Dormir en intervalos pequeños para poder responder a señales
                total_sleep = wait_time * 60
                for _ in range(total_sleep // 10):
                    time.sleep(10)
                    
            except KeyboardInterrupt:
                log.info("[renovacion] Interrupción recibida, saliendo...")
                break
            except Exception as e:
                consecutive_errors += 1
                log.error(f"[renovacion] ✗ Error crítico en loop (ciclo #{cycle_count}): {e}", exc_info=True)
                log.error(f"[renovacion] El servicio CONTINUARÁ después de 2 minutos...")
                # Esperar 2 minutos antes de reintentar
                time.sleep(120)
                
    finally:
        remove_pid()
        log.info(f"[renovacion] Servicio detenido después de {cycle_count} ciclos")


if __name__ == "__main__":
    main()
