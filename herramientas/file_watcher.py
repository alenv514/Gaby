# =============================================================================
# herramientas/file_watcher.py  —  Vigilante de Archivos y Carpetas
# =============================================================================
# Detecta cambios en el sistema de archivos y avisa a Gaby proactivamente:
#   - Archivo nuevo en Descargas → "Alen, llegó 'informe.pdf' a Descargas"
#   - Script modificado → "Alen, cerebro.py cambió. ¿Quieres que lo revise?"
#   - Carpeta de proyecto → avisa cuando hay actividad
#
# Requiere: pip install watchdog
# =============================================================================
import atexit
import os
import time
import threading
from pathlib import Path
from typing import Dict, Any, List, Optional

try:
    from watchdog.observers import Observer
    from watchdog.events import (
        FileSystemEventHandler,
        FileCreatedEvent,
        FileModifiedEvent,
        FileDeletedEvent,
        FileMovedEvent,
    )
    _WATCHDOG_OK = True
except ImportError:
    _WATCHDOG_OK = False
    FileSystemEventHandler = object  # Fallback si watchdog no está instalado

# Cola de eventos — registrada desde cerebro.py mediante iniciar()
_cola_eventos: Any = None
_cola_lock = threading.Lock()

# Observadores activos { nombre: Observer }
_OBSERVADORES: Dict[str, Any] = {}
_OBS_LOCK = threading.Lock()


# =============================================================================
# Inicialización (llamado desde cerebro.py)
# =============================================================================
def iniciar(cola_eventos) -> None:
    """
    Conecta el file_watcher con la cola de eventos de Gaby.
    Llamar desde cerebro.py en main() DESPUÉS de inicializar la cola.
    """
    global _cola_eventos
    with _cola_lock:
        _cola_eventos = cola_eventos


# =============================================================================
# Handler de eventos de watchdog
# =============================================================================
class _GabyHandler(FileSystemEventHandler):
    """Handler que filtra y convierte eventos del filesystem en mensajes para Gaby."""

    def __init__(
        self,
        nombre_watcher: str,
        extensiones_ignorar: List[str] = None,
        solo_extensiones: List[str] = None,
        mensaje_template: str = None,
    ):
        super().__init__()
        self.nombre = nombre_watcher
        self.ignorar = set(extensiones_ignorar or [
            ".tmp", ".lock", ".pyc", ".pyo", "__pycache__"
        ])
        self.solo = set(solo_extensiones or [])
        self.template = mensaje_template
        self._ultimo_evento: float = 0
        self._DEBOUNCE = 2.0  # Segundos mínimos entre eventos del mismo tipo

    def _debe_ignorar(self, ruta: str) -> bool:
        """Filtra eventos de archivos temporales, cache y rutas irrelevantes."""
        p = Path(ruta)
        # Ignorar carpetas ocultas y __pycache__
        for parte in p.parts:
            if parte.startswith(".") or parte == "__pycache__":
                return True
        # Filtrar por extensión si hay restricciones
        ext = p.suffix.lower()
        if ext in self.ignorar:
            return True
        if self.solo and ext not in self.solo:
            return True
        return False

    def _debounce_ok(self) -> bool:
        """Evita spamear eventos en ráfagas rápidas (ej: guardado automático del IDE)."""
        ahora = time.monotonic()
        if ahora - self._ultimo_evento < self._DEBOUNCE:
            return False
        self._ultimo_evento = ahora
        return True

    def _notificar(self, mensaje: str) -> None:
        with _cola_lock:
            cola = _cola_eventos
        if cola is not None and self._debounce_ok():
            cola.put(mensaje)

    def on_created(self, event):
        if event.is_directory or self._debe_ignorar(event.src_path):
            return
        nombre = Path(event.src_path).name
        if self.template:
            msg = self.template.format(evento="nuevo archivo", nombre=nombre, ruta=event.src_path)
        else:
            msg = f"[Watcher '{self.nombre}'] Nuevo archivo detectado: '{nombre}'"
        self._notificar(msg)

    def on_modified(self, event):
        if event.is_directory or self._debe_ignorar(event.src_path):
            return
        nombre = Path(event.src_path).name
        if self.template:
            msg = self.template.format(evento="archivo modificado", nombre=nombre, ruta=event.src_path)
        else:
            msg = f"[Watcher '{self.nombre}'] Archivo modificado: '{nombre}'"
        self._notificar(msg)

    def on_deleted(self, event):
        if event.is_directory or self._debe_ignorar(event.src_path):
            return
        nombre = Path(event.src_path).name
        msg = f"[Watcher '{self.nombre}'] Archivo eliminado: '{nombre}'"
        self._notificar(msg)

    def on_moved(self, event):
        if event.is_directory or self._debe_ignorar(event.dest_path):
            return
        src = Path(event.src_path).name
        dst = Path(event.dest_path).name
        msg = f"[Watcher '{self.nombre}'] Archivo renombrado: '{src}' → '{dst}'"
        self._notificar(msg)


