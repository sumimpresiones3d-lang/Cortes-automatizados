# DOCUMENTACIÓN DE LÓGICA - Sistema de Automatización SUM Vehículos

## 📋 ÍNDICE

### BLOQUE 1: SERVIDOR WEB (FastAPI)
1. [Servidor Web - Visión General](#bloque-1-servidor-web-fastapi)
2. [Fuentes de Datos](#2-fuentes-de-datos)
3. [Flujo de Procesamiento - Cortes Programados](#3-flujo-de-procesamiento---cortes-programados)
4. [Módulos y Stages (Flujo, Ubicación, Pintura)](#4-módulos-y-stages)
5. [Dashboard y Métricas](#5-dashboard-y-métricas)
6. [Sistema de Validación de Paños](#6-sistema-de-validación-de-paños)
7. [Integración con Google Sheets - Dashboard](#7-integración-con-google-sheets---dashboard)
8. [Sistema de Notificaciones](#8-sistema-de-notificaciones)

### BLOQUE 2: SERVICIO STANDALONE DE RENOVACIÓN
9. [Renovación Standalone - Visión General](#bloque-2-servicio-standalone-de-renovación)
10. [Ciclo de Renovación Automática](#10-ciclo-de-renovación-automática)
11. [Integración con Google Sheets - Renovación](#11-integración-con-google-sheets---renovación)
12. [Sistema de Entregas y Stock](#12-sistema-de-entregas-y-stock)

### INFORMACIÓN COMPARTIDA
13. [Roles y Usuarios](#13-roles-y-usuarios)
14. [Construcción de Información](#14-construcción-de-información)

---

# BLOQUE 1: SERVIDOR WEB (FastAPI)

## 1. VISIÓN GENERAL - SERVIDOR WEB

### Propósito
**Servidor web FastAPI** que ejecuta cortes programados del taller VARI OVALO. Descarga reportes de eSUM (Flujo, Ubicación, Pintura) en horarios específicos, genera dashboards en HTML, los envía por email y actualiza Google Sheets con métricas en tiempo real.

### Características Principales
- **Cortes Programados:** Ejecuta descarga de reportes en horarios configurables (ej: 07:55, 10:55, 13:55, 16:25)
- **Dashboard HTML:** Genera reporte visual optimizado para Outlook Classic
- **Email Automático:** Envía dashboard a destinatarios configurados vía Gmail API
- **Google Sheets Incremental:** Actualiza sheet principal cada 1 minuto (job independiente)
- **Validación de Paños:** Alerta de carros sin validar en horarios programados
- **API REST:** Endpoints para configuración, monitoreo y ejecución manual

### Arquitectura del Servidor Web
```
┌─────────────────────────────────────────────────────────────┐
│                    SERVIDOR WEB (FastAPI)                     │
│                                                               │
│  ┌──────────────┐      ┌──────────────┐    ┌──────────────┐ │
│  │   API REST   │ ───▶ │  Scheduler   │───▶│   Runners    │ │
│  │  (Endpoints) │      │(APScheduler) │    │  (Selenium)  │ │
│  └──────────────┘      └──────────────┘    └──────────────┘ │
│         │                     │                     │         │
│         │                     │                     ▼         │
│         │                     │              ┌──────────────┐ │
│         │                     │              │  STAGE 1-3   │ │
│         │                     │              │ Flujo/Ubic/  │ │
│         │                     │              │   Pintura    │ │
│         │                     │              └──────────────┘ │
│         ▼                     ▼                     │         │
│  ┌──────────────┐      ┌──────────────┐           ▼         │
│  │   Database   │      │ Jobs Config  │    ┌──────────────┐ │
│  │   (SQLite)   │      │  - Cortes    │    │  Dashboard   │ │
│  │              │      │  - Validación│    │  Generator   │ │
│  └──────────────┘      └──────────────┘    └──────────────┘ │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
                    ┌──────────────────┐
                    │  Email (Gmail)   │
                    │  Sheets (1 min)  │
                    └──────────────────┘
```

### Jobs Programados en el Servidor

1. **Cortes Diarios** (APScheduler - Cron)
   - Horarios configurables desde BD
   - Ejecuta: Flujo → Ubicación → Pintura → Dashboard → Email
   - Reintento automático en caso de fallo

2. **Sheets Incremental** (APScheduler - Interval)
   - Cada 1 minuto
   - Actualiza sheet principal con últimas métricas
   - Se pausa al completar actualización

3. **Validación de Paños** (APScheduler - Cron)
   - Horarios configurables (ej: 09:00, 15:00)
   - Detecta carros sin validar en ESP. PDI
   - Envía email de alerta

### Puerto y Ejecución
```bash
# Iniciar servidor
uvicorn app.src.api:app  --port 8001

# Acceso
http://localhost:8001
```

---

## 2. FUENTES DE DATOS (Compartidas entre ambos sistemas)

### 2.1 Sistema eSUM (Fuente Principal)
**URL Base:** `https://esum.red.pe`
**Método de Acceso:** Autenticación por sesión (POST con credenciales hasheadas)

#### Credenciales
- **Usuario:** `72444207`
- **Password (Hasheado SHA512):** Se almacena en variable de entorno
- **Cookie de Sesión:** `sec_session_id` (válida por sesión)

#### Reportes Descargados

1. **Reporte de FLUJO** (`stage1/flujo_requests.py`)
   - **Endpoint:** `/reportes_exportar/taller_flujo_exportar.php`
   - **Método:** GET con parámetros
   - **Parámetros:**
     - `taller`: ID del taller (3 = VARI OVALO)
     - `flujo_trabajo`: Tipo de flujo ("TODOS")
     - `fecha_inicio`: Fecha inicial (formato YYYY-MM-DD)
     - `fecha_fin`: Fecha final (formato YYYY-MM-DD)
   - **Formato:** Excel (.xls)
   - **Contenido:** Estado de vehículos en cada proceso del flujo de trabajo
   - **Frecuencia:** Múltiples veces al día (según horarios programados)
   - **Naming:** `REPORTE_FLUJO_YYYYmmdd_HHMMSS.xls`

2. **Reporte de UBICACIÓN** (`stage2/ubicacion_requests.py`)
   - **Endpoint:** `/reportes_exportar/almacenes_ubicacion_exportar.php`
   - **Método:** GET con parámetros
   - **Parámetros:**
     - `taller`: ID del taller (3 = VARI OVALO)
   - **Formato:** Excel (.xls)
   - **Contenido:** Ubicación física actual de cada vehículo, proceso, días transcurridos
   - **Frecuencia:** En cada corte junto con flujo
   - **Naming:** `REPORTE_UBICACION_YYYYmmdd_HHMMSS.xls`

3. **Reporte de PINTURA** (`stage3/pintura_requests.py`)
   - **Endpoint:** `/reportes_exportar/reportes_panosP_exportar_rango_fechas.php`
   - **Método:** GET con parámetros
   - **Parámetros:**
     - `usuario`: ID de usuario (303)
     - `fecha_inicio`: Primer día del mes
     - `fecha_fin`: Fecha actual
   - **Formato:** Excel (.xls)
   - **Contenido:** Paños pintados (pendientes, reprocesados, validados)
   - **Frecuencia:** Renovación automática cada 8 minutos
   - **Naming:** `REPORTE_PINTURA_YYYYmmdd_HHMMSS.xls`

4. **Reporte de REPUESTOS** (`stage4/repuestos_requests.py`)
   - **Endpoint:** `/reportes_exportar/almacenes_pedidos_repuestos_asignados_exportar.php`
   - **Método:** GET con parámetros
   - **Parámetros:**
     - `taller`: Todos los talleres ("0")
     - `inventario`: Todos ("0")
     - `fecha_inicio`: Primer día del mes anterior
     - `fecha_fin`: Fecha actual
   - **Formato:** HTML/XLS
   - **Contenido:** Pedidos de repuestos asignados
   - **Frecuencia:** Renovación automática cada 8 minutos
   - **Naming:** `REPORTE_REPUESTOS_YYYYmmdd_HHMMSS.xls`

### 2.2 Google Sheets (Fuentes Externas)

1. **Sheet de PLANIFICACIÓN**
   - **Variable:** `PLANIFICACION_SHEET_URL`
   - **Contenido:** Planificación de entregas, concesionarios asignados, observaciones
   - **Columnas Clave:** VIN, CONCESIONARIO, OBSERVACIONES, FECHA PLANIFICADA
   - **Uso:** 
     - Merge con ubicación para enriquecer datos
     - Matriz de planificación para dashboard
     - Cálculo de urgentes

2. **Sheet de SOLICITADOS**
   - **Variable:** `SOLICITADOS_CSV_URL`
   - **Contenido:** Vehículos solicitados por concesionarios
   - **Columnas Clave:** VIN, CONCESIONARIO, ESTADO, FECHA SOLICITUD
   - **Uso:**
     - Filtrar carros no listos del estado actual
     - Calcular planificados vs terminados

3. **Sheet de ENTREGAS (Origen)**
   - **ID:** `17CmqG1qglz2E4n5P9VKQc9R6m5RC4XAqpEAoeLpaLXg`
   - **Tab:** "Unidades solicitadas"
   - **Contenido:** Solicitudes de entregas de vehículos
   - **Rango Temporal:** Últimos 3 meses
   - **Uso:** Fuente para entregas por zona

4. **Sheet de STOCK (Destino)**
   - **ID:** `17SwdRJCZpzKapM1TstuR9rtz-ZrgYa4vTQ5p0yfDxgU`
   - **Tabs:** "UBICACION ESUM", "ADMIN"
   - **Contenido:** Stock actualizado de ubicación
   - **Uso:** Sincronización automática de ubicación

5. **Sheet de DASHBOARD PRINCIPAL**
   - **ID:** `15nEl-SJ1K6WqgPZikTLwQVaahTTEErZw_V13aLtBB9E`
   - **Tab:** "DASHBOARD"
   - **Contenido:** Métricas consolidadas del dashboard
   - **Actualización:** Incremental cada 1 minuto por tabla

### 2.3 Base de Datos SQLite

**Ubicación:** `app/src/data/app.db`
**Modo:** WAL (Write-Ahead Logging)

#### Tablas

1. **settings**
   - `key TEXT PRIMARY KEY`
   - `value TEXT`
   - **Uso:** Configuración persistente del sistema

2. **reports**
   - `id INTEGER PRIMARY KEY`
   - `ts TEXT` - Timestamp del reporte
   - `filename TEXT` - Nombre del archivo generado
   - `size_bytes INTEGER` - Tamaño del archivo
   - `success INTEGER` - 1 si exitoso, 0 si falló
   - `duration_ms INTEGER` - Duración en milisegundos
   - `error TEXT` - Mensaje de error (si falló)
   - `kind TEXT` - Tipo: "flujo", "ubicacion", "pintura", "dashboard"
   - **Uso:** Historial de ejecuciones y debugging

3. **schedules**
   - `id INTEGER PRIMARY KEY`
   - `hour INTEGER` - Hora (0-23)
   - `minute INTEGER` - Minuto (0-59)
   - `enabled INTEGER` - 1 activo, 0 desactivado
   - `created_at TEXT`
   - **Constraint:** UNIQUE(hour, minute)
   - **Uso:** Horarios programados para cortes automáticos

4. **email_recipients**
   - `id INTEGER PRIMARY KEY`
   - `email TEXT UNIQUE`
   - `name TEXT`
   - `enabled INTEGER`
   - `created_at TEXT`
   - **Uso:** Destinatarios de emails del dashboard

5. **renovacion_config**
   - `id INTEGER PRIMARY KEY` (siempre 1)
   - `interval_minutes INTEGER` - Intervalo de renovación (15 min)
   - `enabled INTEGER` - Si está habilitada
   - `last_run TEXT` - Última ejecución
   - `last_success TEXT` - Último éxito
   - **Uso:** Control de servicio de renovación

6. **renovacion_logs**
   - `id INTEGER PRIMARY KEY`
   - `ts TEXT` - Timestamp
   - `kind TEXT` - Tipo de renovación
   - `success INTEGER`
   - `error TEXT`
   - `filename TEXT`
   - **Uso:** Log de renovaciones

7. **automation_status**
   - `automation_type TEXT PRIMARY KEY`
   - `is_running INTEGER` - 1 si está ejecutándose
   - `started_at TEXT`
   - `last_update TEXT`
   - **Uso:** Prevenir ejecuciones concurrentes

8. **validacion_schedules**
   - Similar a schedules pero para validación de paños
   - **Uso:** Horarios de validación automática

9. **validacion_emails**
   - Similar a email_recipients pero para validación
   - **Uso:** Destinatarios de alertas de validación

10. **validacion_logs**
    - `id INTEGER PRIMARY KEY`
    - `ts TEXT`
    - `carros_sin_validar INTEGER`
    - `success INTEGER`
    - `error TEXT`
    - `email_sent INTEGER`
    - **Uso:** Historial de validaciones

11. **validacion_excluded_vins**
    - `id INTEGER PRIMARY KEY`
    - `vin TEXT UNIQUE`
    - `reason TEXT` - Razón de exclusión
    - `enabled INTEGER`
    - `created_at TEXT`
    - **Uso:** VINs excluidos de validación automática

---

## 3. FLUJO DE PROCESAMIENTO - CORTES PROGRAMADOS (Servidor Web)

### 3.1 Ciclo de Cortes Automáticos (Servidor Web)

```
┌────────────────────────────────────────────────────────────────┐
│                    INICIO: Horario Programado                   │
│                  (Ej: 07:55, 10:55, 13:55, 16:25)              │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  VERIFICACIÓN: ¿Hay otro proceso en ejecución?                 │
│  - Consulta tabla automation_status                             │
│  - Si está corriendo: ABORTAR (prevenir concurrencia)          │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  STAGE 1: FLUJO (flujo_requests.py)                            │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ 1. Autenticar con eSUM (obtener sec_session_id)          │  │
│  │ 2. GET /taller_flujo_exportar.php                        │  │
│  │    - taller=3 (VARI OVALO)                               │  │
│  │    - flujo_trabajo=TODOS                                 │  │
│  │    - fecha_inicio/fin = HOY                              │  │
│  │ 3. Guardar: downloads/flujo/REPORTE_FLUJO_*.xls          │  │
│  └──────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  STAGE 2: UBICACIÓN (ubicacion_requests.py)                    │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ 1. Usar misma sesión autenticada                         │  │
│  │ 2. GET /almacenes_ubicacion_exportar.php                 │  │
│  │    - taller=3                                            │  │
│  │ 3. Guardar: downloads/ubicacion/REPORTE_UBICACION_*.xls  │  │
│  └──────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  STAGE 3: PINTURA (pintura_requests.py)                        │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ 1. Usar misma sesión autenticada                         │  │
│  │ 2. GET /reportes_panosP_exportar_rango_fechas.php        │  │
│  │    - usuario=303                                         │  │
│  │    - fecha_inicio = 1er día mes actual                   │  │
│  │    - fecha_fin = HOY                                     │  │
│  │ 3. Guardar: downloads/pintura/REPORTE_PINTURA_*.xls      │  │
│  └──────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  GENERACIÓN DE DASHBOARD (dashboard/service.py)                │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ 1. Recolectar archivos de flujo del día actual          │  │
│  │ 2. Obtener último archivo de ubicación                   │  │
│  │ 3. Procesar métricas por dominio:                        │  │
│  │    • Cortes del día (flujo_metrics.py)                   │  │
│  │    • Productividad (flujo_metrics.py)                    │  │
│  │    • Estado actual (ubicacion_metrics.py)                │  │
│  │    • Pintura (pintura_metrics.py)                        │  │
│  │    • Despachos (despacho_metrics.py)                     │  │
│  │    • Entregas por zona (entregas_zona_metrics.py)        │  │
│  │    • Planificación (planificacion_helper.py)             │  │
│  │ 4. Render HTML Outlook Classic                           │  │
│  │ 5. Guardar: downloads/dashboard_html/DASHBOARD_*.html    │  │
│  └──────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  ENVÍO DE EMAIL (email_service_gmail.py)                       │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ 1. Autenticar con Gmail API (OAuth2)                     │  │
│  │ 2. Obtener destinatarios habilitados de BD               │  │
│  │ 3. Leer HTML del dashboard                               │  │
│  │ 4. Detectar tipo de email (Outlook Classic para todos)   │  │
│  │ 5. Enviar email individual a cada destinatario           │  │
│  │ 6. Log de envíos (éxitos/fallos)                         │  │
│  └──────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  ACTUALIZACIÓN DE CACHE (sheets_incremental_job.py)            │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ 1. Guardar métricas en cache global                      │  │
│  │ 2. REACTIVAR ciclo de Google Sheets                      │  │
│  │ 3. RESETEAR tabla de sincronización a TABLA 1            │  │
│  │ 4. Timestamp de última actualización                     │  │
│  └──────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  CLEANUP: Marcar automation_status como NO RUNNING             │
└────────────────────────────────────────────────────────────────┘
```

### 3.2 Manejo de Errores y Reintentos

El sistema implementa un mecanismo robusto de reintentos:

```python
MAX_RETRIES = 3  # Máximo de intentos
RETRY_DELAY_MINUTES = 5  # Espera entre reintentos

def _run_with_retry(kind: str, attempt: int = 1):
    """
    Intenta ejecutar el proceso con reintentos automáticos.
    Si falla:
    1. Espera RETRY_DELAY_MINUTES
    2. Reintenta hasta MAX_RETRIES veces
    3. Limpia archivos generados parcialmente
    4. Registra errores en base de datos
    """
```

**Limpieza en Fallo:**
- Si Stage 1 (Flujo) falla → Elimina archivo de flujo generado
- Si Stage 2 (Ubicación) falla → Elimina flujo y ubicación
- Si Stage 3 (Pintura) falla → Elimina los 3 archivos
- Si Dashboard falla → Elimina todos los archivos del run

---

## 4. MÓDULOS Y STAGES (Usados por Servidor Web)

### 4.1 Stage 1: Flujo (`app/src/stage1/flujo_requests.py`)

**Responsabilidad:** Descargar reporte de flujo de trabajo del taller

**Lógica de Construcción:**

```python
1. AUTENTICACIÓN
   - POST /includes/process_login.php
   - Payload: {usuario_l: "72444207", p_l: "<hash_sha512>"}
   - Validar respuesta == "1"
   - Obtener cookie sec_session_id

2. CÁLCULO DE FECHAS
   - Si months_back = 0:
     - fecha_inicio = HOY
     - fecha_fin = HOY
   - Si months_back > 0:
     - fecha_inicio = Hace N meses
     - fecha_fin = HOY

3. DESCARGA
   - GET /reportes_exportar/taller_flujo_exportar.php
   - Parámetros:
     * taller=3 (VARI OVALO)
     * flujo_trabajo=TODOS
     * fecha_inicio=YYYY-MM-DD
     * fecha_fin=YYYY-MM-DD
   - Content-Type esperado: application/vnd.ms-excel

4. VALIDACIÓN
   - Verificar Content-Type correcto
   - Verificar tamaño > 1024 bytes
   - Verificar contenido binario (Excel)

5. GUARDADO
   - Generar timestamp: YYYYmmdd_HHMMSS
   - Crear directorio: downloads/flujo/
   - Guardar: REPORTE_FLUJO_{timestamp}.xls
```

**Columnas Clave del Reporte:**
- VIN
- PROCESO (etapa actual del vehículo)
- FECHA DE INGRESO A FLUJO
- DÍAS TRANSCURRIDOS
- MODELO, MARCA, COLOR
- OBSERVACIONES

### 4.2 Stage 2: Ubicación (`app/src/stage2/ubicacion_requests.py`)

**Responsabilidad:** Descargar reporte de ubicación física de vehículos

**Lógica de Construcción:**

```python
1. REUTILIZAR SESIÓN
   - Usar sesión autenticada de Stage 1
   - Validar cookie sec_session_id activa

2. DESCARGA
   - GET /reportes_exportar/almacenes_ubicacion_exportar.php
   - Parámetros:
     * taller=3 (VARI OVALO)
   - Sin rango de fechas (snapshot actual)

3. VALIDACIÓN
   - Mismo proceso que Stage 1
   - Verificar estructura de tabla

4. GUARDADO
   - Crear directorio: downloads/ubicacion/
   - Guardar: REPORTE_UBICACION_{timestamp}.xls
```

**Columnas Clave del Reporte:**
- VIN
- PROCESO
- FECHA PLANIFICADA
- FECHA DE INGRESO A FLUJO
- DÍAS TRANSCURRIDOS
- UBICACIÓN FÍSICA
- CONCESIONARIO (puede ser sobrescrito por planificación)
- OBSERVACIONES (puede ser sobrescrito por planificación)

### 4.3 Stage 3: Pintura (`app/src/stage3/pintura_requests.py`)

**Responsabilidad:** Descargar reporte de paños pintados

**Lógica de Construcción:**

```python
1. CÁLCULO DE RANGO
   - Si months_back = 0:
     - fecha_inicio = Día 1 del mes actual
     - fecha_fin = HOY
   - Si months_back > 0:
     - fecha_inicio = Día 1 de hace N meses
     - fecha_fin = HOY
   - Ejemplo: Si hoy es 30-ENE-2026 y months_back=1
     - fecha_inicio = 2025-12-01
     - fecha_fin = 2026-01-30

2. DESCARGA
   - GET /reportes_exportar/reportes_panosP_exportar_rango_fechas.php
   - Parámetros:
     * usuario=303 (ID de usuario eSUM)
     * fecha_inicio=YYYY-MM-DD
     * fecha_fin=YYYY-MM-DD

3. TIMEOUT EXTENDIDO
   - request_timeout = 300 segundos (5 min)
   - Pintura es el reporte más lento

4. GUARDADO
   - Crear directorio: downloads/pintura/
   - Guardar: REPORTE_PINTURA_{timestamp}.xls
```

**Columnas Clave del Reporte:**
- VIN
- PAÑO (nombre del panel)
- ESTADO (Pendiente, Validado, Reproceso)
- FECHA PINTURA
- FECHA VALIDACIÓN
- DEFECTOS

### 4.4 Stage 4: Repuestos (`app/src/stage4/repuestos_requests.py`)

**Responsabilidad:** Descargar reporte de repuestos asignados

**NOTA:** Este stage NO se usa en el servidor web. Solo se usa en el servicio standalone de renovación.

**Lógica de Construcción:**

```python
1. CÁLCULO DE RANGO (siempre 1 mes atrás)
   - fecha_inicio = Día 1 del mes anterior
   - fecha_fin = HOY
   - Ejemplo: Si hoy es 30-ENE-2026
     - fecha_inicio = 2025-12-01
     - fecha_fin = 2026-01-30

2. DESCARGA
   - GET /reportes_exportar/almacenes_pedidos_repuestos_asignados_exportar.php
   - Parámetros:
     * taller=0 (TODOS)
     * inventario=0 (TODOS)
     * fecha_inicio=YYYY-MM-DD
     * fecha_fin=YYYY-MM-DD

3. GUARDADO
   - Directorio especial: downloads/renovacion_reportes/repuestos/
   - Guardar: REPORTE_REPUESTOS_{timestamp}.xls
```

--- (Generado por Servidor Web)

## 5. DASHBOARD Y MÉTRICAS

### 5.1 Generación del Dashboard (`app/src/dashboard/service.py`)

**Flujo de Construcción:**

```
INPUT FILES
│
├─ Flujo: Todos los archivos del día actual
│  └─ Ordenados por timestamp de corte
│
├─ Ubicación: Último archivo generado
│  └─ Representa snapshot actual
│
└─ Pintura: Último archivo disponible
   └─ Datos del mes actual

           │
           ▼
    ┌──────────────┐
    │   PARSING    │
    └──────────────┘
           │
           ├─▶ parse_flujo() → DataFrame
           ├─▶ parse_ubicacion() → DataFrame
           └─▶ get_pintura_data() → dict
           │
           ▼
    ┌──────────────┐
    │   MÉTRICAS   │
    └──────────────┘
           │
           ├─▶ build_cortes() → DataFrame de cortes
           ├─▶ build_productividad() → DataFrame de productividad
           ├─▶ build_estado_actual() → (dist_df, waits_df, term_tot, no_listos)
           ├─▶ build_plan_hecho_nuevo() → (plan_hoy, term_hoy, cumpl)
           ├─▶ get_despachos_data() → dict
           ├─▶ get_entregas_zona_data() → DataFrame
           └─▶ get_planificacion_matrix() → (matriz_df, urgentes_df)
           │
           ▼
    ┌──────────────┐
    │   RENDER     │
    └──────────────┘
           │
           └─▶ render_html_outlook_classic()
               ├─ Bloque 1: Resumen + Paños
               ├─ Bloque 2: Cortes por Hora
               ├─ Bloque 3: Planificación
               ├─ Bloque 4: Despachos y Entregas
               └─ Bloque 5: Productividad
           │
           ▼
    OUTPUT: dashboard_html/DASHBOARD_CLASSIC_{timestamp}.html
```

### 5.2 Métricas Detalladas

#### A. CORTES DEL DÍA (`dashboard/metrics/flujo_metrics.py`)

**Construcción:**
```python
def build_cortes(flujo_files, tz, proc_keys, listos_count, downloads_dir):
    """
    Procesa todos los archivos de flujo del día y construye tabla de cortes.
    
    Para cada archivo:
    1. Extraer timestamp del nombre de archivo
    2. Parsear Excel → DataFrame
    3. Normalizar columnas (VIN, PROCESO)
    4. Contar vehículos por proceso
    5. Calcular diferencia con corte anterior (Delta)
    
    Estructura de salida:
    ┌─────────┬─────────┬─────────┬─────────┬───────┬─────────┐
    │  Hora   │ Ingreso │  RECEP  │   PDI   │  ...  │  LISTOS │
    ├─────────┼─────────┼─────────┼─────────┼───────┼─────────┤
    │ 07:55   │   120   │   45    │   30    │  ...  │   15    │
    │ Delta   │   +5    │   -2    │   +3    │  ...  │   +1    │
    └─────────┴─────────┴─────────┴─────────┴───────┴─────────┘
    
    Lógica de Delta:
    - Verde (positivo): Aumentó cantidad de carros
    - Rojo (negativo): Disminuyó cantidad de carros
    - Gris (cero): Sin cambios
    
    Casos Especiales:
    - Primer corte: Delta = 0 (sin comparación)
    - LISTOS: Se extrae de ubicación, no de flujo
      (carros con PROCESO=LISTOS e INGRESO=HOY)
    """
```

**Procesos Estándar:**
1. INGRESO
2. RECEPCION
3. PDI
4. ACCESORIOS
5. REPUESTOS
6. PINTURA
7. DETALLES
8. DELIVERY
9. LISTOS

#### B. PRODUCTIVIDAD (`dashboard/metrics/flujo_metrics.py`)

**Construcción:**
```python
def build_productividad(flujo_df, dur_min_seconds, dur_max_minutes, proc_keys):
    """
    Analiza productividad del último corte del día.
    
    Para cada proceso:
    1. Filtrar carros en ese proceso
    2. Calcular duración = HOY - FECHA_INGRESO_FLUJO
    3. Clasificar por rangos:
       - Muy Rápido: < dur_min_seconds (1 seg)
       - Rápido: 1 seg - 1 día
       - Normal: 1-3 días
       - Lento: 3-7 días
       - Muy Lento: > 7 días
       - Crítico: > dur_max_minutes (90 días)
    4. Calcular promedio de duración
    5. Identificar VIN más antiguo
    
    Estructura de salida:
    ┌──────────┬───────┬─────────┬────────┬─────────┬───────────┐
    │ Proceso  │ Total │ Promedio│ Normal │  Lento  │ Más Viejo │
    ├──────────┼───────┼─────────┼────────┼─────────┼───────────┤
    │ RECEP    │  45   │ 2.3 días│   30   │   15    │ VIN123... │
    └──────────┴───────┴─────────┴────────┴─────────┴───────────┘
    
    Códigos de Color:
    - Verde: < 3 días
    - Amarillo: 3-7 días
    - Rojo: > 7 días
    """
```

#### C. ESTADO ACTUAL (`dashboard/metrics/ubicacion_metrics.py`)

**Construcción:**
```python
def build_estado_actual(ubicacion_df, proc_listos, proc_wait_prefix, solicitados_csv_url):
    """
    Analiza estado actual del taller según ubicación.
    
    1. DISTRIBUCIÓN POR PROCESO
       - Contar carros en cada proceso
       - Calcular días promedio por proceso
       - Identificar cuellos de botella
    
    2. ESPERAS (Procesos con prefijo "ESP.")
       - Filtrar procesos que empiezan con "ESP."
       - Ejemplos: ESP. PINTURA, ESP. PDI, ESP. REPUESTOS
       - Contar y listar VINs en espera
       - Calcular días en espera
    
    3. TERMINADOS (PROCESO = "LISTOS")
       - Contar carros con PROCESO=LISTOS
       - Filtrar solo los de HOY (FECHA_INGRESO = HOY)
       - Separar por concesionario
    
    4. NO LISTOS (Carros sin solicitar)
       - Cruzar con sheet de solicitados
       - Filtrar carros LISTOS que NO están en solicitados
       - Calcular días en LISTOS sin solicitud
       - Ordenar por antigüedad
    
    Return:
    - dist_df: DataFrame de distribución
    - waits_df: DataFrame de esperas
    - term_tot: Total terminados hoy
    - no_listos_tot: Total listos sin solicitud
    """
```

#### D. PLANIFICACIÓN Y CUMPLIMIENTO

**Construcción:**
```python
def build_plan_hecho_nuevo(matriz_planif, tz, solicitados_planif_url):
    """
    Calcula planificados vs terminados del día.
    
    PLANIFICADOS DE HOY (plan_hoy):
    1. Leer sheet de planificación (matriz_planif)
    2. Buscar columna de HOY (fecha actual)
    3. Contar celdas con valor > 0 en esa columna
    4. Fallback: Si no hay columna de hoy, plan_hoy = 0
    
    TERMINADOS DE HOY (term_hoy):
    1. Leer sheet de solicitados (solicitados_planif_url)
    2. Filtrar VINs con columna "ESTADO" = alguna variante de "terminado"
    3. Buscar columna de fecha (ej: "FECHA TERMINADO", "FECHA DELIVERY")
    4. Filtrar solo los que tienen fecha = HOY
    5. Contar registros únicos
    
    CUMPLIMIENTO (cumpl):
    - Si plan_hoy > 0: cumpl = (term_hoy / plan_hoy) * 100
    - Si plan_hoy = 0: cumpl = 0
    
    Códigos de Color:
    - Verde: cumpl >= 100%
    - Amarillo: 75% <= cumpl < 100%
    - Rojo: cumpl < 75%
    
    Return: (plan_hoy, term_hoy, cumpl)
    """
```

#### E. PINTURA (`dashboard/metrics/pintura_metrics.py`)

**Construcción:**
```python
def get_pintura_data(downloads_dir, tz):
    """
    Analiza estado de paños pintados.
    
    1. BUSCAR ARCHIVO
       - Buscar último reporte en downloads/pintura/
       - O en downloads/renovacion_reportes/pintura/
    
    2. PARSEAR DATOS
       - Leer Excel → DataFrame
       - Normalizar columnas: VIN, PAÑO, ESTADO
    
    3. CLASIFICAR ESTADOS
       - Pendientes: ESTADO contiene "pendiente"
       - Validados: ESTADO contiene "validado"
       - Reprocesos: ESTADO contiene "reproceso"
    
    4. CALCULAR TOTALES
       - Total paños = len(df)
       - Pendientes validación = count(Pendientes)
       - Validados = count(Validados)
       - Reprocesos = count(Reprocesos)
    
    5. CALCULAR % REPROCESOS
       - % = (Reprocesos / Total) * 100
    
    Return:
    {
        "total": int,
        "pendientes": int,
        "validados": int,
        "reprocesos": int,
        "porcentaje_reprocesos": float
    }
    """
```

#### F. DESPACHOS (`dashboard/metrics/despacho_metrics.py`)

**Construcción:**
```python
def get_despachos_data(tz):
    """
    Obtiene despachos desde cache de renovación.
    
    1. BUSCAR ARCHIVO CACHE
       - Buscar: downloads/renovacion_automatica/despachos_cache.csv
       - Generado por servicio de renovación
    
    2. PARSEAR CSV
       - Leer CSV → DataFrame
       - Columnas: VIN, FECHA_DESPACHO, CONCESIONARIO
    
    3. FILTRAR DESPACHOS DE HOY
       - Filtrar FECHA_DESPACHO = HOY
    
    4. CONTAR POR CONCESIONARIO
       - Agrupar por CONCESIONARIO
       - Contar registros por grupo
       - Ordenar por cantidad (desc)
    
    Return:
    {
        "total": int,
        "por_concesionario": [
            {"concesionario": "CONC1", "cantidad": 15},
            {"concesionario": "CONC2", "cantidad": 10},
            ...
        ]
    }
    """
```

#### G. ENTREGAS POR ZONA (`dashboard/metrics/entregas_zona_metrics.py`)

**Construcción:**
```python
def get_entregas_zona_data():
    """
    Obtiene entregas agrupadas por zona desde sheet origen.
    
    1. LEER SHEET ORIGEN
       - Sheet ID: GOOGLE_SHEET_ID_ENTREGAS_ORIGEN
       - Tab: GOOGLE_SHEET_ENTREGAS_ORIGEN_TAB
       - Usar gspread para leer
    
    2. FILTRAR RANGO TEMPORAL
       - Solo últimos N meses (ENTREGAS_MESES_ATRAS = 3)
       - Filtrar por columna de fecha
    
    3. NORMALIZAR ZONAS
       - Buscar columna "ZONA" o "DESTINO"
       - Normalizar nombres (mayúsculas, sin tildes)
       - Agrupar variantes (ej: "Lima Norte" = "LIMA NORTE")
    
    4. CONTAR POR ZONA
       - Agrupar por ZONA
       - Contar registros
       - Calcular porcentaje del total
    
    5. ORDENAR
       - Ordenar por cantidad (desc)
       - Top 10 zonas
    
    Return: DataFrame
    ┌──────────────┬──────────┬────────────┐
    │     Zona     │ Cantidad │ Porcentaje │
    ├──────────────┼──────────┼────────────┤
    │ LIMA NORTE   │   45     │   30%      │
    │ LIMA SUR     │   32     │   21%      │
    │ ...          │   ...    │   ...      │
    └──────────────┴──────────┴────────────┘
    """
```

### 5.3 Render HTML

**Optimización para Outlook Classic:**

```python
def render_html_outlook_classic(cfg, **metrics):
    """
    Genera HTML optimizado para Outlook Classic Desktop.
    
    CARACTERÍSTICAS:
    1. Tablas HTML básicas (no CSS Grid/Flexbox)
    2. Estilos inline (no <style> en <head>)
    3. Colores con atributos bgcolor (no CSS)
    4. Fuentes web-safe (Arial, sans-serif)
    5. Sin JavaScript
    6. Sin SVG/Canvas
    7. Ancho fijo 800px (compatible con Outlook)
    
    ESTRUCTURA:
    <table width="800" cellpadding="0" cellspacing="0">
      <!-- BLOQUE 1: Resumen + Paños -->
      <tr>
        <td bgcolor="#4287f5">
          <h2>RESUMEN DEL DÍA</h2>
        </td>
      </tr>
      <tr>
        <td>
          <table> <!-- Tabla de métricas --> </table>
        </td>
      </tr>
      
      <!-- BLOQUE 2: Cortes -->
      <!-- BLOQUE 3: Planificación -->
      <!-- BLOQUE 4: Despachos y Entregas -->
      <!-- BLOQUE 5: Productividad -->
    </table>
    
    COLORES PROFESIONALES:
    - Header: #4287f5 (azul)
    - Success: #B8E0CD (verde suave)
    - Warning: #FFF4CC (amarillo suave)
    - Danger: #F5CCCC (rojo suave)
    - Light Gray: #F2F2F2
    """
```

---VALIDACIÓN DE PAÑOS (Servidor Web)

### 6.1 Servicio de Validación (`app/src/validacion/validacion_service.py`)

---

## 7. INTEGRACIÓN CON GOOGLE SHEETS - DASHBOARD (Servidor Web)

### 7.1 Cliente de Google Sheets (`app/src/utils/sheets_service.py`)

**Autenticación:**
```python
def get_client(credentials_file="sa.json"):
    """
    Autenticación con Service Account.
    
    CREDENCIALES:
    - Archivo: sa.json (Service Account JSON)
    - Scope: spreadsheets.google.com, drive
    - Librería: gspread + oauth2client
    
    PERMISOS REQUERIDOS:
    - Leer y escribir en spreadsheets compartidos
    - Service Account debe tener acceso (compartir sheet con email SA)
    
    Return: gspread.Client autenticado
    """
```

### 7.2 Actualización Incremental del Dashboard (Servidor Web)

**Job Independiente:** `sheets_incremental_job.py`

**NOTA:** Este job se ejecuta DENTRO del servidor web, cada 1 minuto.one (`renovacion_standalone.py`)

**Características:**
- **Proceso Independiente:** Se ejecuta como servicio separado
- **Intervalo:** Cada 8 minutos
- **PID File:** `renovacion_service.pid`
- **Logs:** `renovacion_standalone.log` (rotación 5MB, 2 backups)

**Ciclo de Renovación:**

```
┌────────────────────────────────────────────────────────────────┐
│                    INICIO: Cada 8 minutos                       │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  DESCARGA 1: FLUJO (Hoy)                                        │
│  - Desde HOY hasta HOY                                          │
│  - Guardar: renovacion_automatica/flujo_cache.csv               │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  DESCARGA 2: FLUJO (2 meses atrás)                             │
│  - Desde hace 2 meses hasta HOY                                 │
│  - Para análisis histórico                                      │
│  - Guardar: renovacion_reportes/flujo/REPORTE_FLUJO_*.xls       │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  DESCARGA 3: UBICACIÓN                                          │
│  - Snapshot actual                                              │
│  - Guardar: renovacion_automatica/ubicacion_cache.csv           │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  MERGE: Ubicación + Planificación                               │
│  - Leer sheet de planificación                                  │
│  - Buscar VINs (primeros 17 caracteres)                         │
│  - Reemplazar CONCESIONARIO y OBSERVACIONES                     │
│  - Sobrescribir archivo de ubicación                            │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  DESCARGA 4: PINTURA                                            │
│  - Desde día 1 del mes anterior hasta HOY                       │
│  - Guardar: renovacion_reportes/pintura/REPORTE_PINTURA_*.xls   │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  DESCARGA 5: REPUESTOS                                          │
│  - Desde día 1 del mes anterior hasta HOY                       │
│  - Guardar: renovacion_reportes/repuestos/REPORTE_*.xls         │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  PROCESAMIENTO: Generar CSVs de Planificados y Despachos       │
│  - Extraer planificados desde ubicación                         │
│  - Extraer despachos desde flujo histórico                      │
│  - Guardar: planificados_cache.csv, despachos_cache.csv         │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  GOOGLE SHEETS: Subir a Sheets Renovación                      │
│  - Sheet ID: SPREADSHEET_ID_REPROCESOS                          │
│  - Tabs: FLUJO, UBICACION, PINTURA, REPUESTOS                   │
│  - Formato: Tabla completa desde A1                             │
│  - Headers + Datos                                              │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  SINCRONIZACIÓN: Stock y Entregas                               │
│  - upload_ubicacion_to_stock()                                  │
│  - update_entregas_vari()                                       │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  LOG: Registrar en renovacion_logs                              │
│  - Timestamp, tipo, éxito, error                                │
│  - Actualizar last_run, last_success en renovacion_config       │
└────────────────────────────────────────────────────────────────┘
```

### 6.2 Lógica de Merge Ubicación + Planificación

```python
def _merge_ubicacion_with_planificados(ubicacion_path, tz):
    """
    Merge quirúrgico que preserva integridad de datos.
    
    PASO 1: LEER ARCHIVOS
    - ubicacion_path: Archivo temporal de ubicación
    - PLANIFICACION_SHEET_URL: Sheet de planificación
    
    PASO 2: NORMALIZAR COLUMNAS
    - Buscar VIN, CONCESIONARIO, OBSERVACIONES
    - Case-insensitive, sin tildes
    
    PASO 3: CREAR DICCIONARIO DE PLANIFICADOS
    - Clave: VIN (17 caracteres, estándar)
    - Valor: (CONCESIONARIO, OBSERVACIONES)
    - Ejemplo:
      {
        "8LBVZA4F5SE02558": ("AUTOLAND S.A.", "Urgente - Cliente VIP"),
        "8LBVZA4F5SE02559": ("MITSUI AUTO", "Pendiente accesorios"),
      }
    
    PASO 4: APLICAR MERGE
    - Para cada fila de ubicación:
      1. Extraer VIN (primeros 17 caracteres)
      2. Buscar en diccionario
      3. Si existe:
         - Reemplazar CONCESIONARIO
         - Reemplazar OBSERVACIONES
      4. Si no existe:
         - Mantener valores originales
    
    PASO 5: SOBRESCRIBIR ARCHIVO
    - Guardar DataFrame modificado en mismo path
    - Preservar formato Excel
    
    CASOS ESPECIALES:
    - VIN con sufijos: Se usa solo los primeros 17 caracteres
    - Columnas faltantes: Se ignoran (no se reemplazan)
    - Valores vacíos: Se reemplazan con string vacío ""
    
    Return: Path del archivo modificado (mismo que entrada)
    """
```

---

## 7. SISTEMA DE VALIDACIÓN DE PAÑOS

### 7.1 Servicio de Validación (`app/src/validacion/validacion_service.py`)

**Propósito:** Detectar vehículos sin validación de paños en zona PDI y enviar alertas

**Flujo de Validación:**

```
┌────────────────────────────────────────────────────────────────┐
│                    INICIO: Horario Programado                   │
│                        (Ej: 09:00, 15:00)                      │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  OBTENER ARCHIVOS                                               │
│  - Último reporte de ubicación                                  │
│  - Último reporte de pintura                                    │
│  - Sheet de solicitados                                         │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  FILTRAR CARROS EN ESPERA PDI                                   │
│  - PROCESO contiene "ESP." y "PDI"                              │
│  - Ejemplos: "ESP. PDI", "ESPERA PDI"                           │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  BUSCAR PAÑOS DE CADA CARRO                                     │
│  - Cruzar VINs con reporte de pintura                           │
│  - Verificar estado de paños:                                   │
│    • PENDIENTE: Esperando validación                            │
│    • VALIDADO: Ya validado                                      │
│    • REPROCESO: Requiere repintar                               │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  IDENTIFICAR SIN VALIDAR                                        │
│  - Carros con paños PENDIENTES o sin registro                   │
│  - Excluir VINs en lista de exclusión                           │
│  - Calcular días en espera PDI                                  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  CLASIFICAR POR URGENCIA                                        │
│  - Normal: 0-2 días en espera                                   │
│  - Advertencia: 3-5 días                                        │
│  - Urgente: > 5 días                                            │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  ¿HAY CARROS SIN VALIDAR?                                       │
│  - Si NO: Terminar sin enviar email                             │
│  - Si SÍ: Continuar                                             │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  GENERAR EMAIL DE ALERTA                                        │
│  - HTML con tabla de carros sin validar                         │
│  - Columnas: VIN, Modelo, Color, Días en Espera, Paños Pend.   │
│  - Códigos de color según urgencia                              │
│  - Ordenar por días (desc)                                      │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  ENVIAR EMAIL                                                   │
│  - Destinatarios: get_enabled_validacion_emails()               │
│  - Asunto: "⚠️ ALERTA: X carros sin validar en ESP. PDI"       │
│  - Usar Gmail API                                               │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  LOG: Registrar en validacion_logs                              │
│  - Timestamp, carros_sin_validar, success, email_sent           │
└────────────────────────────────────────────────────────────────┘
```

### 7.2 Exclusión de VINs

**Tabla:** `validacion_excluded_vins`

**Lógica:**
```python
def apply_exclusions(carros_sin_validar_df):
    """
    Excluye VINs de la lista de alertas.
    
    CASOS DE USO:
    1. Carros en espera prolongada por razones válidas
    2. Carros con validación manual pendiente
    3. Casos especiales que no requieren alerta
    
    PROCESO:
    1. Obtener VINs excluidos habilitados de BD
    2. Normalizar VINs (17 caracteres, mayúsculas)
    3. Filtrar DataFrame:
       - Mantener solo VINs NO excluidos
    4. Log de VINs excluidos encontrados
    
    Return: DataFrame filtrado
    """
```

---

## 8. INTEGRACIÓN CON GOOGLE SHEETS

### 8.1 Cliente de Google Sheets (`app/src/utils/sheets_service.py`)

**Autenticación:**
```python
def get_client(credentials_file="sa.json"):
    """
    Autenticación con Service Account.
    
    CREDENCIALES:
    - Archivo: sa.json (Service Account JSON)
    - Scope: spreadsheets.google.com, drive
    - Librería: gspread + oauth2client
    
    PERMISOS REQUERIDOS:
    - Leer y escribir en spreadsheets compartidos
    - Service Account debe tener acceso (compartir sheet con email SA)
    
    Return: gspread.Client autenticado
    """
```

### 8.2 Actualización Incremental del Dashboard

**Job Independiente:** `sheets_incremental_job.py`

**Flujo:**

```
┌────────────────────────────────────────────────────────────────┐
│              TRIGGER: Cada 1 minuto (APScheduler)               │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  ¿CICLO ACTIVO?                                                 │
│  - Si NO: Esperar nuevas métricas del flujo principal           │
│  - Si SÍ: Continuar                                             │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  OBTENER MÉTRICAS DEL CACHE                                     │
│  - Verificar que no sean muy antiguas (< 2 horas)               │
│  - Si antiguas: Pausar ciclo                                    │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  ACTUALIZAR TODAS LAS TABLAS (Batch)                            │
│  - Tabla 1: Bloque 1 (Resumen + Paños)                          │
│  - Tabla 2: Cortes por Hora                                     │
│  - Tabla 3: Planificación                                       │
│  - Tabla 4: Despachos y Entregas                                │
│  - Tabla 5: Productividad                                       │
│  - Usar batchUpdate para eficiencia (1 request)                 │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  PAUSAR CICLO                                                   │
│  - cycle_active = False                                         │
│  - Esperar que flujo principal genere nuevas métricas           │
└────────────────────────────────────────────────────────────────┘
```

**Formato de Tablas en Sheets:**

```
Sheet: DASHBOARD
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

FILA 1-2: Header
◈ Bloque 1: Resumen + Paños
Última actualización: 2026-01-30 16:30:45

FILAS 3-15: Datos del Bloque 1
┌────────────────┬─────────┬─────────┬─────────┐
│   Métrica      │  Valor  │  Meta   │  Status │
├────────────────┼─────────┼─────────┼─────────┤
│ Plan. Hoy      │   25    │   25    │   ✓     │
│ Term. Hoy      │   23    │   25    │   92%   │
│ Cumplimiento   │   92%   │  100%   │   ⚠     │
└────────────────┴─────────┴─────────┴─────────┘

FILA 16: Separador
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

FILA 17-18: Header
◈ Producción por Corte
Última actualización: 2026-01-30 16:30:45

... (similar para cada tabla)
```

---

## 8. SISTEMA DE NOTIFICACIONES (Servidor Web)

### 8.1 Servicio de Email Gmail (`email_service_gmail.py`)

**Autenticación:**

```python
def authenticate_gmail(allow_interactive=False):
    """
    Autenticación con Gmail API usando OAuth2.
    
    FLUJO INICIAL (Primera vez):
    1. Leer credentials.json (OAuth2 Client ID)
    2. Abrir navegador para autorización
    3. Usuario autoriza aplicación
    4. Obtener token de acceso y refresh token
    5. Guardar en token.json
    
    FLUJO SUBSECUENTE:
    1. Leer token.json
    2. Si token válido: Usar directamente
    3. Si token expirado:
       - Usar refresh token para renovar
       - Guardar nuevo token en token.json
    4. Si refresh falla:
       - Lanzar excepción (requiere re-autorización)
       - NO bloquear servidor (allow_interactive=False)
    
    SCOPES:
    - https://www.googleapis.com/auth/gmail.send
    - Solo envío (no lectura de emails)
    
    Return: Gmail service object
    """
```

**Envío de Dashboard:**

```python
def send_dashboard_email(html_path):
    """
    Envía dashboard por email usando Gmail API.
    
    PREPARACIÓN:
    1. Leer archivo HTML del dashboard
    2. Obtener destinatarios habilitados de BD
    3. Generar asunto dinámico:
       "Dashboard SUM Vehículos - DD/MM/YYYY HH:MM"
    
    DETECCIÓN DE TIPO DE EMAIL:
    - TODOS usan Outlook Classic (get_email_type())
    - HTML optimizado para Outlook Desktop
    - Tablas HTML básicas
    - Estilos inline
    
    CONSTRUCCIÓN DE EMAIL:
    1. Crear MIMEMultipart
    2. Headers:
       - From: cuenta Gmail autenticada
       - To: destinatario actual
       - Subject: asunto dinámico
    3. Body:
       - MIMEText(html, "html", "utf-8")
       - Content-Type: text/html
    
    ENVÍO INDIVIDUAL:
    - Para cada destinatario:
      1. Crear email individual (no CC/BCC)
      2. Encode base64 URL-safe
      3. gmail.users().messages().send()
      4. Log resultado (éxito/fallo)
    
    MANEJO DE ERRORES:
    - HttpError 401: Token expirado (re-autenticar)
    - HttpError 429: Rate limit (retry con backoff)
    - Otros errores: Log y continuar con siguiente destinatario
    
    Return:
    {
        "success": True/False,
        "total_sent": int,
        "total_failed": int,
        "errors": [lista de errores]
    }
    """
```

**Envío de Validación:**

Similar a dashboard pero con:
- Asunto: "⚠️ ALERTA: X carros sin validar en ESP. PDI"
- Destinatarios: `get_enabled_validacion_emails()`
- HTML: Tabla de carros sin validar con códigos de color

### 8.2 Optimización para Outlook

**Desafíos de Outlook Classic:**
1. Motor de renderizado: Microsoft Word (no Webkit/Gecko)
2. No soporta CSS moderno (Grid, Flexbox)
3. No soporta JavaScript, SVG, Canvas
4. Interpretación inconsistente de CSS

**Soluciones Implementadas:**

```html
<!-- 1. Tablas HTML en lugar de divs -->
<table width="800" cellpadding="10" cellspacing="0">
  <tr>
    <td bgcolor="#4287f5" style="color: white; padding: 10px;">
      <h2 style="margin: 0;">TÍTULO</h2>
    </td>
  </tr>
</table>

<!-- 2. Estilos inline (no <style> en <head>) -->
<td style="background-color: #B8E0CD; padding: 8px; text-align: center;">
  Contenido
</td>

<!-- 3. Atributos HTML (bgcolor, width, etc.) -->
<table width="100%" bgcolor="#F2F2F2">
  ...
</table>

<!-- 4. Fuentes web-safe -->
<body style="font-family: Arial, sans-serif; margin: 0; padding: 0;">

<!-- 5. Evitar posicionamiento absoluto/fixed -->
<!-- Todo es flujo normal de documento -->

<!-- 6. Espaciado con celdas vacías -->
<tr><td height="20"></td></tr>  <!-- Espacio vertical -->
```

---

# BLOQUE 2: SERVICIO STANDALONE DE RENOVACIÓN

## 9. RENOVACIÓN STANDALONE - VISIÓN GENERAL

### Propósito
**Servicio independiente** que se ejecuta en un proceso separado del servidor web. Descarga reportes de eSUM cada 8 minutos (Flujo histórico, Ubicación, Pintura, Repuestos), los procesa y los sube a múltiples Google Sheets para análisis y AppSheet.

### Características Principales
- **Proceso Completamente Independiente:** NO depende del servidor FastAPI
- **Intervalo Fijo:** Cada 8 minutos, sin importar horarios
- **Reportes Históricos:** Descarga flujo de 2 meses atrás para análisis
- **Múltiples Sheets:** Actualiza 3 sheets diferentes (Reprocesos, Stock, Entregas)
- **Merge de Datos:** Enriquece ubicación con datos de planificación
- **PID Control:** Archivo PID para gestión del servicio

### Arquitectura Standalone
```
┌─────────────────────────────────────────────────────────────┐
│            SERVICIO STANDALONE (Renovación)                  │
│                   (Proceso Independiente)                     │
│                                                               │
│  ┌──────────────┐                         ┌──────────────┐  │
│  │  renovacion_ │                         │   eSUM API   │  │
│  │  standalone  │────────────────────────▶│  (Requests)  │  │
│  │    .py       │                         └──────────────┘  │
│  └──────────────┘                                │           │
│         │                                        │           │
│         │ Cada 8 minutos                        ▼           │
│         │                              ┌──────────────────┐ │
│         ▼                              │   DESCARGAS:     │ │
│  ┌──────────────┐                      │ • Flujo (HOY)    │ │
│  │  PID File    │                      │ • Flujo (2M)     │ │
│  │renovacion_   │                      │ • Ubicación      │ │
│  │service.pid   │                      │ • Pintura (1M)   │ │
│  └──────────────┘                      │ • Repuestos (1M) │ │
│                                        └──────────────────┘ │
│         │                                        │           │
│         ▼                                        ▼           │
│  ┌──────────────┐                      ┌──────────────────┐ │
│  │  Log File    │                      │  PROCESAMIENTO:  │ │
│  │renovacion_   │                      │ • Merge Planif   │ │
│  │standalone.log│                      │ • Gen CSVs Cache │ │
│  │  (5MB, rot)  │                      │ • Planificados   │ │
│  └──────────────┘                      │ • Despachos      │ │
│                                        └──────────────────┘ │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
                    ┌──────────────────────┐
                    │   GOOGLE SHEETS:     │
                    │ • Reprocesos (4 tabs)│
                    │ • Stock (Ubicación)  │
                    │ • Entregas VARI      │
                    └──────────────────────┘
```

### Diferencias con el Servidor Web

| Aspecto | Servidor Web (FastAPI) | Renovación Standalone |
|---------|------------------------|----------------------|
| **Ejecución** | Servidor web activo 24/7 | Script independiente 24/7 |
| **Intervalo** | Horarios programados (ej: 07:55, 10:55) | Cada 8 minutos fijos |
| **Reportes** | Flujo HOY, Ubicación, Pintura mes actual | Flujo 2M atrás, Ubicación, Pintura 1M, Repuestos 1M |
| **Dashboard** | Genera HTML y envía email | NO genera dashboard |
| **Google Sheets** | Sheet principal (incremental) | 3 sheets: Reprocesos, Stock, Entregas |
| **Dependencias** | APScheduler dentro de FastAPI | Loop infinito propio |
| **Control** | API REST (`/api/schedules`) | Archivo PID + scripts .bat |
| **Logs** | Integrado en logs del servidor | `renovacion_standalone.log` separado |

### Ejecución del Servicio

```bash
# Iniciar (Windows)
python renovacion_standalone.py          # Con consola
pythonw renovacion_standalone.py         # Sin consola (background)

# Scripts de control (Windows)
renovacion_start.bat    # Inicia (mata proceso anterior si existe)
renovacion_stop.bat     # Detiene el servicio
renovacion_logs.bat     # Ver logs en tiempo real

# Archivos de control
renovacion_service.pid  # Contiene PID del proceso en ejecución
renovacion_standalone.log  # Log principal (5MB max, 2 backups)
```

### Configuración

```bash
# .env variables
RENOVACION_INTERVAL_MINUTES=8  # Intervalo entre ciclos (default: 8)
TZ=America/Lima                 # Zona horaria
LOG_LEVEL=INFO                  # Nivel de logging
```

---

## 10. CICLO DE RENOVACIÓN AUTOMÁTICA

### 10.1 Flujo Completo del Ciclo

```
┌────────────────────────────────────────────────────────────────┐
│                    INICIO: Cada 8 minutos                       │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  VERIFICACIÓN: ¿Hay proceso en ejecución?                      │
│  - Consulta tabla automation_status                             │
│  - Si está corriendo: ABORTAR (prevenir concurrencia)          │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  DESCARGA 1: FLUJO (Hoy)                                        │
│  - Fecha: Desde HOY hasta HOY                                   │
│  - Taller: 3 (VARI OVALO)                                       │
│  - Guardar CSV: renovacion_automatica/flujo_cache.csv           │
│  - Uso: Cache rápido para consultas                             │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  DESCARGA 2: FLUJO (2 meses atrás)                             │
│  - Fecha: Desde hace 2 meses hasta HOY                          │
│  - Para: Análisis histórico, despachos                          │
│  - Guardar: renovacion_reportes/flujo/REPORTE_FLUJO_*.xls       │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  DESCARGA 3: UBICACIÓN                                          │
│  - Snapshot actual del taller                                   │
│  - Guardar CSV: renovacion_automatica/ubicacion_cache.csv       │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  MERGE: Ubicación + Planificación                               │
│  - Leer sheet de planificación (PLANIFICACION_SHEET_URL)       │
│  - Para cada VIN (17 chars):                                    │
│    • Buscar en planificación                                    │
│    • Reemplazar CONCESIONARIO si existe                         │
│    • Reemplazar OBSERVACIONES si existe                         │
│  - Sobrescribir archivo ubicacion_cache.csv                     │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  DESCARGA 4: PINTURA                                            │
│  - Fecha: Desde día 1 del mes anterior hasta HOY                │
│  - months_back=1 (configurable)                                 │
│  - Guardar: renovacion_reportes/pintura/REPORTE_PINTURA_*.xls   │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  DESCARGA 5: REPUESTOS                                          │
│  - Fecha: Desde día 1 del mes anterior hasta HOY                │
│  - Taller: 0 (TODOS), Inventario: 0 (TODOS)                    │
│  - Guardar: renovacion_reportes/repuestos/REPORTE_*.xls         │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  PROCESAMIENTO: Generar CSVs Derivados                         │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ 1. PLANIFICADOS_CACHE.CSV                                │  │
│  │    - Extraer de ubicacion_cache.csv                      │  │
│  │    - Filtrar carros con FECHA_PLANIFICADA != NULL        │  │
│  │    - Columnas: VIN, CONCESIONARIO, FECHA_PLANIFICADA     │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ 2. DESPACHOS_CACHE.CSV                                   │  │
│  │    - Extraer de flujo histórico (2 meses)                │  │
│  │    - Buscar transiciones a estado "DESPACHADO"           │  │
│  │    - Columnas: VIN, FECHA_DESPACHO, CONCESIONARIO        │  │
│  └──────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  GOOGLE SHEETS: Subir a Sheet de Reprocesos                    │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ Sheet ID: 1Gc68Jsqag-wK6xaV_KB98Ax5rHo5c2nLuzCmDsZRsIc  │  │
│  │                                                          │  │
│  │ TAB 1: FLUJO                                             │  │
│  │  - Clear sheet completo                                  │  │
│  │  - Escribir headers (fila 1)                             │  │
│  │  - Escribir datos de flujo cache (desde fila 2)          │  │
│  │                                                          │  │
│  │ TAB 2: UBICACION                                         │  │
│  │  - Clear sheet completo                                  │  │
│  │  - Escribir headers                                      │  │
│  │  - Escribir datos mergeados con planificación            │  │
│  │                                                          │  │
│  │ TAB 3: PINTURA                                           │  │
│  │  - Clear sheet completo                                  │  │
│  │  - Escribir headers                                      │  │
│  │  - Escribir datos de pintura (último mes)                │  │
│  │                                                          │  │
│  │ TAB 4: REPUESTOS                                         │  │
│  │  - Clear sheet completo                                  │  │
│  │  - Escribir headers                                      │  │
│  │  - Escribir datos de repuestos (último mes)              │  │
│  └──────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  SINCRONIZACIÓN 1: Stock (upload_ubicacion_to_stock)           │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ Sheet ID: 17SwdRJCZpzKapM1TstuR9rtz-ZrgYa4vTQ5p0yfDxgU  │  │
│  │                                                          │  │
│  │ 1. Actualizar ADMIN tab:                                 │  │
│  │    - B2 = "FORCED_RUNNING"                               │  │
│  │    - B3 = timestamp (último intento)                     │  │
│  │                                                          │  │
│  │ 2. Preparar datos de ubicación:                          │  │
│  │    - Seleccionar solo 8 columnas específicas             │  │
│  │    - Sin headers (solo datos)                            │  │
│  │                                                          │  │
│  │ 3. Tab UBICACION ESUM:                                   │  │
│  │    - Clear desde B2 (columna A queda vacía)              │  │
│  │    - Escribir datos desde B2                             │  │
│  │    - Columnas: VIN, COLOR, FECHA PLAN, INGRESO, DÍAS,   │  │
│  │               MODELO, MARCA, PROCESO                     │  │
│  │                                                          │  │
│  │ 4. Actualizar ADMIN:                                     │  │
│  │    - B2 = "OK"                                           │  │
│  │    - B4 = timestamp (último éxito)                       │  │
│  └──────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  SINCRONIZACIÓN 2: Entregas VARI (update_entregas_vari)        │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ Sheet Origen ID: 17CmqG1qglz2E4n5P9VKQc9R6m5RC4XAqpEA... │  │
│  │ Sheet Destino ID: 1Mw60WyRLuQJk_vyADni6dhdTIM4aAxgz...   │  │
│  │                                                          │  │
│  │ 1. Leer de Sheet Origen (tab "Unidades solicitadas"):   │  │
│  │    - Descargar todos los datos                           │  │
│  │    - Filtrar últimos 3 meses                             │  │
│  │    - Normalizar y limpiar                                │  │
│  │                                                          │  │
│  │ 2. Actualizar ADMIN en Destino:                          │  │
│  │    - B2 = "FORCED_RUNNING"                               │  │
│  │    - B3 = timestamp                                      │  │
│  │                                                          │  │
│  │ 3. COOLDOWN: Esperar 60 segundos                         │  │
│  │    (Prevenir rate limit de Google API)                   │  │
│  │                                                          │  │
│  │ 4. Tab ENTREGAS_VARI_AUTO en Destino:                    │  │
│  │    - Clear sheet completo                                │  │
│  │    - Escribir headers (fila 1)                           │  │
│  │    - Escribir datos filtrados (desde fila 2)             │  │
│  │                                                          │  │
│  │ 5. Actualizar ADMIN:                                     │  │
│  │    - B2 = "OK"                                           │  │
│  │    - B4 = timestamp (éxito)                              │  │
│  │    - B5 = total registros procesados                     │  │
│  └──────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  LOG: Registrar en BD                                           │
│  - Tabla: renovacion_logs                                       │
│  - Campos: ts, kind, success, error, filename                   │
│  - Actualizar: renovacion_config.last_run, last_success         │
└────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌────────────────────────────────────────────────────────────────┐
│  ESPERAR: 8 minutos → Volver a INICIO                           │
└────────────────────────────────────────────────────────────────┘
```

### 10.2 Lógica de Merge Ubicación + Planificación

```python
def _merge_ubicacion_with_planificados(ubicacion_path, tz):
    """
    Merge quirúrgico que preserva integridad de datos.
    
    OBJETIVO:
    Enriquecer el reporte de ubicación con datos de planificación
    (CONCESIONARIO y OBSERVACIONES) para tener información completa.
    
    PASO 1: LEER ARCHIVOS
    - ubicacion_path: CSV temporal de ubicación
    - PLANIFICACION_SHEET_URL: Sheet de Google con planificación
    
    PASO 2: NORMALIZAR COLUMNAS
    - Buscar VIN, CONCESIONARIO, OBSERVACIONES
    - Case-insensitive, sin tildes (función norm())
    
    PASO 3: CREAR DICCIONARIO DE PLANIFICADOS
    - Clave: VIN (primeros 17 caracteres, estándar)
    - Valor: tupla (CONCESIONARIO, OBSERVACIONES)
    - Ejemplo:
      {
        "8LBVZA4F5SE02558": ("AUTOLAND S.A.", "Urgente - Cliente VIP"),
        "8LBVZA4F5SE02559": ("MITSUI AUTO", "Pendiente accesorios"),
      }
    
    PASO 4: APLICAR MERGE
    - Para cada fila de ubicación:
      1. Extraer VIN (primeros 17 caracteres)
      2. Normalizar VIN (mayúsculas, sin espacios)
      3. Buscar en diccionario de planificados
      4. Si existe coincidencia:
         a. Reemplazar columna CONCESIONARIO
         b. Reemplazar columna OBSERVACIONES
      5. Si no existe:
         a. Mantener valores originales de eSUM
    
    PASO 5: SOBRESCRIBIR ARCHIVO
    - Guardar DataFrame modificado en mismo path
    - Preservar formato CSV
    - Log de VINs procesados
    
    CASOS ESPECIALES:
    - VIN con sufijos: Se normalizan a 17 caracteres
      * "8LBVZA4F5SE025580-1" → "8LBVZA4F5SE02558"
    - Columnas faltantes: Se ignoran (no causan error)
    - Valores vacíos: Se reemplazan con string vacío ""
    - VINs no encontrados: Se mantienen datos originales
    
    EJEMPLO PRÁCTICO:
    
    ANTES DEL MERGE (ubicacion.csv):
    VIN,MODELO,CONCESIONARIO,OBSERVACIONES
    8LBVZA4F5SE025580,YARIS,DERCO,"Esperando PDI"
    
    PLANIFICACIÓN (Google Sheet):
    VIN,CONCESIONARIO,OBSERVACIONES
    8LBVZA4F5SE02558,AUTOLAND S.A.,"Urgente - VIP"
    
    DESPUÉS DEL MERGE (ubicacion.csv):
    VIN,MODELO,CONCESIONARIO,OBSERVACIONES
    8LBVZA4F5SE025580,YARIS,AUTOLAND S.A.,"Urgente - VIP"
    
    Return: Path del archivo modificado (mismo que entrada)
    """
```

### 10.3 Generación de CSVs de Cache

#### A. Planificados Cache

```python
def generate_planificados_cache(ubicacion_df):
    """
    Extrae carros planificados desde ubicación.
    
    FILTRO:
    - Carros con FECHA_PLANIFICADA != NULL y != ""
    
    COLUMNAS:
    - VIN (17 caracteres)
    - CONCESIONARIO (ya mergeado)
    - FECHA_PLANIFICADA
    - OBSERVACIONES (ya mergeadas)
    
    OUTPUT:
    - downloads/renovacion_automatica/planificados_cache.csv
    
    USO:
    - Dashboard para calcular planificados del día
    - Análisis de cumplimiento
    """
```

#### B. Despachos Cache

```python
def generate_despachos_cache(flujo_historico_df):
    """
    Extrae despachos desde flujo histórico.
    
    LÓGICA:
    1. Buscar carros en estado "DESPACHADO" o "ENTREGADO"
    2. Extraer fecha de transición a ese estado
    3. Identificar concesionario de destino
    
    COLUMNAS:
    - VIN
    - FECHA_DESPACHO
    - CONCESIONARIO
    - FECHA_INGRESO (para cálculo de días)
    
    OUTPUT:
    - downloads/renovacion_automatica/despachos_cache.csv
    
    USO:
    - Métricas de dashboard (despachos del día)
    - Análisis de entregas
    """
```

---

## 11. INTEGRACIÓN CON GOOGLE SHEETS - RENOVACIÓN

### 11.1 Sheet de Reprocesos (AppSheet)

**Sheet ID:** `1Gc68Jsqag-wK6xaV_KB98Ax5rHo5c2nLuzCmDsZRsIc`  
**URL:** https://docs.google.com/spreadsheets/d/1Gc68Jsqag-wK6xaV_KB98Ax5rHo5c2nLuzCmDsZRsIc/edit

**Propósito:** Alimentar aplicación AppSheet con datos actualizados cada 8 minutos

**Tabs y Estructura:**

1. **TAB: FLUJO**

1. **TAB: FLUJO**
   - **Headers:** Fila 1
   - **Datos:** Desde fila 2
   - **Fuente:** flujo_cache.csv (solo HOY)
   - **Actualización:** Clear completo + Write
   - **Columnas:** VIN, PROCESO, FECHA_INGRESO, DÍAS, MODELO, MARCA, etc.

2. **TAB: UBICACION**
   - **Headers:** Fila 1
   - **Datos:** Desde fila 2
   - **Fuente:** ubicacion_cache.csv (mergeada con planificación)
   - **Actualización:** Clear completo + Write
   - **Columnas Enriquecidas:**
     - VIN, PROCESO, UBICACION
     - CONCESIONARIO ← de planificación (si existe)
     - OBSERVACIONES ← de planificación (si existe)
     - FECHA_PLANIFICADA, DÍAS_TRANSCURRIDOS

3. **TAB: PINTURA**
   - **Headers:** Fila 1
   - **Datos:** Desde fila 2
   - **Fuente:** Último reporte de pintura (1 mes atrás)
   - **Actualización:** Clear completo + Write
   - **Columnas:** VIN, PAÑO, ESTADO, FECHA_PINTURA, FECHA_VALIDACION, DEFECTOS

4. **TAB: REPUESTOS**
   - **Headers:** Fila 1
   - **Datos:** Desde fila 2
   - **Fuente:** Último reporte de repuestos (1 mes atrás)
   - **Actualización:** Clear completo + Write
   - **Columnas:** VIN, FECHA_PEDIDO, REPUESTO, ESTADO, PROVEEDOR

**Método de Actualización:**
```python
# Para cada tab:
1. Clear sheet completo (A1:Z10000)
2. Leer CSV correspondiente
3. Convertir a lista de listas
4. Batch update:
   - Fila 1: Headers
   - Fila 2+: Datos
5. Log de filas escritas
```

---

## 12. SISTEMA DE ENTREGAS Y STOCK (Renovación Standalone)

### 12.1 Sincronización de Stock (`app/src/renovacion/stock_entregas_service.py`)

**Función:** `upload_ubicacion_to_stock()`

```python
def upload_ubicacion_to_stock(ubicacion_path, tz):
    """
    Sube ubicación al sheet de Stock para análisis externo.
    
    PREPARACIÓN DE DATOS:
    1. Leer archivo ubicacion_cache.csv
    2. Recuperar headers (función recover_header)
    3. Seleccionar SOLO 8 columnas en orden específico:
       - VIN
       - COLOR
       - FECHA PLANIFICADA
       - FECHA DE INGRESO A FLUJO
       - DÍAS TRANSCURRIDOS
       - MODELO
       - MARCA
       - PROCESO
    4. Convertir a lista de listas (sin headers)
    
    ACTUALIZACIÓN EN GOOGLE SHEET:
    Sheet ID: 17SwdRJCZpzKapM1TstuR9rtz-ZrgYa4vTQ5p0yfDxgU
    URL: https://docs.google.com/spreadsheets/d/17SwdRJCZpzKapM1TstuR9rtz-ZrgYa4vTQ5p0yfDxgU/edit
    
    PASO 1: Actualizar Health Status
    - Tab ADMIN, celda B2 = "FORCED_RUNNING"
    - Tab ADMIN, celda B3 = timestamp (último intento)
    
    PASO 2: Limpiar Datos Antiguos
    - Tab UBICACION ESUM
    - Rango: B2:I (columna A queda vacía para fórmulas)
    - Clear usando batchUpdate
    
    PASO 3: Escribir Nuevos Datos
    - Tab UBICACION ESUM
    - Inicio: B2 (celda)
    - Método: batchUpdate con updateCells
    - Sin headers (solo datos puros)
    - Máximo: 30,000 filas
    
    PASO 4: Actualizar Success Status
    - Tab ADMIN, celda B2 = "OK"
    - Tab ADMIN, celda B4 = timestamp (último éxito)
    
    ESTRUCTURA EN SHEET:
    ```
    [A][B][C][D][E][F][G][H][I]
    1 | (vacío para fórmulas) - se preserva
    2 |VIN|COLOR|FECHA_PLAN|INGRESO|DÍAS|MODELO|MARCA|PROCESO
    3 |8LB...|ROJO|2026-02-01|2026-01-15|15|YARIS|TOYOTA|PDI
    ...
    ```
    
    MANEJO DE ERRORES:
    - Si falla: Health queda en "FORCED_RUNNING"
    - Log detallado de cada paso
    - NO aborta renovación (continue)
    - Return False si falla
    
    LÍMITES:
    - Si datos > 30,000 filas: Truncar y warning
    - Columnas fijas: Solo 8 (B a I)
    
    Return: True si exitoso, False si falló
    """
```

### 12.2 Actualización de Entregas VARI

**Función:** `update_entregas_vari()`

```python
def update_entregas_vari():
    """
    Sincroniza entregas desde sheet origen a destino.
    
    DESCARGA DESDE SHEET ORIGEN:
    Sheet ID: 17CmqG1qglz2E4n5P9VKQc9R6m5RC4XAqpEAoeLpaLXg
    URL: https://docs.google.com/spreadsheets/d/17CmqG1qglz2E4n5P9VKQc9R6m5RC4XAqpEAoeLpaLXg/edit
    Tab: "Unidades solicitadas"
    
    1. Conectar con Service Account
    2. Abrir worksheet
    3. Leer todos los datos (get_all_values)
    4. Convertir a DataFrame
    
    FILTRAR POR FECHA:
    1. Buscar columna de fecha (variantes):
       - "FECHA", "FECHA SOLICITUD", "FECHA PEDIDO", "FECHA DE SOLICITUD"
    2. Parsear cada valor de fecha (formatos múltiples):
       - DD/MM/YYYY
       - YYYY-MM-DD
       - DD/MM/YYYY HH:MM
    3. Calcular fecha límite:
       - fecha_limite = HOY - 3 meses (ENTREGAS_MESES_ATRAS)
    4. Filtrar: registros con fecha >= fecha_limite
    
    NORMALIZAR DATOS:
    1. Limpiar valores nulos → ""
    2. Convertir todo a string
    3. Eliminar duplicados por VIN (keep='first')
    4. Ordenar por fecha descendente (más recientes primero)
    
    ACTUALIZACIÓN EN SHEET DESTINO:
    Sheet ID: 1Mw60WyRLuQJk_vyADni6dhdTIM4aAxgzuXcfREixgaU
    URL: https://docs.google.com/spreadsheets/d/1Mw60WyRLuQJk_vyADni6dhdTIM4aAxgzuXcfREixgaU/edit
    
    PASO 1: Actualizar ADMIN
    - Tab ADMIN
    - B2 = "FORCED_RUNNING"
    - B3 = timestamp (último intento)
    
    PASO 2: COOLDOWN (CRÍTICO)
    - time.sleep(60)  # 60 segundos
    - Razón: Prevenir error 429 (Too Many Requests)
    - Google Sheets API: 60 write requests/min máximo
    
    PASO 3: Limpiar Sheet Destino
    - Tab: ENTREGAS_VARI_AUTO
    - Clear todo (A1:Z10000)
    
    PASO 4: Escribir Headers
    - Fila 1: Headers del DataFrame
    - update('A1', [headers])
    
    PASO 5: Escribir Datos
    - Desde fila 2 (A2)
    - Batch update con datos filtrados
    - update('A2', data_values)
    
    PASO 6: Actualizar ADMIN (Éxito)
    - B2 = "OK"
    - B4 = timestamp (último éxito)
    - B5 = cantidad de registros procesados
    
    MANEJO DE ERRORES:
    - Múltiples try/except por cada paso
    - Si falla descarga: Log y return False
    - Si falla filtrado: Log y return False
    - Si falla escritura: Health queda "FORCED_RUNNING"
    - NO aborta renovación completa
    
    Return: True si exitoso, False si falló
    """
```

### 12.3 Cooldown de Google API

**Problema:** Google Sheets API tiene límites estrictos
- **Write requests:** 60 por minuto por proyecto
- **Read requests:** 300 por minuto por proyecto
- **Concurrent requests:** 100 máximo

**Solución Implementada:**

```python
# En .env
ENTREGAS_COOLDOWN_SECONDS=60  # Configurable

# En código (stock_entregas_service.py)
import time

def update_entregas_vari():
    # ... preparar datos ...
    
    # COOLDOWN antes de actualizar destino
    log.info(f"[entregas]  Esperando {ENTREGAS_COOLDOWN_SECONDS}s (cooldown API)...")
    time.sleep(ENTREGAS_COOLDOWN_SECONDS)
    
    # ... proceder con actualización ...
```

**Razón del Cooldown:**

```
Renovación cada 8 minutos:
├─ Stock: 3-5 write requests
├─ Reprocesos: 4 write requests (1 por tab)
└─ Entregas: 2-3 write requests

Total por ciclo: 9-12 requests

SIN cooldown:
- Todos los requests en ~10 segundos
- Posible error 429 si hay otros procesos

CON cooldown de 60s:
- Requests distribuidos en el tiempo
- Stock → espera → Entregas
- Nunca excede 60 requests/min
```

**Estrategias Adicionales:**
1. **Batch Updates:** Múltiples operaciones en 1 request
2. **Exponential Backoff:** En caso de error 429
3. **Health Status:** Monitoreo de sincronización en tabs ADMIN

---

## 13. ROLES Y USUARIOS (Compartidos)

### 13.1 Usuario de eSUM

**Credenciales:**
- **Usuario:** `72444207`
- **Tipo:** Usuario de taller
- **Taller Asignado:** VARI OVALO (ID: 3)
- **Usuario ID:** `303` (para reportes específicos como pintura)

**Permisos:**
- Acceso a reportes de taller
- Descarga de exportaciones (Excel)
- Visualización de datos de:
  - Flujo de trabajo
  - Ubicación de vehículos
  - Paños pintados
  - Pedidos de repuestos

**Limitaciones:**
- Sin permisos de escritura
- Solo lectura de datos propios del taller
- No puede modificar configuración del sistema eSUM

**Uso en:**
- ✅ Servidor Web (cortes programados)
- ✅ Renovación Standalone (cada 8 minutos)

### 13.2 Service Account de Google

**Archivo:** `sa.json`

**Tipo:** Google Cloud Service Account

**Permisos:**
- Google Sheets API: Read + Write
- Google Drive API: Access to shared files

**Sheets Compartidos con SA:**

**Escritura (Ambos Sistemas):**

1. **Dashboard Principal**
   - ID: `15nEl-SJ1K6WqgPZikTLwQVaahTTEErZw_V13aLtBB9E`
   - URL: https://docs.google.com/spreadsheets/d/15nEl-SJ1K6WqgPZikTLwQVaahTTEErZw_V13aLtBB9E/edit
   - Usado por: Servidor Web (incremental)
   
2. **Reprocesos (AppSheet)**
   - ID: `1Gc68Jsqag-wK6xaV_KB98Ax5rHo5c2nLuzCmDsZRsIc`
   - URL: https://docs.google.com/spreadsheets/d/1Gc68Jsqag-wK6xaV_KB98Ax5rHo5c2nLuzCmDsZRsIc/edit
   - Usado por: Renovación Standalone
   
3. **Stock**
   - ID: `17SwdRJCZpzKapM1TstuR9rtz-ZrgYa4vTQ5p0yfDxgU`
   - URL: https://docs.google.com/spreadsheets/d/17SwdRJCZpzKapM1TstuR9rtz-ZrgYa4vTQ5p0yfDxgU/edit
   - Usado por: Renovación Standalone
   
4. **Entregas VARI (Destino)**
   - ID: `1Mw60WyRLuQJk_vyADni6dhdTIM4aAxgzuXcfREixgaU`
   - URL: https://docs.google.com/spreadsheets/d/1Mw60WyRLuQJk_vyADni6dhdTIM4aAxgzuXcfREixgaU/edit
   - Usado por: Renovación Standalone

**Solo Lectura (Ambos Sistemas):**

- **Planificación**
  - ID: `19nEl-SJ1j0-tx7GEYhyM4HCnrIGtox36l5qdTIV83tI2A`
  - URL: https://docs.google.com/spreadsheets/d/19nEl-SJ1j0-tx7GEYhyM4HCnrIGtox36l5qdTIV83tI2A/edit
  
- **Solicitados**
  - ID: `1CyiXHJKoJKLx0l0X2mHYWSeFzff3uIXNy78KQGb5fSQ`
  - URL: https://docs.google.com/spreadsheets/d/1CyiXHJKoJKLx0l0X2mHYWSeFzff3uIXNy78KQGb5fSQ/edit
  
- **Entregas VARI (Origen)**
  - ID: `17CmqG1qglz2E4n5P9VKQc9R6m5RC4XAqpEAoeLpaLXg`
  - URL: https://docs.google.com/spreadsheets/d/17CmqG1qglz2E4n5P9VKQc9R6m5RC4XAqpEAoeLpaLXg/edit

### 13.3 Cuenta Gmail para Envío

**Autenticación:** OAuth2 (User Account, no Service Account)

**Archivos:**
- `credentials.json`: OAuth2 Client ID
- `token.json`: Access + Refresh token

**Scopes:**
- `https://www.googleapis.com/auth/gmail.send`

**Limitaciones:**
- Solo envío de emails
- No lectura ni modificación de emails
- Rate limit: 100 emails/día (cuenta gratuita) o 2000/día (Google Workspace)

**Uso en:**
- ✅ Servidor Web (envío de dashboards y alertas)
- ❌ Renovación Standalone (no envía emails)

### 13.4 Destinatarios de Email

**Tabla:** `email_recipients`

**Destinatarios por Defecto (Dashboard):**
1. diegojavier20010@gmail.com (Diego Pacheco)
2. dpsumvehiculos@gmail.com (Sum Vehiculos)
3. dpacheco@sum.pe (Diego Pacheco SUM)
4. hdiaz@sum.pe (Henry Diaz SUM)
5. myahuarcani@sum.pe (Michael Yahuarcani SUM)
6. fzapana@sum.pe (Fernando Zapana SUM)
7. mrodriguez@sum.pe (Matias Rodriguez SUM)
8. jflores@sum.pe (Jose Flores SUM)

**Gestión:**
- Habilitar/deshabilitar vía API o BD
- Agregar/eliminar destinatarios dinámicamente
- Nombre opcional para personalización

**Destinatarios de Validación:**
- dpacheco@sum.pe
- dpsumvehiculos@gmail.com
- Lista separada en `validacion_emails`

**Uso en:**
- ✅ Servidor Web
- ❌ Renovación Standalone

---

## 14. CONSTRUCCIÓN DE INFORMACIÓN (Compartida)

```python
def upload_ubicacion_to_stock(ubicacion_path, tz):
    """
    Sube ubicación al sheet de Stock.
    
    PREPARACIÓN:
    1. Leer archivo de ubicación
    2. Seleccionar solo columnas específicas (en orden):
       - VIN, COLOR, FECHA PLANIFICADA, FECHA DE INGRESO A FLUJO,
       - DÍAS TRANSCURRIDOS, MODELO, MARCA, PROCESO
    3. Filtrar datos (sin headers)
    
    ACTUALIZACIÓN EN SHEET:
    1. Conectar a Sheet de Stock
    2. Actualizar ADMIN:
       - B2 = "FORCED_RUNNING"
       - B3 = timestamp (último intento)
    3. Limpiar hoja UBICACION ESUM desde B2
    4. Batch Update:
       - Request 1: Clear datos antiguos
       - Request 2: Escribir nuevos datos
    5. Actualizar ADMIN:
       - B2 = "OK"
       - B4 = timestamp (último éxito)
    
    MANEJO DE ERRORES:
    - Si falla: Mantener Health="FORCED_RUNNING"
    - Log detallado de errores
    - Return False (no aborta renovación)
    
    LÍMITES:
    - Máximo 30,000 filas (límite de sheet)
    - Solo primeras 30,000 si hay más
    - Warning en log si se trunca
    
    Return: True si exitoso, False si falló
    """
```

### 9.2 Actualización de Entregas VARI

**Función:** `update_entregas_vari()`

```python
def update_entregas_vari():
    """
    Sincroniza entregas desde sheet origen a destino.
    
    DESCARGA DESDE ORIGEN:
    1. Conectar a Sheet Origen
    2. Leer tab "Unidades solicitadas"
    3. Parsear a DataFrame
    
    FILTRAR POR FECHA:
    1. Buscar columna de fecha (variantes):
       - "FECHA", "FECHA SOLICITUD", "FECHA PEDIDO"
    2. Parsear fechas (formatos múltiples)
    3. Calcular fecha límite = HOY - N meses
    4. Filtrar: solo registros >= fecha límite
    
    NORMALIZAR DATOS:
    1. Limpiar valores nulos → ""
    2. Convertir todo a string
    3. Eliminar duplicados por VIN
    4. Ordenar por fecha (desc)
    
    ACTUALIZACIÓN EN DESTINO:
    1. Conectar a Sheet Destino
    2. Actualizar ADMIN:
       - B2 = "FORCED_RUNNING"
       - B3 = timestamp
    3. COOLDOWN: Esperar 60 segundos
       (Prevenir rate limit de Google API)
    4. Limpiar tab ENTREGAS_VARI_AUTO
    5. Escribir headers (fila 1)
    6. Batch write datos (desde fila 2)
    7. Actualizar ADMIN:
       - B2 = "OK"
       - B4 = timestamp (éxito)
       - B5 = total registros
    
    MANEJO DE ERRORES:
    - Múltiples try/except para cada paso
    - Log detallado de fallos
    - Health status refleja estado real
    - Return False (no aborta renovación)
    
    Return: True si exitoso, False si falló
    """
```

### 9.3 Cooldown de Google API

**Razón:** Prevenir errores 429 (Too Many Requests)

**Implementación:**
```python
ENTREGAS_COOLDOWN_SECONDS = 60  # Configurable via .env

# Antes de actualizar entregas
time.sleep(ENTREGAS_COOLDOWN_SECONDS)
log.info(f"Esperando {ENTREGAS_COOLDOWN_SECONDS}s (cooldown API)...")
```

**Límites de Google Sheets API:**
- **Read requests:** 300/min por proyecto
- **Write requests:** 60/min por proyecto
- **Concurrent requests:** 100

**Estrategia:**
- Batch updates (múltiples operaciones en 1 request)
- Cooldown entre operaciones pesadas
- Retry con exponential backoff en errores 429

---

## 10. SISTEMA DE NOTIFICACIONES

### 10.1 Servicio de Email Gmail (`email_service_gmail.py`)

**Autenticación:**

```python
def authenticate_gmail(allow_interactive=False):
    """
    Autenticación con Gmail API usando OAuth2.
    
    FLUJO INICIAL (Primera vez):
    1. Leer credentials.json (OAuth2 Client ID)
    2. Abrir navegador para autorización
    3. Usuario autoriza aplicación
    4. Obtener token de acceso y refresh token
    5. Guardar en token.json
    
    FLUJO SUBSECUENTE:
    1. Leer token.json
    2. Si token válido: Usar directamente
    3. Si token expirado:
       - Usar refresh token para renovar
       - Guardar nuevo token en token.json
    4. Si refresh falla:
       - Lanzar excepción (requiere re-autorización)
       - NO bloquear servidor (allow_interactive=False)
    
    SCOPES:
    - https://www.googleapis.com/auth/gmail.send
    - Solo envío (no lectura de emails)
    
    Return: Gmail service object
    """
```

**Envío de Dashboard:**

```python
def send_dashboard_email(html_path):
    """
    Envía dashboard por email usando Gmail API.
    
    PREPARACIÓN:
    1. Leer archivo HTML del dashboard
    2. Obtener destinatarios habilitados de BD
    3. Generar asunto dinámico:
       "Dashboard SUM Vehículos - DD/MM/YYYY HH:MM"
    
    DETECCIÓN DE TIPO DE EMAIL:
    - TODOS usan Outlook Classic (get_email_type())
    - HTML optimizado para Outlook Desktop
    - Tablas HTML básicas
    - Estilos inline
    
    CONSTRUCCIÓN DE EMAIL:
    1. Crear MIMEMultipart
    2. Headers:
       - From: cuenta Gmail autenticada
       - To: destinatario actual
       - Subject: asunto dinámico
    3. Body:
       - MIMEText(html, "html", "utf-8")
       - Content-Type: text/html
    
    ENVÍO INDIVIDUAL:
    - Para cada destinatario:
      1. Crear email individual (no CC/BCC)
      2. Encode base64 URL-safe
      3. gmail.users().messages().send()
      4. Log resultado (éxito/fallo)
    
    MANEJO DE ERRORES:
    - HttpError 401: Token expirado (re-autenticar)
    - HttpError 429: Rate limit (retry con backoff)
    - Otros errores: Log y continuar con siguiente destinatario
    
    Return:
    {
        "success": True/False,
        "total_sent": int,
        "total_failed": int,
        "errors": [lista de errores]
    }
    """
```

**Envío de Validación:**

Similar a dashboard pero con:
- Asunto: "⚠️ ALERTA: X carros sin validar en ESP. PDI"
- Destinatarios: `get_enabled_validacion_emails()`
- HTML: Tabla de carros sin validar con códigos de color

### 10.2 Optimización para Outlook

**Desafíos de Outlook Classic:**
1. Motor de renderizado: Microsoft Word (no Webkit/Gecko)
2. No soporta CSS moderno (Grid, Flexbox)
3. No soporta JavaScript, SVG, Canvas
4. Interpretación inconsistente de CSS

**Soluciones Implementadas:**

```html
<!-- 1. Tablas HTML en lugar de divs -->
<table width="800" cellpadding="10" cellspacing="0">
  <tr>
    <td bgcolor="#4287f5" style="color: white; padding: 10px;">
      <h2 style="margin: 0;">TÍTULO</h2>
    </td>
  </tr>
</table>

<!-- 2. Estilos inline (no <style> en <head>) -->
<td style="background-color: #B8E0CD; padding: 8px; text-align: center;">
  Contenido
</td>

<!-- 3. Atributos HTML (bgcolor, width, etc.) -->
<table width="100%" bgcolor="#F2F2F2">
  ...
</table>

<!-- 4. Fuentes web-safe -->
<body style="font-family: Arial, sans-serif; margin: 0; padding: 0;">

<!-- 5. Evitar posicionamiento absoluto/fixed -->
<!-- Todo es flujo normal de documento -->

<!-- 6. Espaciado con celdas vacías -->
<tr><td height="20"></td></tr>  <!-- Espacio vertical -->
```

---

## 11. ROLES Y USUARIOS

### 11.1 Usuario de eSUM

**Credenciales:**
- **Usuario:** `72444207`
- **Tipo:** Usuario de taller
- **Taller Asignado:** VARI OVALO (ID: 3)
- **Usuario ID:** `303` (para reportes específicos como pintura)

**Permisos:**
- Acceso a reportes de taller
- Descarga de exportaciones (Excel)
- Visualización de datos de:
  - Flujo de trabajo
  - Ubicación de vehículos
  - Paños pintados
  - Pedidos de repuestos

**Limitaciones:**
- Sin permisos de escritura
- Solo lectura de datos propios del taller
- No puede modificar configuración del sistema eSUM

---

## 14. CONSTRUCCIÓN DE INFORMACIÓN (Compartida)

**Archivo:** `sa.json`

**Tipo:** Google Cloud Service Account

**Permisos:**
- Google Sheets API: Read + Write
- Google Drive API: Access to shared files

**Sheets Compartidos con SA:**
1. Dashboard Principal (15nEl-SJ1K6WqgPZikTLwQVaahTTEErZw_V13aLtBB9E)
2. Reprocesos (1Gc68Jsqag-wK6xaV_KB98Ax5rHo5c2nLuzCmDsZRsIc)
3. Stock (17SwdRJCZpzKapM1TstuR9rtz-ZrgYa4vTQ5p0yfDxgU)
4. Entregas Destino (1Mw60WyRLuQJk_vyADni6dhdTIM4aAxgzuXcfREixgaU)

**Acceso de Solo Lectura:**
- Planificación (19nE1H1j0-tx7GEYhyM4HCnrIGtox36l5qdTIV83tI2A)
- Solicitados (1CyiXHJKoJKLx0l0X2mHYWSeFzff3uIXNy78KQGb5fSQ)
- Entregas Origen (17CmqG1qglz2E4n5P9VKQc9R6m5RC4XAqpEAoeLpaLXg)

### 11.3 Cuenta Gmail para Envío

**Autenticación:** OAuth2 (User Account, no Service Account)

**Archivo:** `credentials.json` (OAuth2 Client ID)

**Token:** `token.json` (Access + Refresh token)

**Scopes:**
- `https://www.googleapis.com/auth/gmail.send`

**Limitaciones:**
- Solo envío de emails
- No lectura ni modificación de emails
- Rate limit: 100 emails/día (cuenta gratuita) o 2000/día (Google Workspace)

### 11.4 Destinatarios de Email

**Tabla:** `email_recipients`

**Destinatarios por Defecto:**
1. diegojavier20010@gmail.com (Diego Pacheco)
2. dpsumvehiculos@gmail.com (Sum Vehiculos)
3. dpacheco@sum.pe (Diego Pacheco SUM)
4. hdiaz@sum.pe (Henry Diaz SUM)
5. myahuarcani@sum.pe (Michael Yahuarcani SUM)
6. fzapana@sum.pe (Fernando Zapana SUM)
7. mrodriguez@sum.pe (Matias Rodriguez SUM)
8. jflores@sum.pe (Jose Flores SUM)

**Gestión:**
- Habilitar/deshabilitar vía API o BD
- Agregar/eliminar destinatarios dinámicamente
- Nombre opcional para personalización

**Destinatarios de Validación:**
- dpacheco@sum.pe
- dpsumvehiculos@gmail.com
- Lista separada en `validacion_emails`

---

## 12. CONSTRUCCIÓN DE INFORMACIÓN

### 12.1 Pipeline de Datos

```
FUENTES EXTERNAS
│
├─ eSUM (Sistema Principal)
│  ├─ Reporte Flujo → Excel
│  ├─ Reporte Ubicación → Excel
│  ├─ Reporte Pintura → Excel
│  └─ Reporte Repuestos → Excel
│
├─ Google Sheets (Externos)
│  ├─ Planificación → CSV
│  ├─ Solicitados → CSV
│  └─ Entregas Origen → CSV
│
           │
           ▼
    ┌──────────────┐
    │   PARSING    │
    │  (Pandas)    │
    └──────────────┘
           │
           ├─ read_any_table() → DataFrame
           ├─ recover_header() → Normalizar columnas
           ├─ parse_date_any() → Convertir fechas
           └─ norm() → Normalizar strings
           │
           ▼
    ┌──────────────┐
    │ ENRIQUECIMIENTO│
    └──────────────┘
           │
           ├─ Merge Ubicación + Planificación
           ├─ Filtrar con Solicitados
           └─ Calcular métricas derivadas
           │
           ▼
    ┌──────────────┐
    │   MÉTRICAS   │
    └──────────────┘
           │
           ├─ Cortes (comparación temporal)
           ├─ Productividad (análisis de tiempos)
           ├─ Estado Actual (snapshot)
           ├─ Planificación (matriz)
           ├─ Pintura (clasificación)
           ├─ Despachos (conteo)
           └─ Entregas (agrupación)
           │
           ▼
    ┌──────────────┐
    │ VISUALIZACIÓN│
    └──────────────┘
           │
           ├─ Render HTML (Dashboard)
           ├─ Tablas Google Sheets
           └─ Emails con alertas
           │
           ▼
    DESTINOS FINALES
    │
    ├─ Email (Gmail API)
    ├─ Google Sheets (Múltiples)
    └─ Archivos Locales (Backup)
```

### 12.2 Transformaciones Clave

#### A. Normalización de Strings

```python
def norm(s):
    """
    Normalización agresiva para matching robusto.
    
    1. Convertir a string
    2. Reemplazar espacios no-breaking (\u00a0) por espacios normales
    3. Eliminar tildes (Á→A, É→E, Í→I, Ó→O, Ú→U)
    4. Convertir a minúsculas
    5. Eliminar espacios múltiples
    6. Trim
    
    Ejemplos:
    "RECEPCIÓN" → "recepcion"
    "ESP.  PDI" → "esp. pdi"
    "Días Transcurridos" → "dias transcurridos"
    
    Uso:
    - Matching de columnas
    - Comparación de procesos
    - Filtrado de estados
    """
```

#### B. Parseo de Fechas

```python
def parse_date_any(s, tz, fmt=None):
    """
    Parseo robusto de fechas en múltiples formatos.
    
    Formatos soportados:
    1. DD/MM/YYYY HH:MM
    2. YYYY-MM-DD HH:MM:SS
    3. DD/MM/YYYY
    4. YYYY-MM-DD
    5. Pandas auto-detect
    
    Casos especiales:
    - "0000-00-00 00:00:00" → None
    - "0000-00-00" → None
    - String vacío → None
    - pd.NaT → None
    
    Return: datetime con timezone o None
    """
```

#### C. Extracción de VIN Base

```python
def _normalize_base_vin(value):
    """
    Normaliza VIN a formato estándar (17 caracteres).
    
    1. Convertir a string
    2. Extraer solo alfanuméricos (0-9, A-Z)
    3. Convertir a mayúsculas
    4. Tomar primeros 17 caracteres
    
    Ejemplos:
    "8LBVZA4F5SE025580-1" → "8LBVZA4F5SE02558"
    "LS4ASL2E6TE158439" → "LS4ASL2E6TE158439"
    "vin-123abc" → "VIN123ABC"
    
    Uso:
    - Matching entre archivos
    - Deduplicación
    - Búsqueda en sheets
    """
```

#### D. Clasificación de Duraciones

```python
def classify_duration(dias_transcurridos):
    """
    Clasifica duración en proceso por rangos.
    
    Rangos:
    - Muy Rápido: < 1 segundo (registros instantáneos)
    - Rápido: 1 segundo - 1 día
    - Normal: 1-3 días
    - Lento: 3-7 días
    - Muy Lento: 7-90 días
    - Crítico: > 90 días
    
    Códigos de Color:
    - Verde: Normal o mejor
    - Amarillo: Lento
    - Rojo: Muy Lento o Crítico
    
    Return: (clasificación: str, color: str)
    """
```

### 12.3 Cálculos Derivados

#### A. Delta de Cortes

```python
def calculate_delta(current_count, previous_count):
    """
    Calcula cambio entre cortes consecutivos.
    
    Formula:
    delta = current_count - previous_count
    
    Interpretación:
    - Positivo: Ingresaron carros al proceso
    - Negativo: Salieron carros del proceso
    - Cero: Sin cambios
    
    Ejemplo:
    Corte 07:55: RECEP = 45
    Corte 10:55: RECEP = 48
    Delta = +3 (ingresaron 3 carros)
    
    Casos Especiales:
    - Primer corte: delta = 0 (sin referencia)
    - Proceso nuevo: delta = current_count
    """
```

#### B. Porcentaje de Cumplimiento

```python
def calculate_cumplimiento(terminados, planificados):
    """
    Calcula cumplimiento de meta del día.
    
    Formula:
    cumpl = (terminados / planificados) * 100
    
    Casos Especiales:
    - Si planificados = 0: cumpl = 0
    - Si terminados > planificados: cumpl > 100%
    
    Redondeo:
    - 1 decimal (ej: 92.5%)
    
    Códigos de Color:
    - Verde: >= 100%
    - Amarillo: 75-99%
    - Rojo: < 75%
    """
```

#### C. Días Transcurridos

```python
def calculate_dias_transcurridos(fecha_ingreso, fecha_referencia):
    """
    Calcula días desde ingreso hasta referencia.
    
    Formula:
    dias = (fecha_referencia - fecha_ingreso).days
    
    Casos Especiales:
    - Si fecha_ingreso = None: dias = 0
    - Si fecha_ingreso > fecha_referencia: dias = 0
    - Mismo día: dias = 0
    
    Precisión:
    - Solo días completos (no horas/minutos)
    - Trunca decimales hacia abajo
    
    Uso:
    - Productividad
    - Alertas de validación
    - Carros sin solicitar
    """
```

### 12.4 Agregaciones

#### A. Conteo por Proceso

```python
def count_by_process(df):
    """
    Cuenta vehículos agrupados por proceso.
    
    1. Normalizar columna PROCESO
    2. Group by PROCESO
    3. Count registros
    4. Ordenar por orden lógico (no alfabético)
    
    Orden Lógico:
    INGRESO → RECEPCION → PDI → ACCESORIOS → 
    REPUESTOS → PINTURA → DETALLES → DELIVERY → LISTOS
    
    Return: DataFrame[proceso, cantidad]
    """
```

#### B. Promedio de Duración

```python
def avg_duration_by_process(df):
    """
    Calcula duración promedio por proceso.
    
    1. Para cada proceso:
       - Calcular días transcurridos por carro
       - Sumar total de días
       - Dividir por cantidad de carros
    2. Redondear a 1 decimal
    3. Ordenar por proceso (lógico)
    
    Filtros:
    - Excluir duraciones < 1 segundo (instantáneos)
    - Excluir duraciones > 90 días (críticos/anómalos)
    
    Return: DataFrame[proceso, promedio_dias]
    """
```

#### C. Top N por Criterio

```python
def top_n(df, column, n=10, ascending=False):
    """
    Obtiene top N registros por columna.
    
    1. Ordenar por columna (desc o asc)
    2. Tomar primeros N
    3. Resetear índice
    
    Ejemplos:
    - Top 10 más antiguos: column='dias', ascending=False
    - Top 10 más rápidos: column='duracion', ascending=True
    - Top 10 concesionarios: column='cantidad', ascending=False
    
    Return: DataFrame truncado a N filas
    """
```

---

## 13. MONITOREO Y DEBUGGING

### 13.1 Logs

**Configuración:** `app/src/log.py`

```python
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")  # DEBUG, INFO, WARNING, ERROR

Handlers:
- Console (stdout)
- File Rotating (5MB max, 2 backups)

Format:
YYYY-MM-DD HH:MM:SS [LEVEL] module:line - message
```

**Logs por Módulo:**
- `api`: Eventos de API y scheduler
- `runner`: Ejecución de stages
- `stage1.flujo`: Descarga de flujo
- `stage2.ubicacion`: Descarga de ubicación
- `stage3.pintura`: Descarga de pintura
- `stage4.repuestos`: Descarga de repuestos
- `dashboard`: Generación de dashboard
- `sheets_service`: Interacciones con Google Sheets
- `sheets_incremental_job`: Job incremental
- `renovacion`: Servicio de renovación
- `validacion`: Validación de paños
- `email.gmail`: Envío de emails

### 13.2 Base de Datos de Reportes

**Tabla:** `reports`

**Query útiles:**

```sql
-- Últimos 10 cortes
SELECT ts, kind, success, duration_ms, error 
FROM reports 
ORDER BY id DESC 
LIMIT 10;

-- Tasa de éxito por tipo
SELECT kind, 
       COUNT(*) as total,
       SUM(success) as exitosos,
       ROUND(SUM(success) * 100.0 / COUNT(*), 2) as tasa_exito
FROM reports
GROUP BY kind;

-- Promedio de duración por tipo (últimos 30 días)
SELECT kind,
       AVG(duration_ms) / 1000.0 as avg_segundos
FROM reports
WHERE ts >= date('now', '-30 days')
  AND success = 1
GROUP BY kind;

-- Últimos errores
SELECT ts, kind, error
FROM reports
WHERE success = 0
ORDER BY id DESC
LIMIT 20;
```

### 13.3 Health Checks

**Endpoint:** `GET /health`

```json
{
  "status": "healthy",
  "uptime_seconds": 123456,
  "last_report": {
    "ts": "2026-01-30T16:30:45-05:00",
    "kind": "dashboard",
    "success": true
  },
  "scheduled_jobs": 5,
  "next_run": "2026-01-30T17:00:00-05:00",
  "database": "connected",
  "sheets_sync": {
    "active": false,
    "last_update": "2026-01-30T16:31:00-05:00"
  }
}
```

### 13.4 Debugging de Validación

**VIN de Debug:** `LS4ASL2E6TE158439`

```python
DEBUG_VIN = "LS4ASL2E6TE158439"

def _is_debug_vin(vin):
    """Verifica si es el VIN de debug."""
    return _normalize_base_vin(vin) == DEBUG_VIN

def _log_debug_vin(message, *args):
    """Log especial para VIN de debug."""
    log.info(f"[validacion][debug-vin] {message}", *args)

# En código:
if _is_debug_vin(vin):
    _log_debug_vin("VIN detectado en paso X: %s", vin)
```

---

## APÉNDICE A: Variables de Entorno

```bash
# eSUM
ESUM_USER=72444207
ESUM_PASS_HASHED=<sha512_hash>
ESUM_BASE_URL=https://esum.red.pe
ESUM_USUARIO_ID=303
ESUM_TALLER_VALUES=3,50

# Scheduling
SCHEDULE_HOURS=3  # Intervalo legacy (si no hay horarios)
TZ=America/Lima

# Google Sheets URLs
PLANIFICACION_SHEET_URL=https://docs.google.com/...
SOLICITADOS_CSV_URL=https://docs.google.com/...
SOLICITADOS_PLANIF_URL=https://docs.google.com/...

# Google Sheet IDs
GOOGLE_SHEET_ID_STOCK=17SwdRJCZpzKapM1TstuR9rtz-ZrgYa4vTQ5p0yfDxgU
GOOGLE_SHEET_ID_ENTREGAS_ORIGEN=17CmqG1qglz2E4n5P9VKQc9R6m5RC4XAqpEAoeLpaLXg
GOOGLE_SHEET_ID_ENTREGAS_DESTINO=1Mw60WyRLuQJk_vyADni6dhdTIM4aAxgzuXcfREixgaU

# Retries y Timeouts
MAX_RETRIES=3
RETRY_DELAY_MINUTES=5
PAGE_TIMEOUT=300
DOWNLOAD_TIMEOUT=300
ENTREGAS_COOLDOWN_SECONDS=60

# Logging
LOG_LEVEL=INFO
DEBUG_MODE=false
SAVE_HTML_ON_ERROR=true

# SMTP (Fallback - no usado con Gmail API)
SMTP_HOST=smtp.mailersend.net
SMTP_PORT=587
SMTP_USE_TLS=1
```

---

## APÉNDICE B: Estructura de Archivos

```
downloads/
├── flujo/                    # Reportes de flujo del día
│   ├── REPORTE_FLUJO_20260130_075500.xls
│   ├── REPORTE_FLUJO_20260130_105500.xls
│   └── ...
├── ubicacion/                # Reportes de ubicación
│   ├── REPORTE_UBICACION_20260130_075530.xls
│   └── ...
├── pintura/                  # Reportes de pintura (flujo principal)
│   └── REPORTE_PINTURA_20260130_075600.xls
├── dashboard_html/           # Dashboards generados
│   ├── DASHBOARD_CLASSIC_20260130_075830.html
│   └── ...
├── renovacion_automatica/    # Cache de renovación
│   ├── flujo_cache.csv
│   ├── ubicacion_cache.csv
│   ├── planificados_cache.csv
│   └── despachos_cache.csv
└── renovacion_reportes/      # Reportes de renovación
    ├── flujo/
    │   └── REPORTE_FLUJO_20260130_080000.xls
    ├── pintura/
    │   └── REPORTE_PINTURA_20260130_080100.xls
    └── repuestos/
        └── REPORTE_REPUESTOS_20260130_080200.xls
```

---

## APÉNDICE C: Flujos de Error Comunes

### Error: Token de Gmail Expirado

```
Síntoma: Email no se envía, log muestra "Token expirado"
Solución:
1. Ejecutar endpoint: GET /auth/gmail
2. Seguir flujo OAuth2 en navegador
3. Autorizar aplicación
4. Sistema guarda nuevo token.json
```

### Error: Rate Limit de Google Sheets

```
Síntoma: Error 429 en logs de Sheets
Solución Automática:
- Exponential backoff implementado
- Retry después de 30s, 60s, 120s
Solución Manual:
- Aumentar ENTREGAS_COOLDOWN_SECONDS
- Reducir frecuencia de renovación
```

### Error: VIN No Encontrado en Planificación

```
Síntoma: CONCESIONARIO no se actualiza en ubicación
Causa: VIN con formato diferente (sufijos, espacios)
Solución:
- normalize_base_vin() extrae solo primeros 17 caracteres
- Si persiste: Verificar formato en sheet de planificación
```

### Error: Corte Falla en Stage 2

```
Síntoma: Flujo exitoso, Ubicación falla
Causa Común: Sesión eSUM expirada entre stages
Solución Automática:
- Cleanup: Elimina archivos de stages anteriores
- Retry: Reintenta todo el flujo desde Stage 1
- Nueva sesión en cada retry
```

---

**FIN DE LA DOCUMENTACIÓN**

*Última actualización: 30 de enero de 2026*
*Versión del Sistema: 2.0 (Requests directos, sin Selenium)*
