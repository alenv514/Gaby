# =============================================================================
# ui/server.py  —  Servidor Flask + WebSocket para la UI de Gaby
# =============================================================================
# Expone la interfaz visual en http://localhost:5000
# Recibe eventos de cerebro.py (estado, mensajes) y voz_tts.py (amplitud)
# y los reenvía al navegador en tiempo real vía WebSocket.
# =============================================================================
import threading
import logging
import os
import secrets
from flask import Flask, send_from_directory
from flask_socketio import SocketIO, emit

# Silenciar el flood de peticiones HTTP GET/POST /socket.io/ de Werkzeug en consola
logging.getLogger("werkzeug").setLevel(logging.ERROR)

_PORT = int(os.environ.get("GABY_UI_PORT", "5050"))
_STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
_ALLOWED_ORIGINS = [
    f"http://127.0.0.1:{_PORT}",
    f"http://localhost:{_PORT}",
]

app = Flask(__name__, static_folder=_STATIC_DIR)
app.config["SECRET_KEY"] = secrets.token_hex(32)

socketio = SocketIO(
    app,
    cors_allowed_origins=_ALLOWED_ORIGINS,
    async_mode="threading",
    # Werkzeug no soporta upgrade HTTP→WebSocket. Forzamos long-polling,
    # que es igualmente rápido para una app local y elimina el error 500.
    allow_upgrades=False,
    transports=["polling"],
    logger=False,
    engineio_logger=False,
)

# Estado global (para enviarlo al cliente cuando reconecta)
from collections import deque
_estado_actual: str = "durmiendo"
_voz_activa: bool = True
_progreso_actual = {"detalle": "", "fase": "durmiendo"}
_historial_ui: deque = deque(maxlen=80)
_cola_eventos = None
_lock = threading.Lock()

# --- Confirmación de seguridad (bidireccional UI ↔ cerebro) ---
import queue as _queue
_seguridad_lock    = threading.Lock()     # Serializa solicitudes concurrentes al modal
_seguridad_event   = threading.Event()    # Señal de que llegó respuesta
_seguridad_cola    = _queue.Queue()       # Lleva el 'si'/'no' de vuelta al cerebro


# =============================================================================
# Rutas HTTP
# =============================================================================
@app.route("/")
def index():
    return send_from_directory(_STATIC_DIR, "index.html", max_age=0)


@app.route("/<path:filename>")
def static_files(filename):
    return send_from_directory(_STATIC_DIR, filename, max_age=0)


# =============================================================================
# Eventos WebSocket → desde el navegador
# =============================================================================
def _emitir_estado_cliente(incluir_historial: bool = True) -> None:
    """Sincroniza estado, voz, progreso y opcionalmente historial al cliente actual."""
    with _lock:
        estado = _estado_actual
        voz = _voz_activa
        progreso = dict(_progreso_actual)
        historial = list(_historial_ui) if incluir_historial else []
    emit("gaby_estado", {"estado": estado})
    emit("voz_estado", {"activo": voz})
    emit("gaby_progreso", progreso)
    if historial:
        emit("historial_ui", {"mensajes": historial})


@socketio.on("connect")
def handle_connect():
    """Al conectar, sincronizar estado, voz, progreso e historial de sesión al cliente."""
    _emitir_estado_cliente(incluir_historial=True)


@socketio.on("solicitar_estado")
def handle_solicitar_estado():
    """Re-sincroniza estado tras completar el handshake (evita eventos perdidos pre-ACK)."""
    _emitir_estado_cliente(incluir_historial=False)


@socketio.on("disconnect")
def handle_disconnect():
    """Al desconectar la UI, liberar cualquier bloqueo temporal de Push-to-Talk."""
    try:
        from herramientas.voz_stt import set_ptt_chat_bloqueado
        set_ptt_chat_bloqueado(False)
    except Exception:
        pass


@socketio.on("enviar_texto")
def handle_texto(data):
    """El usuario escribe en la UI → guardar en historial de sesión y meterlo en la cola."""
    global _cola_eventos
    with _lock:
        cola = _cola_eventos
    texto = ((data or {}).get("texto") or "").strip()
    if texto:
        with _lock:
            _historial_ui.append({"role": "alen", "texto": texto})
        try:
            emit("mensaje_nuevo", {"role": "alen", "texto": texto}, broadcast=True, include_self=False)
        except Exception:
            pass
        if cola is not None:
            cola.put(texto)


@socketio.on("toggle_voz")
def handle_toggle_voz(data):
    """Enciende o apaga las respuestas por voz (TTS) desde el botón del chat."""
    activo = bool((data or {}).get("activo", True))
    set_voz_activa(activo)
    if not activo:
        interrumpido = False
        try:
            from herramientas.voz_tts import interrumpir_voz, esta_hablando
            if esta_hablando():
                interrumpir_voz()
                interrumpido = True
        except Exception:
            pass
        with _lock:
            estaba_hablando = (_estado_actual == "hablando")
        if interrumpido or estaba_hablando:
            emitir_estado("durmiendo")


@socketio.on("chat_foco")
def handle_chat_foco(data):
    """Bloquea Push-to-Talk [M] mientras el usuario está en la sección del chat."""
    try:
        from herramientas.voz_stt import set_ptt_chat_bloqueado
        activo = bool((data or {}).get("activo", False))
        set_ptt_chat_bloqueado(activo)
    except Exception:
        pass


