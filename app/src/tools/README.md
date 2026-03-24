# SUMB### 🔍 Consul#### `GET /tools/consultas/retrasados-en-zona?zona={zona}&limit={limit}&offset={offset}`
VINs de retrasados en una zona específica (ordenados por fecha más reciente primero).

**Parámetros**:
- `zona` (requerido): Zona/proceso
- `limit` (opcional, default: 20): Límite de resultados
- `offset` (opcional, default: 0): Offset para paginación

```json
{
  "zona": "PINTURA",
  "total": 15,
  "mostrando": 15,
  "mensaje": "Mostrando 15 de 15 resultados",
  "limit": 20,
  "offset": 0,
  "tiene_mas": false,
  "vehiculos": [
    {
      "vin": "ABC123",
      "marca": "JETOUR",
      "modelo": "HILUX",
      "color": "GRIS OSCURO METALICO",
      "fecha_planificada": "05/10/2025",
      "dias_retraso": 8,
      "ubicacion": "PINTURA"
    }
  ]
}
``` Paginación (`/tools/consultas`)

**PAGINACIÓN OPCIONAL**: Parámetros `limit` (default: 20, max: 100) y `offset` (default: 0)

**ORDENAMIENTO**: Los resultados con fechas se muestran ordenados por más recientes primero (Delta ascendente)

**RESPUESTA**: Todas las respuestas incluyen: `total`, `mostrando`, `mensaje` ("Mostrando X de Y resultados")

#### `GET /tools/consultas/retrasados-en-zona?zona={zona}&limit={limit}&offset={offset}`
VINs de retrasados en una zona específica (ordenados por fecha más reciente primero).ls API

API especializada para consultas desde WhatsApp Bot con IA generativa.

## 📋 Índice de Endpoints

### � Consultas Específicas con Paginación (`/tools/consultas`)

**IMPORTANTE: Todos los endpoints tienen paginación obligatoria (limit + offset)**

#### `GET /tools/consultas/retrasados-en-zona?zona={zona}&limit={limit}&offset={offset}`
VINs de retrasados en una zona específica.
```json
{
  "zona": "PINTURA",
  "total": 15,
  "limit": 20,
  "offset": 0,
  "tiene_mas": false,
  "vehiculos": [
    {
      "vin": "ABC123",
      "fecha_planificada": "05/10/2025",
      "dias_retraso": 8,
      "ubicacion": "PINTURA"
    }
  ]
}
```

#### `GET /tools/consultas/planificados-por-fecha?fecha={fecha}&ubicacion_actual={ubicacion}&limit={limit}&offset={offset}`
Vehículos planificados para una fecha, opcionalmente filtrados por ubicación actual (ordenados por más recientes primero).

**Parámetros**:
- `fecha` (requerido): Fecha en formato DD/MM/YYYY o YYYY-MM-DD
- `ubicacion_actual` (opcional): Filtrar por ubicación actual
- `limit` (opcional, default: 20): Límite de resultados
- `offset` (opcional, default: 0): Offset para paginación

```json
{
  "fecha": "14/10/2025",
  "ubicacion_filtro": "ACONDICIONADO",
  "total": 8,
  "mostrando": 8,
  "mensaje": "Mostrando 8 de 8 resultados",
  "limit": 20,
  "offset": 0,
  "tiene_mas": false,
  "vehiculos": [
    {
      "vin": "XYZ789",
      "marca": "TOYOTA",
      "modelo": "FORTUNER",
      "color": "BLANCO PERLADO",
      "fecha_planificada": "14/10/2025",
      "ubicacion_actual": "ACONDICIONADO",
      "tipo": "A tiempo",
      "delta": 1
    }
  ]
}
```

#### `GET /tools/consultas/vehiculos-en-proceso?proceso={proceso}&limit={limit}&offset={offset}`
Vehículos actualmente en un proceso/zona.

**Parámetros**:
- `proceso` (requerido): Proceso/zona
- `limit` (opcional, default: 20): Límite de resultados
- `offset` (opcional, default: 0): Offset para paginación

```json
{
  "proceso": "REPUESTOS",
  "total": 30,
  "mostrando": 20,
  "mensaje": "Mostrando 20 de 30 resultados",
  "limit": 20,
  "offset": 0,
  "tiene_mas": true,
  "vehiculos": [
    {
      "vin": "DEF456",
      "marca": "TOYOTA",
      "modelo": "HILUX",
      "color": "NEGRO",
      "ubicacion": "ZONA DE ESPERA REPUESTOS",
      "proceso": "REPUESTO"
    }
  ]
}
```

#### `GET /tools/consultas/planificados-en-ubicacion?fecha={fecha}&ubicacion={ubicacion}&limit={limit}&offset={offset}`
Consulta combinada: planificados para una fecha que están en ubicación específica.

