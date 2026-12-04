import os
from unittest.mock import patch, MagicMock
from herramientas import sistema, web, shell_persistente, network_monitor
from core.agente import GabyAgent
import ui.server as ui_server


def test_v1_cors_y_secret_key_dinamico():
    """Verifica que ui/server.py no use SECRET_KEY hardcodeado y restrinja CORS a localhost."""
    assert ui_server.app.config["SECRET_KEY"] != "gaby-ui-secret-2025"
    assert len(ui_server.app.config["SECRET_KEY"]) >= 64
    assert ui_server._ALLOWED_ORIGINS == ["http://127.0.0.1:5050", "http://localhost:5050"]


def test_v2_bloqueo_secretos_y_datos_sagrados():
    """Verifica que leer, escribir, modificar, borrar o mover .env, .key y bases de datos sagradas sea bloqueado."""
    for secreto in [".env", ".bitacora_key", "config.json", "mi_llave.key", "C:/Users/Acer Predator/gaby/.env"]:
        res = sistema.leer_archivo(secreto)
        assert "bloqueado por seguridad" in res.lower()

    for sagrado in ["bitacora.db", "memoria_alen.json", "relacion.json", "historial.json", ".env"]:
        assert "bloqueada por seguridad" in sistema.escribir_archivo(sagrado, "hack").lower()
        assert "bloqueada por seguridad" in sistema.modificar_archivo(sagrado, "a", "b").lower()
        assert "bloqueada por seguridad" in sistema.borrar_archivo(sagrado).lower()
        assert "bloqueada por seguridad" in sistema.mover_o_renombrar_archivo(sagrado, "copia.bak").lower()


def test_v3_modal_seguridad_herramientas_destructivas():
    """Verifica que borrar_archivo permanente, suspender_equipo, gestionar_proceso(terminar) y PowerShell destructivo activen confirmación."""
    agente = object.__new__(GabyAgent)

    with patch("ui.server.solicitar_confirmacion_seguridad", return_value=False) as mock_modal:
        # 1. Borrado permanente sin papelera -> requiere confirmación
        agente._rechazos_seguridad_consecutivos = 0
        assert agente._verificar_seguridad({"ruta": "archivo.txt", "enviar_papelera": False}, "borrar_archivo") is False
        assert mock_modal.called

        # 2. Borrado normal con papelera -> Nivel 1, no requiere modal
        mock_modal.reset_mock()
        assert agente._verificar_seguridad({"ruta": "archivo.txt", "enviar_papelera": True}, "borrar_archivo") is True
        assert not mock_modal.called

        # 3. Suspender equipo -> requiere confirmación
        mock_modal.reset_mock()
        agente._rechazos_seguridad_consecutivos = 0
        assert agente._verificar_seguridad({}, "suspender_equipo") is False
        assert mock_modal.called

        # 4. Gestionar proceso (terminar) -> requiere confirmación
        mock_modal.reset_mock()
        agente._rechazos_seguridad_consecutivos = 0
        assert agente._verificar_seguridad({"accion": "terminar", "objetivo": "chrome"}, "gestionar_proceso") is False
        assert mock_modal.called

        # 5. Gestionar proceso (listar) -> Nivel 0, no requiere modal
        mock_modal.reset_mock()
        assert agente._verificar_seguridad({"accion": "listar"}, "gestionar_proceso") is True
        assert not mock_modal.called

        # 6. PowerShell Invoke-Expression / Remove-Item -> requiere confirmación
        mock_modal.reset_mock()
        agente._rechazos_seguridad_consecutivos = 0
        assert agente._verificar_seguridad({"comando": "Invoke-Expression $payload"}, "ejecutar_powershell") is False
        assert mock_modal.called


