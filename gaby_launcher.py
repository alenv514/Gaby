# =============================================================================
# gaby_launcher.py  —  Punto de entrada principal con ventana nativa
# =============================================================================
# Arranca Gaby como aplicación de escritorio:
#   • Una ventana nativa (pywebview) sin barra de navegador
#   • Un ícono en la bandeja del sistema (pystray)
#   • El CMD queda visible para logs técnicos
#
# Uso: .venv\Scripts\python gaby_launcher.py
#   o: doble clic en "Gaby.bat" (reemplaza a iniciar_gaby.bat)
# =============================================================================
import os
import sys
import threading
import time
import socket as _socket

# --- Señal para que cerebro.py no abra el navegador (pywebview lo hace) ---
os.environ["GABY_PYWEBVIEW"] = "1"

# --- Asegurar que el directorio raíz de Gaby está en el path ---
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


# =============================================================================
# 1. Arrancar Gaby (cerebro.py) en un hilo daemon
# =============================================================================
def _run_gaby():
    try:
        import cerebro
        cerebro.main()
    except Exception as e:
        print(f"[Launcher] Error en cerebro: {e}")


print("=" * 60)
print("  GABY ARQUITECTA — Iniciando sistema...")
print("=" * 60)

t_gaby = threading.Thread(target=_run_gaby, daemon=True, name="Gaby-Cerebro")
t_gaby.start()


# =============================================================================
# 2. Esperar a que el servidor Flask esté listo
# =============================================================================
_UI_PORT = int(os.environ.get("GABY_UI_PORT", "5050"))


def _esperar_flask(puerto: int = _UI_PORT, timeout: float = 30.0) -> bool:
    """Polling hasta que localhost:puerto acepte conexiones."""
    inicio = time.time()
    while time.time() - inicio < timeout:
        try:
            s = _socket.create_connection(("127.0.0.1", puerto), timeout=0.5)
            s.close()
            return True
        except OSError:
            time.sleep(0.4)
    return False

print(f"[Launcher] Esperando que la UI de Gaby Arquitecta arranque en puerto {_UI_PORT}...")
if _esperar_flask():
    print("[Launcher] Servidor UI listo.")
else:
    print("[Launcher] Tiempo de espera agotado. Abriendo de todos modos...")


# =============================================================================
# 3. Ícono de la bandeja del sistema (pystray) en hilo separado
# =============================================================================
_window_ref = None  # Referencia global a la ventana pywebview


def _crear_icono_imagen():
    """Crea el ícono del tray: círculo vino con borde rosa dorado."""
    from PIL import Image, ImageDraw
    img  = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Círculo de relleno vino
    draw.ellipse([3, 3, 61, 61], fill=(139, 26, 74))
    # Borde rosa dorado
    draw.ellipse([3, 3, 61, 61], outline=(212, 114, 138), width=3)
    # Punto central brillante
    draw.ellipse([28, 28, 36, 36], fill=(245, 160, 181))
    return img


def _mostrar_ventana(icon, item):
    global _window_ref
    if _window_ref:
        try:
            _window_ref.show()
            _window_ref.restore()
        except Exception:
            pass


def _ejecutar_limpieza_cierre() -> None:
    """Detiene subsistemas y procesos hijos antes de terminar el proceso principal."""
    global _closing
    _closing = True
    try:
        import cerebro
        cerebro.cerrar_subsistemas_gaby()
    except Exception:
        pass


def _salir(icon, item):
    _ejecutar_limpieza_cierre()
    try:
        icon.stop()
    except Exception:
        pass
    global _window_ref
    if _window_ref:
        try:
            _window_ref.destroy()
        except Exception:
            pass
    os._exit(0)


def _run_tray():
    import pystray
    menu = pystray.Menu(
        pystray.MenuItem("Abrir Gaby Arquitecta", _mostrar_ventana, default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Salir", _salir),
    )
    tray = pystray.Icon(
        name="GabyArquitecta",
        icon=_crear_icono_imagen(),
        title="Gaby Arquitecta",
        menu=menu,
    )
    tray.run()


t_tray = threading.Thread(target=_run_tray, daemon=True, name="Gaby-Tray")
t_tray.start()


# =============================================================================
# 4. Ventana pywebview (debe correr en el hilo principal)
# =============================================================================
import webview

# Cerrar ventana → minimizar al tray en vez de matar el proceso
_closing = False

def _on_closed():
    """Al cerrar la ventana X, ocultar en vez de terminar."""
    global _closing
    if not _closing:
        try:
            _window_ref.hide()
        except Exception:
            pass

_window_ref = webview.create_window(
    title            = "Gaby Arquitecta",
    url              = f"http://127.0.0.1:{_UI_PORT}",
    width            = 1000,
    height           = 700,
    min_size         = (700, 500),
    resizable        = True,
    background_color = "#080005",
    on_top           = False,
)

print("[Launcher] Abriendo ventana de Gaby...")
webview.start(debug=False)

# Si webview.start() termina, limpiar subsistemas y salir limpiamente
_ejecutar_limpieza_cierre()
os._exit(0)
