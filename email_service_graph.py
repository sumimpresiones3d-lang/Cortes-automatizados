"""
Microsoft Graph API - Envío de Emails SIMPLIFICADO
===================================================

✅ SIN autenticación interactiva (sin navegador)
✅ SIN redirect URI
✅ SOLO client_id + client_secret + tenant_id
✅ Se puede usar INMEDIATAMENTE

USO:
1. Admin crea App en Azure con Application permissions: Mail.Send
2. Admin te da: client_id, client_secret, tenant_id
3. Creas graph_credentials.json con esos datos
4. ¡LISTO! Puedes enviar emails

COMPATIBILIDAD:
- Drop-in replacement para email_service_gmail.py
- Mismas funciones, misma API
- Solo cambia el import
"""

import os
import json
import base64
import logging
from datetime import datetime
from pathlib import Path
import requests

try:
    from app.src.log import setup_logging
    setup_logging(os.getenv("LOG_LEVEL", "INFO"))
except Exception:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s:%(lineno)d - %(message)s"
    )

log = logging.getLogger("email.graph")

# Archivos de configuración
CREDENTIALS_FILE = "graph_credentials.json"

def _load_credentials():
    """Carga credenciales de Azure App Registration"""
    if not os.path.exists(CREDENTIALS_FILE):
        raise FileNotFoundError(
            f"❌ No se encontró {CREDENTIALS_FILE}\n"
            f"📝 Sigue los pasos en CORREO_ADMIN_TI.md para obtener las credenciales.\n"
            f"💡 Luego crea el archivo con este formato:\n"
            f"{{\n"
            f'  "client_id": "tu-client-id",\n'
            f'  "client_secret": "tu-client-secret",\n'
            f'  "tenant_id": "tu-tenant-id",\n'
            f'  "sender_email": "dpsumvehiculos@gmail.com"\n'
            f"}}"
        )
    
    with open(CREDENTIALS_FILE, 'r') as f:
        creds = json.load(f)
    
    required_keys = ['client_id', 'client_secret', 'tenant_id']
    missing = [k for k in required_keys if k not in creds]
    if missing:
        raise ValueError(f"❌ Faltan claves en {CREDENTIALS_FILE}: {missing}")
    
    return creds


def get_access_token():
    """
    Obtiene access token usando Client Credentials Flow.
    
    NO REQUIERE:
    - ❌ Navegador
    - ❌ Redirect URI
    - ❌ Autenticación interactiva
    
    SOLO REQUIERE:
    - ✅ client_id
    - ✅ client_secret
    - ✅ tenant_id
    
    Returns:
        str: Access token válido
    """
    creds = _load_credentials()
    
    tenant_id = creds['tenant_id']
    token_url = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
    
    payload = {
        'client_id': creds['client_id'],
        'client_secret': creds['client_secret'],
        'scope': 'https://graph.microsoft.com/.default',
        'grant_type': 'client_credentials'
    }
    
    try:
        response = requests.post(token_url, data=payload)
        response.raise_for_status()
        
        token_data = response.json()
        access_token = token_data['access_token']
        
        log.info("✓ Token obtenido exitosamente")
        return access_token
        
    except requests.exceptions.RequestException as e:
        log.error(f"❌ Error obteniendo token: {e}")
        if hasattr(e, 'response') and e.response is not None:
            log.error(f"Response: {e.response.text}")
        raise Exception(f"No se pudo obtener access token: {e}")


