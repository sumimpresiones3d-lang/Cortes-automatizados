# dashboard/service.py
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from datetime import datetime
import logging

from ..dashboard.config import DashboardConfig
from ..dashboard.render_html_final import render_html, render_html_outlook_classic
from ..dashboard.common import extract_cut_from_filename, norm
from ..dashboard.metrics.flujo_metrics import parse_flujo, build_cortes, build_productividad
from ..dashboard.metrics.ubicacion_metrics import parse_ubicacion, build_estado_actual, build_plan_hecho
from ..dashboard.metrics.pintura_metrics import get_pintura_data
from ..dashboard.metrics.despacho_metrics import get_despachos_data
from ..dashboard.metrics.entregas_zona_metrics import get_entregas_zona_data

log = logging.getLogger("dashboard.service")

@dataclass(frozen=True)
class DashboardInputs:
    flujo_files: list[Path]
    ubicacion_file: Path

def generate_dashboard_pdf(inputs: DashboardInputs, cfg: DashboardConfig) -> Path:
    log.info("Iniciando generación de Dashboard HTML")
    if not inputs.flujo_files:
        raise RuntimeError("Sin archivos de Flujo")
    if not inputs.ubicacion_file or not Path(inputs.ubicacion_file).exists():
        raise RuntimeError("Archivo de Ubicación no encontrado")

    # Ordenar cortes por timestamp
    flujo_files = sorted(inputs.flujo_files, key=lambda p: extract_cut_from_filename(p, cfg.tz))

    # Metricas por dominio
    u_df = parse_ubicacion(inputs.ubicacion_file, cfg.tz)
    listos_count = 0
    if "_PROC" in u_df.columns:
        listos_mask = u_df["_PROC"].map(norm).eq("listos")
        if "_INGRESO" in u_df.columns:
            today = datetime.now(cfg.tz).date()
            def _ingreso_es_hoy(val):
                if val is None:
                    return False
                try:
                    if hasattr(val, 'astimezone'):
                        return val.astimezone(cfg.tz).date() == today
                    return val.date() == today
                except Exception:
                    return False
            ingreso_mask = u_df["_INGRESO"].apply(_ingreso_es_hoy)
            listos_count = int((listos_mask & ingreso_mask).sum())
        else:
            listos_count = 0
    cortes_df = build_cortes(flujo_files, cfg.tz, cfg.proc_keys, listos_count=listos_count, downloads_dir=cfg.downloads)
    fl_last   = parse_flujo(flujo_files[-1], cfg.tz)
    prod_df   = build_productividad(fl_last, cfg.dur_min_seconds, cfg.dur_max_minutes, cfg.proc_keys)

    dist_df, waits_df, term_tot, no_listos_tot = build_estado_actual(
        u_df,
        proc_listos=cfg.proc_listos,
        proc_wait_prefix=cfg.proc_wait_prefix,
        solicitados_csv_url=cfg.solicitados_csv_url,
    )
    
    pintura = get_pintura_data(cfg.downloads, cfg.tz)
    
    # Despachos
    despachos = get_despachos_data(cfg.tz)
    
    # Entregas a zona
    entregas_zona = get_entregas_zona_data()
    
    # Planificación (opcional)
    planificacion = None
    urgentes_planificacion = None
    if cfg.planificacion_sheet_url:
        try:
            from .planificacion_helper import get_planificacion_matrix
            planificacion, urgentes_planificacion = get_planificacion_matrix(cfg.tz, cfg.planificacion_sheet_url)
        except Exception as e:
            log.warning(f"[dashboard] Planificacion no disponible: {e}")

    # Calcular planificadas/terminadas con nueva l�gica
    import pandas as pd
    from .solicitados_helper import build_plan_hecho_nuevo
    
    # DEBUG: Diagnóstico de configuración
    log.info(f"[dashboard] DEBUG - solicitados_planif_url: {len(cfg.solicitados_planif_url)} chars, exists: {bool(cfg.solicitados_planif_url)}")
    
    urgentes_df = urgentes_planificacion if isinstance(urgentes_planificacion, pd.DataFrame) else pd.DataFrame()
    matriz_valida = planificacion if planificacion is not None and not planificacion.empty else pd.DataFrame()
    log.info(f"[dashboard] DEBUG - matriz_valida shape: {matriz_valida.shape}")
    
    plan_hoy, term_hoy, cumpl = build_plan_hecho_nuevo(matriz_valida, cfg.tz, cfg.solicitados_planif_url)
    log.info(f"[dashboard] DEBUG - Resultados: plan={plan_hoy}, term={term_hoy}, cumpl={cumpl}")

    # CAMBIO: Usar Outlook Classic para TODO (HTML y PDF)
    from .render_html_final import render_html_outlook_classic
    
    out_path = render_html_outlook_classic(
        cfg=cfg,
        cortes_df=cortes_df,
        prod_df=prod_df,
        dist_df=dist_df,
        waits_df=waits_df,
        plan_hoy=plan_hoy,
        term_hoy=term_hoy,
        cumpl=cumpl,
        term_tot=term_tot,
        no_listos_tot=no_listos_tot,
        pintura=pintura,
        despachos=despachos,
        entregas_zona=entregas_zona,
        planificacion=planificacion,
        urgentes=urgentes_df,
    )
    log.info(f"Dashboard HTML generado en: {out_path}")
    
    # Construir dict de métricas para Google Sheets (incluye DataFrames)
    metrics = {
        "plan_hoy": plan_hoy,
        "term_hoy": term_hoy,
        "cumpl": cumpl,
        "term_tot": term_tot,
        "no_listos_tot": no_listos_tot,
        "pintura": pintura,
        "despachos": despachos,
        "entregas_zona": entregas_zona,
        # DataFrames para tablas adicionales en Sheets
        "cortes_df": cortes_df,
        "prod_df": prod_df,
        "dist_df": dist_df,
        "waits_df": waits_df,
        "planificacion": planificacion,
    }
    
    return out_path, metrics

