# =============================================================================
# tests/test_mejoras_hermes.py  —  Tests de Mejoras Inspiradas en Hermes Agent
# =============================================================================
import os
import json
from pathlib import Path
from unittest.mock import patch

import herramientas.sistema as mod_sistema
import herramientas.habilidades as mod_habilidades
import herramientas.memoria as mod_memoria
import core.historial as mod_historial
from core.agente import GabyAgent


class TestEdicionQuirurgicaYCheckpoints:
    """Verifica Fuzzy Match, validación de sintaxis AST y Rollback desde Checkpoints."""

    def test_modificar_archivo_fuzzy_y_deshacer_cambio(self, tmp_path, monkeypatch):
        chk_dir = tmp_path / ".gaby_checkpoints"
        monkeypatch.setattr(mod_sistema, "_CHECKPOINTS_DIR", chk_dir)

        archivo_py = tmp_path / "servicio_escuela.py"
        codigo_original = (
            "def calcular_raciones(alumnos: int) -> int:\n"
            "    base = alumnos * 2\n"
            "    return base\n"
        )
        archivo_py.write_text(codigo_original, encoding="utf-8")

        # 1. Reemplazo con diferencias de indentación/espacios (Fuzzy Match por línea)
        bloque_buscar = "  base = alumnos * 2  \n  return base "
        bloque_nuevo = "    base = alumnos * 3\n    return base + 10"
        res_mod = mod_sistema.modificar_archivo(str(archivo_py), bloque_buscar, bloque_nuevo)

        assert "✅ Archivo modificado quirúrgicamente" in res_mod
        assert "Sintaxis Python AST verificada" in res_mod
        assert "alumnos * 3" in archivo_py.read_text(encoding="utf-8")

        # 2. Deshacer el cambio y verificar que vuelve al original exacto
        res_undo = mod_sistema.deshacer_cambio_archivo(str(archivo_py))
        assert "⏪ Cambio deshecho exitosamente" in res_undo
        assert archivo_py.read_text(encoding="utf-8") == codigo_original

    def test_modificar_archivo_detecta_error_sintaxis_python(self, tmp_path, monkeypatch):
        chk_dir = tmp_path / ".gaby_checkpoints"
        monkeypatch.setattr(mod_sistema, "_CHECKPOINTS_DIR", chk_dir)

        archivo_py = tmp_path / "roto.py"
        archivo_py.write_text("def saludar():\n    return 'hola'\n", encoding="utf-8")

        res_mod = mod_sistema.modificar_archivo(
            str(archivo_py),
            "return 'hola'",
            "return 'hola' (\n",
        )
        assert "⚠️ ALERTA DE SINTAXIS PYTHON" in res_mod


class TestMemoriaProceduralHabilidades:
    """Verifica el bucle cerrado de aprendizaje de habilidades (guardar, listar, leer y contador)."""

    def test_ciclo_completo_habilidades(self, tmp_path, monkeypatch):
        hab_dir = tmp_path / "habilidades"
        uso_path = hab_dir / ".uso_habilidades.json"
        monkeypatch.setattr(mod_habilidades, "_HABILIDADES_DIR", hab_dir)
        monkeypatch.setattr(mod_habilidades, "_USO_PATH", uso_path)

        # 1. Crear habilidad
        res_crear = mod_habilidades.guardar_habilidad(
            nombre="Patron SpringBoot UTA",
            descripcion="Reglas para proyectos Spring Boot estilo Estudiantes sin comentarios ni CSS",
            procedimiento="1. Usar Java 21.\n2. Cero comentarios.\n3. HTML puro sin CSS.",
            categoria="universidad",
        )
        assert "✅ Habilidad 'patron_springboot_uta' creada" in res_crear
        assert (hab_dir / "patron_springboot_uta.md").exists()

        # 2. Listar habilidades
        res_lista = mod_habilidades.listar_habilidades()
        assert "patron_springboot_uta" in res_lista
        assert "Usos: 0" in res_lista

        # 3. Leer habilidad e incrementar contador de uso
        res_leer = mod_habilidades.leer_habilidad("springboot_uta")
        assert "Usos: 1" in res_leer
        assert "HTML puro sin CSS" in res_leer

        # 4. Índice compacto para el system prompt
        indice = mod_habilidades.obtener_indice_habilidades_prompt()
        assert "`patron_springboot_uta`" in indice