def _build_graph_email(sender: str, to: str, subject: str, html_content: str, attachment_path: str = None):
    """
    Construye payload JSON para Microsoft Graph API.
    
    Args:
        sender: Email del remitente
        to: Email del destinatario
        subject: Asunto
        html_content: Contenido HTML
        attachment_path: Ruta al PDF adjunto (opcional)
    
    Returns:
        dict: Payload para Graph API
    """
    # Reemplazar logo con CID para imágenes inline
    import re
    
    def replace_logo_div(m):
        return '<div class="logo"><img src="cid:sumlogo" alt="SUM Logo" style="height:60px;width:auto;display:block"></div>'
    
    try:
        html_with_cid = re.sub(
            r'<div\s+class="logo"[^>]*>.*?</div>',
            replace_logo_div,
            html_content,
            flags=re.DOTALL | re.IGNORECASE
        )
    except Exception:
        html_with_cid = html_content
    
    # Estructura del email
    message = {
        "message": {
            "subject": subject,
            "body": {
                "contentType": "HTML",
                "content": html_with_cid
            },
            "toRecipients": [
                {
                    "emailAddress": {
                        "address": to
                    }
                }
            ],
            "from": {
                "emailAddress": {
                    "address": sender
                }
            }
        }
    }
    
    # Agregar attachments
    attachments = []
    
    # Logo inline
    logo_path = Path('app') / 'src' / 'images' / 'sum-logo.webp'
    if logo_path.exists():
        with open(logo_path, 'rb') as f:
            logo_data = base64.b64encode(f.read()).decode('utf-8')
        
        attachments.append({
            "@odata.type": "#microsoft.graph.fileAttachment",
            "name": "sum-logo.webp",
            "contentType": "image/webp",
            "contentBytes": logo_data,
            "contentId": "sumlogo",
            "isInline": True
        })
    
    # PDF adjunto
    if attachment_path and os.path.exists(attachment_path):
        with open(attachment_path, 'rb') as f:
            pdf_data = base64.b64encode(f.read()).decode('utf-8')
        
        attachments.append({
            "@odata.type": "#microsoft.graph.fileAttachment",
            "name": os.path.basename(attachment_path),
            "contentType": "application/pdf",
            "contentBytes": pdf_data,
            "isInline": False
        })
    
    if attachments:
        message["message"]["attachments"] = attachments
    
    return message


def send_graph_email(access_token: str, sender: str, payload: dict):
    """
    Envía email usando Microsoft Graph API.
    
    Args:
        access_token: Token de acceso
        sender: Email del remitente (debe tener permisos)
        payload: Payload del email
    
    Returns:
        True si el envío fue exitoso
    """
    # Endpoint para enviar desde una cuenta específica
    endpoint = f"https://graph.microsoft.com/v1.0/users/{sender}/sendMail"
    
    headers = {
        'Authorization': f'Bearer {access_token}',
        'Content-Type': 'application/json'
    }
    
    response = requests.post(endpoint, headers=headers, json=payload)
    
    if response.status_code == 202:  # Accepted
        return True
    else:
        error_msg = f"Error {response.status_code}: {response.text}"
        raise Exception(error_msg)


# ============================================================================
# FUNCIONES COMPATIBLES CON email_service_gmail.py
# ============================================================================

def send_dashboard_email(html_file_path, recipients=None):
    """
    Envía dashboard HTML por email.
    
    COMPATIBLE con email_service_gmail.py (mismo API).
    
    Args:
        html_file_path: Ruta al HTML del dashboard
        recipients: Lista de emails (opcional, usa DB si no se especifica)
    
    Returns:
        dict con resultados
    """
    try:
        # Obtener recipients
        if recipients is None:
            try:
                from app.src.database import get_enabled_email_recipients
                db_recipients = get_enabled_email_recipients()
                recipients = [r['email'] for r in db_recipients]
                log.info(f"Usando {len(recipients)} recipients de DB")
            except Exception as e:
                log.warning(f"Error obteniendo recipients: {e}, usando fallback")
                recipients = [
                    'diegojavier20010@gmail.com',
                    'dpsumvehiculos@gmail.com',
                    'dpacheco@sum.pe'
                ]
        
        # Leer HTML
        with open(html_file_path, 'r', encoding='utf-8') as f:
            html_content = f.read()
        
        # Generar PDF
        pdf_path = None
        try:
            from html_to_pdf_local import html_to_pdf_local
            pdf_path = html_to_pdf_local(html_file_path)
            if pdf_path:
                log.info(f"PDF generado: {pdf_path}")
        except Exception as e:
            log.warning(f"Error generando PDF: {e}")
        
        # Obtener token
        access_token = get_access_token()
        
        # Obtener sender de config
        creds = _load_credentials()
        sender = creds.get('sender_email', 'dpsumvehiculos@gmail.com')
        
        # Configurar mensaje
        fecha_actual = datetime.now().strftime("%d/%m/%Y %H:%M")
        subject = f"📊 Reporte Automático VARI OVALO - {fecha_actual}"
        
        # Enviar
        sent_emails = []
        errors = []
        
        for recipient in recipients:
            try:
                log.info(f"📧 Enviando a: {recipient}")
                
                payload = _build_graph_email(
                    sender=sender,
                    to=recipient,
                    subject=subject,
                    html_content=html_content,
                    attachment_path=pdf_path
                )
                
                send_graph_email(access_token, sender, payload)
                
                sent_emails.append(recipient)
                log.info(f"✓ Email enviado a: {recipient}")
                
            except Exception as error:
                error_msg = f"Error enviando a {recipient}: {error}"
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
        error_msg = f"Archivo no encontrado: {html_file_path}"
        log.error(error_msg)
        return {'success': False, 'errors': [error_msg]}
    
    except Exception as error:
        error_msg = f"Error general: {error}"
        log.error(error_msg)
        return {'success': False, 'errors': [error_msg]}


