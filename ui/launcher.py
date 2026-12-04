# =============================================================================
# ui/launcher.py  —  Abre el navegador automáticamente al iniciar Gaby
# =============================================================================
import threading
import time
import webbrowser


def abrir_navegador(puerto: int = 5050, delay: float = 2.0) -> None:
    """
    Abre el navegador en la UI de Gaby tras un breve delay para que
    el servidor Flask tenga tiempo de arrancar.
    Llamado desde cerebro.py en un hilo daemon.
    """
    def _abrir():
        time.sleep(delay)
        url = f"http://127.0.0.1:{puerto}"
        print(f"   [UI] Abriendo interfaz visual en {url}")
        webbrowser.open(url)

    t = threading.Thread(target=_abrir, daemon=True, name="Gaby-UI-Launcher")
    t.start()