class TestMemoriaEpisodicaFTS5YTruncado:
    """Verifica el archivado automático al podar historial y el truncado 40% Head / 60% Tail + Spill."""

    def test_recortar_historial_archiva_en_fts5_y_permite_buscar(self, tmp_path, monkeypatch):
        db_test = tmp_path / "memoria_episodica_test.db"
        monkeypatch.setattr(mod_memoria, "_EPISODICA_DB_PATH", str(db_test))

        mensajes = [
            {"role": "system", "content": "System prompt"},
            {"role": "user", "content": "Necesito calcular las raciones de alimentos para la escuela Ambato"},
            {"role": "assistant", "content": "Claro Alen, configuramos el módulo de inventario escolar con raciones diarias."},
            {"role": "user", "content": "Turno reciente 1"},
            {"role": "assistant", "content": "Respuesta reciente 1"},
            {"role": "user", "content": "Turno reciente 2"},
            {"role": "assistant", "content": "Respuesta reciente 2"},
        ]

        # Podar conservando solo los últimos 2 turnos -> el turno de 'raciones de alimentos' se archiva en FTS5
        recortados = mod_historial.recortar_historial(mensajes, max_turns=2)
        assert len(recortados) == 5  # system + 2 turnos (4 msgs)

        # Ahora buscar en conversaciones pasadas lo que salió de historial.json
        res_busqueda = mod_memoria.buscar_conversaciones_pasadas("raciones alimentos Ambato")
        assert "Recuerdos de conversaciones pasadas" in res_busqueda
        assert "inventario escolar" in res_busqueda or "raciones de alimentos" in res_busqueda

    def test_truncar_resultado_conserva_40_head_60_tail_y_spill(self, tmp_path, monkeypatch):
        spill_dir = tmp_path / "spill"
        monkeypatch.setattr(mod_historial, "_SPILL_DIR", spill_dir)

        inicio_unico = "INICIO_CABECERA_COMPILACION_12345\n"
        medio_relleno = "LINEA_INTERMEDIA_RELLENO\n" * 800  # ~20,000 chars
        final_traceback = "\nTRACEBACK_FINAL_ERROR_LINEA_999: NullPointerException en DespachoService"
        texto_largo = inicio_unico + medio_relleno + final_traceback

        resultado = mod_historial._truncar_resultado(texto_largo)

        assert "INICIO_CABECERA_COMPILACION_12345" in resultado
        assert "TRACEBACK_FINAL_ERROR_LINEA_999: NullPointerException" in resultado
        assert "RESULTADO TRUNCADO (40% Inicio / 60% Final)" in resultado
        archivos_spill = list(spill_dir.glob("output_*.txt"))
        assert len(archivos_spill) == 1
        assert final_traceback in archivos_spill[0].read_text(encoding="utf-8")


class TestCircuitBreakerSeguridad:
    """Verifica que tras 3 rechazos consecutivos de comandos críticos se active el Circuit Breaker."""

    @patch.object(GabyAgent, "_verificar_conexion")
    @patch.object(GabyAgent, "_cargar_historial")
    def test_circuit_breaker_bloquea_tras_tres_rechazos(self, mock_hist, mock_conn):
        agente = GabyAgent()
        with patch("ui.server.solicitar_confirmacion_seguridad", return_value=False) as mock_modal:
            assert agente._verificar_seguridad({"comando": "shutdown /s /t 0"}) is False
            assert agente._verificar_seguridad({"comando": "format C:"}) is False
            assert agente._verificar_seguridad({"comando": "rm -rf /"}) is False
            assert agente._rechazos_seguridad_consecutivos == 3

            # En el 4to intento el Circuit Breaker corta en seco sin siquiera abrir el modal UI
            assert agente._verificar_seguridad({"comando": "del /s C:\\*"}) is False
            assert mock_modal.call_count == 3