# =============================================================================
# API pública — Herramientas para Gaby (tool calls)
# =============================================================================
def observar_carpeta(
    ruta: str,
    nombre: str,
    mensaje_personalizado: str = "",
    solo_extensiones: str = "",
    recursivo: bool = True,
) -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Comienza a vigilar una carpeta. Cuando detecta cambios, avisa a Gaby.

    Args:
        ruta: Ruta de la carpeta a vigilar (ej: C:\\Users\\...\\Downloads)
        nombre: Identificador único para este watcher (ej: "descargas", "proyecto")
        mensaje_personalizado: Template del mensaje. Usa {evento}, {nombre}, {ruta}.
                               Si se omite, usa un mensaje estándar.
        solo_extensiones: Extensiones separadas por coma (ej: ".py,.js"). Vacío = todas.
        recursivo: Si vigilar subcarpetas también (True por defecto).
    """
    if not _WATCHDOG_OK:
        return (
            "watchdog no está instalado.\n"
            "Para activar el File Watcher, ejecuta:\n"
            "  .venv\\Scripts\\pip install watchdog"
        )

    ruta_path = Path(ruta).expanduser()
    if not ruta_path.exists():
        return f"La ruta '{ruta}' no existe. Verifica que la carpeta esté creada."
    if not ruta_path.is_dir():
        return f"'{ruta}' no es una carpeta."

    with _OBS_LOCK:
        if nombre in _OBSERVADORES:
            _OBSERVADORES[nombre].stop()
            _OBSERVADORES[nombre].join(timeout=2)
            del _OBSERVADORES[nombre]

    # Parsear extensiones
    exts = [e.strip() if e.strip().startswith(".") else f".{e.strip()}"
            for e in solo_extensiones.split(",") if e.strip()] if solo_extensiones else []

    # Template del mensaje
    template = mensaje_personalizado if mensaje_personalizado else None

    handler = _GabyHandler(
        nombre_watcher=nombre,
        solo_extensiones=exts,
        mensaje_template=template,
    )
    observer = Observer()
    observer.schedule(handler, str(ruta_path), recursive=recursivo)
    observer.daemon = True
    observer.start()

    with _OBS_LOCK:
        _OBSERVADORES[nombre] = observer

    filtro = f" (solo {solo_extensiones})" if solo_extensiones else " (todos los archivos)"
    return (
        f"Vigilando '{ruta_path}'{filtro}.\n"
        f"  Nombre watcher: '{nombre}'\n"
        f"  Recursivo:      {'Sí' if recursivo else 'No'}\n"
        f"  Gaby te avisará cuando detecte cambios."
    )


def detener_watcher(nombre: str) -> str:
    """[Nivel 1 — Reversible / Cotidiano] Detiene un File Watcher por su nombre."""
    with _OBS_LOCK:
        if nombre not in _OBSERVADORES:
            activos = list(_OBSERVADORES.keys())
            if activos:
                return f"No existe watcher '{nombre}'. Activos: {', '.join(activos)}"
            return "No hay watchers activos."
        observer = _OBSERVADORES.pop(nombre)

    try:
        observer.stop()
        observer.join(timeout=3)
        return f"Watcher '{nombre}' detenido."
    except Exception as e:
        return f"Error al detener watcher '{nombre}': {e}"


def detener_todos() -> None:
    """Detiene limpiamente todos los File Watchers activos al cerrar Gaby."""
    with _OBS_LOCK:
        activos = list(_OBSERVADORES.values())
        _OBSERVADORES.clear()
    for obs in activos:
        try:
            obs.stop()
            obs.join(timeout=2.0)
        except Exception:
            pass


atexit.register(detener_todos)


def listar_watchers() -> str:
    """[Nivel 0 — Solo lectura] Lista todos los File Watchers activos."""
    if not _WATCHDOG_OK:
        return "watchdog no está instalado. Instala con: pip install watchdog"

    with _OBS_LOCK:
        if not _OBSERVADORES:
            return "No hay watchers activos en este momento."

        lineas = [f"File Watchers activos ({len(_OBSERVADORES)}):\n"]
        for nombre, obs in _OBSERVADORES.items():
            estado = "Ejecutando" if obs.is_alive() else "Detenido"
            lineas.append(f"  [{nombre}] — {estado}")
        return "\n".join(lineas)


def vigilar_descargas(mensaje: str = "") -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Atajo: activa el watcher en la carpeta de Descargas del usuario.
    Cuando llega un archivo nuevo, Gaby avisa proactivamente.
    """
    descargas = Path.home() / "Downloads"
    if not descargas.exists():
        descargas = Path.home() / "Descargas"
    if not descargas.exists():
        return f"No se encontró la carpeta de Descargas en {Path.home()}"

    template = (
        mensaje if mensaje
        else f"[Descarga] Llegó un archivo nuevo: '{{nombre}}'. ¿Quieres que haga algo con él?"
    )
    return observar_carpeta(
        ruta=str(descargas),
        nombre="descargas",
        mensaje_personalizado=template,
        recursivo=False,  # Solo la raíz de Descargas
    )


