# tools/client.py
"""
Endpoints orientados al cliente final.
- Consulta de ubicación para una lista de VINs o fragmentos retornando campos listos
  para que el bot construya su mensaje.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List
from zoneinfo import ZoneInfo

import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from ..log import get_logger
from ..dashboard.metrics.ubicacion_metrics import parse_ubicacion
from .utils_tools import get_renovacion_report_path

log = get_logger("tools.client")
router = APIRouter(prefix="/tools/client", tags=["SUMBOT - Client"])


class FetchUbicacionRequest(BaseModel):
    vins: List[str] = Field(..., description="Lista de VINs o fragmentos a consultar")
    tz: str = Field(default="America/Lima", description="Zona horaria (compatibilidad)")

    @field_validator("vins")
    @classmethod
    def _sanitize_vins(cls, values: Iterable[str]) -> List[str]:
        cleaned: List[str] = []
        for raw in values:
            if raw is None:
                continue
            vin = str(raw).strip().upper()
            if vin:
                cleaned.append(vin)
        if not cleaned:
            raise ValueError("Debes proporcionar al menos un VIN válido")
        seen = set()
        ordered: List[str] = []
        for vin in cleaned:
            if vin not in seen:
                seen.add(vin)
                ordered.append(vin)
        return ordered


class UbicacionMatch(BaseModel):
    vin: str
    taller: str | None = None
    proceso: str | None = None
    concesionario: str | None = None
    marca: str | None = None
    modelo: str | None = None
    color: str | None = None


class UbicacionResult(BaseModel):
    query: str
    total: int
    matches: List[UbicacionMatch]


class FetchUbicacionResponse(BaseModel):
    results: List[UbicacionResult]


@dataclass
class UbicacionEntry:
    vin: str
    taller: str | None = None
    proceso: str | None = None
    concesionario: str | None = None
    marca: str | None = None
    modelo: str | None = None
    color: str | None = None


def _clean_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    return text


def _format_row(row: pd.Series) -> UbicacionEntry:
    vin = _clean_text(row.get("_VIN")) or ""
    return UbicacionEntry(
        vin=vin,
        taller=_clean_text(row.get("_TALLER")),
        proceso=_clean_text(row.get("_UBICACION")),
        concesionario=_clean_text(row.get("_CONCESIONARIO")),
        marca=_clean_text(row.get("_MARCA")),
        modelo=_clean_text(row.get("_MODELO")),
        color=_clean_text(row.get("_COLOR")),
    )


@router.post("/fetch-ubicacion", response_model=FetchUbicacionResponse)
async def fetch_ubicacion_client(payload: FetchUbicacionRequest) -> FetchUbicacionResponse:
    """
    Retorna la ubicación de una lista de VINs con campos individuales para el bot.
    """
    report_path = get_renovacion_report_path("ubicacion")
    if not report_path or not report_path.exists():
        log.error("Reporte de ubicación no encontrado en la ruta esperada.")
        raise HTTPException(status_code=404, detail="No hay reporte de ubicación disponible")

    try:
        ZoneInfo(payload.tz)  # Validar formato aunque no se use directamente
    except Exception as exc:
        log.warning(f"Zona horaria inválida '{payload.tz}', usando America/Lima. Detalle: {exc}")

    log.info(f"Consultando ubicación para {len(payload.vins)} VINs/fragmentos")
    try:
        df = parse_ubicacion(report_path, ZoneInfo("America/Lima"))
    except Exception as exc:
        log.error(f"Error leyendo el reporte de ubicación: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail="No se pudo leer el reporte de ubicación")

    if "_VIN" not in df.columns:
        log.error("El reporte de ubicación no contiene columna VIN normalizada (_VIN).")
        raise HTTPException(status_code=500, detail="El reporte de ubicación es inválido")

    results_payload: List[UbicacionResult] = []

    for vin_fragment in payload.vins:
        mask = df["_VIN"].str.contains(vin_fragment, na=False, case=False)
        matches = df[mask]

        match_entries: List[UbicacionMatch] = []
        if not matches.empty:
            for _, row in matches.iterrows():
                entry = _format_row(row)
                match_entries.append(
                    UbicacionMatch(
                        vin=entry.vin,
                        taller=entry.taller,
                        proceso=entry.proceso,
                        concesionario=entry.concesionario,
                        marca=entry.marca,
                        modelo=entry.modelo,
                        color=entry.color,
                    )
                )

        results_payload.append(
            UbicacionResult(
                query=vin_fragment,
                total=len(match_entries),
                matches=match_entries,
            )
        )

    return FetchUbicacionResponse(results=results_payload)