class TestSubagentesParalelos:
    """Verifica la ejecución concurrente de subagentes y el bloqueo de herramientas destructivas."""

    def test_catalogo_seguro_subagente_bloquea_herramientas_destructivas(self):
        from herramientas.subagentes import _obtener_catalogo_seguro_subagente
        mapa_seguro, _ = _obtener_catalogo_seguro_subagente()

        # Herramientas de lectura permitidas
        assert "leer_archivo" in mapa_seguro
        assert "generar_grafo_archivo" in mapa_seguro
        assert "leer_habilidad" in mapa_seguro

        # Herramientas destructivas o recursivas estrictamente excluidas
        assert "delegar_subtareas" not in mapa_seguro
        assert "borrar_archivo" not in mapa_seguro
        assert "ejecutar_powershell" not in mapa_seguro
        assert "suspender_equipo" not in mapa_seguro

    def test_delegar_subtareas_en_paralelo(self):
        from herramientas.subagentes import delegar_subtareas

        def _fake_chat_con_ia(mensajes, tools=None, max_tokens=1024, usar_reasoner=False):
            # Si es el primer paso (aún no hay role=="tool" en mensajes), solicita listar_habilidades
            tiene_tool = any(m.get("role") == "tool" for m in mensajes)
            if not tiene_tool:
                return {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "listar_habilidades",
                                    "arguments": {},
                                }
                            }
                        ],
                    }
                }
            return {
                "message": {
                    "content": "Subagente verificó el catálogo de habilidades correctamente.",
                    "tool_calls": [],
                }
            }

        with patch("core.motor_llm.chat_con_ia", side_effect=_fake_chat_con_ia):
            reporte = delegar_subtareas(
                tareas=[
                    "Verificar catálogo de habilidades de universidad",
                    "Verificar catálogo de habilidades de arquitectura",
                ],
                contexto_compartido="Proyecto Gaby",
            )

        assert "Enjambre de Subagentes de Gaby" in reporte
        assert "Subagente #1" in reporte
        assert "Subagente #2" in reporte
        assert "listar_habilidades" in reporte
        assert "Evidencia estructurada de herramientas:" in reporte
        assert "ruta_resultado:" in reporte
        assert "[RESUMEN NO VERIFICADO]:" in reporte
        assert "Subagente verificó el catálogo de habilidades correctamente." in reporte

    def test_subagentes_entregan_evidencia_estructurada_al_turno_y_prompt_exige_archivo_linea(self):
        from herramientas.subagentes import delegar_subtareas, obtener_ultima_evidencia_subagentes

        prompts_sistema_vistos = []

        def _fake_chat_con_ia(mensajes, tools=None, max_tokens=1024, usar_reasoner=False):
            if mensajes and mensajes[0].get("role") == "system":
                prompts_sistema_vistos.append(mensajes[0]["content"])
            tiene_tool = any(m.get("role") == "tool" for m in mensajes)
            if not tiene_tool:
                return {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "listar_habilidades",
                                    "arguments": {},
                                }
                            }
                        ],
                    }
                }
            return {
                "message": {
                    "content": "Dato encontrado en habilidades/protocolo_arquitectura_modular.md:1",
                    "tool_calls": [],
                }
            }

        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = [{"role": "user", "content": "delega revision"}]
        agente._capsulas_activas = {}
        agente._evidencia_turno = []
        agente._resultados_turno = agente._evidencia_turno

        with patch("core.motor_llm.chat_con_ia", side_effect=_fake_chat_con_ia):
            tool_calls = [{
                "function": {
                    "name": "delegar_subtareas",
                    "arguments": {"tareas": ["Revisar habilidades"]},
                }
            }]
            agente._procesar_y_ejecutar_herramientas(tool_calls)

        assert prompts_sistema_vistos
        assert "hallazgos verificados" not in prompts_sistema_vistos[0].lower()
        assert "archivo:línea" in prompts_sistema_vistos[0]

        ev_sub = obtener_ultima_evidencia_subagentes()
        assert len(ev_sub) == 1
        assert ev_sub[0]["herramienta"] == "listar_habilidades"
        assert ev_sub[0]["estado"] == "ok"
        assert ev_sub[0]["origen"] == "subagente#1"
        assert ev_sub[0]["ruta_resultado"].endswith(".txt")

        # Y la evidencia del subagente se incorporó al almacén de evidencia del turno del agente principal
        ev_turno = agente.obtener_evidencia_turno()
        origenes = [e["origen"] for e in ev_turno]
        assert "principal" in origenes
        assert "subagente#1" in origenes


