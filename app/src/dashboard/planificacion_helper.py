# dashboard/planificacion_helper.py
from __future__ import annotations
from datetime import datetime, timedelta
import pandas as pd
import logging, re
from zoneinfo import ZoneInfo

log = logging.getLogger("planificacion")

# ---------- util ----------
def _norm(s: str) -> str:
    t = str(s or "")
    t = (t.replace("Á","A").replace("É","E").replace("Í","I").replace("Ó","O").replace("Ú","U")
           .replace("á","a").replace("é","e").replace("í","i").replace("ó","o").replace("ú","u"))
    return " ".join(t.strip().lower().split())

def _gsheet_export_csv_url(url: str) -> str:
    m = re.search(r"/spreadsheets/d/([^/]+)/", url)
    if not m: return url
    file_id = m.group(1)
    gid_m = re.search(r"[?&#]gid=(\d+)", url)
    gid = gid_m.group(1) if gid_m else None
    base = f"https://docs.google.com/spreadsheets/d/{file_id}/export?format=csv"
    return f"{base}&gid={gid}" if gid else base

def _weekday_es(dt: datetime) -> str:
    # 0=lunes … 6=domingo
    nombres = ["lunes","martes","miércoles","jueves","viernes","sábado","domingo"]
    return nombres[dt.weekday()]

def _canon_zona(z: str) -> str:
    """Normaliza zona y colapsa 'Zona de Espera XXX' -> 'XXX'"""
    n = _norm(z)
    
    # Normalización especial: ZONA DE INGRESO → LAVADO (zona de espera de lavado)
    if n == "zona de ingreso":
        n = "lavado"
        
    # quitar 'zona de espera' y quedarnos con lo que sigue
    if n.startswith("zona de espera"):
        n = n.replace("zona de espera", "", 1).strip(" -:_")
    
    # Manejo especial para encoding de RECEPCIÓN
    # Detectar variantes con problemas de encoding  
    if "recepci" in n:  # Catches "recepción", "recepciã"n", etc.
        n = "recepcion"
    
    # equivalencias (todas en minúsculas para matching)
    repl = {
        "proceso pdi": "pdi",
        "pdi": "pdi", 
        "control de calidad": "control de calidad",
        "recepcion": "recepcion",
        "acondicionado": "acondicionado",
        "lavado": "lavado",
        "pintura": "pintura",
        "glp": "glp",
        "repuesto": "repuestos",   # Consolidar REPUESTO (sin S) como REPUESTOS
        "repuestos": "repuestos", 
        "bocamaza": "bocamaza",
        "listos": "listos",
        "de bocamaza": "bocamaza",
        "nan": "fuera del esum",   # Mapear NAN a FUERA DEL ESUM
        "fuera de esum": "fuera del esum"
    }
    for k, v in repl.items():
        if n == k:
            n = v
            break
    
    # Mapeo final a formato de mayúsculas consistente con el orden deseado
    tit = {
        "pdi": "PDI",
        "glp": "GLP",
        "bocamaza": "BOCAMAZA", 
        "listos": "LISTOS",
        "control de calidad": "CONTROL DE CALIDAD",
        "recepcion": "RECEPCION",  # Sin tilde para consistencia con orden_deseado
        "acondicionado": "ACONDICIONADO",
        "lavado": "LAVADO", 
        "pintura": "PINTURA",
        "repuestos": "REPUESTOS",
        "fuera del esum": "FUERA DEL ESUM",
        "despacho": "DESPACHO"  # Agregado para soportar esta zona
    }
    if n in tit:
        return tit[n]
    return n.capitalize()



def _is_listos_ubicacion(ubic: str) -> bool:
    """
    Verifica si la ubicación coincide con el patrón LISTOS o LISTOS - REVISADO/REVISADOS.
    Según la fórmula: REGEXMATCH(ESPACIOS(L21), "(?i)^LISTOS(\s*-\s*REVISADOS?)?$")
    """
    ubic_clean = " ".join(str(ubic).strip().split())  # ESPACIOS() en Sheets
    # Patrón case-insensitive: empieza con LISTOS, opcionalmente seguido de " - REVISADO" o " - REVISADOS"
    pattern = r"^LISTOS(\s*-\s*REVISADOS?)?$"
    return bool(re.match(pattern, ubic_clean, re.IGNORECASE))

