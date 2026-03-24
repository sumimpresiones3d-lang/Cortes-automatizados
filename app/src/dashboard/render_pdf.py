# dashboard/render_pdf.py
from __future__ import annotations

from pathlib import Path
from datetime import datetime
from typing import Any, Iterable, Optional

import logging
import pandas as pd
import matplotlib
matplotlib.use("Agg")  # backend sin GUI
from matplotlib.backends.backend_pdf import PdfPages
import matplotlib.pyplot as plt


log = logging.getLogger("dashboard.render")


# ---------------------------
# Utilidades de dibujo
# ---------------------------

def _tz_suffix(dt: datetime) -> str:
    """Devuelve sufijo estilo 'UTC-5' según el offset del datetime."""
    off = dt.utcoffset() or 0
    total_min = int(off.total_seconds() // 60)
    sign = "+" if total_min >= 0 else "-"
    hh = abs(total_min) // 60
    return f"UTC{sign}{hh}"

def _draw_table(ax, df: pd.DataFrame, title: Optional[str] = None,
                foot: Optional[str] = None, fontsize: int = 9,
                header_wrap: int = 0) -> None:
    import textwrap

    ax.axis("off")
    table_df = df.copy()

    # Envolver encabezados si es necesario
    if header_wrap and header_wrap > 0:
        new_cols: list[str] = []
        for c in table_df.columns:
            s = str(c)
            new_cols.append("\n".join(textwrap.wrap(s, width=header_wrap)) if len(s) > header_wrap else s)
        table_df.columns = new_cols

    # Reemplazar NaN por guiones para una tabla más limpia
    table_df = table_df.fillna("-")

    if title:
        ax.set_title(title, loc="left", fontsize=12, pad=10)

    tbl = ax.table(
        cellText=table_df.values,
        colLabels=table_df.columns,
        loc="upper left",
        cellLoc="left",
        bbox=[0.0, 0.0, 1.0, 0.95],
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(fontsize)
    tbl.scale(1, 1.15)

    if foot:
        ax.text(0.0, -0.04, foot, fontsize=8, ha="left", va="top", transform=ax.transAxes)

def _draw_kpis(ax, items: Iterable[tuple[str, Any]]) -> None:
    import textwrap
    ax.axis("off")
    y = 0.9
    for k, v in items:
        ax.text(0.02, y, f"{k}", fontsize=11, ha="left", va="center", weight="bold")
        
        # Formatear valor con wrap para textos largos
        if v is None:
            valor_texto = "-"
        else:
            valor_str = str(v)
            # Si el texto es muy largo (ej. lista de cortes), cortarlo y hacer wrap
            if len(valor_str) > 50:
                # Truncar y agregar salto de línea cada ~40 caracteres
                wrapped_lines = textwrap.wrap(valor_str, width=40, max_lines=2)
                valor_texto = "\n".join(wrapped_lines)
                if len(wrapped_lines) == 2 and len(valor_str) > 80:
                    valor_texto += "..."
            else:
                valor_texto = valor_str
        
        ax.text(0.6, y, valor_texto, fontsize=10, ha="left", va="center")
        
        # Ajustar espaciado si hay salto de línea
        y_decrement = 0.18 if "\n" in valor_texto else 0.12
        y -= y_decrement

def _create_planificacion_single_page(pdf: PdfPages, plan_df: pd.DataFrame, timestamp: datetime) -> None:
    """
    Dibuja una sola página con la matriz de planificación con formato personalizado:
    - Headers con fechas en la primera fila
    - Números > 0 en rojo
    - Fila TOTAL en negrita
    - Líneas divisorias entre grupos
    - Porcentajes combinados por grupo
    """
    import matplotlib.patches as patches
    
    df_show = plan_df.copy()
    df_show = df_show.reset_index()
    
    # Crear headers: ZONA, RETRASOS, fechas, TOTAL, %
    headers = list(df_show.columns)
    
    fig = plt.figure(figsize=(11.69, 8.27))  # A4 horizontal
    fig.subplots_adjust(left=0.02, right=0.98, top=0.90, bottom=0.05)

    ax = fig.add_subplot(1, 1, 1)
    ax.axis("off")

    title = f"PLANIFICACIÓN (hoy + 8 días) – {timestamp.strftime('%d/%m/%Y %H:%M')}"
    ax.set_title(title, loc="left", fontsize=10, pad=15, weight="bold")

    # Incluir headers en los datos para dibujar
    nrows = len(df_show) + 1  # +1 para headers
    ncols = len(headers)
    cell_height = 0.7 / nrows
    cell_width = 0.88 / ncols
    
    # Sin agrupación (comportamiento simple)
    
    # Dibujar headers
    for j in range(ncols):
        x = j * cell_width + 0.06
        y = 0.8 - cell_height
        
        # Dibujar celda header
        rect = patches.Rectangle((x, y), cell_width, cell_height, 
                               linewidth=0.8, edgecolor='black', facecolor='lightgray')
        ax.add_patch(rect)
        
        # Texto header
        ax.text(x + cell_width/2, y + cell_height/2, headers[j], 
               ha='center', va='center', fontsize=7, 
               color='black', weight='bold')
    
    # Dibujar filas de datos
    for i in range(len(df_show)):
        zona = str(df_show.iloc[i, 0])
        is_total_row = zona == "TOTAL"
        
        for j in range(ncols):
            x = j * cell_width + 0.06
            y = 0.8 - (i + 2) * cell_height  # +2 para headers y offset
            
            val = df_show.iloc[i, j]
            
            # Formato de texto
            if is_total_row:
                text_color = 'black'
                weight = 'bold' 
                fontsize = 7
            else:
                # Valores numéricos > 0 en rojo (excepto primera y última columna)
                try:
                    if j > 0 and j < ncols-2 and str(val).isdigit():  # columnas de días
                        num_val = int(val)
                        text_color = 'red' if num_val > 0 else 'black'
                    else:
                        text_color = 'black'
                except:
                    text_color = 'black'
                weight = 'normal'
                fontsize = 7
            
            # Dibujar celda
            rect = patches.Rectangle((x, y), cell_width, cell_height, 
                                   linewidth=0.5, edgecolor='black', facecolor='none')
            ax.add_patch(rect)
            
            # Mostrar el valor tal como viene del DataFrame (sin lógica compleja)
            display_text = str(val)
            
            ax.text(x + cell_width/2, y + cell_height/2, display_text, 
                   ha='center', va='center', fontsize=fontsize, 
                   color=text_color, weight=weight)
        
        # Sin líneas divisorias (comportamiento simple)

    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    
    pdf.savefig(fig)
    plt.close(fig)


def _create_planificacion_table(ax, analysis: dict) -> None:
    """Tabla de planificación por día (recibe el dict ya calculado)."""
    ax.axis("off")
    planificacion = analysis.get("planificacion_por_dia", {}) or {}
    if not planificacion:
        ax.text(0.5, 0.5, "Sin datos de planificación", ha="center", va="center", fontsize=12)
        return

    # Zonas únicas y días en orden de aparición
    zonas = set()
    for dia_data in planificacion.values():
        zonas.update(dia_data.keys())
    zonas_ordenadas = sorted(zonas)
    dias = list(planificacion.keys())

    # Matriz
    filas = []
    encabezados = ["ZONA"] + dias + ["TOTAL", "%"]
    totales_por_zona: dict[str, int] = {}
    total_general = sum(analysis.get("totales_por_zona", {}).values())

    for zona in zonas_ordenadas:
        fila = [zona]
        total_zona = 0
        for dia in dias:
            cnt = int(planificacion[dia].get(zona, 0))
            fila.append(str(cnt) if cnt > 0 else "-")
            total_zona += cnt
        fila.append(str(total_zona))
        pct = (total_zona / total_general * 100) if total_general > 0 else 0.0
        fila.append(f"{pct:.1f}%")
        filas.append(fila)
        totales_por_zona[zona] = total_zona

    fila_total = ["TOTAL"]
    for dia in dias:
        total_dia = sum(int(planificacion[dia].get(z, 0)) for z in zonas_ordenadas)
        fila_total.append(str(total_dia))
    fila_total.append(str(total_general))
    fila_total.append("100.0%")
    filas.append(fila_total)

    df = pd.DataFrame(filas, columns=encabezados)
    _draw_table(ax, df, "PLANIFICACIÓN SEMANAL", fontsize=7)

def _create_planificacion_page(pdf: PdfPages, analysis_or_df, timestamp: datetime) -> None:
    """
    Si recibe un DataFrame (matriz de planificación), dibuja 1 recuadro único.
    Si recibe el dict 'analysis' legacy, usa el layout anterior (KPIs + tablas).
    """
    # Caso nuevo: DataFrame ya listo
    if isinstance(analysis_or_df, pd.DataFrame):
        _create_planificacion_single_page(pdf, analysis_or_df, timestamp)
        return

    # ----- Fallback legacy (tu implementación actual) -----
    analysis = analysis_or_df or {}
    fig = plt.figure(figsize=(11.69, 8.27))  # A4 horizontal
    fig.subplots_adjust(left=0.06, right=0.98, top=0.93, bottom=0.08)
    gs = fig.add_gridspec(3, 2, height_ratios=[0.3, 0.4, 0.3], width_ratios=[1, 1])

    # Resumen
    ax_res = fig.add_subplot(gs[0, :])
    _draw_kpis(ax_res, [
        ("Análisis de Planificación", timestamp.strftime("%d/%m/%Y %H:%M")),
        ("Total Retrasos", analysis.get("total_retrasos", 0)),
        ("Total Planificados (8 días)", analysis.get("total_planificados", 0)),
        ("Período", f"{analysis.get('fecha_inicio', '')} - {analysis.get('fecha_fin', '')}"),
    ])

    # Retrasos por zona
    ax_ret = fig.add_subplot(gs[1, 0])
    retrasos = analysis.get("retrasos_por_zona", {}) or {}
    if retrasos:
        retrasos_df = pd.DataFrame(
            [{"Zona": z, "Retrasos": c} for z, c in sorted(retrasos.items())]
        )
        _draw_table(ax_ret, retrasos_df, "RETRASOS POR ZONA", fontsize=9)
    else:
        ax_ret.axis("off")
        ax_ret.text(0.5, 0.5, "Sin datos de retrasos", ha="center", va="center", fontsize=12)

    # Tabla semanal
    ax_tab = fig.add_subplot(gs[1, 1])
    _create_planificacion_table(ax_tab, analysis)

    # Porcentajes por zona
    ax_pct = fig.add_subplot(gs[2, :])
    tot = analysis.get("totales_por_zona", {}) or {}
    pct = analysis.get("porcentajes_por_zona", {}) or {}
    if tot:
        df_pct = pd.DataFrame(
            [{"Zona": z, "Total": tot[z], "Porcentaje": f"{pct.get(z, 0):.1f}%"}]
            for z in sorted(tot.keys())
        )
        _draw_table(ax_pct, df_pct, "DISTRIBUCIÓN POR ZONA (Próximos 8 días)", fontsize=9)
    else:
        ax_pct.axis("off")
        ax_pct.text(0.5, 0.5, "Sin datos de distribución", ha="center", va="center", fontsize=12)

    pdf.savefig(fig)
    plt.close(fig)

# ---------------------------
# Render principal
# ---------------------------

def _create_despachos_table(despachos: dict) -> pd.DataFrame:
    """Crear DataFrame para mostrar la tabla de despachos."""
    rows = []
    
    # Lima
    lima = despachos.get("lima", {"ejecutados": 0, "planificados": 0})
    rows.append({
        "Lista": "Lima",
        "Ratio": f"{lima['ejecutados']} / {lima['planificados']}"
    })
    
    # Provincia
    prov = despachos.get("provincia", {"ejecutados": 0, "planificados": 0})
    rows.append({
        "Lista": "Provincia", 
        "Ratio": f"{prov['ejecutados']} / {prov['planificados']}"
    })
    
    # Kevin
    kevin = despachos.get("kevin", {"ejecutados": 0, "planificados": 0})
    rows.append({
        "Lista": "Kevin",
        "Ratio": f"{kevin['ejecutados']} / {kevin['planificados']}"
    })
    
    return pd.DataFrame(rows)

def _create_entregas_zona_table(entregas_zona: dict) -> pd.DataFrame:
    """Crear DataFrame para mostrar la tabla de entregas a zona."""
    rows = []
    
    # Unidades Pendientes
    rows.append({
        "Estado": "Unidades Pendientes",
        "Cantidad": entregas_zona.get("pendiente", 0)
    })
    
    # Unidades Rechazadas
    rows.append({
        "Estado": "Unidades Rechazadas", 
        "Cantidad": entregas_zona.get("rechazado", 0)
    })
    
    # Unidades Aceptadas
    rows.append({
        "Estado": "Unidades Aceptadas",
        "Cantidad": entregas_zona.get("aceptado", 0)
    })
    
    # Unidades No Revisadas
    rows.append({
        "Estado": "Unidades No Revisadas",
        "Cantidad": entregas_zona.get("no_revisado", 0)
    })
    
    return pd.DataFrame(rows)

def render_pdf(
    *,
    cortes_df: pd.DataFrame,
    prod_df: pd.DataFrame,
    dist_df: pd.DataFrame,
    waits_df: pd.DataFrame,
    plan_hoy: int,
    term_hoy: int,
    cumpl: Optional[float],
    term_tot: int,
    no_listos_tot: int,
    pintura: dict,                           # {"total_mes": x, "total_hoy": y}
    despachos: dict,                         # {"lima": {...}, "provincia": {...}, "kevin": {...}, "total": x}
    entregas_zona: dict,                     # {"no_revisado": x, "pendiente": y, "rechazado": z, "aceptado": w, "total": t}
    cfg: Any,                                # Debe exponer cfg.tz (ZoneInfo) y cfg.downloads (Path)
    planificacion: Optional[Any] = None,     # Dict o DataFrame de planificación (opcional)
) -> Path:
    """
    Genera el PDF del dashboard con 2 páginas core (+1 de planificación si viene).
    Retorna el Path del PDF generado en cfg.downloads.
    """
    now = datetime.now(cfg.tz)
    suffix = _tz_suffix(now)

    # Etiquetas de cortes (si existe columna "Corte")
    try:
        cortes_labels = list(map(str, cortes_df["Corte"].tolist()))
    except Exception:
        cortes_labels = []

    out_name = f"REPORTE_DASHBOARD_{now.strftime('%Y%m%d_%H%M%S')}.pdf"
    out_path = Path(cfg.downloads) / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with PdfPages(out_path) as pdf:
        # Página 1: KPIs + Estado actual + Cortes
        fig = plt.figure(figsize=(11.69, 8.27))  # A4 landscape
        fig.subplots_adjust(left=0.06, right=0.98, top=0.93, bottom=0.08)
        gs = fig.add_gridspec(2, 2, height_ratios=[0.48, 0.52], width_ratios=[1, 1])

        ax_kpis   = fig.add_subplot(gs[0, 0])
        ax_estado = fig.add_subplot(gs[0, 1])
        ax_cortes = fig.add_subplot(gs[1, :])

        # Formatear cortes de manera más compacta cuando hay muchos
        cortes_texto = "-"
        if cortes_labels:
            if len(cortes_labels) <= 3:
                cortes_texto = ", ".join(cortes_labels)
            else:
                # Mostrar primeros 3 y el total
                cortes_texto = f"{', '.join(cortes_labels[:3])} (+{len(cortes_labels)-3} más)"
        
        _draw_kpis(ax_kpis, [
            ("Fecha", f"{now.strftime('%d/%m/%Y %H:%M')} {suffix}"),
            ("Cortes hoy", cortes_texto),
            ("Planificadas hoy", plan_hoy),
            ("Terminadas hoy", term_hoy),
            ("Cumplimiento (%)", None if cumpl is None else round(float(cumpl), 1)),
            ("Terminados totales", term_tot),
            ("No listos totales", no_listos_tot),
            ("Paños del mes", int(pintura.get("total_mes", 0))),
            ("Paños de hoy", int(pintura.get("total_hoy", 0))),
        ])

        _draw_table(ax_estado, dist_df, "Estado actual SUM VEHÍCULOS (no listos)",
                    header_wrap=0, fontsize=8)

        _draw_table(ax_cortes, cortes_df, "Producción por corte (Flujo)",
                    header_wrap=12, fontsize=8)
        ax_cortes.text(0.0, -0.08, "Leyenda: Z.E = Zona de Espera • T. = Tiempo",
                       fontsize=8, ha="left", va="top", transform=ax_cortes.transAxes)

        pdf.savefig(fig)
        plt.close(fig)

        # Página 2: Productividad + Zonas de espera + Despachos + Entregas a zona
        fig = plt.figure(figsize=(11.69, 8.27))
        fig.subplots_adjust(left=0.04, right=0.99, top=0.93, bottom=0.08)
        gs = fig.add_gridspec(1, 4, height_ratios=[1], width_ratios=[1, 1, 1, 1])

        ax_prod       = fig.add_subplot(gs[0, 0])
        ax_waits      = fig.add_subplot(gs[0, 1])
        ax_despacho   = fig.add_subplot(gs[0, 2])
        ax_entregas   = fig.add_subplot(gs[0, 3])

        _draw_table(ax_prod,  prod_df,   "Productividad del día (Flujo)",
                    header_wrap=10, fontsize=7)
        _draw_table(ax_waits, waits_df,  "Zonas de espera (no listos)",
                    header_wrap=0,  fontsize=7)
        
        # Crear tabla de despachos
        despacho_df = _create_despachos_table(despachos)
        _draw_table(ax_despacho, despacho_df, f"DESPACHOS: {despachos['total']}",
                    header_wrap=0, fontsize=7)
        
        # Crear tabla de entregas a zona
        entregas_df = _create_entregas_zona_table(entregas_zona)
        _draw_table(ax_entregas, entregas_df, f"ENTREGAS A ZONA: {entregas_zona['total']}",
                    header_wrap=0, fontsize=7)

        pdf.savefig(fig)
        plt.close(fig)

        # Página 3 (opcional): Planificación
        if planificacion is not None and not (hasattr(planificacion, 'empty') and planificacion.empty):
            try:
                _create_planificacion_page(pdf, planificacion, now)
            except Exception as e:
                log.warning(f"No se pudo generar la página de planificación: {e}")

    log.info(f"Dashboard PDF generado: {out_path.name}")
    return out_path