def test_v4_anti_ssrf_en_leer_pagina_web():
    """Verifica que leer_pagina_web bloquee localhost, loopback, IPs privadas y esquemas file://."""
    urls_peligrosas = [
        "http://127.0.0.1:5000",
        "http://localhost:11434/api/tags",
        "http://169.254.169.254/latest/meta-data/",
        "http://192.168.1.1/admin",
        "file:///C:/Windows/System32/drivers/etc/hosts",
    ]
    for u in urls_peligrosas:
        res = web.leer_pagina_web(u)
        assert "bloqueada por seguridad" in res.lower() or "esquema de url no permitido" in res.lower()


def test_v5_terminar_arbol_proceso_windows():
    """Verifica que _terminar_arbol_proceso invoque taskkill /F /T /PID en Windows."""
    mock_proc = MagicMock()
    mock_proc.pid = 99999
    mock_proc.poll.return_value = None
    with patch("platform.system", return_value="Windows"), patch("subprocess.run") as mock_run:
        shell_persistente._terminar_arbol_proceso(mock_proc)
        mock_run.assert_called_once()
        cmd_args = mock_run.call_args[0][0]
        assert cmd_args[:4] == ["taskkill", "/F", "/T", "/PID"]
        assert cmd_args[4] == "99999"


def test_v6_borrar_archivo_cancela_si_falta_send2trash(tmp_path):
    """AUD-001: Si enviar_papelera=True y send2trash no está disponible, nunca debe borrar permanentemente."""
    archivo = tmp_path / "importante.txt"
    archivo.write_text("contenido valioso", encoding="utf-8")
    carpeta = tmp_path / "subcarpeta"
    carpeta.mkdir()
    (carpeta / "dato.txt").write_text("123", encoding="utf-8")

    with patch.object(sistema, "send2trash", None):
        res_f = sistema.borrar_archivo(str(archivo), enviar_papelera=True)
        res_d = sistema.borrar_archivo(str(carpeta), enviar_papelera=True)

    assert "cancelada por seguridad" in res_f.lower()
    assert "cancelada por seguridad" in res_d.lower()
    assert archivo.exists()
    assert (carpeta / "dato.txt").exists()


def test_v7_bloqueo_secretos_en_abrir_buscar_y_comprimir(tmp_path):
    """AUD-002: abrir_archivo, buscar_archivos, buscar_texto_en_archivos y comprimir omiten/bloquean secretos."""
    import zipfile

    proy = tmp_path / "proyecto_demo"
    proy.mkdir()
    env_file = proy / ".env"
    env_file.write_text("DEEPSEEK_API_KEY=sk-secreto-critico-999\n", encoding="utf-8")
    cfg_file = proy / "config.json"
    cfg_file.write_text('{"TOKEN_INTERNO": "oculto-123"}\n', encoding="utf-8")
    key_file = proy / "firma.key"
    key_file.write_text("PRIVATE-KEY-DATA", encoding="utf-8")
    code_file = proy / "app.py"
    code_file.write_text("def saludar():\n    return 'hola'\n", encoding="utf-8")

    with patch("os.startfile", create=True) as mock_start:
        for protegido in (str(env_file), str(cfg_file), str(key_file), ".env.production"):
            res_ab = sistema.abrir_archivo(protegido)
            assert "bloqueado por seguridad" in res_ab.lower()
        assert not mock_start.called

    res_busq_arch = sistema.buscar_archivos("env", ruta_base=str(proy))
    assert ".env" not in res_busq_arch

    res_grep_env = sistema.buscar_texto_en_archivos("DEEPSEEK_API_KEY", ruta_base=str(proy))
    assert "no se encontró" in res_grep_env.lower()
    assert "sk-secreto-critico-999" not in res_grep_env
    res_grep_cfg = sistema.buscar_texto_en_archivos("TOKEN_INTERNO", ruta_base=str(proy))
    assert "no se encontró" in res_grep_cfg.lower()
    assert "oculto-123" not in res_grep_cfg

    assert "bloqueada por seguridad" in sistema.comprimir_o_descomprimir("comprimir", str(env_file)).lower()

    zip_out = tmp_path / "entrega.zip"
    res_zip = sistema.comprimir_o_descomprimir("comprimir", str(proy), str(zip_out))
    assert "exitosamente" in res_zip.lower()
    with zipfile.ZipFile(zip_out, "r") as zf:
        nombres_zip = set(zf.namelist())
    assert "app.py" in nombres_zip
    assert ".env" not in nombres_zip
    assert "config.json" not in nombres_zip
    assert "firma.key" not in nombres_zip