**Parámetros**:
- `fecha` (requerido): Fecha planificada (DD/MM/YYYY)
- `ubicacion` (requerido): Ubicación actual del vehículo
- `limit` (opcional, default: 20): Límite de resultados
- `offset` (opcional, default: 0): Offset para paginación

```json
{
  "fecha": "13/10/2025",
  "ubicacion": "ACONDICIONADO",
  "total": 5,
  "mostrando": 5,
  "mensaje": "Mostrando 5 de 5 resultados",
  "vehiculos": [...]
}
```

#### `GET /tools/consultas/rechazados-en-zona?zona={zona}&limit={limit}&offset={offset}`
Vehículos en zonas de rechazo/reproceso.

**Parámetros**:
- `zona` (opcional): Filtro adicional de zona
- `limit` (opcional, default: 20): Límite de resultados
- `offset` (opcional, default: 0): Offset para paginación

```json
{
  "zona_filtro": null,
  "total": 3,
  "mostrando": 3,
  "mensaje": "Mostrando 3 de 3 resultados",
  "limit": 20,
  "offset": 0,
  "vehiculos": [...]
}
```

---

### �🚗 Vehículos - Estadísticas (`/tools/vehiculos`)

#### `GET /tools/vehiculos/estadisticas-retrasados`
Estadísticas de vehículos retrasados (sin datos individuales).
```json
{
  "total": 57,
  "promedio_dias_retraso": 5.8,
  "max_dias_retraso": 15,
  "por_ubicacion": {
    "PINTURA": 10,
    "REPUESTOS": 19,
    "ACONDICIONADO": 14
  }
}
```

#### `GET /tools/vehiculos/conteo-por-zona`
Conteo de vehículos agrupados por zona/proceso.
```json
{
  "total_vehiculos": 320,
  "por_proceso": {
    "LAVADO": 20,
    "PINTURA": 45,
    "REPUESTOS": 30,
    "LISTOS": 15
  },
  "por_ubicacion": {
    "ZONA DE ESPERA REPUESTOS": 12,
    "ZONA DE ESPERA PINTURA": 8
  }
}
```

#### `GET /tools/vehiculos/zonas-espera`
Estadísticas de vehículos en zonas de espera.
```json
{
  "total": 20,
  "por_zona": {
    "ZONA DE ESPERA REPUESTOS": 12,
    "ZONA DE ESPERA PINTURA": 8
  }
}
```

#### `GET /tools/vehiculos/estadisticas-listos`
Estadísticas de vehículos en estado LISTOS.
```json
{
  "total_listos": 15,
  "listos_hoy": 8,
  "por_modelo": {
    "HILUX": 5,
    "FORTUNER": 3,
    "RAV4": 2
  }
}
```

#### `GET /tools/vehiculos/distribucion-por-modelo`
Distribución de vehículos por modelo.
```json
{
  "total": 320,
  "top_modelos": {
    "HILUX": 80,
    "FORTUNER": 65,
    "RAV4": 45,
    "COROLLA": 40
  }
}
```

---

### 🔄 Flujo (`/tools/flujo`)

#### `GET /tools/flujo/estado?proceso={proceso}`
Estado del flujo. `proceso` puede ser nombre específico o `all`.
```json
{
  "ultima_actualizacion": "REPORTE_FLUJO_20251013_140710",
  "total_cortes_hoy": 5,
  "procesos": {
    "PINTURA": {
      "actual": 45,
      "esperado": 50,
      "diferencia": -5,
      "porcentaje": 90.0
    }
  }
}
```

#### `GET /tools/flujo/productividad`
Métricas de productividad del día.
```json
{
  "procesos": [
    {
      "proceso": "LAVADO",
      "cantidad": 30,
      "duracion_promedio_min": 15.5,
      "duracion_total_hrs": 7.75
    }
  ]
}
```

#### `GET /tools/flujo/historico-cortes`
Listado de cortes realizados hoy con timestamps.
```json
{
  "total": 5,
  "cortes": [
    {
      "hora": "08:00:39",
      "timestamp": "2025-10-13T08:00:39-05:00",
      "archivo": "REPORTE_FLUJO_20251013_080039.xls"
    }
  ]
}
```

#### `GET /tools/flujo/resumen`
Resumen ejecutivo del flujo (ideal para bot).
```json
{
  "estado_general": "NORMAL",
  "total_vehiculos": 320,
  "listos_hoy": 15,
  "proceso_critico": "PINTURA",
  "diferencia": -5,
  "mensaje": "Se han realizado 5 cortes hoy. 15 vehículos terminados..."
}
```

---