# =============================================================================
# Registro de herramientas
# =============================================================================
TOOLS_MAP: Dict[str, Any] = {
    "observar_carpeta":   observar_carpeta,
    "detener_watcher":    detener_watcher,
    "listar_watchers":    listar_watchers,
    "vigilar_descargas":  vigilar_descargas,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "vigilar_descargas",
            "description": "[Nivel 1 — Reversible / Cotidiano] Activa la vigilancia de la carpeta Descargas. Gaby te avisa proactivamente cuando llega un archivo nuevo. Úsalo cuando Alen diga 'avísame cuando llegue el archivo' o similar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mensaje": {"type": "string", "description": "Mensaje personalizado al detectar una descarga. Si se omite, usa un mensaje estándar."}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "observar_carpeta",
            "description": "[Nivel 1 — Reversible / Cotidiano] Vigila una carpeta específica y avisa a Gaby cuando detecta archivos nuevos, modificados o eliminados. Ideal para monitorear proyectos, carpetas de trabajo o cualquier directorio.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta":                {"type": "string", "description": "Ruta completa de la carpeta a vigilar."},
                    "nombre":              {"type": "string", "description": "Nombre identificador del watcher (ej: 'proyecto', 'documentos', 'logs')."},
                    "mensaje_personalizado": {"type": "string", "description": "Template del mensaje. Usa {evento}, {nombre}, {ruta} como placeholders."},
                    "solo_extensiones":    {"type": "string", "description": "Extensiones a vigilar separadas por coma (ej: '.py,.js'). Vacío = todas."},
                    "recursivo":           {"type": "boolean", "description": "Si vigilar subcarpetas también (por defecto True)."}
                },
                "required": ["ruta", "nombre"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "detener_watcher",
            "description": "[Nivel 1 — Reversible / Cotidiano] Detiene la vigilancia de una carpeta por su nombre.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre": {"type": "string", "description": "Nombre del watcher a detener."}
                },
                "required": ["nombre"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "listar_watchers",
            "description": "[Nivel 0 — Solo lectura] Lista todos los File Watchers activos y su estado.",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
]