def test_v8_anti_zip_slip_en_descomprimir(tmp_path):
    """AUD-003: descomprimir bloquea archivos ZIP con entradas ../ fuera del directorio destino."""
    import zipfile

    zip_malicioso = tmp_path / "trampa.zip"
    destino = tmp_path / "extraccion_segura"
    archivo_escapado = tmp_path / "escape_afuera.txt"

    with zipfile.ZipFile(zip_malicioso, "w") as zf:
        zf.writestr("ok.txt", "inocuo")
        zf.writestr("../escape_afuera.txt", "payload malicioso")

    res = sistema.comprimir_o_descomprimir("descomprimir", str(zip_malicioso), str(destino))
    assert "bloqueada por seguridad" in res.lower()
    assert "zip slip" in res.lower()
    assert not archivo_escapado.exists()


def test_v9_anti_ssrf_dns_rebinding_redirects_y_abrir_web():
    """AUD-005: Bloquea dominios que resuelven a IPs internas, redirecciones HTTP a localhost y esquemas peligrosos en abrir_pagina_web."""
    addrinfo_loopback = [(2, 1, 6, "", ("127.0.0.1", 0))]
    with patch("herramientas.web.socket.getaddrinfo", return_value=addrinfo_loopback), \
         patch("requests.get") as mock_get, \
         patch("webbrowser.open") as mock_open:
        res_leer = web.leer_pagina_web("https://rebind-attacker.example.com/api")
        res_abrir = web.abrir_pagina_web("https://rebind-attacker.example.com")
        assert "bloqueada por seguridad" in res_leer.lower()
        assert "bloqueada por seguridad" in res_abrir.lower()
        assert not mock_get.called
        assert not mock_open.called

    addrinfo_publica = [(2, 1, 6, "", ("93.184.216.34", 0))]
    resp_302 = MagicMock()
    resp_302.status_code = 302
    resp_302.headers = {"Location": "http://127.0.0.1:5050/internal"}
    with patch("herramientas.web.socket.getaddrinfo", return_value=addrinfo_publica), \
         patch("requests.get", return_value=resp_302) as mock_get_red:
        res_red = web.leer_pagina_web("https://sitio-publico.example.com/post")
        assert "redirección bloqueada por seguridad" in res_red.lower()
        assert mock_get_red.call_count == 1

    with patch("webbrowser.open") as mock_open_bad:
        for url_mala in ("http://localhost:5050", "file:///C:/Windows/win.ini", "javascript:alert(1)"):
            res_bad = web.abrir_pagina_web(url_mala)
            assert "bloqueada por seguridad" in res_bad.lower()
        assert not mock_open_bad.called


def test_v10_ping_servidor_bloquea_inyeccion_de_flags():
    """AUD-005: ping_servidor rechaza opciones '-'/'/' y caracteres fuera de hostname/IP."""
    with patch("subprocess.run") as mock_run:
        for payload in ("-t", "/t", "--help", "8.8.8.8 & calc.exe", "8.8.8.8;ls"):
            res = network_monitor.ping_servidor(payload)
            assert "bloqueado por seguridad" in res.lower()
        assert not mock_run.called


