# =============================================================================
# herramientas/vision.py - Visión de Pantalla y Conciencia Visual (Screen Awareness)
# =============================================================================
"""Módulo de visión de pantalla para Gaby.

Permite capturar el escritorio interactivo de Windows en tiempo real,
detectar la ventana activa en primer plano y procesar imágenes mediante
modelos de visión multimodales locales (como moondream en Ollama).
"""

import os
import io
import time
import base64
import ctypes
import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

from PIL import Image, ImageGrab

try:
    from .sistema import _resolver_ruta
except ImportError:
    def _resolver_ruta(ruta: str) -> str:
        p = Path(ruta)
        if p.is_absolute():
            return str(p)
        return str(Path.home() / "Desktop" / ruta)


# =============================================================================
# VINCULACIÓN AL ESCRITORIO INTERACTIVO DE WINDOWS
# =============================================================================
def _vincular_escritorio_interactivo() -> bool:
    """Vincula el hilo actual al escritorio interactivo activo de Windows (WinSta0)."""
    try:
        user32 = ctypes.windll.user32
        # DESKTOP_READOBJECTS = 0x0001, DESKTOP_CREATEWINDOW = 0x0002, GENERIC_ALL = 0x01FF
        hdesk = user32.OpenInputDesktop(0, False, 0x01FF)
        if not hdesk:
            hdesk = user32.OpenDesktopW("Default", 0, False, 0x01FF)
        if hdesk:
            user32.SetThreadDesktop(hdesk)
            return True
    except Exception:
        pass
    return False


def _obtener_ventana_activa() -> str:
    """Obtiene el título de la ventana que el usuario tiene en primer plano."""
    try:
        _vincular_escritorio_interactivo()
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buff = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buff, length + 1)
            return buff.value.strip()
    except Exception:
        pass
    return ""


def _capturar_pantalla_cruda() -> Image.Image:
    """Captura la pantalla completa vinculando el hilo al escritorio interactivo."""
    _vincular_escritorio_interactivo()
    try:
        return ImageGrab.grab(all_screens=True)
    except Exception:
        return ImageGrab.grab()


def _optimizar_imagen_para_vision(img: Image.Image, ancho_max: int = 1280, calidad: int = 85) -> str:
    """Redimensiona la imagen proporcionalmente y la codifica a JPEG Base64."""
    img_rgb = img.convert("RGB")
    ancho, alto = img_rgb.size
    if ancho > ancho_max:
        nuevo_alto = int(alto * (ancho_max / ancho))
        img_rgb = img_rgb.resize((ancho_max, nuevo_alto), Image.Resampling.LANCZOS)

    buffer = io.BytesIO()
    img_rgb.save(buffer, format="JPEG", quality=calidad, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("utf-8")


# =============================================================================
# HERRAMIENTAS PÚBLICAS
# =============================================================================
def ver_pantalla(pregunta: str = "Describe lo que ves en la pantalla en detalle.") -> str:
    """[Nivel 0 — Solo lectura] Captura la pantalla completa de la laptop y la ventana activa para análisis visual."""
    try:
        ventana_activa = _obtener_ventana_activa()
        img = _capturar_pantalla_cruda()
        imagen_b64 = _optimizar_imagen_para_vision(img, ancho_max=1280, calidad=85)

        # Marcador estructurado para intercepción directa en cerebro.py
        marcador = f"__IMAGEN_PANTALLA__:{imagen_b64}"
        if ventana_activa:
            marcador += f"__VENTANA__:{ventana_activa}"
        marcador += "__FIN_IMAGEN__"
        return marcador

    except Exception as e:
        return f"Error al capturar la pantalla para análisis visual: {str(e)}"


def guardar_captura_pantalla(nombre_archivo: str = "", carpeta: str = "Escritorio") -> str:
    """[Nivel 1 — Reversible / Cotidiano] Toma una captura de pantalla a máxima resolución y la guarda en disco."""
    try:
        ahora = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        if not nombre_archivo or not nombre_archivo.strip():
            nombre_final = f"captura_{ahora}.png"
        else:
            nombre_limpio = nombre_archivo.strip()
            if not (nombre_limpio.endswith(".png") or nombre_limpio.endswith(".jpg")):
                nombre_limpio += ".png"
            nombre_final = nombre_limpio

        # Resolver directorio destino
        carpeta_destino = carpeta.strip() if carpeta else "Escritorio"
        if not os.path.isabs(carpeta_destino):
            carpeta_res = _resolver_ruta(carpeta_destino)
            if not os.path.isdir(carpeta_res):
                carpeta_res = str(Path.home() / "Desktop")
        else:
            carpeta_res = carpeta_destino

        os.makedirs(carpeta_res, exist_ok=True)
        ruta_completa = os.path.join(carpeta_res, nombre_final)

        # Captura y guardado en máxima resolución
        img = _capturar_pantalla_cruda()
        img.save(ruta_completa)

        return f"Captura de pantalla guardada exitosamente en:\n{ruta_completa}"
    except Exception as e:
        return f"Error al guardar captura de pantalla: {str(e)}"


# =============================================================================
# MAPA DE HERRAMIENTAS Y ESQUEMAS DE FUNCTION CALLING
# =============================================================================
TOOLS_MAP: Dict[str, Any] = {
    "ver_pantalla": ver_pantalla,
    "guardar_captura_pantalla": guardar_captura_pantalla,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "ver_pantalla",
            "description": "[Nivel 0 — Solo lectura] Captura la pantalla actual de la laptop de Alen y la ventana activa en primer plano para analizarla visualmente con tu modelo de visión. Úsala cuando Alen te pregunte qué tiene en pantalla, qué dice un error, qué código hay abierto o qué video está viendo.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pregunta": {
                        "type": "string",
                        "description": "Pregunta o indicación específica de lo que se desea analizar en la pantalla. Ej: '¿Qué error muestra la terminal?', '¿Qué página web o video está abierto?'"
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "guardar_captura_pantalla",
            "description": "[Nivel 1 — Cotidiano] Toma una captura de pantalla completa a resolución nativa y la guarda como archivo PNG en el Escritorio o carpeta seleccionada.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_archivo": {
                        "type": "string",
                        "description": "Nombre deseado del archivo. Ej: 'screenshot.png', 'error_codigo.png'. Si se omite, se genera con fecha y hora."
                    },
                    "carpeta": {
                        "type": "string",
                        "description": "Carpeta donde guardar la imagen. Por defecto 'Escritorio'."
                    }
                },
                "required": []
            }
        }
    }
]
