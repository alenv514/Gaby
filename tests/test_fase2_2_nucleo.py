# =============================================================================
# tests/test_fase2_2_nucleo.py — Pruebas de Confiabilidad Fase 2.2
# =============================================================================
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import core.motor_llm as motor_llm
import cerebro
import herramientas.voz_tts as voz_tts
from cerebro import GabyAgent
from core.hechos_proyecto import extraer_hechos_proyecto
from core.migraciones_sql import detectar_riesgos_migracion_sql, reducir_migraciones_ddl
from core.verificador import verificar_respuesta_contra_evidencia


def test_motor_llm_cooldown_recuperable_y_finish_reason_length(monkeypatch):
    """Verifica cooldown temporal ante fallo transitorio y detección real de finish_reason=='length'."""
    monkeypatch.setattr(motor_llm, "USAR_DEEPSEEK", True)
    monkeypatch.setattr(motor_llm, "_deepseek_cooldown_hasta", 0.0)
    monkeypatch.setattr(motor_llm, "_DEEPSEEK_COOLDOWN_SEG", 60.0)
    monkeypatch.setattr(motor_llm, "OLLAMA_DISPONIBLE", True)

    fake_ollama = MagicMock()
    fake_ollama.chat.return_value = {"message": {"content": "Respaldo local ok", "tool_calls": []}}
    monkeypatch.setattr(motor_llm, "ollama", fake_ollama, raising=False)

    # 1. Fallo transitorio de red -> cae a Ollama y activa cooldown, pero USAR_DEEPSEEK base sigue True
    with patch.object(motor_llm, "_chat_deepseek_con_retry", side_effect= TimeoutError("red lenta")):
        res_fallback = motor_llm.chat_con_ia([{"role": "user", "content": "hola"}])
        assert res_fallback["message"]["content"] == "Respaldo local ok"
        assert motor_llm.USAR_DEEPSEEK is True
        assert motor_llm.get_usar_deepseek() is False

    # 2. Al expirar el cooldown, get_usar_deepseek() se recupera automáticamente
    monkeypatch.setattr(motor_llm, "_deepseek_cooldown_hasta", time.monotonic() - 1.0)
    assert motor_llm.get_usar_deepseek() is True

    # 3. finish_reason == 'length' en respuesta.choices[0] marca truncado en texto y en tool_calls
    fake_msg_txt = MagicMock(content="Texto cortado a mitad", tool_calls=None)
    fake_choice_txt = MagicMock(message=fake_msg_txt, finish_reason="length")
    fake_resp_txt = MagicMock(choices=[fake_choice_txt])

    with patch.object(motor_llm, "_chat_deepseek_con_retry", return_value=fake_resp_txt):
        res_len = motor_llm.chat_con_ia([{"role": "user", "content": "explica"}])
        assert "Respuesta truncada por límite de tokens" in res_len["message"]["content"]
        assert res_len["finish_reason"] == "length"

    tc_roto = MagicMock()
    tc_roto.function.name = "escribir_archivo"
    tc_roto.function.arguments = '{"ruta": "a.txt", "contenido": "incompleto'
    fake_msg_tc = MagicMock(content="", tool_calls=[tc_roto])
    fake_choice_tc = MagicMock(message=fake_msg_tc, finish_reason="length")
    fake_resp_tc = MagicMock(choices=[fake_choice_tc])

    with patch.object(motor_llm, "_chat_deepseek_con_retry", return_value=fake_resp_tc):
        res_tc = motor_llm.chat_con_ia([{"role": "user", "content": "escribe"}])
        args_out = res_tc["message"]["tool_calls"][0]["function"]["arguments"]
        assert args_out["_truncado"] is True


def test_agente_reconstruye_mensajes_cierre_tras_tc_extra():
    """Verifica que si el cierre emite un bloque DSML/invoke (tc_extra), el reintento reciba su resultado real."""
    agente = GabyAgent.__new__(GabyAgent)
    agente.messages = [
        {"role": "system", "content": "prompt"},
        {"role": "user", "content": "consulta el estado"},
    ]
    agente._capsulas_activas = {"arquitecta_dev": True}
    agente._evidencia_turno = []
    agente._resultados_turno = agente._evidencia_turno
    agente._thinking = MagicMock()
    agente._emitir_ui_estado = MagicMock()
    agente._emitir_ui_progreso = MagicMock()
    agente._publicar_respuesta = MagicMock()

    mensajes_recibidos = []

    def fake_chat(mensajes, **kwargs):
        mensajes_recibidos.append(list(mensajes))
        if len(mensajes_recibidos) == 1:
            return {
                "message": {
                    "content": '<｜DSML｜invoke name="estado_sistema"><｜DSML｜parameter name="modo">resumen</｜DSML｜parameter></｜DSML｜invoke>',
                    "tool_calls": [],
                }
            }
        return {"message": {"content": "El sistema opera con 42 procesos activos.", "tool_calls": []}}

    with patch("core.agente._invocar_chat_con_ia", side_effect=fake_chat), \
         patch.dict(cerebro.HERRAMIENTAS_MAP, {"estado_sistema": lambda **_k: "Sistema activo: 42 procesos."}):
        agente._generar_respuesta_final()

    assert len(mensajes_recibidos) == 2
    segunda_llamada = mensajes_recibidos[1]
    contenidos_segunda = "\n".join(str(m.get("content", "")) for m in segunda_llamada)
    assert "Sistema activo: 42 procesos." in contenidos_segunda
    assert "estado_sistema=ok" in segunda_llamada[-1]["content"]
    agente._publicar_respuesta.assert_called_once()


