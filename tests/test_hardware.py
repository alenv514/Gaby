# =============================================================================
# tests/test_hardware.py - Pruebas para la suite de monitoreo de hardware de Gaby
# =============================================================================

import queue
import pytest
from unittest.mock import patch, MagicMock

from herramientas.hardware_monitor import (
    _obtener_bateria,
    _obtener_cpu_ram,
    _obtener_gpu_nvidia,
    _obtener_disco,
    _obtener_procesos_pesados,
    consultar_bateria,
    consultar_temperatura,
    consultar_hardware,
    _bucle_guardian,
    iniciar_guardian_hardware,
    detener_guardian_hardware,
    TOOLS_MAP,
    DEFINICION_HERRAMIENTAS,
    _ESTADO_PREVIO,
    _ESTADO_LOCK,
)


class TestTelemetriaHardware:
    """Pruebas de funciones de telemetría interna."""

    @patch("psutil.sensors_battery")
    def test_obtener_bateria_enchufada(self, mock_bat):
        mock_obj = MagicMock()
        mock_obj.percent = 85
        mock_obj.power_plugged = True
        mock_obj.secsleft = -2
        mock_bat.return_value = mock_obj

        res = _obtener_bateria()
        assert res is not None
        assert res["porcentaje"] == 85
        assert res["enchufada"] is True
        assert res["minutos_restantes"] is None

    @patch("psutil.sensors_battery")
    def test_obtener_bateria_descargando(self, mock_bat):
        mock_obj = MagicMock()
        mock_obj.percent = 18
        mock_obj.power_plugged = False
        mock_obj.secsleft = 3600  # 60 minutos
        mock_bat.return_value = mock_obj

        res = _obtener_bateria()
        assert res is not None
        assert res["porcentaje"] == 18
        assert res["enchufada"] is False
        assert res["minutos_restantes"] == 60

    @patch("shutil.which", return_value="C:\\Windows\\System32\\nvidia-smi.exe")
    @patch("subprocess.run")
    def test_obtener_gpu_nvidia_exitoso(self, mock_sub, mock_which):
        mock_sub.return_value = MagicMock(
            returncode=0,
            stdout="NVIDIA GeForce RTX 4080 Laptop GPU, 55, 12, 12282, 1286, 15.4\n"
        )

        res = _obtener_gpu_nvidia()
        assert res is not None
        assert "RTX 4080" in res["nombre"]
        assert res["temperatura_c"] == 55
        assert res["utilizacion_pct"] == 12
        assert res["vram_total_mb"] == 12282
        assert res["vram_usada_mb"] == 1286
        assert res["potencia_w"] == 15.4


class TestConsultasPublicas:
    """Pruebas de las herramientas bajo demanda."""

    @patch("herramientas.hardware_monitor._obtener_bateria")
    def test_consultar_bateria_cargando(self, mock_b):
        mock_b.return_value = {"porcentaje": 99, "enchufada": True, "minutos_restantes": None}
        res = consultar_bateria()
        assert "Batería de la Laptop: 99%" in res
        assert "Conectada a la corriente y cargada al 100%" in res

    @patch("herramientas.hardware_monitor._obtener_bateria")
    def test_consultar_bateria_baja_descargando(self, mock_b):
        mock_b.return_value = {"porcentaje": 15, "enchufada": False, "minutos_restantes": 35}
        res = consultar_bateria()
        assert "Batería de la Laptop: 15%" in res
        assert "En batería (desconectada del cargador)" in res
        assert "aproximadamente 35 minutos" in res
        assert "Advertencia: El nivel de batería está bajo" in res

    @patch("herramientas.hardware_monitor._obtener_bateria")
    def test_consultar_bateria_no_detectada(self, mock_b):
        mock_b.return_value = None
        res = consultar_bateria()
        assert "No se detectó batería" in res

    @patch("herramientas.hardware_monitor._obtener_gpu_nvidia")
    @patch("herramientas.hardware_monitor._obtener_cpu_ram")
    def test_consultar_temperatura_gpu(self, mock_cpu, mock_gpu):
        mock_gpu.return_value = {
            "nombre": "NVIDIA GeForce RTX 4080 Laptop GPU",
            "temperatura_c": 62,
            "utilizacion_pct": 25,
            "vram_total_mb": 12282,
            "vram_usada_mb": 2048,
            "potencia_w": 45.0,
        }
        mock_cpu.return_value = {"cpu_pct": 14.5, "cores": 32, "ram": {"pct": 40.0}}

        res = consultar_temperatura()
        assert "Diagnóstico Térmico del Equipo" in res
        assert "62°C (Temperatura óptima de operación)" in res
        assert "CPU: 14.5%" in res

    @patch("herramientas.hardware_monitor._obtener_bateria")
    @patch("herramientas.hardware_monitor._obtener_cpu_ram")
    @patch("herramientas.hardware_monitor._obtener_gpu_nvidia")
    @patch("herramientas.hardware_monitor._obtener_disco")
    def test_consultar_hardware_completo(self, mock_d, mock_g, mock_c, mock_b):
        mock_b.return_value = {"porcentaje": 80, "enchufada": True, "minutos_restantes": None}
        mock_c.return_value = {
            "cpu_pct": 20.0,
            "cores": 32,
            "ram": {"pct": 55.0, "usada_gb": 8.5, "total_gb": 16.0, "libre_gb": 7.5}
        }
        mock_g.return_value = {
            "nombre": "NVIDIA GeForce RTX 4080 Laptop GPU",
            "temperatura_c": 50,
            "utilizacion_pct": 5,
            "vram_total_mb": 12282,
            "vram_usada_mb": 1200,
            "potencia_w": 10.0,
        }
        mock_d.return_value = {"libre_gb": 400.0, "total_gb": 1000.0, "pct": 60.0}

        res = consultar_hardware()
        assert "Reporte Integral de Hardware" in res
        assert "Batería: 80% (Cargando / Conectada)" in res
        assert "CPU: 20.0%" in res
        assert "Memoria RAM: 55.0%" in res
        assert "RTX 4080" in res
        assert "Disco C: 400.0 GB libres" in res