### 📦 Despachos (`/tools/despachos`)

#### `GET /tools/despachos/estado`
Estado actual de despachos por lista.
```json
{
  "total_ejecutados": 45,
  "total_planificados": 50,
  "cumplimiento_general": 90.0,
  "por_lista": {
    "lima": {
      "ejecutados": 20,
      "planificados": 25,
      "cumplimiento": 80.0,
      "estado": "ATENCIÓN"
    }
  }
}
```

#### `GET /tools/despachos/entregas`
Entregas por zona.
```json
{
  "total_ejecutados": 30,
  "total_planificados": 35,
  "por_zona": {
    "NORTE": {...},
    "SUR": {...}
  }
}
```

#### `GET /tools/despachos/resumen`
Resumen ejecutivo de despachos.
```json
{
  "estado": "BUENO",
  "mensaje": "Despachos: 45/50 (90.0%)...",
  "alerta": false,
  "listas_criticas": [],
  "cumplimiento": 90.0
}
```

---

### 📄 Reportes (`/tools/reportes`)

#### `GET /tools/reportes/dashboard/ultimo?formato={formato}`
Descarga último dashboard (formato: `html` o `pdf`).
- Retorna: Archivo HTML/PDF

#### `GET /tools/reportes/dashboard/info`
Info del último dashboard sin descargarlo.
```json
{
  "existe": true,
  "nombre": "DASHBOARD_CLASSIC_20251013_140710.html",
  "fecha_generacion": "2025-10-13 14:07:10",
  "tamano_kb": 245.5,
  "url_descarga": "/tools/reportes/dashboard/ultimo?formato=html"
}
```

#### `GET /tools/reportes/flujo/ultimo`
Descarga último reporte de flujo (XLS).

#### `GET /tools/reportes/ubicacion/ultimo`
Descarga último reporte de ubicación (XLS).

#### `GET /tools/reportes/pintura/ultimo`
Descarga último reporte de pintura (XLS).

#### `GET /tools/reportes/listar`
Lista todos los reportes generados hoy.
```json
{
  "flujo": [...],
  "ubicacion": [...],
  "pintura": [...],
  "dashboard": [...]
}
```

#### `GET /tools/reportes/estadisticas`
Estadísticas de reportes.
```json
{
  "hoy": {
    "total": 20,
    "por_tipo": {
      "flujo": 5,
      "ubicacion": 5,
      "pintura": 5,
      "dashboard": 5
    }
  },
  "ultimo_corte": "14:07:10",
  "mensaje": "Se han generado 5 cortes hoy..."
}
```

---

### 📅 Planificación (`/tools/planificacion`)

#### `GET /tools/planificacion/hoy`
Planificación del día actual.
```json
{
  "planificadas": 50,
  "terminadas": 45,
  "pendientes": 5,
  "cumplimiento": 90.0,
  "estado": "EXCELENTE"
}
```

#### `GET /tools/planificacion/proximos-dias?dias={dias}`
Planificación próximos N días.
```json
{
  "dias": [
    {
      "fecha": "lunes, 14",
      "total": 62,
      "por_proceso": {
        "PINTURA": 20,
        "LAVADO": 15
      }
    }
  ]
}
```

#### `GET /tools/planificacion/urgentes`
Vehículos urgentes (hoy + retrasados).
```json
{
  "total": 25,
  "hoy": [...],
  "retrasados": [
    {
      "vin": "ABC123",
      "fecha_planificada": "05/10/2025",
      "ubicacion": "PINTURA",
      "delta": 8
    }
  ]
}
```

#### `GET /tools/planificacion/resumen`
Resumen ejecutivo de planificación.
```json
{
  "estado": "BUENO",
  "mensaje": "Planificación al 90.0%. 45 de 50 terminadas...",
  "alerta": false,
  "cumplimiento": 90.0,
  "retrasados": 3
}
```

#### `GET /tools/planificacion/retrasos-por-proceso`
Retrasos agrupados por proceso.
```json
{
  "total_retrasados": 57,
  "por_proceso": {
    "LAVADO": 0,
    "PINTURA": 10,
    "REPUESTOS": 19
  }
}
```

---

### 🌐 General (`/tools`)

#### `GET /tools/resumen-ejecutivo`
**★ ENDPOINT PRINCIPAL PARA EL BOT ★**

Resumen ejecutivo completo del sistema.
```json
{
  "estado_general": "NORMAL",
  "mensaje": "✅ Todos los sistemas operando normalmente. Listos hoy: 15...",
  "alertas": [],
  "metricas": {
    "flujo": {
      "estado": "NORMAL",
      "listos_hoy": 15,
      "proceso_critico": "N/A"
    },
    "planificacion": {
      "estado": "EXCELENTE",
      "cumplimiento": 90.0,
      "retrasados": 3
    },
    "despachos": {
      "estado": "BUENO",
      "cumplimiento": 85.0
    }
  }
}
```

