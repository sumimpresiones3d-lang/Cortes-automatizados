"""
Generador de PDF local usando pdfkit + wkhtmltopdf
Sin límites de API, completamente local
"""
import pdfkit
import os
import logging
import shutil
from pathlib import Path

log = logging.getLogger(__name__)

def setup_wkhtmltopdf():
    """Detecta la ubicación de wkhtmltopdf automáticamente (Windows/Linux/macOS).
    - Soporta override con env var `WKHTMLTOPDF_PATH`
    - Detecta en PATH con `shutil.which`
    - Prueba rutas comunes por sistema
    """
    env_path = os.getenv("WKHTMLTOPDF_PATH")
    if env_path:
        if env_path == "wkhtmltopdf" and shutil.which("wkhtmltopdf"):
            return {"path_wkhtmltopdf": "wkhtmltopdf"}
        if os.path.exists(env_path):
            return {"path_wkhtmltopdf": env_path}

    which_path = shutil.which("wkhtmltopdf")
    if which_path:
        return {"path_wkhtmltopdf": which_path}

    possible_paths = [
        # Windows
        r"C:\\Program Files\\wkhtmltopdf\\bin\\wkhtmltopdf.exe",
        r"C:\\Program Files (x86)\\wkhtmltopdf\\bin\\wkhtmltopdf.exe",
        r"C:\\wkhtmltopdf\\bin\\wkhtmltopdf.exe",
        # Linux
        "/usr/bin/wkhtmltopdf",
        "/usr/local/bin/wkhtmltopdf",
        "/snap/bin/wkhtmltopdf",
        "/opt/wkhtmltopdf/bin/wkhtmltopdf",
        # macOS (Homebrew / MacPorts)
        "/opt/homebrew/bin/wkhtmltopdf",
        "/usr/local/opt/wkhtmltopdf/bin/wkhtmltopdf",
        "/opt/local/bin/wkhtmltopdf",
    ]

    for path in possible_paths:
        if os.path.exists(path):
            return {"path_wkhtmltopdf": path}

    return None

def html_to_pdf_local(html_file_path, pdf_output_path=None):
    """
    Convierte HTML a PDF usando wkhtmltopdf local
    
    Args:
        html_file_path: Ruta al archivo HTML
        pdf_output_path: Ruta de salida PDF (opcional)
    
    Returns:
        str|None: Ruta del PDF generado o None si falló
    """
    try:
        html_path = Path(html_file_path)
        if not html_path.exists():
            log.error(f"Archivo HTML no encontrado: {html_file_path}")
            return None
        
        # Ruta de salida
        if not pdf_output_path:
            # Si el HTML está en .../downloads/dashboard_html, guardar PDF en .../downloads/dashboard_pdf
            try:
                parent_name = html_path.parent.name.lower()
            except Exception:
                parent_name = ""
            if parent_name == "dashboard_html":
                pdf_dir = html_path.parent.parent / "dashboard_pdf"
                pdf_dir.mkdir(parents=True, exist_ok=True)
                pdf_output_path = pdf_dir / f"{html_path.stem}.pdf"
            else:
                pdf_output_path = html_path.with_suffix('.pdf')
        
        # Configurar wkhtmltopdf
        config = setup_wkhtmltopdf()
        if not config:
            log.error("wkhtmltopdf no encontrado. Instálalo desde: https://wkhtmltopdf.org/downloads.html")
            return None
        
        # Opciones de PDF
        options = {
            'page-size': 'A4',
            'margin-top': '0.75in',
            'margin-right': '0.75in',
            'margin-bottom': '0.75in',
            'margin-left': '0.75in',
            'encoding': "UTF-8",
            'no-outline': None,
            'enable-local-file-access': None,
            'print-media-type': None,
            'background': None
        }
        
        log.info(f"Generando PDF local: {html_file_path} -> {pdf_output_path}")

        # Generar PDF
        pdfkit.from_file(
            str(html_path),
            str(pdf_output_path),
            options=options,
            configuration=pdfkit.configuration(wkhtmltopdf=config["path_wkhtmltopdf"]) 
        )
        
        # Verificar que se creó
        pdf_path = Path(pdf_output_path)
        if pdf_path.exists():
            file_size = pdf_path.stat().st_size
            log.info(f"PDF generado: {pdf_output_path}")
            log.info(f"Tamaño del PDF: {file_size / 1024:.1f} KB")
            return str(pdf_output_path)
        else:
            log.error("PDF no se generó correctamente")
            return None
            
    except Exception as e:
        log.error(f"Error generando PDF local: {e}")
        return None

def html_content_to_pdf_local(html_content, pdf_output_path):
    """
    Convierte contenido HTML directo a PDF
    
    Args:
        html_content: String con HTML completo
        pdf_output_path: Ruta donde guardar el PDF
    
    Returns:
        str|None: Ruta del PDF o None si falló
    """
    try:
        config = setup_wkhtmltopdf()
        if not config:
            log.error("wkhtmltopdf no encontrado")
            return None
        
        options = {
            'page-size': 'A4',
            'margin-top': '0.75in',
            'margin-right': '0.75in', 
            'margin-bottom': '0.75in',
            'margin-left': '0.75in',
            'encoding': "UTF-8",
            'no-outline': None,
            'enable-local-file-access': None,
            'print-media-type': None
        }
        
        # Generar desde string HTML
        pdfkit.from_string(
            html_content,
            pdf_output_path,
            options=options,
            configuration=pdfkit.configuration(wkhtmltopdf=config["path_wkhtmltopdf"]) 
        )
        
        if Path(pdf_output_path).exists():
            log.info(f"PDF generado desde contenido HTML: {pdf_output_path}")
            return pdf_output_path
        else:
            return None
            
    except Exception as e:
        log.error(f"Error generando PDF desde contenido: {e}")
        return None

if __name__ == "__main__":
    # Test simple por consola
    try:
        # Intentar color logging si existe el módulo del proyecto
        try:
            from app.src.log import setup_logging  # type: ignore
            setup_logging("INFO")
        except Exception:
            logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s:%(lineno)d - %(message)s")

        log.info("Test PDF Local")
        config = setup_wkhtmltopdf()
        if config:
            log.info(f"wkhtmltopdf encontrado: {config}")
            test_html = """
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset=\"UTF-8\">
                <title>Test PDF Local</title>
                <style>
                    body { font-family: Arial; margin: 20px; }
                    h1 { color: #2c3e50; }
                    table { width: 100%; border-collapse: collapse; }
                    th, td { border: 1px solid #ddd; padding: 8px; }
                    th { background: #34495e; color: white; }
                </style>
            </head>
            <body>
                <h1>Dashboard PDF Local</h1>
                <p>Generado localmente sin límites de API</p>
                <table>
                    <tr><th>Métrica</th><th>Valor</th></tr>
                    <tr><td>Producción</td><td>100 unidades</td></tr>
                    <tr><td>Cumplimiento</td><td>95%</td></tr>
                </table>
            </body>
            </html>
            """
            result = html_content_to_pdf_local(test_html, "test_local.pdf")
            if result:
                log.info("Test exitoso. Revisa test_local.pdf")
            else:
                log.error("Test falló al generar PDF")
        else:
            log.error("wkhtmltopdf no encontrado. Descárgalo: https://wkhtmltopdf.org/downloads.html")
    except Exception as e:
        log.error(f"Error en test: {e}")