class TestGuardianHardware:
    """Pruebas del guardián proactivo en segundo plano y cooldowns."""

    def test_alerta_bateria_baja_emite_evento(self):
        cola = queue.Queue()
        # Resetear estado previo
        with _ESTADO_LOCK:
            _ESTADO_PREVIO["alerta_20_enviada"] = False
            _ESTADO_PREVIO["alerta_10_enviada"] = False
            _ESTADO_PREVIO["ultimo_estado_plugged"] = False

        with patch("herramientas.hardware_monitor._obtener_bateria") as mock_b, \
             patch("herramientas.hardware_monitor._obtener_gpu_nvidia", return_value=None), \
             patch("herramientas.hardware_monitor._obtener_cpu_ram", return_value={"cpu_pct": 10, "ram": {"pct": 30}}), \
             patch("herramientas.hardware_monitor._evento_detener_guardian") as mock_stop:

            # Primera iteración ejecuta, segunda iteración detiene
            mock_stop.is_set.side_effect = [False, True]
            mock_b.return_value = {"porcentaje": 18, "enchufada": False, "minutos_restantes": 30}

            _bucle_guardian(cola, intervalo_seg=0.01)

            assert not cola.empty()
            alerta = cola.get_nowait()
            assert "BATERÍA BAJA" in alerta
            assert "18%" in alerta
            assert _ESTADO_PREVIO["alerta_20_enviada"] is True

    def test_alerta_bateria_critica_10_emite_evento(self):
        cola = queue.Queue()
        with _ESTADO_LOCK:
            _ESTADO_PREVIO["alerta_20_enviada"] = True
            _ESTADO_PREVIO["alerta_10_enviada"] = False
            _ESTADO_PREVIO["ultimo_estado_plugged"] = False

        with patch("herramientas.hardware_monitor._obtener_bateria") as mock_b, \
             patch("herramientas.hardware_monitor._obtener_gpu_nvidia", return_value=None), \
             patch("herramientas.hardware_monitor._obtener_cpu_ram", return_value={"cpu_pct": 10, "ram": {"pct": 30}}), \
             patch("herramientas.hardware_monitor._evento_detener_guardian") as mock_stop:

            mock_stop.is_set.side_effect = [False, True]
            mock_b.return_value = {"porcentaje": 8, "enchufada": False, "minutos_restantes": 12}

            _bucle_guardian(cola, intervalo_seg=0.01)

            assert not cola.empty()
            alerta = cola.get_nowait()
            assert "BATERÍA CRÍTICA" in alerta
            assert "8%" in alerta
            assert _ESTADO_PREVIO["alerta_10_enviada"] is True

    def test_guardian_no_emite_alerta_por_ram_o_cpu_alta(self):
        cola = queue.Queue()
        with _ESTADO_LOCK:
            _ESTADO_PREVIO["alerta_20_enviada"] = False
            _ESTADO_PREVIO["alerta_10_enviada"] = False
            _ESTADO_PREVIO["ultimo_estado_plugged"] = True

        with patch("herramientas.hardware_monitor._obtener_bateria") as mock_b, \
             patch("herramientas.hardware_monitor._obtener_gpu_nvidia", return_value=None), \
             patch("herramientas.hardware_monitor._obtener_cpu_ram", return_value={"cpu_pct": 99, "ram": {"pct": 98}}), \
             patch("herramientas.hardware_monitor._evento_detener_guardian") as mock_stop:

            # Tres iteraciones seguidas con RAM/CPU al 98-99% no deben emitir alertas pasivas
            mock_stop.is_set.side_effect = [False, False, False, False, False, True]
            mock_b.return_value = {"porcentaje": 90, "enchufada": True, "minutos_restantes": None}

            _bucle_guardian(cola, intervalo_seg=0.01)

            assert cola.empty()


class TestRegistroHardware:
    """Verificación de registros y esquemas."""

    def test_herramientas_en_mapa(self):
        for h in ["consultar_bateria", "consultar_temperatura", "consultar_hardware"]:
            assert h in TOOLS_MAP

    def test_esquemas_en_definicion(self):
        nombres = [e["function"]["name"] for e in DEFINICION_HERRAMIENTAS]
        for h in ["consultar_bateria", "consultar_temperatura", "consultar_hardware"]:
            assert h in nombres
