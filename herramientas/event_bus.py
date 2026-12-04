# =============================================================================
# herramientas/event_bus.py  —  Bus de Eventos Centralizado para Gaby
# =============================================================================
# Cola compartida que actúa como canal de comunicación asíncrono entre:
#   - cerebro.py     (consumidor principal)
#   - scheduler.py   (productor: tareas programadas)
#   - file_watcher.py (productor: cambios en disco)
#   - cualquier módulo proactivo futuro
#
# Patrón: cerebro.py registra su cola activa con set_cola().
#         Los productores llaman a poner_evento() sin necesitar referencia directa.
# =============================================================================
import queue as _queue_module
import threading

# Cola por defecto (se reemplaza por la real de voz_stt cuando el módulo de voz está activo)
_cola_activa: _queue_module.Queue = _queue_module.Queue()
_lock = threading.Lock()


def set_cola(cola: _queue_module.Queue) -> None:
    """
    Registra la cola activa del sistema.
    Llamado desde cerebro.py en main() con la cola real (de voz_stt o la local).
    """
    global _cola_activa
    with _lock:
        _cola_activa = cola


def get_cola() -> _queue_module.Queue:
    """Devuelve la cola activa registrada."""
    with _lock:
        return _cola_activa


def poner_evento(mensaje: str) -> None:
    """
    Inyecta un evento de texto en el bucle principal de Gaby.
    Es thread-safe: puede llamarse desde cualquier hilo.

    El mensaje aparecerá como si Alen lo hubiera dicho —
    Gaby lo procesará con el LLM y responderá.
    """
    with _lock:
        _cola_activa.put(mensaje)
