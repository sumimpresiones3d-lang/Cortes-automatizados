import os
import base64
import json
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from email.mime.image import MIMEImage
from datetime import datetime
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
import logging

try:
    from app.src.log import setup_logging  # if run as module
    setup_logging(os.getenv("LOG_LEVEL", "INFO"))
except Exception:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s:%(lineno)d - %(message)s")

log = logging.getLogger("email.gmail")

# Si modificas estos scopes, borra el archivo token.json
SCOPES = ['https://www.googleapis.com/auth/gmail.send']

# Dominios que usan Outlook Classic/Desktop (requieren tablas HTML básicas)
OUTLOOK_CLASSIC_DOMAINS = {
    'sum.pe'  # Outlook Classic Desktop - usa tablas tipo Word
}

# Dominios que usan motor de Word empresarial (requieren máxima optimización) 
WORD_ENGINE_DOMAINS = {
    # Agregar aquí otros dominios empresariales si es necesario
}

# Dominios que requieren HTML optimizado para email estándar
EMAIL_OPTIMIZED_DOMAINS = {
    'outlook.com', 'outlook.es', 'outlook.co.uk', 'outlook.fr', 'outlook.de',
    'hotmail.com', 'hotmail.es', 'hotmail.co.uk', 'hotmail.fr', 'hotmail.de',
    'live.com', 'live.es', 'live.co.uk', 'live.fr', 'live.de',
    'msn.com', 'passport.com', 'windowslive.com'
}

def get_email_type(email: str) -> str:
    """
    TODOS USAN OUTLOOK CLASSIC AHORA
    Siempre retorna 'outlook_classic' para todos los emails
    """
    # CAMBIO: Todos usan Outlook Classic, sin importar el dominio
    return 'outlook_classic'


def authenticate_gmail(allow_interactive: bool = False):
    """
    Autentica con Gmail API.
    
    Args:
        allow_interactive: Si True, permite abrir navegador para autenticación.
                          Si False (default), falla si no hay token válido.
    
    Returns:
        Gmail service object
        
    Raises:
        Exception si no hay token válido y allow_interactive=False
    """
    creds = None
    
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
    
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                log.info("Refrescando token de acceso...")
                creds.refresh(Request())
                log.info("✓ Token refrescado exitosamente")
            except Exception as e:
                log.error(f"Error al refrescar token: {e}")
                log.warning("Se requiere re-autenticación. Eliminando token.json...")
                if os.path.exists('token.json'):
                    os.remove('token.json')
                creds = None
        
        if not creds or not creds.valid:
            if not allow_interactive:
                # NO bloquear - lanzar excepción para que el llamador maneje
                raise Exception("Token de Gmail expirado. Usa /auth/gmail para re-autenticarte sin bloquear el servidor.")
            
            log.info("Iniciando flujo de autenticación OAuth2...")
            flow = InstalledAppFlow.from_client_secrets_file(
                'credentials.json', 
                SCOPES,
                redirect_uri='http://localhost:0'
            )
            creds = flow.run_local_server(
                port=0,
                access_type='offline',
                prompt='consent'
            )
            log.info("Autenticación completada")
        
        with open('token.json', 'w') as token:
            token.write(creds.to_json())
            log.info("Token guardado en token.json")
    
    return build('gmail', 'v1', credentials=creds)

