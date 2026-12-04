# =============================================================================
# tests/test_fase3_cobertura_e_higiene.py — Pruebas de Fase 3 (Cobertura e Higiene)
# =============================================================================
import json
import queue
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import config_manager
import core.verificador as mod_verif
import herramientas.event_bus as mod_bus
import herramientas.file_watcher as mod_watcher
import herramientas.memoria as mod_memoria
import herramientas.network_monitor as mod_net
import herramientas.shell_persistente as mod_shell
from herramientas import DEFINICION_HERRAMIENTAS, HERRAMIENTAS_MAP
from herramientas.persistencia import cargar_json_seguro, guardar_json_atomico


def test_todas_las_89_herramientas_declaran_nivel_riesgo_en_docstring_y_schema():
    """Garantiza que las 89 herramientas declaren explícitamente su Nivel 0-3 en código y JSON Schema."""
    assert len(HERRAMIENTAS_MAP) == 89
    assert len(DEFINICION_HERRAMIENTAS) == 89

    pat_nivel = re.compile(r"\bnivel\s*[0123]\b", re.IGNORECASE)
    schemas_por_nombre = {s["function"]["name"]: s["function"]["description"] for s in DEFINICION_HERRAMIENTAS}

    sin_doc = [nom for nom, fn in HERRAMIENTAS_MAP.items() if not pat_nivel.search(fn.__doc__ or "")]
    sin_schema = [nom for nom, desc in schemas_por_nombre.items() if not pat_nivel.search(desc or "")]

    assert sin_doc == [], f"Herramientas sin Nivel en docstring: {sin_doc}"
    assert sin_schema == [], f"Herramientas sin Nivel en schema JSON: {sin_schema}"


def test_persistencia_atomica_concurrente_sin_colision_tmp_y_rotacion_jsonl(tmp_path: Path, monkeypatch):
    """Verifica escrituras concurrentes sin colisión de .tmp y rotación acotada en JSONL y FTS5."""
    archivo_json = tmp_path / "estado_concurrente.json"
    errores: list[Exception] = []

    def _escritor(id_hilo: int):
        try:
            for j in range(6):
                guardar_json_atomico(archivo_json, {"hilo": id_hilo, "iter": j}, crear_backup=True)
        except Exception as exc:
            errores.append(exc)

    hilos = [threading.Thread(target=_escritor, args=(i,)) for i in range(8)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=10)

    assert errores == []
    datos = cargar_json_seguro(archivo_json)
    assert isinstance(datos, dict) and "hilo" in datos
    assert list(tmp_path.glob("*.tmp")) == []

    # Rotación de auditoria_turnos.jsonl
    monkeypatch.setattr(mod_verif, "_MAX_LINEAS_AUDITORIA_JSONL", 10)
    monkeypatch.setattr(mod_verif, "_CONSERVAR_LINEAS_AUDITORIA_JSONL", 6)
    ruta_turnos = tmp_path / "auditoria_turnos.jsonl"
    for idx in range(12):
        mod_verif.registrar_turno_jsonl(
            mensaje_usuario=f"consulta {idx}",
            respuesta_final=f"respuesta {idx}",
            evidencia=[],
            afirmaciones_marcadas=[],
            ruta_jsonl=ruta_turnos,
        )
    lineas = ruta_turnos.read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 7
    assert json.loads(lineas[0])["mensaje_usuario"] == "consulta 5"
    assert json.loads(lineas[-1])["mensaje_usuario"] == "consulta 11"

    # Retención sincronizada en memoria_episodica.db (FTS5)
    db_fts = tmp_path / "episodica_cap.db"
    monkeypatch.setattr(mod_memoria, "_EPISODICA_DB_PATH", str(db_fts))
    monkeypatch.setattr(mod_memoria, "_MAX_FILAS_EPISODICA", 5)
    lote = [{"role": "user", "content": f"Decisión técnica número {i} sobre arquitectura"} for i in range(8)]
    mod_memoria.archivar_mensajes_en_fts(lote)

    with sqlite3.connect(str(db_fts)) as conn:
        total = conn.execute("SELECT COUNT(*) FROM mensajes_archivo").fetchone()[0]
    assert total == 5
    res_busq = mod_memoria.buscar_conversaciones_pasadas("número 7")
    assert "número 7" in res_busq


