from pathlib import Path
import queue
from unittest.mock import MagicMock, patch

import pytest

import cerebro
from core.agente import GabyAgent
from herramientas import voz_stt
from ui import server as ui_server


ROOT_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _limpiar_estado_ui_y_ptt():
    voz_stt.set_ptt_chat_bloqueado(False)
    ui_server.set_voz_activa(True)
    with ui_server._lock:
        ui_server._historial_ui.clear()
    ui_server.emitir_progreso("", "durmiendo")
    yield
    voz_stt.set_ptt_chat_bloqueado(False)
    ui_server.set_voz_activa(True)
    with ui_server._lock:
        ui_server._historial_ui.clear()
    ui_server.emitir_progreso("", "durmiendo")


def test_ptt_bloqueado_en_chat_ignora_tecla_m_win32(monkeypatch):
    fake_user32 = MagicMock()
    fake_user32.GetAsyncKeyState.side_effect = lambda vk: 0x8000 if vk == voz_stt._VK_M else 0
    fake_ctypes = MagicMock()
    fake_ctypes.windll.user32 = fake_user32

    monkeypatch.setattr(voz_stt, "ctypes", fake_ctypes)
    monkeypatch.setattr(voz_stt, "_es_ventana_gaby_activa", lambda: True)

    voz_stt.set_ptt_chat_bloqueado(False)
    assert voz_stt._esta_ptt_presionado() is True

    voz_stt.set_ptt_chat_bloqueado(True)
    assert voz_stt._esta_ptt_presionado() is False

    voz_stt.set_ptt_chat_bloqueado(False)
    assert voz_stt._esta_ptt_presionado() is True


def test_socketio_chat_foco_y_desconexion_restauran_ptt():
    client = ui_server.socketio.test_client(ui_server.app)
    try:
        assert client.is_connected()
        client.get_received()

        client.emit("chat_foco", {"activo": True})
        assert voz_stt.get_ptt_chat_bloqueado() is True

        client.emit("chat_foco", {"activo": False})
        assert voz_stt.get_ptt_chat_bloqueado() is False

        client.emit("chat_foco", {"activo": True})
        assert voz_stt.get_ptt_chat_bloqueado() is True
    finally:
        client.disconnect()

    assert voz_stt.get_ptt_chat_bloqueado() is False


def test_socketio_toggle_voz_interrumpe_tts_si_esta_hablando():
    client = ui_server.socketio.test_client(ui_server.app)
    try:
        client.get_received()
        with patch("herramientas.voz_tts.esta_hablando", return_value=True), \
             patch("herramientas.voz_tts.interrumpir_voz") as mock_interrumpir:
            client.emit("toggle_voz", {"activo": False})

        assert ui_server.esta_voz_activa() is False
        mock_interrumpir.assert_called_once()

        eventos = client.get_received()
        estados = [
            e["args"][0]["estado"]
            for e in eventos
            if e["name"] == "gaby_estado" and e["args"]
        ]
        assert "durmiendo" in estados

        client.emit("toggle_voz", {"activo": True})
        assert ui_server.esta_voz_activa() is True
    finally:
        client.disconnect()


def test_socketio_enviar_texto_progreso_e_historial(monkeypatch):
    cola_test = queue.Queue()
    monkeypatch.setattr(ui_server, "_cola_eventos", cola_test)

    client1 = ui_server.socketio.test_client(ui_server.app)
    client2 = None
    try:
        client1.get_received()
        client1.emit("enviar_texto", {"texto": "hola gaby con m"})
        assert cola_test.get(timeout=1.0) == "hola gaby con m"

        ui_server.emitir_progreso("Ejecutando leer_archivo...", "pensando")
        recibidos_1 = client1.get_received()
        progresos = [
            e["args"][0]
            for e in recibidos_1
            if e["name"] == "gaby_progreso" and e["args"]
        ]
        assert {"detalle": "Ejecutando leer_archivo...", "fase": "pensando"} in progresos

        client2 = ui_server.socketio.test_client(ui_server.app)
        recibidos_2 = client2.get_received()
        nombres_2 = {e["name"]: e["args"][0] for e in recibidos_2 if e["args"]}
        assert "voz_estado" in nombres_2
        assert nombres_2["gaby_progreso"] == {"detalle": "Ejecutando leer_archivo...", "fase": "pensando"}
        assert {"role": "alen", "texto": "hola gaby con m"} in nombres_2["historial_ui"]["mensajes"]
    finally:
        if client2 is not None:
            client2.disconnect()
        client1.disconnect()


def test_cerebro_decir_respeta_toggle_voz_ui(monkeypatch):
    monkeypatch.setattr(cerebro, "MODULO_VOZ_ACTIVO", True)
    mock_hablar = MagicMock()
    monkeypatch.setattr(cerebro, "hablar", mock_hablar)

    ui_server.set_voz_activa(False)
    cerebro._decir("Respuesta solo en texto")
    mock_hablar.assert_not_called()

    ui_server.set_voz_activa(True)
    cerebro._decir("Respuesta con voz")
    mock_hablar.assert_called_once_with("Respuesta con voz")


