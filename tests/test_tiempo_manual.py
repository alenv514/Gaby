# =============================================================================
# tests/test_tiempo_manual.py - Pruebas para Consulta de Fecha y Hora
# =============================================================================
import threading

import herramientas.tiempo as mod_tiempo
from herramientas import HERRAMIENTAS_CORE_SCHEMAS, HERRAMIENTAS_MAP
from herramientas.tiempo import DEFINICION_HERRAMIENTAS, TOOLS_MAP, obtener_hora_fecha


class TestHerramientasTiempo:
    """Verifica que tiempo.py exponga únicamente obtener_hora_fecha sin hilos daemon ni alarmas."""

    def test_obtener_hora_fecha(self):
        res = obtener_hora_fecha()
        assert isinstance(res, str)
        assert "Son las " in res
        assert "Hoy es " in res

    def test_nivel_riesgo_y_registro_core(self):
        assert "Nivel 0" in (obtener_hora_fecha.__doc__ or "")
        assert list(TOOLS_MAP.keys()) == ["obtener_hora_fecha"]
        assert len(DEFINICION_HERRAMIENTAS) == 1
        assert "Nivel 0" in DEFINICION_HERRAMIENTAS[0]["function"]["description"]
        assert "obtener_hora_fecha" in HERRAMIENTAS_MAP
        nombres_core = {s["function"]["name"] for s in HERRAMIENTAS_CORE_SCHEMAS}
        assert "obtener_hora_fecha" in nombres_core

    def test_ausencia_alarmas_temporizadores_y_monitor_daemon(self):
        eliminadas = (
            "poner_alarma",
            "poner_temporizador",
            "poner_recordatorio",
            "listar_eventos_tiempo",
            "cancelar_evento_tiempo",
            "_iniciar_monitor",
            "_monitor_eventos",
        )
        for attr in eliminadas:
            assert not hasattr(mod_tiempo, attr)
            assert attr not in HERRAMIENTAS_MAP

        hilos_activos = [t.name for t in threading.enumerate()]
        assert "Gaby-Monitor-Tiempo" not in hilos_activos