def _build_email_with_inline_logo(sender, to, subject, html_content, attachment_path=None):
    """Construye un MIME message con HTML, logo inline (CID) y adjunto opcional."""
    # Contenedor principal 'related' para inline images
    message = MIMEMultipart('related')
    message['to'] = to
    message['from'] = sender
    message['subject'] = subject

    # Parte alternativa (text/plain opcional + text/html)
    alt = MIMEMultipart('alternative')
    message.attach(alt)

    # Opcional: versión de texto simple mínima
    alt.attach(MIMEText('Dashboard automático SUM VEHÍCULOS', 'plain', 'utf-8'))

    # Reemplazar bloque del logo por un <img src="cid:sumlogo">
    try:
        # Buscar el contenedor del logo
        import re
        def replace_logo_div(m):
            return '<div class="logo"><img src="cid:sumlogo" alt="SUM Logo" style="height:60px;width:auto;display:block"></div>'
        html_with_cid = re.sub(r'<div\s+class="logo"[^>]*>.*?</div>', replace_logo_div, html_content, flags=re.DOTALL|re.IGNORECASE)
    except Exception:
        html_with_cid = html_content

    # HTML
    alt.attach(MIMEText(html_with_cid, 'html', 'utf-8'))

    # Adjuntar logo inline (usar WEBP existente)
    logo_path = os.path.join('app', 'src', 'images', 'sum-logo.webp')
    if os.path.exists(logo_path):
        with open(logo_path, 'rb') as f:
            img_data = f.read()
        img = MIMEImage(img_data, _subtype='webp')
        img.add_header('Content-ID', '<sumlogo>')
        img.add_header('Content-Disposition', 'inline')
        message.attach(img)

    # Adjuntar PDF si existe
    if attachment_path and os.path.exists(attachment_path):
        with open(attachment_path, 'rb') as attachment:
            part = MIMEApplication(attachment.read())
            part.add_header('Content-Disposition', f'attachment; filename={os.path.basename(attachment_path)}')
            message.attach(part)

    return {'raw': base64.urlsafe_b64encode(message.as_bytes()).decode()}

