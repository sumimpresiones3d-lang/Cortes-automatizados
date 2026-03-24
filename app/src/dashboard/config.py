# dashboard/config.py
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo
import os

# Conjuntos usados en el análisis
DEFAULT_PROC_LISTOS = {"listos", "listos - revisado"}
DEFAULT_PROC_WAIT_PREFIX = "zona de"

# Orden base de procesos para cortes/productividad y para ordenar tablas
DEFAULT_PROC_KEYS = [
    "lavado",
    "recepcin",  # Sin la ó como aparece en el Excel
    "proceso pdi",
    "bocamaza",
    "glp",
    "pintura",
    "repuesto",  # Singular como aparece en el Excel
    "acondicionado",
    "control de calidad"
]


@dataclass(frozen=True)
class DashboardConfig:
    # Dónde guardar el PDF/HTML y de dónde leer archivos XLS/XLSX
    downloads: Path = Path("./downloads")
    # Zona horaria
    tz: ZoneInfo = ZoneInfo("America/Lima")

    # Parámetros para filtrar duraciones de productividad
    dur_min_seconds: float = 1.0          # debajo de esto, ruido
    dur_max_minutes: float = 90.0         # encima de esto, outliers

    # Integraciones opcionales
    solicitados_csv_url: str = "https://docs.google.com/spreadsheets/d/1CyiXHJKoJKLx0l0X2mHYWSeFzff3uIXNy78KQGb5fSQ/export?format=csv&gid=1456947512"         # Google Sheet (CSV export) para filtrar chasis 'p'
    planificacion_sheet_url: str = "https://docs.google.com/spreadsheets/d/19nE1H1j0-tx7GEYhyM4HCnrIGtox36l5qdTIV83tI2A/export?format=csv&gid=0"     # Google Sheet con planificación (8 días)
    solicitados_planif_url: str = "https://docs.google.com/spreadsheets/d/1CyiXHJKoJKLx0l0X2mHYWSeFzff3uIXNy78KQGb5fSQ/export?format=csv&gid=1456947512"      # Google Sheet para obtener planificadas hoy

    # Reglas de clasificación y orden visual
    proc_listos: set[str] = field(default_factory=lambda: set(DEFAULT_PROC_LISTOS))
    proc_wait_prefix: str = DEFAULT_PROC_WAIT_PREFIX
    proc_keys: list[str] = field(default_factory=lambda: list(DEFAULT_PROC_KEYS))

    @staticmethod
    def from_env() -> "DashboardConfig":
        # Cargar variables de entorno desde .env si existe
        try:
            from dotenv import load_dotenv
            load_dotenv()
        except ImportError:
            pass  # dotenv es opcional
            
        tz = ZoneInfo(os.getenv("TZ", "America/Lima"))
        downloads = Path(os.getenv("DOWNLOADS_DIR", "./downloads"))

        dur_min_seconds = float(os.getenv("DUR_MIN_SECONDS", "1"))
        dur_max_minutes = float(os.getenv("DUR_MAX_MINUTES", "90"))

        solicitados_csv_url = (os.getenv("SOLICITADOS_CSV_URL", "") or "").strip()
        planificacion_sheet_url = (os.getenv("PLANIFICACION_SHEET_URL", "") or "").strip()
        solicitados_planif_url = (os.getenv("SOLICITADOS_PLANIF_URL", "") or "").strip()

        # Permitir override de lista de procesos (coma-separado)
        proc_keys_env = (os.getenv("DASH_PROC_KEYS", "") or "").strip()
        proc_keys = (
            [p.strip().lower() for p in proc_keys_env.split(",") if p.strip()]
            if proc_keys_env else list(DEFAULT_PROC_KEYS)
        )

        return DashboardConfig(
            downloads=downloads,
            tz=tz,
            dur_min_seconds=dur_min_seconds,
            dur_max_minutes=dur_max_minutes,
            solicitados_csv_url=solicitados_csv_url,
            planificacion_sheet_url=planificacion_sheet_url,
            solicitados_planif_url=solicitados_planif_url,
            proc_keys=proc_keys,
        )
