# dashboard/render_html_final.py
"""
Reemplazo elegante del render_pdf.py usando HTML con paleta SUM
Genera reportes consolidados en un solo archivo HTML autocontenido
"""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import pandas as pd
import logging
import base64

log = logging.getLogger(__name__)


def get_logo_html() -> str:
    """Obtiene el logo en HTML priorizando el SVG provisto; fallback a WEBP base64 o SVG simple."""
    images_dir = Path(__file__).parent.parent / "images"
    svg_path = images_dir / "sum-logo-svg.svg"
    webp_path = images_dir / "sum-logo.webp"
    # 1) Preferir SVG del usuario, embebido inline
    try:
        if svg_path.exists():
            svg_markup = svg_path.read_text(encoding="utf-8")
            # No forzar tamaño aquí; CSS aplica sobre .logo svg
            log.info(f"Logo SVG embebido: {svg_path}")
            return svg_markup
    except Exception as e:
        log.warning(f"No se pudo leer SVG: {e}")
    # 2) Fallback a WEBP en base64 (para entornos sin SVG)
    try:
        if webp_path.exists():
            with open(webp_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode()
            return f'<img src="data:image/webp;base64,{b64}" alt="SUM Logo" />'
    except Exception as e:
        log.warning(f"No se pudo leer WEBP: {e}")
    # 3) Fallback a SVG simple
    return (
        '<svg width="80" height="60" viewBox="0 0 100 60" xmlns="http://www.w3.org/2000/svg">\n'
        '  <text x="50" y="25" font-family="Arial, sans-serif" font-size="20" font-weight="bold" text-anchor="middle" fill="white">SUM</text>\n'
        '  <text x="50" y="40" font-family="Arial, sans-serif" font-size="8" text-anchor="middle" fill="#95a5a6">VEHÍCULOS</text>\n'
        '</svg>'
    )


def render_html(cfg, cortes_df, prod_df, dist_df, waits_df, plan_hoy, term_hoy,
               cumpl, term_tot, no_listos_tot, pintura, despachos, entregas_zona,
               planificacion=None, urgentes=None):
    """Genera HTML dashboard elegante con todas las métricas."""
    
    # Timezone Lima
    tz = timezone(timedelta(hours=-5))
    now = datetime.now(tz)
    
    # Logo (SVG inline prioritario)
    logo_html = get_logo_html()
    
    # Color de cumplimiento
    if cumpl is None:
        cumpl_class = "cumpl-poor"  # Sin datos = pobre
    elif cumpl >= 90:
        cumpl_class = "cumpl-excellent"
    elif cumpl >= 70:
        cumpl_class = "cumpl-good"  
    else:
        cumpl_class = "cumpl-poor"
    
    html_template = f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Reporte SUM VEHÍCULOS - VARI OVALO- {now.strftime('%d/%m/%Y %H:%M')}</title>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        
        body {{
            font-family: 'Arial', 'Helvetica', sans-serif;
            background: #f5f5f5;
            color: #333;
            font-size: 13px;
            line-height: 1.4;
        }}
        
        .container {{
            max-width: 1200px;
            margin: 0 auto;
            background: white;
            box-shadow: 0 0 10px rgba(0,0,0,0.1);
        }}
        
        .header {{
            background: linear-gradient(135deg, #2c3e50 0%, #34495e 100%);
            color: white;
            padding: 20px;
            text-align: center;
            border-bottom: 3px solid #95a5a6;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 20px;
        }}
        
        .logo {{
            flex-shrink: 0;
        }}
        .logo img, .logo svg {{
            height: 60px;
            width: auto;
            display: block;
        }}
        
        .header-text h1 {{
            font-size: 28px;
            margin-bottom: 8px;
            font-weight: 300;
            color: #000000;
        }}
        
        .timestamp {{
            font-size: 14px;
            opacity: 0.9;
        }}
        
        .content {{
            padding: 20px;
        }}
        
        /* Secciones continuas */
        .section {{
            margin-bottom: 25px;
        }}
        
        .section:last-child {{
            margin-bottom: 0;
        }}
        
        /* KPIs */
        .kpi-section {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 20px;
            margin-bottom: 20px;
        }}
        
        .kpi-box {{
            background: white;
            border: 1px solid #bdc3c7;
            border-radius: 5px;
            padding: 15px;
        }}
        
        .kpi-item {{
            display: flex;
            justify-content: space-between;
            padding: 8px 0;
            border-bottom: 1px solid #ecf0f1;
        }}
        
        .kpi-item:last-child {{
            border-bottom: none;
        }}
        
        .kpi-label {{
            font-weight: bold;
            color: #34495e;
        }}
        
        .kpi-value {{
            color: #2c3e50;
            font-weight: 500;
        }}
        
        /* Tablas */
        .table-container {{
            background: white;
            border: 1px solid #bdc3c7;
            border-radius: 5px;
            overflow: hidden;
            margin-bottom: 20px;
        }}
        
        .table-title {{
            background: #34495e;
            color: white;
            padding: 12px 15px;
            font-weight: bold;
            font-size: 14px;
        }}
        
        .table {{
            width: 100%;
            border-collapse: collapse;
        }}
        
        .table th {{
            background: #34495e;
            color: white;
            padding: 10px 12px;
            text-align: left;
            font-weight: bold;
            font-size: 12px;
        }}
        
        .table td {{
            padding: 8px 12px;
            border-bottom: 1px solid #ecf0f1;
            font-size: 11px;
        }}
        
        .table tr:nth-child(even) {{
            background: #f8f9fa;
        }}
        
        .table tr:hover {{
            background: #e8f4f8;
        }}
        
        /* 4 columnas para métricas */
        .four-columns {{
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 20px;
            margin-bottom: 20px;
        }}
        
        .column {{
            background: white;
        }}
        
        /* Colores específicos */
        .cumpl-excellent {{ color: #27ae60; font-weight: bold; }}
        .cumpl-good {{ color: #f39c12; font-weight: bold; }}
        .cumpl-poor {{ color: #e74c3c; font-weight: bold; }}
        
        /* Planificación específica */
        .planificacion th {{
            text-align: center;
            padding: 8px 4px;
            font-size: 10px;
        }}
        
        .planificacion td {{
            text-align: center;
            padding: 6px 4px;
            font-size: 11px;
        }}
        
        .planificacion .proceso {{
            text-align: left;
            padding: 6px 8px;
            font-weight: bold;
        }}
        
        .planificacion .highlight {{
            color: #e74c3c;
            font-weight: bold;
        }}
        
        .planificacion .total-row {{
            background-color: #f8f9fa;
            font-weight: bold;
        }}
        
        .planificacion .percent {{
            background-color: #ecf0f1;
            color: #333;
            white-space: nowrap;
        }}
        /* Encabezados de días en dos líneas */
    .planificacion th.th-day {{ text-align: center; line-height: 1.1; }}
    .planificacion th.th-day .d {{ display: block; font-weight: 600; }}
    .planificacion th.th-day .n {{ display: block; font-size: 10px; opacity: 0.85; }}
    .planificacion th.th-total {{ text-align: center; }}
    .planificacion th.th-pct {{ text-align: center; min-width: 36px; }}
        
        /* Footer info */
        .footer-info {{
            color: #7f8c8d;
            font-style: italic;
            margin-top: 20px;
            text-align: center;
        }}
        
        /* Headers responsive para desktop */
        .desktop-header {{
            display: inline;
        }}
        
        .mobile-header {{
            display: none;
        }}
        
        /* ========== RESPONSIVE DESIGN ========== */
        @media screen and (max-width: 768px) {{
            body {{
                font-size: 12px;
            }}
            
            .container {{
                margin: 0;
                box-shadow: none;
            }}
            
            .header {{
                flex-direction: column;
                padding: 15px;
                gap: 10px;
            }}
            
            .header-text h1 {{
                font-size: 20px;
            }}
            
            .content {{
                padding: 15px;
            }}
            
            /* KPIs en una sola columna en móvil */
            .kpi-section {{
                grid-template-columns: 1fr;
                gap: 15px;
            }}
            
            /* Cuatro columnas se vuelven dos en tablet */
            .four-columns {{
                grid-template-columns: repeat(2, 1fr);
                gap: 15px;
            }}
            
            /* Tablas responsivas con scroll horizontal */
            .table-container {{
                overflow-x: auto;
                -webkit-overflow-scrolling: touch;
            }}
            
            .table {{
                min-width: 500px;
                font-size: 11px;
            }}
            
            .table th, .table td {{
                padding: 6px 4px;
                white-space: nowrap;
            }}
            
            /* Planificación más compacta */
            .planificacion {{
                font-size: 10px;
            }}
            
            .planificacion th, .planificacion td {{
                padding: 4px 2px;
            }}
            
            /* Ajustar secciones */
            .section {{
                margin-bottom: 20px;
            }}
        }}
        
        @media screen and (max-width: 480px) {{
            body {{
                font-size: 11px;
            }}
            
            .header {{
                padding: 10px;
            }}
            
            .header-text h1 {{
                font-size: 18px;
            }}
            
            .content {{
                padding: 10px;
            }}
            
            /* Una sola columna en móviles pequeños */
            .four-columns {{
                grid-template-columns: 1fr;
                gap: 10px;
            }}
            
            .kpi-section {{
                gap: 10px;
            }}
            
            .table {{
                font-size: 9px;
                min-width: 300px;
            }}
            
            .table th, .table td {{
                padding: 3px 1px;
                white-space: nowrap;
                font-size: 8px;
            }}
            
            /* Tablas extra compactas para producción */
            .table.compact {{ font-size: 7px; }}
            .table.compact th, .table.compact td {{
                padding: 1px 1px;
                font-size: 7px;
                line-height: 1.05;
            }}
            
            /* Headers responsive */
            .desktop-header {{
                display: none;
            }}
            
            .mobile-header {{
                display: inline;
            }}
            
            /* Logo más pequeño en móvil */
            .logo img, .logo svg {{
                height: 40px !important;
                width: auto;
            }}
            
            .section {{
                margin-bottom: 15px;
            }}
            
            .section-title {{
                font-size: 16px;
            }}
        }}
        
        /* ========== MEJORAR VISUALIZACIÓN DE TABLAS ========== */
        .table-wrapper {{
            background: white;
            border-radius: 5px;
            overflow: hidden;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            margin-bottom: 15px;
        }}
        
        .table-container {{
            overflow-x: auto;
            -webkit-overflow-scrolling: touch;
        }}
    .table.compact th, .table.compact td {{ white-space: nowrap; }}
        
        /* Mejorar contraste en móvil (sin headers sticky para evitar desplazamientos) */
        @media screen and (max-width: 768px) {{
            .table th {{
                background: #34495e !important;
                color: white;
            }}
            .table tr:nth-child(even) {{ background: #f8f9fa; }}
            .table tr:hover {{ background: #e3f2fd; }}
        }}

        /* ========== IMPRESIÓN/PDF: Ajustes, saltos y evitar cortes ========== */
        @media print {{
            * {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
            .header-text h1 {{ color: #34495e !important; }}

            /* Clases utilitarias para controlar páginas */
            .page-break-before {{ page-break-before: always; }}
            .page-break-after  {{ page-break-after: always;  }}
            .avoid-break       {{ page-break-inside: avoid;  }}

            /* Evitar que tablas se corten entre páginas */
            table {{
                page-break-inside: avoid !important;
                break-inside: avoid !important;
                page-break-before: auto;
            }}
            
            /* Evitar que filas se corten entre páginas */
            thead {{ display: table-header-group; }}
            tfoot {{ display: table-footer-group; }}
            tr, th, td {{ 
                page-break-inside: avoid !important; 
                break-inside: avoid !important;
            }}
            
            /* Evitar corte de contenedores principales */
            .table-wrapper, .table-container, .kpi-box, .four-columns, .column {{ 
                page-break-inside: avoid !important;
                break-inside: avoid !important;
            }}
            
            /* Evitar huérfanas y viudas */
            * {{
                orphans: 3;
                widows: 3;
            }}
            
            /* Secciones completas */
            .section {{
                page-break-inside: avoid !important;
                break-inside: avoid !important;
            }}
            
            /* Los headers H3 (títulos de tablas) deben mantenerse con su contenido siguiente */
            h3 {{
                page-break-after: avoid !important;
                break-after: avoid !important;
                page-break-inside: avoid !important;
                break-inside: avoid !important;
            }}
        }}
        
        /* Reglas generales para evitar cortes (también fuera de @media print) */
        table {{
            page-break-inside: avoid;
            break-inside: avoid;
        }}
        
        tr {{
            page-break-inside: avoid;
            break-inside: avoid;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <div class="logo">
                {logo_html}
            </div>
            <div class="header-text">
                <h1>Reporte SUM VEHÍCULOS - VARI OVALO</h1>
                <div class="timestamp" style="font-size: 12px; color: #000000;">{now.strftime('%d/%m/%Y %H:%M')} UTC-5</div>
            </div>
        </div>
        
        <div class="content">
            <!-- SECCIÓN 1: KPIs + Estado + Cortes -->
            <div class="section">
                <div class="kpi-section">
                    <!-- KPIs Izquierda -->
                    <div class="kpi-box">
                        <div class="kpi-item">
                            <span class="kpi-label">Fecha: </span>
                            <span class="kpi-value">{now.strftime('%d/%m/%Y %H:%M')} UTC-5</span>
                        </div>"""
    
    # Cortes hoy
    if not cortes_df.empty:
        cortes_list = ", ".join(cortes_df['Corte'].astype(str))
        html_template += f"""
                        <div class="kpi-item">
                            <span class="kpi-label">Cortes hoy: </span>
                            <span class="kpi-value">{cortes_list}</span>
                        </div>"""
    
    html_template += f"""
                        <div class="kpi-item">
                            <span class="kpi-label">Planificadas hoy: </span>
                            <span class="kpi-value">{plan_hoy}</span>
                        </div>
                        <div class="kpi-item">
                            <span class="kpi-label">Terminadas hoy: </span>
                            <span class="kpi-value">{term_hoy}</span>
                        </div>
                        <div class="kpi-item">
                            <span class="kpi-label">Cumplimiento: </span>
                            <span class="kpi-value {cumpl_class}">{'N/A' if cumpl is None else f'{cumpl:.1f}%'}</span>
                        </div>
                    </div>
                    
                    <!-- KPIs Derecha -->
                    <div class="kpi-box">
                        <div class="kpi-item">
                            <span class="kpi-label">Total terminadas: </span>
                            <span class="kpi-value">{term_tot}</span>
                        </div>
                        <div class="kpi-item">
                            <span class="kpi-label">No listos total: </span>
                            <span class="kpi-value">{no_listos_tot}</span>
                        </div>
                        <div class="kpi-item">
                            <span class="kpi-label">Pintura mes: </span>
                            <span class="kpi-value">{pintura.get('total_mes', 0)}</span>
                        </div>
                        <div class="kpi-item">
                            <span class="kpi-label">Pintura hoy: </span>
                            <span class="kpi-value">{pintura.get('total_hoy', 0)}</span>
                        </div>
                    </div>
                </div>
                
                <!-- Estado y Cortes -->"""
    
    # Tabla de estado actual (distribución)
    if not dist_df.empty:
        html_template += """
                <div class="table-wrapper">
                    <div class="table-container">
                        <div class="table-title">Distribución por proceso actual</div>
                        <table class="table compact">
                            <thead>
                                <tr>"""
        for col in dist_df.columns:
            html_template += f"<th>{col}</th>"
        html_template += """</tr>
                            </thead>
                            <tbody>"""
        for _, row in dist_df.iterrows():
            html_template += "<tr>"
            for col in dist_df.columns:
                html_template += f"<td>{row[col]}</td>"
            html_template += "</tr>"
        html_template += """</tbody>
                        </table>
                    </div>
                </div>"""
    
    # Tabla de cortes
    if not cortes_df.empty:
        # Mapeo de nombres a siglas fijas (compactas)
        column_short_names = {
            'Corte': 'Corte',
            'Lavado': 'LAV',
            'Recepcion': 'REC',
            'Proceso Pdi': 'PDI',
            'Bocamaza': 'BOCA',
            'Glp': 'GLP',
            'Pintura': 'PINT',
            'Repuestos': 'REP',
            'Acondicionado': 'ACON',
            'Control De Calidad': 'CC',
            'Listos': 'LIST',
            'Total': 'TOT'
        }
        
        html_template += """
                <!-- Forzar que esta tabla (Flujo) empiece en página nueva y termine la página -->
                <div class="table-wrapper page-break-before page-break-after">
                    <div class="table-container">
                        <div class="table-title">Producción por corte (Flujo)</div>
                        <table class="table compact">
                            <thead>
                                <tr>"""
        for col in cortes_df.columns:
            short_name = column_short_names.get(col, col[:4])  # Fallback abreviado
            # Mostrar siempre la sigla para compactar en PDF/HTML
            html_template += f'<th>{short_name}</th>'
        html_template += """</tr>
                            </thead>
                            <tbody>"""
        for _, row in cortes_df.iterrows():
            html_template += "<tr>"
            for col in cortes_df.columns:
                html_template += f"<td>{row[col]}</td>"
            html_template += "</tr>"
        html_template += """</tbody>
                        </table>
                    </div>
                </div>
            </div>"""
    
    # SECCIÓN 2: 4 Columnas
    html_template += """
            
            <!-- SECCIÓN 2: 4 Columnas -->
            <div class="section">
                <div class="four-columns">"""
    
    # Columna 1: Productividad
    if not prod_df.empty:
        # Headers cortos para productividad
        prod_short_names = {
            'Proceso': 'Proc',
            'Cantidad': 'Cant',
            'Tiempo prom. (min)': 'T.Prom',
            'T. mín. (min)': 'T.Min',
            'T. máx. (min)': 'T.Max'
        }
        
        html_template += """
                    <div class="column">
                        <div class="table-wrapper">
                            <div class="table-container">
                                <div class="table-title">Productividad del día (Flujo)</div>
                                <table class="table compact">
                                    <thead>
                                        <tr>"""
        for col in prod_df.columns:
            short_name = prod_short_names.get(col, col[:4])
            html_template += f'<th><span class="desktop-header">{col}</span><span class="mobile-header">{short_name}</span></th>'
        html_template += """</tr>
                                    </thead>
                                    <tbody>"""
        for _, row in prod_df.iterrows():
            html_template += "<tr>"
            for col in prod_df.columns:
                html_template += f"<td>{row[col]}</td>"
            html_template += "</tr>"
        html_template += """</tbody>
                            </table>
                        </div>
                    </div>"""
    
    # Columna 2: Zonas de espera
    if not waits_df.empty:
        # Headers cortos para zonas
        zones_short_names = {
            'Cliente': 'Cliente',
            'Zona': 'Zona',
            'Cantidad': 'Cant'
        }
        
        html_template += """
                    <div class="column">
                        <div class="table-wrapper">
                            <div class="table-container">
                                <div class="table-title">Zonas de espera (no listos)</div>
                                <table class="table compact">
                                    <thead>
                                        <tr>"""
        for col in waits_df.columns:
            short_name = zones_short_names.get(col, col[:4])
            html_template += f'<th><span class="desktop-header">{col}</span><span class="mobile-header">{short_name}</span></th>'
        html_template += """</tr>
                                    </thead>
                                    <tbody>"""
        for _, row in waits_df.iterrows():
            html_template += "<tr>"
            for col in waits_df.columns:
                html_template += f"<td>{row[col]}</td>"
            html_template += "</tr>"
        html_template += """</tbody>
                                </table>
                            </div>
                        </div>
                    </div>"""
    
    # Columna 3: Despachos
    html_template += f"""
                    <div class="column">
                        <div class="table-container">
                            <div class="table-title">DESPACHOS: {despachos.get('total', 0)}</div>
                            <table class="table">
                                <thead>
                                    <tr><th>Lista</th><th>Ratio</th></tr>
                                </thead>
                                <tbody>
                                    <tr><td>Lima</td><td>{despachos['lima']['ejecutados']} / {despachos['lima']['planificados']}</td></tr>
                                    <tr><td>Provincia</td><td>{despachos['provincia']['ejecutados']} / {despachos['provincia']['planificados']}</td></tr>
                                    <tr><td>Kevin</td><td>{despachos['kevin']['ejecutados']} / {despachos['kevin']['planificados']}</td></tr>
                                </tbody>
                            </table>
                        </div>
                    </div>"""
    
    # Columna 4: Entregas zona
    html_template += f"""
                    <div class="column">
                        <div class="table-container">
                            <div class="table-title">ENTREGAS A ZONA: {entregas_zona.get('total', 0)}</div>
                            <table class="table">
                                <thead>
                                    <tr><th>Estado</th><th>Cantidad</th></tr>
                                </thead>
                                <tbody>
                                    <tr><td>Unidades Pendientes</td><td>{entregas_zona.get('pendiente', 0)}</td></tr>
                                    <tr><td>Unidades Rechazadas</td><td>{entregas_zona.get('rechazado', 0)}</td></tr>
                                    <tr><td>Unidades Aceptadas</td><td>{entregas_zona.get('aceptado', 0)}</td></tr>
                                    <tr><td>Unidades No Revisadas</td><td>{entregas_zona.get('no_revisado', 0)}</td></tr>
                                </tbody>
                            </table>
                        </div>
                    </div>
                </div>
            </div>"""
    
    # SECCIÓN 3: Planificación 
    if planificacion is not None and not (hasattr(planificacion, 'empty') and planificacion.empty):
        # Abreviaturas para procesos y encabezados
        proc_abbr = {
            'lavado': 'LAV',
            'recepcion': 'REC',
            'recepción': 'REC',
            'proceso pdi': 'PDI',
            'pdi': 'PDI',
            'bocamaza': 'BOCA',
            'glp': 'GLP',
            'pintura': 'PINT',
            'repuesto': 'REP',
            'repuestos': 'REP',
            'acondicionado': 'ACON',
            'control de calidad': 'CC',
            'listos': 'LIST',
            'fuera del esum': 'FUERA',
            'despacho': 'DESPAC',
            'total': 'TOT'
        }
        day_map = {
            'lunes': 'lun', 'martes': 'mar', 'miercoles': 'mie', 'miércoles': 'mie',
            'jueves': 'jue', 'viernes': 'vie', 'sabado': 'sab', 'sábado': 'sab', 'domingo': 'dom'
        }
        def abbr_day(col: str) -> str:
            s = str(col).strip().lower()
            # if contains comma pattern: "martes, 16"
            if ',' in s:
                parts = [p.strip() for p in s.split(',')]
                name = day_map.get(parts[0], parts[0][:3])
                num = ''.join(ch for ch in parts[1] if ch.isdigit()) if len(parts) > 1 else ''
                # Two-line label
                return f"<span class=\"d\">{name}</span><span class=\"n\">{num}</span>"
            # extract any digits and day name
            import re
            m = re.search(r'(lunes|martes|miercoles|miércoles|jueves|viernes|sabado|sábado|domingo)', s)
            digits = ''.join(ch for ch in s if ch.isdigit())
            if m:
                name = day_map.get(m.group(0), m.group(0)[:3])
                return f"<span class=\"d\">{name}</span><span class=\"n\">{digits}</span>"
            # TOTAL / % / others
            if s == 'total':
                return 'TOT'
            if s == '%':
                return '%'
            if s in ('procesos', 'proceso'):
                return 'Proc'
            if 'retras' in s:
                return 'Ret'
            return col[:4]
        
        if urgentes is not None and hasattr(urgentes, 'empty') and not urgentes.empty:
            html_template += """
                <div class="table-wrapper">
                    <div class="table-container">
                        <div class="table-title">Urgentes (planificacion)</div>
                        <table class="table">
                            <thead>
                                <tr>"""
            for col in urgentes.columns:
                html_template += f'<th>{col}</th>'
            html_template += """</tr>
                            </thead>
                            <tbody>"""
            for _, row in urgentes.iterrows():
                html_template += "<tr>"
                for col in urgentes.columns:
                    html_template += f"<td>{row[col]}</td>"
                html_template += "</tr>"
            html_template += """</tbody>
                        </table>
                    </div>
                </div>
        """

        html_template += f"""
            
            <!-- SECCIÓN 3: Planificación -->
            <div class="section page-break-before">
                <div class="table-wrapper">
                    <div class="table-container">
                        <div class="table-title">PLANIFICACIÓN (hoy + 8 días) – {now.strftime('%d/%m/%Y %H:%M')}</div>
                        <table class="table planificacion compact">
                            <thead>
                                <tr>"""
        if hasattr(planificacion, 'columns'):
            # Primera cabecera fija para procesos
            html_template += '<th>Proc</th>'
            # Resto de cabeceras: días + TOTAL + % con clases
            for col in planificacion.columns:
                col_l = str(col).strip().lower()
                if col_l == 'total':
                    html_template += '<th class="th-total">TOT</th>'
                elif col_l == '%':
                    html_template += '<th class="th-pct">%</th>'
                elif 'retras' in col_l:
                    html_template += '<th>Ret</th>'
                else:
                    html_template += f'<th class="th-day">{abbr_day(str(col))}</th>'
        html_template += """</tr>
                            </thead>
                            <tbody>"""
        
        # Filas planificación con formato especial
        # Procesos a excluir del HTML
        procesos_excluir = ['fuera del esum', 'fuera', 'despacho', 'despac']
        
        if hasattr(planificacion, 'iterrows'):
            for index_name, row in planificacion.iterrows():
                # Excluir DESPACHO y FUERA DEL ESUM
                if str(index_name).strip().lower() in procesos_excluir:
                    continue
                    
                # Detectar fila TOTAL usando el nombre de la fila
                row_is_total = isinstance(index_name, str) and index_name.strip().upper() == 'TOTAL'
                row_class = ' class="total-row"' if row_is_total else ''
                html_template += f"<tr{row_class}>"

                # Primera celda: nombre del proceso abreviado
                proc_key = str(index_name).strip().lower()
                proc_label = proc_abbr.get(proc_key, index_name)
                html_template += f'<td class="proceso">{proc_label}</td>'

                # Celdas de datos en orden de columnas
                for col in planificacion.columns:
                    value = row[col]
                    if str(col).strip() == '%':
                        html_template += f'<td class="percent">{value}</td>'
                    else:
                        try:
                            sv = str(value)
                            num_val = float(sv) if sv.replace('.', '', 1).isdigit() else 0
                            if num_val > 0 and str(col).upper() not in ['TOTAL', '%'] and not row_is_total:
                                html_template += f'<td class="highlight">{value}</td>'
                            else:
                                html_template += f'<td>{value}</td>'
                        except Exception:
                            html_template += f'<td>{value}</td>'
                html_template += "</tr>"
        
        html_template += """</tbody>
                        </table>
                    </div>
                </div>
            </div>"""
    
    html_template += f"""
        </div>
        
        <div class="footer-info">
            Generado automáticamente • {now.strftime('%d/%m/%Y %H:%M:%S')} UTC-5
        </div>
    </div>
</body>
</html>"""
    
    # Guardar archivo
    timestamp = now.strftime('%Y%m%d_%H%M%S')
    filename = f"DASHBOARD_{timestamp}.html"
    out_dir = cfg.downloads / "dashboard_html"
    out_dir.mkdir(exist_ok=True, parents=True)
    filepath = out_dir / filename

    filepath.write_text(html_template, encoding='utf-8')
    
    log.info(f"Dashboard HTML generado: {filename}")
    return filepath


def get_logo_html_email() -> str:
    """Obtiene el logo optimizado para emails - prioriza imagen base64 sobre SVG"""
    images_dir = Path(__file__).parent.parent / "images"
    webp_path = images_dir / "sum-logo.webp"
    png_path = images_dir / "sum-logo.png"
    jpg_path = images_dir / "sum-logo.jpg"
    
    # 1) Preferir WEBP/PNG/JPG en base64 (mejor compatibilidad con email)
    for img_path, mime_type in [(webp_path, "webp"), (png_path, "png"), (jpg_path, "jpeg")]:
        try:
            if img_path.exists():
                with open(img_path, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode()
                return f'<img src="data:image/{mime_type};base64,{b64}" alt="SUM Logo" style="height:50px; width:auto; display:block;" />'
        except Exception as e:
            log.warning(f"No se pudo leer {img_path}: {e}")
    
    # 2) Fallback: texto simple compatible con todos los clientes
    return '<div style="background:#34495e; color:white; padding:10px; text-align:center; font-family:Arial,sans-serif; font-size:16px; font-weight:bold;">SUM VEHÍCULOS</div>'



def render_html_outlook_classic(cfg, cortes_df, prod_df, dist_df, waits_df, plan_hoy, term_hoy,
                               cumpl, term_tot, no_listos_tot, pintura, despachos, entregas_zona,
                               planificacion=None, urgentes=None):
    """
    Genera HTML para Outlook Classic (Desktop) con orden igual al render_html normal
    - Orden: 1) Paños Pintura, 2) Cortes con info completa, 3) Distribución y Productividad al final
    - Tablas simples sin CSS avanzado
    - Sin emojis para máxima compatibilidad
    """
    
    # Timezone Lima
    tz = timezone(timedelta(hours=-5))
    now = datetime.now(tz)
    
    # Color de cumplimiento (solo texto, sin colores)
    if cumpl is None:
        cumpl_status = "SIN DATOS"
    elif cumpl >= 90:
        cumpl_status = "EXCELENTE"
    elif cumpl >= 70:
        cumpl_status = "BUENO"  
    else:
        cumpl_status = "REQUIERE ATENCION"
    
    # HTML con tablas tipo Word (compatible Outlook Classic) - SIN EMOJIS
    html_template = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>Dashboard SUM - {now.strftime('%d/%m/%Y')}</title>
    <style type="text/css">
        @media print {{
            /* Evitar corte de tablas entre páginas */
            table {{
                page-break-inside: avoid;
                break-inside: avoid;
            }}
            
            /* Evitar corte de filas de tabla */
            tr {{
                page-break-inside: avoid;
                break-inside: avoid;
            }}
            
            /* Permitir salto de página antes de tablas si es necesario */
            table {{
                page-break-before: auto;
            }}
            
            /* Evitar huérfanas y viudas */
            * {{
                orphans: 3;
                widows: 3;
            }}
            
            /* Evitar corte de divs principales */
            div {{
                page-break-inside: avoid;
                break-inside: avoid;
            }}
        }}
        
        /* Estilos generales para impresión y visualización */
        table {{
            page-break-inside: avoid !important;
            break-inside: avoid !important;
        }}
        
        tr {{
            page-break-inside: avoid !important;
            break-inside: avoid !important;
        }}
        
        /* Los headers H3 deben mantenerse con sus tablas siguientes */
        h3 {{
            page-break-after: avoid !important;
            break-after: avoid !important;
            page-break-inside: avoid !important;
            break-inside: avoid !important;
        }}
    </style>
</head>
<body style="font-family: Arial, sans-serif; margin: 20px; background-color: #ffffff;">

<div style="text-align: center; border: 2px solid #2c5aa0; padding: 15px; margin-bottom: 20px; background-color: #f8f9fa;">
    <h2 style="color: #2c5aa0; margin: 0;">DASHBOARD PRODUCCIÓN SUM VEHÍCULOS</h2>
    <p style="color: #666; margin: 5px 0;"><strong>{now.strftime('%d/%m/%Y %H:%M:%S')} UTC-5</strong></p>
</div>

<!-- RESUMEN EJECUTIVO -->
<table style="width: 100%; border-collapse: collapse; margin-bottom: 25px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
    <tr style="background-color: #2c5aa0; color: white;">
        <th colspan="2" style="border: 1px solid #1a365d; padding: 12px; text-align: center; font-size: 14px;">
            RESUMEN EJECUTIVO
        </th>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 10px; background-color: #f0f8ff; font-weight: bold; width: 65%;">
            CUMPLIMIENTO GENERAL
        </td>
        <td style="border: 1px solid #666; padding: 10px; text-align: center; font-weight: bold; color: #2c5aa0; font-size: 14px;">
            {'N/A' if cumpl is None else f'{cumpl:.1f}%'} ({cumpl_status})
        </td>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 10px; background-color: #f8f9fa; font-weight: bold;">
            PLANIFICADAS HOY
        </td>
        <td style="border: 1px solid #666; padding: 10px; text-align: center; font-size: 13px;">
            {plan_hoy} unidades
        </td>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 10px; background-color: #f0f8ff; font-weight: bold;">
            TERMINADAS HOY
        </td>
        <td style="border: 1px solid #666; padding: 10px; text-align: center; font-size: 13px;">
            {term_hoy} unidades
        </td>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 10px; background-color: #f8f9fa; font-weight: bold;">
            TOTAL TERMINADAS
        </td>
        <td style="border: 1px solid #666; padding: 10px; text-align: center; font-weight: bold; color: #28a745; font-size: 13px;">
            {term_tot} unidades
        </td>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 10px; background-color: #f0f8ff; font-weight: bold;">
            NO LISTOS
        </td>
        <td style="border: 1px solid #666; padding: 10px; text-align: center; color: #dc3545; font-weight: bold; font-size: 13px;">
            {no_listos_tot} unidades
        </td>
    </tr>
</table>

<!-- 1. PAÑOS PINTURA (AL INICIO como en versión normal) -->
<h3 style="color: #2c5aa0; border-bottom: 2px solid #2c5aa0; padding-bottom: 5px; margin-top: 25px;">
    PAÑOS PINTURA
</h3>
<table style="width: 100%; border-collapse: collapse; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
    <tr style="background-color: #2c5aa0; color: white;">
        <th style="border: 1px solid #1a365d; padding: 10px; text-align: left;">PERÍODO</th>
        <th style="border: 1px solid #1a365d; padding: 10px; text-align: center;">UNIDADES</th>
        <th style="border: 1px solid #1a365d; padding: 10px; text-align: center;">ESTADO</th>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 10px; background-color: #f0f8ff; font-weight: bold;">MES ACTUAL</td>
        <td style="border: 1px solid #666; padding: 10px; text-align: center; font-weight: bold; color: #2c5aa0; font-size: 14px;">{pintura.get('total_mes', 0)}</td>
        <td style="border: 1px solid #666; padding: 10px; text-align: center; font-size: 12px;">Acumulado</td>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 10px; background-color: #f8f9fa; font-weight: bold;">HOY</td>
        <td style="border: 1px solid #666; padding: 10px; text-align: center; font-weight: bold; color: #28a745; font-size: 14px;">{pintura.get('total_hoy', 0)}</td>
        <td style="border: 1px solid #666; padding: 10px; text-align: center; font-size: 12px;">Diario</td>
    </tr>
</table>"""
    
    
    # 2. CORTES PROCESADOS HOY con toda la información
    cortes_list = ""
    if not cortes_df.empty:
        cortes_list = ", ".join(cortes_df['Corte'].astype(str))
    
    html_template += f"""
<!-- 2. CORTES PROCESADOS HOY -->
<h3 style="color: #2c5aa0; border-bottom: 2px solid #2c5aa0; padding-bottom: 5px; margin-top: 25px;">
    CORTES PROCESADOS HOY
</h3>
<p style="font-weight: bold; color: #333; margin-bottom: 15px;">Cortes del día: {cortes_list}</p>"""
    
    # Tabla de producción por corte (Flujo) - IGUAL que versión normal
    if not cortes_df.empty:
        # Mapeo de nombres a siglas (igual que versión normal)
        column_short_names = {
            'Corte': 'Corte',
            'Lavado': 'LAV',
            'Recepcion': 'REC',
            'Proceso Pdi': 'PDI',
            'Bocamaza': 'BOCA',
            'Glp': 'GLP',
            'Pintura': 'PINT',
            'Repuestos': 'REP',
            'Acondicionado': 'ACON',
            'Control De Calidad': 'CC',
            'Listos': 'LIST',
            'Total': 'TOT'
        }
        
        html_template += """
<table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
    <tr style="background-color: #2c5aa0; color: white;">
        <th colspan="12" style="border: 1px solid #333; padding: 10px; text-align: center;">
            PRODUCCIÓN POR CORTE (FLUJO)
        </th>
    </tr>
    <tr style="background-color: #34495e; color: white;">"""
        
        for col in cortes_df.columns:
            short_name = column_short_names.get(col, col[:4])
            html_template += f'<th style="border: 1px solid #333; padding: 8px; text-align: center;">{short_name}</th>'
        
        html_template += "</tr>"
        
        for _, row in cortes_df.iterrows():
            html_template += "<tr>"
            for col in cortes_df.columns:
                html_template += f'<td style="border: 1px solid #666; padding: 8px; text-align: center;">{row[col]}</td>'
            html_template += "</tr>"
        
        html_template += "</table>"
    
    # Productividad del día (Flujo) - como en versión normal
    if not prod_df.empty and len(prod_df.columns) >= 5:
        html_template += """
<table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
    <tr style="background-color: #2c5aa0; color: white;">
        <th colspan="5" style="border: 1px solid #333; padding: 10px; text-align: center;">
            PRODUCTIVIDAD DEL DÍA (FLUJO)
        </th>
    </tr>
    <tr style="background-color: #34495e; color: white;">
        <th style="border: 1px solid #333; padding: 8px;">Proceso</th>
        <th style="border: 1px solid #333; padding: 8px;">Cantidad</th>
        <th style="border: 1px solid #333; padding: 8px;">T.Prom (min)</th>
        <th style="border: 1px solid #333; padding: 8px;">T.Min (min)</th>
        <th style="border: 1px solid #333; padding: 8px;">T.Max (min)</th>
    </tr>"""
        
        for _, row in prod_df.iterrows():
            # Validar que la fila tiene suficientes columnas
            if len(row) >= 5:
                html_template += f"""
    <tr>
        <td style="border: 1px solid #666; padding: 8px;">{row.iloc[0]}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{row.iloc[1]}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{row.iloc[2]}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{row.iloc[3]}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{row.iloc[4]}</td>
    </tr>"""
        
        html_template += "</table>"
    
    # Zonas de espera (no listos)
    if not waits_df.empty and len(waits_df.columns) >= 3:
        html_template += """
<table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
    <tr style="background-color: #2c5aa0; color: white;">
        <th colspan="3" style="border: 1px solid #333; padding: 10px; text-align: center;">
            ZONAS DE ESPERA (NO LISTOS)
        </th>
    </tr>
    <tr style="background-color: #34495e; color: white;">
        <th style="border: 1px solid #333; padding: 8px;">Cliente</th>
        <th style="border: 1px solid #333; padding: 8px;">Zona</th>
        <th style="border: 1px solid #333; padding: 8px;">Cantidad</th>
    </tr>"""
        
        for _, row in waits_df.iterrows():
            # Validar que la fila tiene suficientes columnas
            if len(row) >= 3:
                html_template += f"""
    <tr>
        <td style="border: 1px solid #666; padding: 8px;">{row.iloc[0]}</td>
        <td style="border: 1px solid #666; padding: 8px;">{row.iloc[1]}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{row.iloc[2]}</td>
    </tr>"""
        
        html_template += "</table>"

    # DESPACHOS
    html_template += f"""
<table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
    <tr style="background-color: #2c5aa0; color: white;">
        <th colspan="4" style="border: 1px solid #333; padding: 10px; text-align: center;">
            DESPACHOS TOTALES: {despachos.get('total', 0)}
        </th>
    </tr>
    <tr style="background-color: #34495e; color: white;">
        <th style="border: 1px solid #333; padding: 8px;">Destino</th>
        <th style="border: 1px solid #333; padding: 8px;">Ejecutados</th>
        <th style="border: 1px solid #333; padding: 8px;">Planificados</th>
        <th style="border: 1px solid #333; padding: 8px;">% Cumpl.</th>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 8px; font-weight: bold;">LIMA</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center; color: #28a745; font-weight: bold;">{despachos['lima']['ejecutados']}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{despachos['lima']['planificados']}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{(despachos['lima']['ejecutados']/max(despachos['lima']['planificados'], 1)*100):.0f}%</td>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 8px; font-weight: bold;">PROVINCIA</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center; color: #28a745; font-weight: bold;">{despachos['provincia']['ejecutados']}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{despachos['provincia']['planificados']}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{(despachos['provincia']['ejecutados']/max(despachos['provincia']['planificados'], 1)*100):.0f}%</td>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 8px; font-weight: bold;">KEVIN</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center; color: #28a745; font-weight: bold;">{despachos['kevin']['ejecutados']}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{despachos['kevin']['planificados']}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{(despachos['kevin']['ejecutados']/max(despachos['kevin']['planificados'], 1)*100):.0f}%</td>
    </tr>
</table>

<!-- ENTREGAS A ZONA -->
<table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
    <tr style="background-color: #2c5aa0; color: white;">
        <th colspan="3" style="border: 1px solid #333; padding: 10px; text-align: center;">
            ENTREGAS A ZONA: {entregas_zona.get('total', 0)}
        </th>
    </tr>
    <tr style="background-color: #34495e; color: white;">
        <th style="border: 1px solid #333; padding: 8px;">Estado</th>
        <th style="border: 1px solid #333; padding: 8px;">Cantidad</th>
        <th style="border: 1px solid #333; padding: 8px;">% del Total</th>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 8px; font-weight: bold;">PENDIENTES</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center; color: #ffc107; font-weight: bold;">{entregas_zona.get('pendiente', 0)}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{(entregas_zona.get('pendiente', 0)/max(entregas_zona.get('total', 1), 1)*100):.0f}%</td>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 8px; font-weight: bold;">ACEPTADAS</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center; color: #28a745; font-weight: bold;">{entregas_zona.get('aceptado', 0)}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{(entregas_zona.get('aceptado', 0)/max(entregas_zona.get('total', 1), 1)*100):.0f}%</td>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 8px; font-weight: bold;">RECHAZADAS</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center; color: #dc3545; font-weight: bold;">{entregas_zona.get('rechazado', 0)}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{(entregas_zona.get('rechazado', 0)/max(entregas_zona.get('total', 1), 1)*100):.0f}%</td>
    </tr>
    <tr>
        <td style="border: 1px solid #666; padding: 8px; font-weight: bold;">NO REVISADAS</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center; color: #6c757d; font-weight: bold;">{entregas_zona.get('no_revisado', 0)}</td>
        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{(entregas_zona.get('no_revisado', 0)/max(entregas_zona.get('total', 1), 1)*100):.0f}%</td>
    </tr>
</table>
"""


    # 3. PLANIFICACIÓN COMPLETA (como en versión normal pero sin emojis)
    if planificacion is not None and not (hasattr(planificacion, 'empty') and planificacion.empty):
        # Mapeo de días y procesos (igual que versión normal)
        day_map = {
            'lunes': 'lun', 'martes': 'mar', 'miercoles': 'mie', 'miércoles': 'mie',
            'jueves': 'jue', 'viernes': 'vie', 'sabado': 'sab', 'sábado': 'sab', 'domingo': 'dom'
        }
        
        proc_abbr = {
            'lavado': 'LAV', 'recepcin': 'REC', 'recepcion': 'REC', 'recepc': 'REC', 'proceso pdi': 'PDI',
            'bocamaza': 'BOCA', 'glp': 'GLP', 'pintura': 'PINT', 'repuesto': 'REP', 'repuestos': 'REP',
            'acondicionado': 'ACON', 'control de calidad': 'CC', 'listado de entrega': 'LIST', 'listos': 'LIST',
            'fuera del esum': 'FUERA', 'despacho': 'DESPAC', 'total': 'TOT'
        }
        
        def abbr_day_classic(col: str) -> str:
            s = str(col).strip().lower()
            # Patrón con coma: "martes, 16"
            if ',' in s:
                parts = [p.strip() for p in s.split(',')]
                name = day_map.get(parts[0], parts[0][:3])
                num = ''.join(ch for ch in parts[1] if ch.isdigit()) if len(parts) > 1 else ''
                return f"{name}<br>{num}" if num else name
            # Extraer dígitos y nombre del día
            import re
            m = re.search(r'(lunes|martes|miercoles|miércoles|jueves|viernes|sabado|sábado|domingo)', s)
            digits = ''.join(ch for ch in s if ch.isdigit())
            if m:
                name = day_map.get(m.group(0), m.group(0)[:3])
                return f"{name}<br>{digits}" if digits else name
            # Casos especiales
            if s == 'total': return 'TOT'
            if s == '%': return '%'
            if 'retras' in s: return 'Ret'
            return str(col)[:6]  # Truncar si es muy largo
        
        html_template += f"""
<!-- 3. PLANIFICACIÓN COMPLETA -->
<h3 style="color: #2c5aa0; border-bottom: 2px solid #2c5aa0; padding-bottom: 5px; margin-top: 25px;">
    PLANIFICACIÓN (hoy + 8 días) – {now.strftime('%d/%m/%Y %H:%M')}
</h3>
<table style="width: 100%; border-collapse: collapse; margin-bottom: 20px; font-size: 11px;">
    <thead>
        <tr style="background-color: #2c5aa0; color: white;">"""
        
        if hasattr(planificacion, 'columns'):
            # Primera cabecera fija para procesos
            html_template += '<th style="border: 1px solid #333; padding: 6px; text-align: left;">Proc</th>'
            # Resto de cabeceras: días + TOTAL + %
            for col in planificacion.columns:
                col_l = str(col).strip().lower()
                if col_l == 'total':
                    html_template += '<th style="border: 1px solid #333; padding: 6px; text-align: center;">TOT</th>'
                elif col_l == '%':
                    html_template += '<th style="border: 1px solid #333; padding: 6px; text-align: center;">%</th>'
                elif 'retras' in col_l:
                    html_template += '<th style="border: 1px solid #333; padding: 6px; text-align: center;">Ret</th>'
                else:
                    day_header = abbr_day_classic(str(col))
                    html_template += f'<th style="border: 1px solid #333; padding: 6px; text-align: center; line-height: 1.2;">{day_header}</th>'
                    
        html_template += """
        </tr>
    </thead>
    <tbody>"""
        
        # Filas de planificación
        # Procesos a excluir del HTML
        procesos_excluir = ['fuera del esum', 'fuera', 'despacho', 'despac']
        
        if hasattr(planificacion, 'iterrows'):
            for index_name, row in planificacion.iterrows():
                # Excluir DESPACHO y FUERA DEL ESUM
                if str(index_name).strip().lower() in procesos_excluir:
                    continue
                    
                # Detectar fila TOTAL
                row_is_total = isinstance(index_name, str) and index_name.strip().upper() == 'TOTAL'
                row_style = 'background-color: #e3f2fd; font-weight: bold;' if row_is_total else ''
                
                html_template += f'<tr style="{row_style}">'
                
                # Primera celda: nombre del proceso abreviado
                proc_key = str(index_name).strip().lower()
                proc_label = proc_abbr.get(proc_key, str(index_name)[:6])  # Truncar si no está en mapeo
                cell_bg = '#f0f8ff' if not row_is_total else '#e3f2fd'
                html_template += f'<td style="border: 1px solid #666; padding: 6px; background-color: {cell_bg}; font-weight: bold;">{proc_label}</td>'
                
                # Celdas de datos en orden de columnas
                for col in planificacion.columns:
                    value = row[col]
                    if str(col).strip() == '%':
                        html_template += f'<td style="border: 1px solid #666; padding: 6px; text-align: center; font-size: 10px;">{value}</td>'
                    else:
                        try:
                            sv = str(value)
                            num_val = float(sv) if sv.replace('.', '', 1).isdigit() else 0
                            # Resaltar valores > 0 que no sean TOTAL o %
                            if num_val > 0 and str(col).upper() not in ['TOTAL', '%'] and not row_is_total:
                                html_template += f'<td style="border: 1px solid #666; padding: 6px; text-align: center; background-color: #fff3cd; font-weight: bold;">{value}</td>'
                            else:
                                html_template += f'<td style="border: 1px solid #666; padding: 6px; text-align: center;">{value}</td>'
                        except Exception:
                            html_template += f'<td style="border: 1px solid #666; padding: 6px; text-align: center;">{value}</td>'
                            
                html_template += "</tr>"
                
        html_template += """
    </tbody>
</table>"""

    # Urgentes (planificacion)
    if urgentes is not None and hasattr(urgentes, 'empty') and not urgentes.empty:
        html_template += """
<h3 style="color: #2c5aa0; border-bottom: 2px solid #2c5aa0; padding-bottom: 5px; margin-top: 25px;">
    URGENTES
</h3>
<table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
    <tr style="background-color: #2c5aa0; color: white;">
"""
        for col in urgentes.columns:
            html_template += f'    <th style="border: 1px solid #333; padding: 8px; text-align: center;">{col}</th>'
        html_template += """
    </tr>
"""
        for _, row in urgentes.iterrows():
            html_template += "    <tr>"
            for col in urgentes.columns:
                html_template += f'        <td style="border: 1px solid #666; padding: 8px; text-align: center;">{row[col]}</td>'
            html_template += "    </tr>"
        html_template += """
</table>
"""

    
    # 4. DISTRIBUCIÓN POR PROCESO ACTUAL (al final como solicitado)
    if not dist_df.empty:
        html_template += """
<!-- 4. DISTRIBUCIÓN POR PROCESO ACTUAL -->
<h3 style="color: #2c5aa0; border-bottom: 2px solid #2c5aa0; padding-bottom: 5px; margin-top: 25px;">
    DISTRIBUCIÓN POR PROCESO ACTUAL
</h3>
<table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
    <tr style="background-color: #2c5aa0; color: white;">"""
        
        for col in dist_df.columns:
            html_template += f'<th style="border: 1px solid #333; padding: 10px; text-align: center;">{col}</th>'
        
        html_template += "</tr>"
        
        for _, row in dist_df.iterrows():
            html_template += "<tr>"
            for col in dist_df.columns:
                html_template += f'<td style="border: 1px solid #666; padding: 10px; text-align: center;">{row[col]}</td>'
            html_template += "</tr>"
        
        html_template += "</table>"
    
    
    html_template += f"""

<div style="text-align: center; margin-top: 20px; padding-top: 15px; border-top: 2px solid #2c5aa0; color: #666;">
    <p><strong>Generado automáticamente el {now.strftime('%d/%m/%Y %H:%M:%S')} UTC-5</strong></p>
    <p>Sistema de reportes automatizados - SUM VEHÍCULOS</p>
</div>

</body>
</html>"""
    
    # Guardar archivo con sufijo _CLASSIC
    timestamp = now.strftime('%Y%m%d_%H%M%S')
    filename = f"DASHBOARD_CLASSIC_{timestamp}.html"
    out_dir = cfg.downloads / "dashboard_html"
    out_dir.mkdir(exist_ok=True, parents=True)
    filepath = out_dir / filename

    filepath.write_text(html_template, encoding='utf-8')
    
    log.info(f"Dashboard HTML para OUTLOOK CLASSIC generado: {filename}")
    return filepath