def _generate_optimized_html(original_html_path, email_type):
    """
    Genera HTML optimizado según el tipo de email
    Args:
        original_html_path: Ruta al HTML original
        email_type: 'email' | 'word' 
    """
    try:
        # Importar las funciones de dashboard
        import sys
        from pathlib import Path
        dashboard_path = Path(__file__).parent / "app" / "src" / "dashboard"
        sys.path.insert(0, str(dashboard_path.parent.parent))
        
        from app.src.dashboard.render_html_final import render_html, render_html_outlook_classic
        from app.src.dashboard.config import DashboardConfig
        from app.src.selenium_runner import _collect_flujo_files_today, _latest_ubicacion
        from app.src.dashboard.metrics.pintura_metrics import get_pintura_data
        from app.src.dashboard.metrics.despacho_metrics import get_despachos_data
        from app.src.dashboard.metrics.entregas_zona_metrics import get_entregas_zona_data
        from zoneinfo import ZoneInfo
        
        # Usar la configuración existente
        cfg = DashboardConfig()
        tz = ZoneInfo("America/Lima")
        
        # Obtener los archivos más recientes usando funciones correctas
        flujo_files = _collect_flujo_files_today(cfg.downloads, tz)
        ubic = _latest_ubicacion(cfg.downloads)
        
        if not flujo_files or not ubic:
            raise Exception("No se encontraron archivos de flujo o ubicación recientes")
        
        # Recalcular métricas (esto es rápido)
        from app.src.dashboard.common import extract_cut_from_filename, norm
        from app.src.dashboard.metrics.flujo_metrics import parse_flujo, build_cortes, build_productividad
        from app.src.dashboard.metrics.ubicacion_metrics import parse_ubicacion, build_estado_actual
        
        flujo_files = sorted(flujo_files, key=lambda p: extract_cut_from_filename(p, cfg.tz))
        u_df = parse_ubicacion(ubic, cfg.tz)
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
        fl_last = parse_flujo(flujo_files[-1], cfg.tz)
        prod_df = build_productividad(fl_last, cfg.dur_min_seconds, cfg.dur_max_minutes, cfg.proc_keys)
        
        dist_df, waits_df, term_tot, no_listos_tot = build_estado_actual(
            u_df,
            proc_listos=cfg.proc_listos,
            proc_wait_prefix=cfg.proc_wait_prefix,
            solicitados_csv_url=cfg.solicitados_csv_url,
        )
        
        pintura = get_pintura_data(cfg.downloads, cfg.tz)
        despachos = get_despachos_data(cfg.tz)
        entregas_zona = get_entregas_zona_data()
        
        # Planificacion (opcional)
        planificacion = None
        urgentes_planificacion = None
        if cfg.planificacion_sheet_url:
            try:
                from app.src.dashboard.planificacion_helper import get_planificacion_matrix
                planificacion, urgentes_planificacion = get_planificacion_matrix(cfg.tz, cfg.planificacion_sheet_url)
            except Exception as e:
                log.warning(f"Planificacion no disponible para HTML optimizado: {e}")

        # Calcular plan/termino
        import pandas as pd
        from app.src.dashboard.solicitados_helper import build_plan_hecho_nuevo
        
        urgentes_df = urgentes_planificacion if isinstance(urgentes_planificacion, pd.DataFrame) else pd.DataFrame()
        matriz_valida = planificacion if planificacion is not None and not planificacion.empty else pd.DataFrame()
        plan_hoy, term_hoy, cumpl = build_plan_hecho_nuevo(matriz_valida, cfg.tz, cfg.solicitados_planif_url)
        
        # CAMBIO: Siempre usar Outlook Classic para TODO
        # HTML Outlook Classic para email y PDF
        email_html_path = render_html_outlook_classic(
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
        
        # Leer contenido y eliminar archivo temporal
        with open(email_html_path, 'r', encoding='utf-8') as f:
            optimized_content = f.read()
        
        # Limpiar archivo temporal
        try:
            email_html_path.unlink()
        except Exception:
            pass
        
        log.info(f"HTML optimizado ({email_type}) generado exitosamente")
        return optimized_content
        
    except Exception as e:
        log.warning(f"Error generando HTML optimizado ({email_type}): {e}, usando HTML original")
        # Fallback: leer el HTML original
        with open(original_html_path, 'r', encoding='utf-8') as f:
            return f.read()

def send_dashboard_email(html_file_path, recipients=None):
    """
    Envía el dashboard HTML por Gmail API con PDF adjunto
    
    LÓGICA INTELIGENTE:
    - PDF: Siempre generado desde el HTML original (se ve bien en todos lados)
    - HTML del email: Si el destinatario tiene @outlook/@hotmail/@live, usa versión optimizada
    
    Args:
        html_file_path: Ruta al archivo HTML del dashboard (versión original)
        recipients: Lista de emails destino (opcional, usa los habilitados de la DB)
    """
    try:
        # Obtener recipients de la DB si no se especifican
        if recipients is None:
            try:
                from app.src.database import get_enabled_email_recipients
                db_recipients = get_enabled_email_recipients()
                recipients = [r['email'] for r in db_recipients]
                log.info(f"Usando {len(recipients)} recipients de la DB: {recipients}")
            except Exception as e:
                log.warning(f"Error obteniendo recipients de DB: {e}, usando fallback hardcoded")
                recipients = [
                    'diegojavier20010@gmail.com',
                    'dpsumvehiculos@gmail.com',
                    'dpacheco@sum.pe'
                ]
        
        # Leer el contenido HTML original
        with open(html_file_path, 'r', encoding='utf-8') as f:
            html_content_original = f.read()
        
        # Generar PDF desde HTML usando wkhtmltopdf local
        pdf_path = None
        try:
            from html_to_pdf_local import html_to_pdf_local
            pdf_path = html_to_pdf_local(html_file_path)
            if pdf_path:
                log.info(f"PDF generado localmente: {pdf_path}")
            else:
                log.warning("No se pudo generar PDF, enviando solo HTML")
        except Exception as e:
            log.warning(f"Error generando PDF: {e}, enviando solo HTML")
        
        # Autenticar con Gmail
        service = authenticate_gmail()
        
    # Configurar el mensaje
        from datetime import datetime
        fecha_actual = datetime.now().strftime("%d/%m/%Y %H:%M")
        
        subject = f" Reporte Automático VARI OVALO - {fecha_actual}"
        sender = "dpsumvehiculos@gmail.com"  # Tu email autorizado
        
        # Enviar a cada destinatario
        sent_emails = []
        errors = []
        
        for recipient in recipients:
            try:
                # CAMBIO: Todos usan Outlook Classic ahora
                log.info(f"� ENVIANDO A: {recipient} - usando HTML Outlook Classic (TODOS usan este formato)")
                
                # Ya no necesitamos generar HTML diferente porque service.py ya genera con render_html_outlook_classic
                html_content_for_email = html_content_original
                
                # Crear mensaje con logo inline + PDF adjunto (si existe)
                message = _build_email_with_inline_logo(
                    sender=sender,
                    to=recipient,
                    subject=subject,
                    html_content=html_content_for_email,
                    attachment_path=pdf_path
                )
                
                # Enviar email
                result = service.users().messages().send(userId="me", body=message).execute()
                sent_emails.append(recipient)
                log.info(f"Email enviado a: {recipient} (id: {result['id']})")
                
            except HttpError as error:
                error_msg = f"Error enviando a {recipient}: {error}"
                errors.append(error_msg)
                log.error(error_msg)
            except Exception as error:
                error_msg = f"Error inesperado enviando a {recipient}: {error}"
                errors.append(error_msg)
                log.error(error_msg)
        
        return {
            'success': len(sent_emails) > 0,
            'sent_to': sent_emails,
            'errors': errors,
            'total_sent': len(sent_emails),
            'total_errors': len(errors)
        }
        
    except FileNotFoundError:
        error_msg = f"Archivo HTML no encontrado: {html_file_path}"
        log.error(error_msg)
        return {'success': False, 'errors': [error_msg]}
    
    except Exception as error:
        error_msg = f"Error general en envío de email: {error}"
        log.error(error_msg)
        return {'success': False, 'errors': [error_msg]}

if __name__ == "__main__":
    # Test rápido
    log.info("Test de Gmail API")
    
    # Crear un HTML de prueba simple
    from datetime import datetime
    test_html = """
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <title>Test Dashboard</title>
    </head>
    <body>
    <h1>Test de Gmail API</h1>
        <p>Este es un email de prueba enviado desde Gmail API.</p>
        <p><strong>Fecha:</strong> {fecha}</p>
    </body>
    </html>
    """.format(fecha=datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
    
    # Guardar HTML temporal
    test_file = "test_dashboard.html"
    with open(test_file, 'w', encoding='utf-8') as f:
        f.write(test_html)
    
    # Enviar test
    result = send_dashboard_email(test_file)
    log.info("Resultado del test:")
    log.info(json.dumps(result, indent=2, ensure_ascii=False))
    
    # Limpiar archivo temporal
    if os.path.exists(test_file):
        os.remove(test_file)

def send_error_notification_gmail(stage: str, error_msg: str, attempt: int, max_retries: int, next_retry_time: str = None):
    """
    Envía notificación de error usando Gmail API
    """
    try:
        # Obtener recipients de error (admin emails)
        recipients = ["dpsumvehiculos@gmail.com", "diegojavier20010@gmail.com"]
        
        subject = f"🚨 Error en Sistema SUM - {stage} (intento {attempt}/{max_retries})"
        
        html_content = f"""
        <h2>Error en Sistema de Reportes SUM</h2>
        <p><strong>Etapa:</strong> {stage}</p>
        <p><strong>Intento:</strong> {attempt} de {max_retries}</p>
        <p><strong>Error:</strong> {error_msg}</p>
        {f'<p><strong>Próximo reintento:</strong> {next_retry_time}</p>' if next_retry_time else ''}
        <hr>
        <p><em>Sistema de notificaciones automáticas - SUM VEHÍCULOS</em></p>
        """
        
        service = authenticate_gmail()
        sender = "dpsumvehiculos@gmail.com"
        
        for recipient in recipients:
            try:
                message = _build_email_with_inline_logo(
                    sender=sender,
                    to=recipient,
                    subject=subject,
                    html_content=html_content
                )
                
                service.users().messages().send(userId="me", body=message).execute()
                log.info(f"Notificación de error enviada a: {recipient}")
                
            except Exception as e:
                log.error(f"Error enviando notificación a {recipient}: {e}")
        
        return True
        
    except Exception as e:
        log.error(f"Error en send_error_notification_gmail: {e}")
        return False


def send_sheets_error_notification(error_msg: str, retry_count: int, recipient: str = "d.pacheco@sum.pe"):
    """
    Envía notificación específica de error en actualización incremental de Google Sheets.
    Se usa cuando el ciclo de actualización falla después de múltiples reintentos.
    
    Args:
        error_msg: Mensaje de error detallado
        retry_count: Número de reintentos realizados
        recipient: Email del destinatario (por defecto d.pacheco@sum.pe)
    """
    try:
        from datetime import datetime
        now = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        
        subject = f"🚨 Error Crítico - Actualización Google Sheets ({retry_count} reintentos fallidos)"
        
        html_content = f"""
        <h2 style="color: #d32f2f;">Error Crítico en Actualización de Google Sheets</h2>
        
        <div style="background-color: #ffebee; padding: 15px; border-left: 4px solid #d32f2f; margin: 20px 0;">
            <h3>⚠️ El ciclo de actualización incremental ha fallado</h3>
            <p>El sistema intentó actualizar las tablas del Google Sheet pero falló después de <strong>{retry_count} reintentos</strong>.</p>
        </div>
        
        <h3>Detalles del Error:</h3>
        <pre style="background-color: #f5f5f5; padding: 10px; border-radius: 4px; overflow-x: auto;">{error_msg}</pre>
        
        <h3>Información Adicional:</h3>
        <ul>
            <li><strong>Fecha/Hora:</strong> {now}</li>
            <li><strong>Reintentos realizados:</strong> {retry_count}</li>
            <li><strong>Estado del ciclo:</strong> PAUSADO</li>
        </ul>
        
        <h3>Acciones Recomendadas:</h3>
        <ol>
            <li>Verificar el estado del Google Sheet y credenciales</li>
            <li>Revisar los logs del sistema para más detalles</li>
            <li>Usar el endpoint <code>POST /sheets/force-update-from-files</code> para reintentar manualmente</li>
            <li>Verificar que la API de Google Sheets esté disponible</li>
        </ol>
        
        <hr style="margin: 30px 0;">
        <p style="color: #666; font-size: 12px;">
            <em>Sistema de notificaciones automáticas - SUM VEHÍCULOS</em><br>
            <em>Este correo se envía solo cuando el sistema no puede recuperarse automáticamente.</em>
        </p>
        """
        
        service = authenticate_gmail()
        sender = "dpsumvehiculos@gmail.com"
        
        message = _build_email_with_inline_logo(
            sender=sender,
            to=recipient,
            subject=subject,
            html_content=html_content
        )
        
        service.users().messages().send(userId="me", body=message).execute()
        log.info(f" Notificación de error de Sheets enviada a: {recipient}")
        
        return True
        
    except Exception as e:
        log.error(f" Error enviando notificación de Sheets: {e}")
        return False


def send_validacion_email(html_content: str, recipients: list, tz=None):
    """
    Envía email de validación de paños a múltiples destinatarios.
    
    Args:
        html_content: HTML generado por validacion_service
        recipients: Lista de emails
        tz: Zona horaria (opcional)
    
    Returns:
        True si se envió exitosamente a al menos un destinatario
    """
    try:
        from zoneinfo import ZoneInfo
        if tz is None:
            tz = ZoneInfo("America/Lima")
        
        now = datetime.now(tz)
        fecha_str = now.strftime("%d/%m/%Y %H:%M")
        
        service = authenticate_gmail()
        sender = "dpsumvehiculos@gmail.com"
        
        subject = f"Validación de Paños Pendientes - {fecha_str}"
        
        success_count = 0
        
        for recipient in recipients:
            try:
                message = _build_email_with_inline_logo(
                    sender=sender,
                    to=recipient,
                    subject=subject,
                    html_content=html_content
                )
                
                service.users().messages().send(userId="me", body=message).execute()
                log.info(f"✓ Email de validación enviado a: {recipient}")
                success_count += 1
                
            except Exception as e:
                log.error(f"✗ Error enviando email a {recipient}: {e}")
        
        if success_count > 0:
            log.info(f"✓ Email de validación enviado a {success_count}/{len(recipients)} destinatarios")
            return True
        else:
            log.error("✗ No se pudo enviar email a ningún destinatario")
            return False
        
    except Exception as e:
        log.error(f"✗ Error general enviando email de validación: {e}")
        return False