#### `GET /tools/salud`
Health check del servicio.
```json
{
  "status": "ok",
  "timestamp": "2025-10-13T14:30:00",
  "version": "1.0.0",
  "service": "SUMBOT Tools API"
}
```

#### `GET /tools/estadisticas-generales`
Estadísticas generales del sistema.
```json
{
  "fecha": "2025-10-13",
  "hora": "14:30:00",
  "total_vehiculos": 320,
  "vehiculos_listos": 13,
  "cortes_realizados": 5,
  "retrasados": 57
}
```

---

### 🤝 Client (`/tools/client`)

#### `POST /tools/client/fetch-ubicacion`
Devuelve los datos clave de ubicación de una lista de VINs o fragmentos.
```json
{
  "vins": ["VF1ABC12345678901", "8038"]
}
```
**Respuesta (JSON con todos los matches por fragmento):**
```json
{
  "results": [
    {
      "query": "VF1ABC12345678901",
      "total": 1,
      "matches": [
        {
          "vin": "VF1ABC12345678901",
          "taller": "TALLER CENTRAL",
          "proceso": "ACONDICIONADO",
          "concesionario": "SUM MOTORS",
          "marca": "RENAULT",
          "modelo": "DUSTER",
          "color": "BLANCO"
        }
      ]
    },
    {
      "query": "8038",
      "total": 2,
      "matches": [
        {
          "vin": "WAUZZZF34S1068038P",
          "taller": "PDI",
          "proceso": "ACONDICIONADO",
          "concesionario": "AUDI STORE",
          "marca": "AUDI",
          "modelo": "Q5",
          "color": "NEGRO"
        },
        {
          "vin": "XYZ8038XYZ",
          "taller": "TALLER 2",
          "proceso": "LAVADO",
          "concesionario": "SUM MOTORS",
          "marca": "RENAULT",
          "modelo": "DUSTER",
          "color": "GRIS"
        }
      ]
    }
  ]
}
```
Incluye un registro por fragmento consultado (`query`) y un arreglo `matches` con todas las coincidencias encontradas.

---

## 💡 Ejemplos de Uso para el Bot

### Pregunta: "¿Cómo va todo?"
```http
GET /tools/resumen-ejecutivo
```

### Pregunta: "¿Qué VINs están retrasados en pintura?"
```http
GET /tools/consultas/retrasados-en-zona?zona=PINTURA
```
*Por defecto muestra 20 resultados, ordenados por más recientes (menor retraso primero)*

### Pregunta: "Dame los primeros 10 retrasados en pintura"
```http
GET /tools/consultas/retrasados-en-zona?zona=PINTURA&limit=10
```

### Pregunta: "¿Qué carros planificados para el 14 de octubre están en acondicionado?"
```http
GET /tools/consultas/planificados-por-fecha?fecha=14/10/2025&ubicacion_actual=ACONDICIONADO
```
*Por defecto muestra 20, ordenados por fecha más cercana a la consulta*

### Pregunta: "¿Cuántos rechazados tenemos?"
```http
GET /tools/consultas/rechazados-en-zona
```
*Muestra los primeros 20 por defecto*

### Pregunta: "¿Qué carros hay en repuestos?"
```http
GET /tools/consultas/vehiculos-en-proceso?proceso=REPUESTOS
```
*Muestra los primeros 20 por defecto*

### Pregunta: "¿Cuántos carros están retrasados?" (estadística)
```http
GET /tools/vehiculos/estadisticas-retrasados
```

### Pregunta: "¿Cuántos hay por zona?" (estadística)
```http
GET /tools/vehiculos/conteo-por-zona
```

### Pregunta: "¿Cómo va el flujo?"
```http
GET /tools/flujo/resumen
```

### Pregunta: "Dame el último reporte"
```http
GET /tools/reportes/dashboard/ultimo?formato=html
```

### Pregunta: "¿Cómo van los despachos?"
```http
GET /tools/despachos/resumen
```

---

## 🔧 Parámetros Comunes

- `tz`: Zona horaria (default: `America/Lima`)
- Todos los endpoints retornan JSON
- Códigos HTTP: 200 (OK), 404 (No encontrado), 500 (Error), 503 (Servicio no disponible)

---

## 🚀 Testing

Documentación interactiva disponible en:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

---

## 📝 Notas

- Los endpoints están optimizados para respuestas rápidas del bot
- Todos los mensajes están en español, listos para el usuario final
- Los resúmenes incluyen emojis y formato amigable
- Los datos se obtienen de los últimos reportes generados