def _build_urgentes_table(df: pd.DataFrame, tz: ZoneInfo, vin_col: str | None, fecha_col: str | None, zona_col: str | None) -> pd.DataFrame:
    cols = ['VIN', 'Fecha planificacion', 'Tipo', 'Ubicacion']
    if vin_col is None or fecha_col is None or '_fecha' not in df.columns:
        return pd.DataFrame(columns=cols)

    # Detectar columnas de Marca, Modelo, Color
    cols_norm = {c: _norm(c) for c in df.columns}
    marca_col = next((c for c, n in cols_norm.items() if n == "marca"), None)
    modelo_col = next((c for c, n in cols_norm.items() if n == "modelo"), None)
    color_col = next((c for c, n in cols_norm.items() if n == "color"), None)
    
    # Agregar columnas extras si existen
    if marca_col:
        cols.append('Marca')
    if modelo_col:
        cols.append('Modelo')
    if color_col:
        cols.append('Color')

    today = datetime.now(tz).date()
    urgentes_hoy: list[dict] = []
    urgentes_retraso: list[dict] = []

    for _, row in df.iterrows():
        fecha_val = row.get('_fecha')
        if pd.isna(fecha_val):
            continue
        try:
            fecha_date = fecha_val.date()
        except Exception:
            continue

        vin_val = str(row.get(vin_col, '') or '-').strip().upper() or '-'
        ubic_val = str(row.get(zona_col, '') or '-').strip() if zona_col else '-'
        
        # Extraer Marca, Modelo, Color si existen
        marca_val = str(row.get(marca_col, 'N/A')).strip() if marca_col else 'N/A'
        if marca_val in ['nan', 'None', '']:
            marca_val = 'N/A'
            
        modelo_val = str(row.get(modelo_col, 'N/A')).strip() if modelo_col else 'N/A'
        if modelo_val in ['nan', 'None', '']:
            modelo_val = 'N/A'
            
        color_val = str(row.get(color_col, 'N/A')).strip() if color_col else 'N/A'
        if color_val in ['nan', 'None', '']:
            color_val = 'N/A'
        
        # Verificar si la ubicación es "LISTOS" (según fórmula de Sheets)
        is_listos = _is_listos_ubicacion(ubic_val)

        # Construir dict base con datos comunes
        base_data = {
            'VIN': vin_val,
            'Fecha planificacion': fecha_date.strftime('%d/%m/%Y'),
            'Ubicacion': ubic_val,
        }
        if marca_col:
            base_data['Marca'] = marca_val
        if modelo_col:
            base_data['Modelo'] = modelo_val
        if color_col:
            base_data['Color'] = color_val

        if fecha_date == today:
            urgentes_hoy.append({**base_data, 'Tipo': 'A tiempo'})
        elif fecha_date < today:
            # Según la fórmula: solo es RETRASO si fecha < HOY() Y NO es LISTOS
            if not is_listos:
                dias = (today - fecha_date).days
                urgentes_retraso.append({**base_data, 'Tipo': 'Retraso', '_dias': dias})
            else:
                # Si es LISTOS, se marca como "A tiempo" aunque la fecha sea pasada
                urgentes_hoy.append({**base_data, 'Tipo': 'A tiempo'})

    urgentes_retraso.sort(key=lambda r: (r.get('_dias', 0), r['VIN']))
    
    # LOG: Conteo de urgentes
    log.info(f"Tabla URGENTES construida:")
    log.info(f"  • Planificados HOY (A tiempo): {len(urgentes_hoy)}")
    log.info(f"  • RETRASADOS (fecha < HOY y NO listos): {len(urgentes_retraso)}")
    
    # Convertir _dias a Delta para uso externo
    for item in urgentes_retraso:
        item['Delta'] = item.pop('_dias', 0)
    
    # Para los de hoy, Delta = 0
    for item in urgentes_hoy:
        item['Delta'] = 0
    
    combined = urgentes_hoy + urgentes_retraso
    if not combined:
        return pd.DataFrame(columns=cols + ['Delta'])
    return pd.DataFrame(combined)

# ---------- API principal ----------