def send_error_notification_gmail(stage: str, error_msg: str, attempt: int, 
                                  max_retries: int, next_retry_time: str = None):
    """Notificación de error (compatible con email_service_gmail.py)"""
    try:
        access_token = get_access_token()
        creds = _load_credentials()
        sender = creds.get('sender_email', 'dpsumvehiculos@gmail.com')
        
        recipients = ["dpsumvehiculos@gmail.com", "diegojavier20010@gmail.com"]
        subject = f"🚨 Error en Sistema SUM - {stage} (intento {attempt}/{max_retries})"
        
        html_content = f"""
        <html>
        <body style="font-family: Arial, sans-serif;">
        <h2 style="color: #d32f2f;">Error en Sistema de Reportes SUM</h2>
        <p><strong>Etapa:</strong> {stage}</p>
        <p><strong>Intento:</strong> {attempt} de {max_retries}</p>
        <p><strong>Error:</strong> {error_msg}</p>
        {f'<p><strong>Próximo reintento:</strong> {next_retry_time}</p>' if next_retry_time else ''}
        <hr>
        <p style="color: #666; font-size: 12px;">
            <em>Sistema de notificaciones automáticas - SUM VEHÍCULOS</em>
        </p>
        </body>
        </html>
        """
        
        for recipient in recipients:
            try:
                payload = _build_graph_email(sender, recipient, subject, html_content)
                send_graph_email(access_token, sender, payload)
                log.info(f"✓ Notificación enviada a: {recipient}")
            except Exception as e:
                log.error(f"Error enviando a {recipient}: {e}")
        
        return True
        
    except Exception as e:
        log.error(f"Error en notificación: {e}")
        return False


def send_sheets_error_notification(error_msg: str, retry_count: int, 
                                   recipient: str = "d.pacheco@sum.pe"):
    """Notificación de error en Sheets (compatible con email_service_gmail.py)"""
    try:
        access_token = get_access_token()
        creds = _load_credentials()
        sender = creds.get('sender_email', 'dpsumvehiculos@gmail.com')
        
        now = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        subject = f"🚨 Error Crítico - Google Sheets ({retry_count} reintentos)"
        
        html_content = f"""
        <html>
        <body style="font-family: Arial, sans-serif;">
        <h2 style="color: #d32f2f;">Error Crítico en Google Sheets</h2>
        <div style="background-color: #ffebee; padding: 15px; border-left: 4px solid #d32f2f;">
            <h3>⚠️ Actualización fallida después de {retry_count} reintentos</h3>
        </div>
        <h3>Error:</h3>
        <pre style="background-color: #f5f5f5; padding: 10px;">{error_msg}</pre>
        <p><strong>Fecha:</strong> {now}</p>
        <hr>
        <p style="color: #666; font-size: 12px;">
            <em>Sistema automático - SUM VEHÍCULOS</em>
        </p>
        </body>
        </html>
        """
        
        payload = _build_graph_email(sender, recipient, subject, html_content)
        send_graph_email(access_token, sender, payload)
        log.info(f"✓ Notificación de Sheets enviada a: {recipient}")
        
        return True
        
    except Exception as e:
        log.error(f"Error enviando notificación: {e}")
        return False


def send_validacion_email(html_content: str, recipients: list, tz=None):
    """Email de validación (compatible con email_service_gmail.py)"""
    try:
        from zoneinfo import ZoneInfo
        if tz is None:
            tz = ZoneInfo("America/Lima")
        
        access_token = get_access_token()
        creds = _load_credentials()
        sender = creds.get('sender_email', 'dpsumvehiculos@gmail.com')
        
        now = datetime.now(tz)
        fecha_str = now.strftime("%d/%m/%Y %H:%M")
        subject = f"⚠️ Validación de Paños Pendientes - {fecha_str}"
        
        success_count = 0
        
        for recipient in recipients:
            try:
                payload = _build_graph_email(sender, recipient, subject, html_content)
                send_graph_email(access_token, sender, payload)
                log.info(f"✓ Email enviado a: {recipient}")
                success_count += 1
            except Exception as e:
                log.error(f"Error enviando a {recipient}: {e}")
        
        return success_count > 0
        
    except Exception as e:
        log.error(f"Error en validación: {e}")
        return False


