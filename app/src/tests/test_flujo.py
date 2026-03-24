from pathlib import Path
from zoneinfo import ZoneInfo
import os
from selenium import webdriver

from ..stage1 import FlujoConfig, generate_flujo_report, FlujoError
from log import setup_logging, get_logger
from dotenv import load_dotenv
load_dotenv()


def build_driver(downloads_dir: Path) -> webdriver.Chrome:
    log = get_logger("main")
    downloads_dir.mkdir(parents=True, exist_ok=True)
    opts = webdriver.ChromeOptions()
    prefs = {
        "download.default_directory": str(downloads_dir.resolve()),
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "safebrowsing.enabled": True,
    }
    opts.add_experimental_option("prefs", prefs)

    headless_env = (os.getenv("HEADLESS", "1") or "").strip().lower()
    headless = headless_env not in ("0", "false", "no", "off")
    log.info(f"HEADLESS env: '{headless_env}' -> headless={headless}")
    if headless:
        opts.add_argument("--headless=new")
        log.debug("Chrome en modo headless")
    else:
        log.info("Chrome con UI visible (no headless)")

    if (os.getenv("CHROME_DETACH", "0") or "").strip().lower() in ("1", "true", "yes", "on"):
        opts.add_experimental_option("detach", True)
        log.debug("Chrome configurado con detach=True")

    opts.add_argument("--window-size=1920,1080")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    return webdriver.Chrome(options=opts)


def main() -> int:
    setup_logging()
    log = get_logger("main")
    log.info("Iniciando proceso de reporte FLUJO")
    base_url = os.getenv("ESUM_BASE_URL", "https://esum.red.pe/index.php")
    user = os.getenv("ESUM_USER", "72444207")
    password = os.getenv("ESUM_PASS", "72444207")

    tz = ZoneInfo(os.getenv("TZ", "America/Lima"))
    taller_text = os.getenv("ESUM_TALLER_TEXT", "VARI OVALO")
    taller_values = tuple(v.strip() for v in os.getenv("ESUM_TALLER_VALUES", "3,50").split(",") if v.strip())

    page_timeout = int(os.getenv("PAGE_TIMEOUT", "60"))
    download_timeout = int(os.getenv("DOWNLOAD_TIMEOUT", "180"))

    cfg = FlujoConfig(
        base_url=base_url,
        user=user,
        password=password,
        tz=tz,
        taller_text=taller_text,
        taller_values=taller_values,
        page_timeout=page_timeout,
        download_timeout=download_timeout,
    )

    downloads = Path("./app/src/downloads")
    log.debug(f"Descargas en: {downloads.resolve()}")
    driver = build_driver(downloads)
    log.info("WebDriver iniciado")

    try:
        out_path = generate_flujo_report(driver, downloads, cfg)
        log.info(f"FLUJO OK: {out_path}")
        # Aquí podrías llamar a db.insert_report(...) si ya tienes db.py
        return 0
    except FlujoError as e:
        log.error(f"FLUJO ERROR: {e}")
        return 1
    finally:
        try:
            keep_open = (os.getenv("KEEP_BROWSER_OPEN", "0") or "").strip().lower() in ("1", "true", "yes", "on")
            if keep_open:
                log.warning("KEEP_BROWSER_OPEN activo: el navegador quedará abierto")
            else:
                driver.quit()
                log.debug("WebDriver cerrado")
        except Exception as e:
            log.warning(f"Error al cerrar WebDriver: {e}")


if __name__ == "__main__":
    raise SystemExit(main())