@socketio.on("security_response")
def handle_security_response(data):
    """El usuario aprobó o negó la alerta de seguridad desde la UI."""
    respuesta = (data.get("respuesta") or "no").strip().lower()
    _seguridad_cola.put(respuesta)
    _seguridad_event.set()


@socketio.on("ptt_estado")
def handle_ptt_estado(data):
    """Sincroniza el estado Push-to-Talk (tecla M) presionado/soltado desde la UI."""
    try:
        from herramientas.voz_stt import set_ptt_ui_estado
        activo = bool((data or {}).get("activo", False))
        set_ptt_ui_estado(activo)
    except Exception:
        pass


# =============================================================================
# API pública — llamada desde cerebro.py y voz_tts.py
# =============================================================================
def esta_voz_activa() -> bool:
    """Devuelve True si el audio TTS de Gaby está encendido en la UI."""
    with _lock:
        return _voz_activa


def set_voz_activa(activo: bool) -> None:
    """Actualiza el estado de voz (ON/OFF) y lo sincroniza con los clientes UI."""
    global _voz_activa
    with _lock:
        _voz_activa = bool(activo)
    try:
        socketio.emit("voz_estado", {"activo": bool(activo)})
    except Exception:
        pass


def emitir_progreso(detalle: str, fase: str = "pensando") -> None:
    """Emite qué está haciendo Gaby en tiempo real hacia la UI ('Pensando...', 'Ejecutando ...')."""
    global _progreso_actual
    payload = {"detalle": str(detalle or ""), "fase": str(fase or "pensando")}
    with _lock:
        _progreso_actual = payload
    try:
        socketio.emit("gaby_progreso", payload)
    except Exception:
        pass


def emitir_estado(estado: str) -> None:
    """
    Cambia el estado visual de Gaby.
    Estados: 'durmiendo' | 'escuchando' | 'pensando' | 'hablando'
    """
    global _estado_actual, _progreso_actual
    with _lock:
        _estado_actual = estado
        if estado in ("durmiendo", "hablando", "escuchando"):
            _progreso_actual = {"detalle": "", "fase": estado}
            limpiar_prog = True
        else:
            limpiar_prog = False
    try:
        socketio.emit("gaby_estado", {"estado": estado})
        if limpiar_prog:
            socketio.emit("gaby_progreso", {"detalle": "", "fase": estado})
    except Exception:
        pass


def emitir_mensaje(role: str, texto: str) -> None:
    """
    Añade un mensaje al historial de chat de la UI.
    role: 'alen' | 'gaby' | 'system'
    """
    payload = {"role": role, "texto": texto}
    with _lock:
        _historial_ui.append(payload)
    try:
        socketio.emit("mensaje_nuevo", payload)
    except Exception:
        pass


def emitir_amplitud(amplitud: float) -> None:
    """
    Emite el nivel de amplitud del audio de Gaby (0.0 – 1.0).
    Llamado desde voz_tts.py durante la reproducción de cada fragmento.
    """
    try:
        socketio.emit("gaby_amplitud", {"amplitud": max(0.0, min(1.0, float(amplitud)))})
    except Exception:
        pass


def solicitar_confirmacion_seguridad(
    descripcion: str,
    timeout: int = 40,
    comando: str = "",
    motivo: str = "",
) -> bool:
    """
    Envía una alerta de seguridad a la UI del navegador y espera la respuesta
    del usuario (clic en Sí o No en el popup).
    Devuelve True si el usuario aprobó, False si negó o si expiró el timeout.
    """
    with _seguridad_lock:
        _seguridad_event.clear()
        while not _seguridad_cola.empty():
            try:
                _seguridad_cola.get_nowait()
            except Exception:
                break
        payload = {
            "descripcion": descripcion,
            "comando": comando or descripcion,
            "motivo": motivo or "Nivel 2/3 — Requiere tu aprobación explícita",
        }
        try:
            socketio.emit("security_alert", payload)
        except Exception:
            return False

        respondido = _seguridad_event.wait(timeout=timeout)
        if not respondido:
            # Timeout: auto-negar
            try:
                socketio.emit("security_alert_cerrar", {})
            except Exception:
                pass
            return False

        try:
            respuesta = _seguridad_cola.get_nowait()
            return respuesta in ("si", "s", "yes", "ok")
        except Exception:
            return False


# =============================================================================
# Arranque en hilo daemon
# =============================================================================
def iniciar_ui(cola_eventos, puerto: int = _PORT) -> int:
    """
    Inicia el servidor Flask+SocketIO en un hilo daemon.
    Llamado desde cerebro.py en main() — no bloquea el loop principal.
    Devuelve el puerto donde está escuchando.
    """
    global _cola_eventos
    with _lock:
        _cola_eventos = cola_eventos
    for origen in (f"http://127.0.0.1:{puerto}", f"http://localhost:{puerto}"):
        if origen not in _ALLOWED_ORIGINS:
            _ALLOWED_ORIGINS.append(origen)

    def _run():
        socketio.run(
            app,
            host="127.0.0.1",
            port=puerto,
            debug=False,
            use_reloader=False,
            log_output=False,
            allow_unsafe_werkzeug=True,
        )

    t = threading.Thread(target=_run, daemon=True, name="Gaby-UI-Server")
    t.start()
    return puerto