def get_planificacion_matrix(
    tz: ZoneInfo,
    sheet_url: str,
    horizonte_dias: int = 9,  # hoy + 8 (como tu cuadro)
    include_detalle: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame] | tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Devuelve una tupla con la matriz resumida y el dataframe de urgentes.
    Opcionalmente puede incluir el detalle completo (todas las filas con fecha valida).
    La matriz tiene columnas:
    ['RETRASOS', '<lunes, 15>', ..., 'TOTAL', '%'] indexado por ZONA (filas).
    'ZONA DE ESPERA XXX' se computa como 'XXX' (no hay fila 'Zona de Espera').
    """
    empty_df = pd.DataFrame()
    if not sheet_url:
        log.warning('[planificacion] URL vacia')
        if include_detalle:
            return empty_df, empty_df, empty_df
        return empty_df, empty_df

    url = _gsheet_export_csv_url(sheet_url)
    try:
        raw = pd.read_csv(url)
    except Exception as e:
        log.warning(f"[planificacion] No pude leer CSV: {e}")
        if include_detalle:
            return empty_df, empty_df, empty_df
        return empty_df, empty_df

    cols_norm = {c: _norm(c) for c in raw.columns}
    vin_col = next((c for c, n in cols_norm.items() if 'vin' in n), None)
    marca_col = next((c for c, n in cols_norm.items() if n == 'marca'), None)
    modelo_col = next((c for c, n in cols_norm.items() if n == 'modelo'), None)
    color_col = next((c for c, n in cols_norm.items() if n == 'color'), None)
    # columnas (busqueda mas flexible para manejar problemas de encoding)
    fecha_col = None
    zona_col = None

    for c, n in cols_norm.items():
        # Buscar fecha planificacion (varios formatos posibles)
        if 'planific' in n and 'fecha' in n:
            fecha_col = c
        # Buscar ubicacion esum (varios formatos posibles)
        elif 'ubicacion' in n and 'esum' in n:
            zona_col = c

    # Fallback si no encontramos las columnas exactas
    if not fecha_col:
        fecha_col = next((c for c, n in cols_norm.items() if 'planific' in n), None)
    if not zona_col:
        zona_col = next((c for c, n in cols_norm.items() if 'esum' in n), None)
    if not fecha_col or not zona_col:
        log.warning(f"[planificacion] Columnas requeridas no encontradas. fecha={fecha_col} zona={zona_col}")
        if include_detalle:
            return empty_df, empty_df, empty_df
        return empty_df, empty_df

    df = raw.copy()
    df['_fecha'] = pd.to_datetime(df[fecha_col], errors='coerce', dayfirst=True)
    df = df.dropna(subset=['_fecha'])

    urgentes_df = _build_urgentes_table(df, tz, vin_col, fecha_col, zona_col)

    # Filtrar zonas no deseadas ANTES de normalizar
    def should_exclude(zona_raw):
        z_lower = str(zona_raw).lower().strip()
        # NO excluir "fuera de esum" ni "nan" - ahora se incluyen como "FUERA DEL ESUM"
        if 'listos' in z_lower:
            z_norm = _norm(zona_raw)
            return z_norm != 'listos'
        return False

    df = df[~df[zona_col].apply(should_exclude)]
    df['_zona'] = df[zona_col].astype(str).map(_canon_zona)

    # Filtrar solo las filas con zona normalizada valida
    df = df[df['_zona'].notna()]
    
    # CONSOLIDACIÓN: Normalizar la zona original también para evitar duplicados
    # Esto consolida "RECEPCION" y "RECEPCIÓN" en una sola zona
    # Aplicamos la misma normalización sin tilde al zona_col original
    df[zona_col] = df['_zona']

    detalle_df = pd.DataFrame()
    if include_detalle:
        detalle_records: list[dict] = []
        now_dt = datetime.now(tz)
        today = now_dt.date()
        horizon_end = (now_dt + timedelta(days=max(horizonte_dias - 1, 0))).date()
        for _, row in df.iterrows():
            fecha_val = row.get('_fecha')
            if pd.isna(fecha_val):
                continue
            try:
                fecha_date = fecha_val.date()
            except Exception:
                continue
            if fecha_date > horizon_end:
                continue

            vin_val = (str(row.get(vin_col, '') or '-').strip().upper() or '-') if vin_col else '-'
            ubic_val = str(row.get(zona_col, '') or '-').strip()
            is_listos = _is_listos_ubicacion(ubic_val)

            dias_diff = (fecha_date - today).days
            if dias_diff == 0:
                tipo = 'A tiempo'
                delta_val = 0
            elif dias_diff > 0:
                tipo = 'Programado'
                delta_val = -dias_diff
            else:
                if not is_listos:
                    tipo = 'Retraso'
                    delta_val = abs(dias_diff)
                else:
                    tipo = 'A tiempo'
                    delta_val = 0

            marca_val = str(row.get(marca_col, 'N/A')).strip() if marca_col else 'N/A'
            if marca_val.lower() in {'', 'nan', 'none'}:
                marca_val = 'N/A'

            modelo_val = str(row.get(modelo_col, 'N/A')).strip() if modelo_col else 'N/A'
            if modelo_val.lower() in {'', 'nan', 'none'}:
                modelo_val = 'N/A'

            color_val = str(row.get(color_col, 'N/A')).strip() if color_col else 'N/A'
            if color_val.lower() in {'', 'nan', 'none'}:
                color_val = 'N/A'

            detalle_records.append({
                'VIN': vin_val,
                'Marca': marca_val,
                'Modelo': modelo_val,
                'Color': color_val,
                'Fecha planificacion': fecha_date.strftime('%d/%m/%Y'),
                'Ubicacion': ubic_val,
                'Tipo': tipo,
                'Delta': int(delta_val),
            })

        if detalle_records:
            detalle_df = pd.DataFrame(detalle_records)
            detalle_df = detalle_df[['VIN', 'Marca', 'Modelo', 'Color', 'Fecha planificacion', 'Ubicacion', 'Tipo', 'Delta']]
        else:
            detalle_df = pd.DataFrame(columns=['VIN', 'Marca', 'Modelo', 'Color', 'Fecha planificacion', 'Ubicacion', 'Tipo', 'Delta'])

    now = datetime.now(tz)
    hoy = now.date()

    # columnas de horizonte: hoy..hoy+8
    dias = [(now + timedelta(days=i)).date() for i in range(horizonte_dias)]
    dia_cols = [f"{_weekday_es(datetime.combine(d, datetime.min.time()))}, {d.day:02d}" for d in dias]

    # RETRASOS (fecha < hoy) - PERO solo si NO es LISTOS (segun formula de Sheets)
    # Aplicar el mismo filtro que en la tabla de urgentes
    df_retrasos = df[df['_fecha'].dt.date < hoy].copy()
    log.info(f"Vehiculos con fecha < HOY: {len(df_retrasos)}")

    df_retrasos['_es_listos'] = df_retrasos[zona_col].apply(_is_listos_ubicacion)
    listos_retrasados = df_retrasos[df_retrasos['_es_listos']]
    log.info(f"De esos, estan en LISTOS (NO cuentan como retraso): {len(listos_retrasados)}")

    # Solo contar como retraso si NO es LISTOS
    df_retrasos = df_retrasos[~df_retrasos['_es_listos']]
    log.info(f"RETRASOS REALES (fecha < HOY y NO en LISTOS): {len(df_retrasos)}")

    retrasos = df_retrasos.groupby('_zona').size().to_dict()
    log.info(f"Retrasos por zona: {retrasos}")

    # Proximos dias
    mask = (df['_fecha'].dt.date >= hoy) & (df['_fecha'].dt.date <= dias[-1])
    prox = df[mask].copy()
    prox['_dia_label'] = prox['_fecha'].dt.date.map(
        lambda d: f"{_weekday_es(datetime.combine(d, datetime.min.time()))}, {d.day:02d}"
    )

    # conteos por zona y dia
    tabla = prox.pivot_table(index='_zona', columns='_dia_label', values=fecha_col, aggfunc='count', fill_value=0)

    # asegurar todas las columnas del horizonte en orden
    for col in dia_cols:
        if col not in tabla.columns:
            tabla[col] = 0
    tabla = tabla[dia_cols] if len(tabla) > 0 else pd.DataFrame(index=[], columns=dia_cols)

    # IMPORTANTE: Asegurar que todas las zonas con retrasos aparezcan en la tabla
    # aunque no tengan datos futuros
    for zona_retraso in retrasos.keys():
        if zona_retraso not in tabla.index:
            # Agregar fila con ceros para los dias futuros
            nueva_fila = pd.Series(0, index=tabla.columns, name=zona_retraso)
            tabla = pd.concat([tabla, nueva_fila.to_frame().T])

    # Orden deseado de procesos - INCLUYE DESPACHO para coincidir con el flujo completo
    orden_deseado = ['LAVADO', 'RECEPCION', 'PDI', 'BOCAMAZA', 'GLP', 'PINTURA',
                     'REPUESTOS', 'ACONDICIONADO', 'CONTROL DE CALIDAD', 'LISTOS', 
                     'FUERA DEL ESUM', 'DESPACHO']

    for proceso in orden_deseado:
        if proceso not in tabla.index:
            nueva_fila = pd.Series(0, index=tabla.columns, name=proceso)
            tabla = pd.concat([tabla, nueva_fila.to_frame().T])

    # inserta retrasos al inicio
    tabla.insert(0, 'RETRASOS', tabla.index.map(lambda z: int(retrasos.get(z, 0))))

    # totales y porcentajes individuales (comportamiento simple)
    tabla['TOTAL'] = tabla.sum(axis=1)
    total_general = int(tabla['TOTAL'].sum())
    tabla['%'] = tabla['TOTAL'].apply(lambda x: f"{(x / total_general * 100):.2f}%" if total_general else '0.00%')

    # Ordenamiento especifico segun el orden deseado (ya definido arriba)
    orden_final = []
    for proceso in orden_deseado:
        if proceso in tabla.index:
            orden_final.append(proceso)

    # Agregar cualquier proceso no contemplado al final
    for proceso in tabla.index:
        if proceso not in orden_final:
            orden_final.append(proceso)

    tabla = tabla.loc[orden_final]

    # fila TOTAL
    total_row = pd.DataFrame([{
        **{'RETRASOS': int(tabla['RETRASOS'].sum())},
        **{c: int(tabla[c].sum()) for c in dia_cols},
        'TOTAL': int(tabla['TOTAL'].sum()),
        '%': '100.00%',
    }], index=['TOTAL'])

    out = pd.concat([tabla, total_row], axis=0)
    # bonificacion estatica en index (ZONA en mayusculas fuertes salvo capitalizados)
    out.index = [str(i).upper() if i in ['PDI', 'GLP', 'BOCAMAZA', 'LISTOS', 'TOTAL'] else str(i).upper() for i in out.index]
    
    # CONSOLIDACIÓN FINAL: Sumar filas con nombres normalizados iguales
    # Esto maneja casos como "RECEPCION" vs "RECEPCIÓN" que aparecen como filas separadas
    # Normalizamos el índice sin tildes y luego agrupamos
    index_normalizado = {}
    for idx in out.index:
        # Normalizar removiendo tildes
        idx_norm = (str(idx).replace("Á","A").replace("É","E").replace("Í","I")
                           .replace("Ó","O").replace("Ú","U").replace("á","a")
                           .replace("é","e").replace("í","i").replace("ó","o")
                           .replace("ú","u"))
        index_normalizado[idx] = idx_norm
    
    # Si hay duplicados (mismo índice normalizado), consolidar sumándolos
    out['_idx_norm'] = out.index.map(index_normalizado)
    
    # Agrupar por índice normalizado y sumar valores numéricos
    if out['_idx_norm'].duplicated().any():
        # Hay duplicados, consolidar
        columnas_numericas = [c for c in out.columns if c not in ['%', '_idx_norm']]
        
        # Para la columna '%', tomaremos el valor recalculado después
        out_consolidado = out.groupby('_idx_norm')[columnas_numericas].sum()
        
        # Recalcular porcentajes
        total_general = int(out_consolidado.loc['TOTAL', 'TOTAL']) if 'TOTAL' in out_consolidado.index else out_consolidado['TOTAL'].sum()
        out_consolidado['%'] = out_consolidado['TOTAL'].apply(
            lambda x: f"{(x / total_general * 100):.2f}%" if total_general and x != total_general else ('100.00%' if x == total_general else '0.00%')
        )
        
        out = out_consolidado
        
        # RE-APLICAR ORDEN DESEADO después de consolidación
        # groupby() pierde el orden original, así que debemos reordenar
        orden_normalizado = [p.replace("Á","A").replace("É","E").replace("Í","I")
                              .replace("Ó","O").replace("Ú","U") for p in orden_deseado]
        orden_normalizado.append('TOTAL')  # TOTAL siempre al final
        
        orden_reordenado = []
        for proc in orden_normalizado:
            if proc in out.index:
                orden_reordenado.append(proc)
        # Agregar cualquier proceso no contemplado al final (antes de TOTAL)
        for proc in out.index:
            if proc not in orden_reordenado:
                orden_reordenado.append(proc)
        
        out = out.loc[orden_reordenado]
    else:
        # No hay duplicados, solo eliminar la columna auxiliar
        out = out.drop(columns=['_idx_norm'])
    
    # Establecer nombre del indice como "PROCESOS" en lugar de "Index"
    out.index.name = 'PROCESOS'
    if include_detalle:
        return out, urgentes_df, detalle_df
    return out, urgentes_df