def test_agente_emite_progreso_y_cierra_durmiendo_cuando_voz_apagada(monkeypatch):
    progresos = []
    estados = []
    mensajes = []

    monkeypatch.setattr(cerebro, "MODULO_VOZ_ACTIVO", True)
    monkeypatch.setattr(cerebro, "_ui_progreso", lambda d, f="pensando": progresos.append((d, f)))
    monkeypatch.setattr(cerebro, "_ui_estado", lambda e: estados.append(e))
    monkeypatch.setattr(cerebro, "_ui_mensaje", lambda r, t: mensajes.append((r, t)))
    mock_decir = MagicMock()
    monkeypatch.setattr(cerebro, "_decir", mock_decir)

    ui_server.set_voz_activa(False)

    with patch.object(GabyAgent, "_verificar_conexion", return_value=None), \
         patch.object(GabyAgent, "_cargar_historial", return_value=None):
        agente = GabyAgent(model="test-model")

    agente.messages = [{"role": "system", "content": "Eres Gaby"}]

    tool_mock = MagicMock(return_value="Archivo listo")
    monkeypatch.setitem(cerebro.HERRAMIENTAS_MAP, "demo_tool", tool_mock)

    respuestas = iter([
        {
            "message": {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "function": {"name": "demo_tool", "arguments": {}},
                    }
                ],
            }
        },
        {
            "message": {
                "role": "assistant",
                "content": "Listo Alen, ya quedó revisado.",
            }
        },
    ])

    with patch("core.agente._invocar_chat_con_ia", side_effect=lambda **_: next(respuestas)):
        res = agente.enviar_mensaje("revisa esto en chat")

    assert "Listo Alen" in (res or "")
    assert any("Pensando" in d or "Analizando" in d for d, _ in progresos)
    assert any(d == "Ejecutando demo_tool..." and f == "pensando" for d, f in progresos)
    assert progresos[-1] == ("", "durmiendo")
    assert estados[-1] == "durmiendo"
    assert ("gaby", "Listo Alen, ya quedó revisado.") in mensajes


def test_archivos_ui_usan_paleta_gaby_y_controles_esperados():
    html = (ROOT_DIR / "ui" / "static" / "index.html").read_text(encoding="utf-8")
    css = (ROOT_DIR / "ui" / "static" / "css" / "gaby.css").read_text(encoding="utf-8")
    js = (ROOT_DIR / "ui" / "static" / "js" / "app.js").read_text(encoding="utf-8")

    for elemento_id in ("chat-fab", "chat-drawer", "btn-voz-toggle", "chat-activity", "text-input"):
        assert elemento_id in html

    for color_gaby in ("#080005", "#8B1A4A", "#C4426A", "#F5A0B5", "#F5E6D3"):
        assert color_gaby in css
    assert "#3b82f6" not in css.lower()

    for evento in ("chat_foco", "toggle_voz", "gaby_progreso", "enviar_texto", "historial_ui", "solicitar_estado"):
        assert evento in js
    assert "socket.connected" in js
    assert "pendientes" in js
    assert "new ParticleSystem(this.dom.canvas)" in js
    assert "this.particles.start()" in js

    assert (ROOT_DIR / "ui" / "static" / "js" / "socket.io.min.js").is_file()
    assert "/js/socket.io.min.js" in html
    assert "cdnjs.cloudflare.com" not in html

    launcher_app = (ROOT_DIR / "gaby_launcher.py").read_text(encoding="utf-8")
    launcher_web = (ROOT_DIR / "ui" / "launcher.py").read_text(encoding="utf-8")
    assert "http://127.0.0.1:" in launcher_app and "5050" in launcher_app
    assert "http://localhost:" not in launcher_app
    assert "127.0.0.1" in launcher_web


def test_cambio_11_solicitar_estado_y_titulo_127(monkeypatch):
    client = ui_server.socketio.test_client(ui_server.app)
    try:
        client.get_received()
        ui_server.set_voz_activa(False)
        ui_server.emitir_progreso("Verificando...", "pensando")
        client.get_received()

        client.emit("solicitar_estado")
        eventos = client.get_received()
        nombres = {e["name"]: e["args"][0] for e in eventos if e["args"]}
        assert nombres["voz_estado"] == {"activo": False}
        assert nombres["gaby_progreso"] == {"detalle": "Verificando...", "fase": "pensando"}
        assert "historial_ui" not in nombres
    finally:
        ui_server.set_voz_activa(True)
        ui_server.emitir_progreso("", "durmiendo")
        client.disconnect()

    fake_user32 = MagicMock()
    fake_user32.GetForegroundWindow.return_value = 123
    fake_user32.GetWindowTextLengthW.return_value = 21
    def _fill_buf(hwnd, buf, n):
        buf.value = "Gaby - 127.0.0.1:5000"
        return 21
    fake_user32.GetWindowTextW.side_effect = _fill_buf
    fake_ctypes = MagicMock()
    fake_ctypes.windll.user32 = fake_user32
    monkeypatch.setattr(voz_stt, "ctypes", fake_ctypes)
    assert voz_stt._es_ventana_gaby_activa() is True