def test_v11_compuerta_nivel2_sin_falsos_positivos_y_reset_circuit_breaker():
    """AUD-004 / AUD-009 / AUD-015: Exige modal en GitHub/shell_persistente/subir_a_github=True,
    omite falsos positivos en herramientas de archivos/búsqueda y reinicia Circuit Breaker por turno."""
    import inspect
    from herramientas.arquitectura import generar_blueprint_arquitectura, generar_hoja_ruta_refactor

    assert inspect.signature(generar_blueprint_arquitectura).parameters["subir_a_github"].default is False
    assert inspect.signature(generar_hoja_ruta_refactor).parameters["subir_a_github"].default is False

    agente = object.__new__(GabyAgent)
    agente._rechazos_seguridad_consecutivos = 0

    with patch("ui.server.solicitar_confirmacion_seguridad", return_value=False) as mock_modal:
        # 1. Herramientas que NO son de terminal no disparan falsos positivos aunque mencionen comandos críticos
        assert agente._verificar_seguridad(
            {"ruta": "guia.md", "contenido": "Nunca ejecutes rm -rf / ni taskkill /F"},
            "escribir_archivo",
        ) is True
        assert agente._verificar_seguridad(
            {"texto_a_buscar": "Invoke-Expression"},
            "buscar_texto_en_archivos",
        ) is True
        assert agente._verificar_seguridad(
            {"nombre_proyecto": "Demo", "subir_a_github": False},
            "generar_blueprint_arquitectura",
        ) is True
        assert not mock_modal.called

        # 2. Herramientas Nivel 2 mutantes (GitHub, shell_persistente, subir_a_github=True) SÍ exigen confirmación
        for fn_nivel2, args_n2 in [
            ("crear_repositorio_github", {"nombre_repo": "demo"}),
            ("subir_cambios_github", {"ruta_proyecto": "."}),
            ("commitear_unidad_trabajo", {"archivos": ["a.py"], "mensaje": "fix"}),
            ("crear_pull_request_github", {"titulo": "PR test"}),
            ("lanzar_proceso_background", {"nombre": "srv", "comando": "python -m http.server"}),
            ("ejecutar_y_esperar", {"comando": "echo ok"}),
            ("generar_blueprint_arquitectura", {"nombre_proyecto": "Demo", "subir_a_github": True}),
        ]:
            agente._rechazos_seguridad_consecutivos = 0
            mock_modal.reset_mock()
            assert agente._verificar_seguridad(args_n2, fn_nivel2) is False
            assert mock_modal.called

    # 3. Payload estructurado y lock en ui.server.solicitar_confirmacion_seguridad
    ui_server._seguridad_cola.put("si")
    ui_server._seguridad_event.set()
    with patch.object(ui_server.socketio, "emit") as mock_emit:
        def _simular_respuesta(evento, payload):
            if evento == "security_alert":
                assert payload["comando"] == "git push origin main"
                assert "Nivel 2" in payload["motivo"]
                ui_server._seguridad_cola.put("si")
                ui_server._seguridad_event.set()

        mock_emit.side_effect = _simular_respuesta
        assert ui_server.solicitar_confirmacion_seguridad(
            "subir_cambios_github: git push origin main",
            timeout=2,
            comando="git push origin main",
            motivo="Nivel 2 — Publicación remota",
        ) is True

    # 4. Reinicio de _rechazos_seguridad_consecutivos al iniciar un nuevo turno en enviar_mensaje
    agente_turno = object.__new__(GabyAgent)
    agente_turno.messages = []
    agente_turno._max_turns = 5
    agente_turno._capsulas_activas = {}
    agente_turno._rechazos_seguridad_consecutivos = 3
    with patch("core.agente._invocar_chat_con_ia", return_value={"message": {"content": "Hola Alen.", "tool_calls": []}}), \
         patch.object(GabyAgent, "_publicar_respuesta"), \
         patch.object(GabyAgent, "_recortar_historial"):
        agente_turno.enviar_mensaje("hola", reproducir_voz=False)
    assert agente_turno._rechazos_seguridad_consecutivos == 0