def test_migraciones_sql_ignora_comentarios_y_punto_y_coma_dentro_de_strings():
    """Verifica que '--', '/* */' y ';' dentro de literales SQL no rompan CREATE ni ALTER TABLE."""
    sql_v1 = (
        "CREATE TABLE configuraciones (\n"
        "    id SERIAL PRIMARY KEY,\n"
        "    plantilla VARCHAR(120) DEFAULT 'hola; -- no es comentario /* tampoco */',\n"
        "    activo BOOLEAN NOT NULL DEFAULT TRUE\n"
        ");\n"
        "ALTER TABLE configuraciones ADD COLUMN prefijo VARCHAR(40) DEFAULT 'a;b--c', ADD COLUMN orden INT DEFAULT 1;\n"
    )
    res = reducir_migraciones_ddl([("001_init.sql", sql_v1, 1)])
    tablas = {t["nombre"]: t for t in res["tablas"]}
    assert "configuraciones" in tablas
    nombres_cols = [c["nombre"] for c in tablas["configuraciones"]["columnas"]]
    assert nombres_cols == ["id", "plantilla", "activo", "prefijo", "orden"]

    riesgos = detectar_riesgos_migracion_sql([("001_init.sql", sql_v1, 1)])
    assert riesgos == []


def test_hechos_proyecto_extrae_dependencias_build_gradle_kts(tmp_path: Path):
    """Verifica que build.gradle.kts active la detección de stack JVM y dependencias declaradas."""
    gradle_kts = (
        "plugins {\n"
        '    kotlin("jvm") version "1.9.24"\n'
        '    id("org.springframework.boot") version "3.3.0"\n'
        "}\n"
        "kotlin {\n"
        "    jvmToolchain(21)\n"
        "}\n"
        "dependencies {\n"
        '    implementation("org.springframework.boot:spring-boot-starter-data-jpa")\n'
        '    runtimeOnly("org.postgresql:postgresql")\n'
        "}\n"
    )
    (tmp_path / "build.gradle.kts").write_text(gradle_kts, encoding="utf-8")
    hechos = extraer_hechos_proyecto(tmp_path)
    assert hechos["tiene_manifiesto"] is True
    assert "build.gradle.kts" in hechos["manifiestos_leidos"]
    assert "JVM 21" in hechos["stack_verificado"]
    assert "spring-boot" in hechos["dependencias_presentes"]
    assert "jpa" in hechos["dependencias_presentes"]
    assert "postgresql" in hechos["dependencias_presentes"]


def test_verificador_paso1_detecta_tecnologia_inventada_y_respeta_stopwords():
    """Verifica que modo_estricto sin herramientas bloquee tecnologías inventadas pero permita sustantivos comunes."""
    res_inventada = verificar_respuesta_contra_evidencia(
        respuesta="El servicio utiliza MotorInventadoDB y CacheFantasma.io para responder.",
        evidencia=[],
        mensaje_usuario="¿Qué motor usa este módulo?",
        modo_estricto=True,
    )
    assert res_inventada["valido"] is False
    assert any("MotorInventadoDB" in h for h in res_inventada["hallazgos"])

    res_discurso = verificar_respuesta_contra_evidencia(
        respuesta="Claro Alen, revisaré el Contrato, el Modelo y el Esquema en la Carpeta del Repositorio.",
        evidencia=[],
        mensaje_usuario="Revisa el diseño por favor",
        modo_estricto=True,
    )
    assert res_discurso["valido"] is True, f"Marcó falsos positivos: {res_discurso['hallazgos']}"


def test_cierre_subsistemas_y_token_turno_tts(monkeypatch):
    """Verifica cierre idempotente de subsistemas y aislamiento de turnos en voz_tts."""
    monkeypatch.setattr(cerebro, "_subsistemas_cerrados", False)
    with patch("herramientas.hardware_monitor.detener_guardian_hardware") as m_hw, \
         patch("herramientas.file_watcher.detener_todos") as m_fw, \
         patch("herramientas.shell_persistente._limpiar_procesos_al_salir") as m_sh, \
         patch("herramientas.voz_tts.interrumpir_voz") as m_iv, \
         patch("herramientas.voz_tts._cerrar_servidor_si_corresponde") as m_vb:
        cerebro.cerrar_subsistemas_gaby()
        cerebro.cerrar_subsistemas_gaby()  # Segunda llamada idempotente
        assert m_hw.call_count == 1
        assert m_fw.call_count == 1
        assert m_sh.call_count == 1
        assert m_iv.call_count == 1
        assert m_vb.call_count == 1

    # Verificar que un turno TTS viejo queda cancelado tras avanzar el token y no pisa _procesando_voz del turno nuevo
    t_viejo = voz_tts._siguiente_turno_voz()
    t_nuevo = voz_tts._siguiente_turno_voz()
    voz_tts._stop_event.clear()
    assert voz_tts._turno_cancelado(t_viejo) is True
    assert voz_tts._turno_cancelado(t_nuevo) is False