# Alias para compatibilidad
def authenticate_gmail(allow_interactive: bool = False):
    """Alias para compatibilidad (no hace nada, Graph no necesita autenticación interactiva)"""
    return {"access_token": get_access_token()}


def get_email_type(email: str) -> str:
    """Compatibilidad con email_service_gmail.py"""
    return 'outlook_classic'


# ============================================================================
# TEST
# ============================================================================

if __name__ == "__main__":
    print("\n" + "="*70)
    print("🧪 TEST DE MICROSOFT GRAPH API - MODO SIMPLE")
    print("="*70)
    
    # Test 1: Verificar credenciales
    print("\n📋 PASO 1: Verificar credenciales")
    try:
        creds = _load_credentials()
        print(f"✅ Credenciales cargadas:")
        print(f"   - Client ID: {creds['client_id'][:8]}...")
        print(f"   - Tenant ID: {creds['tenant_id']}")
        print(f"   - Sender: {creds.get('sender_email', 'No configurado')}")
    except Exception as e:
        print(f"❌ Error: {e}")
        exit(1)
    
    # Test 2: Obtener token
    print("\n🔑 PASO 2: Obtener access token")
    try:
        token = get_access_token()
        print(f"✅ Token obtenido: {token[:20]}...")
    except Exception as e:
        print(f"❌ Error: {e}")
        exit(1)
    
    # Test 3: Enviar email de prueba
    print("\n📧 PASO 3: Enviar email de prueba")
    
    test_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <title>Test Graph API</title>
    </head>
    <body style="font-family: Arial, sans-serif; padding: 20px;">
        <h1 style="color: #0078d4;">✅ Microsoft Graph API Funciona!</h1>
        <p>Email enviado exitosamente usando <strong>Client Credentials Flow</strong>.</p>
        <p><strong>Fecha:</strong> {datetime.now().strftime("%d/%m/%Y %H:%M:%S")}</p>
        
        <div style="background-color: #e7f3ff; padding: 15px; border-left: 4px solid #0078d4; margin: 20px 0;">
            <h3>✨ Ventajas de este método:</h3>
            <ul>
                <li>✅ Sin navegador ni autenticación interactiva</li>
                <li>✅ Sin redirect URI</li>
                <li>✅ Solo endpoint + credenciales</li>
                <li>✅ Funciona INMEDIATAMENTE</li>
                <li>✅ 100% compatible con código existente</li>
            </ul>
        </div>
        
        <hr>
        <p style="color: #666; font-size: 12px;">
            <em>Sistema de Email Automático - SUM VEHÍCULOS</em>
        </p>
    </body>
    </html>
    """
    
    test_file = "test_graph_simple.html"
    with open(test_file, 'w', encoding='utf-8') as f:
        f.write(test_html)
    
    try:
        result = send_dashboard_email(
            html_file_path=test_file,
            recipients=["diegojavier20010@gmail.com"]  # Cambiar por tu email
        )
        
        print(f"\n📊 Resultados:")
        print(f"   - Éxito: {'✅ SÍ' if result['success'] else '❌ NO'}")
        print(f"   - Enviados: {result['total_sent']}")
        print(f"   - Errores: {result['total_errors']}")
        
        if result['sent_to']:
            print(f"   - Destinatarios: {', '.join(result['sent_to'])}")
        
        if result['errors']:
            print(f"\n❌ Detalles de errores:")
            for error in result['errors']:
                print(f"   • {error}")
        
    except Exception as e:
        print(f"❌ Error en test: {e}")
    finally:
        if os.path.exists(test_file):
            os.remove(test_file)
    
    print("\n" + "="*70)
    print("🎉 Test completado")
    print("="*70)
    print("\nSi recibiste el email, ¡todo funciona perfecto!")
    print("Ahora puedes reemplazar email_service_gmail.py con este archivo.\n")