def test_shell_persistente_ciclo_completo():
    """Prueba ejecutar_y_esperar, lanzar_proceso_background, leer_output, listar y detener."""
    cmd_ok = f'"{sys.executable}" -c "print(\'salida_controlada_ok\')"'
    res_ok = mod_shell.ejecutar_y_esperar(cmd_ok, timeout_segundos=10)
    assert "salida_controlada_ok" in res_ok

    cmd_lento = f'"{sys.executable}" -c "import time; time.sleep(4)"'
    res_to = mod_shell.ejecutar_y_esperar(cmd_lento, timeout_segundos=1)
    assert "Timeout" in res_to

    cmd_bg = f'"{sys.executable}" -c "import time; print(\'proceso_bg_listo\', flush=True); time.sleep(15)"'
    nombre_proc = "test_bg_fase3"
    try:
        res_lanzar = mod_shell.lanzar_proceso_background(nombre_proc, cmd_bg)
        assert "iniciado" in res_lanzar

        res_lista = mod_shell.listar_procesos_gaby()
        assert nombre_proc in res_lista

        salida_bg = ""
        for _ in range(10):
            salida_bg = mod_shell.leer_output_proceso(nombre_proc)
            if "proceso_bg_listo" in salida_bg:
                break
            time.sleep(0.1)
        assert "proceso_bg_listo" in salida_bg
    finally:
        res_stop = mod_shell.detener_proceso(nombre_proc)
        assert "terminado" in res_stop or "No existe" in res_stop


def test_file_watcher_y_event_bus(tmp_path: Path):
    """Prueba bus de eventos y ciclo de vida de file_watcher."""
    cola_original = mod_bus.get_cola()
    cola_test: queue.Queue = queue.Queue()
    try:
        mod_bus.set_cola(cola_test)
        mod_bus.poner_evento("alerta_prueba")
        assert cola_test.get_nowait() == "alerta_prueba"
    finally:
        mod_bus.set_cola(cola_original)

    cola_w: queue.Queue = queue.Queue()
    mod_watcher.iniciar(cola_w)
    try:
        if mod_watcher._WATCHDOG_OK:
            res_obs = mod_watcher.observar_carpeta(str(tmp_path), "watcher_fase3", solo_extensiones=".py")
            assert "Vigilando" in res_obs
            assert "watcher_fase3" in mod_watcher.listar_watchers()

            handler = mod_watcher._GabyHandler("watcher_fase3", solo_extensiones=[".py"])
            ev_fake = SimpleNamespace(is_directory=False, src_path=str(tmp_path / "modulo.py"))
            handler.on_created(ev_fake)
            assert "modulo.py" in cola_w.get(timeout=1.0)

            res_det = mod_watcher.detener_watcher("watcher_fase3")
            assert "detenido" in res_det
    finally:
        mod_watcher.detener_todos()
        assert mod_watcher._OBSERVADORES == {}


def test_network_monitor_herramientas_lectura():
    """Verifica ver_velocidad_red, top_procesos_red, interfaces_red y resumen_red sin esperas reales."""
    fake_counters = SimpleNamespace(bytes_recv=204800, bytes_sent=102400, packets_recv=50, packets_sent=40)
    fake_conn = SimpleNamespace(pid=1234, status="ESTABLISHED")
    fake_addr = SimpleNamespace(family="AddressFamily.AF_INET", address="192.168.1.10", netmask="255.255.255.0")
    fake_stat = SimpleNamespace(isup=True, speed=1000)
    fake_proc = MagicMock()
    fake_proc.name.return_value = "python.exe"

    with patch.object(mod_net, "_velocidad_instantanea", return_value={"descarga": 512000.0, "subida": 128000.0}), \
         patch("psutil.net_io_counters", return_value=fake_counters), \
         patch("psutil.net_connections", return_value=[fake_conn]), \
         patch("psutil.Process", return_value=fake_proc), \
         patch("psutil.net_if_addrs", return_value={"Ethernet": [fake_addr]}), \
         patch("psutil.net_if_stats", return_value={"Ethernet": fake_stat}):
        assert "Descarga actual" in mod_net.ver_velocidad_red()
        assert "python.exe" in mod_net.top_procesos_red(top_n=3)
        assert "192.168.1.10" in mod_net.interfaces_red()
        from herramientas.network_monitor import resumen_red
        assert "Ethernet" in resumen_red() or "Descarga" in resumen_red()


def test_ausencia_residuos_personales_en_config_modelfile_y_env_example():
    """Confirma limpieza de residuos de la edición personal y preservación de la configuración de voz activa."""
    raiz = Path(__file__).resolve().parent.parent
    modelfile_txt = (raiz / "Modelfile").read_text(encoding="utf-8")
    env_example_txt = (raiz / ".env.example").read_text(encoding="utf-8")
    reqs_txt = (raiz / "requirements.txt").read_text(encoding="utf-8")

    for prohibido in ("reproducir_en_spotify", "guardar_nota_bitacora", "SPOTIFY_CLIENT_ID", "BITACORA_ENCRYPTION_KEY", "TELEGRAM_BOT_TOKEN"):
        assert prohibido not in modelfile_txt
        assert prohibido not in env_example_txt
        assert prohibido not in config_manager._DEFAULTS
        assert prohibido not in config_manager._CLAVES_SECRETAS

    assert "spotipy" not in reqs_txt
    assert config_manager.config["TTS_SPEAKER_WAV"] == "voces/gaby_corta.wav"
    assert int(config_manager.config["TTS_NFE_STEPS"]) == 16
