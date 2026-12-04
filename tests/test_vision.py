# =============================================================================
# tests/test_vision.py - Pruebas para la suite de visión de pantalla de Gaby
# =============================================================================

import os
import io
import base64
import tempfile
import pytest
from unittest.mock import patch, MagicMock
from PIL import Image

from herramientas.vision import (
    _vincular_escritorio_interactivo,
    _obtener_ventana_activa,
    _optimizar_imagen_para_vision,
    ver_pantalla,
    guardar_captura_pantalla,
    TOOLS_MAP,
    DEFINICION_HERRAMIENTAS,
)


class TestOptimizacionImagen:
    """Pruebas de preprocesamiento y optimización de imágenes para visión."""

    def test_redimensionamiento_y_base64_valido(self):
        # Crear imagen sintética grande de 2560x1600
        img_grande = Image.new("RGB", (2560, 1600), color=(128, 64, 200))
        b64_res = _optimizar_imagen_para_vision(img_grande, ancho_max=1280, calidad=80)

        assert isinstance(b64_res, str)
        assert len(b64_res) > 100

        # Decodificar y verificar que la imagen resultante tiene ancho <= 1280
        bytes_recuperados = base64.b64decode(b64_res)
        img_opt = Image.open(io.BytesIO(bytes_recuperados))
        assert img_opt.size[0] <= 1280
        assert img_opt.size[1] == 800  # Proporcional a 2560x1600

    def test_imagen_pequena_no_se_agranda(self):
        img_pequena = Image.new("RGB", (800, 600), color=(50, 100, 150))
        b64_res = _optimizar_imagen_para_vision(img_pequena, ancho_max=1280)

        bytes_recuperados = base64.b64decode(b64_res)
        img_opt = Image.open(io.BytesIO(bytes_recuperados))
        assert img_opt.size == (800, 600)


class TestHerramientaVerPantalla:
    """Pruebas de ver_pantalla y sus marcadores estructurados."""

    @patch("herramientas.vision._obtener_ventana_activa")
    @patch("herramientas.vision._capturar_pantalla_cruda")
    def test_ver_pantalla_formato_marcador(self, mock_captura, mock_ventana):
        mock_ventana.return_value = "Visual Studio Code - gaby"
        mock_captura.return_value = Image.new("RGB", (1920, 1080), color=(0, 0, 0))

        resultado = ver_pantalla("¿Qué ves?")

        assert resultado.startswith("__IMAGEN_PANTALLA__:")
        assert "__VENTANA__:Visual Studio Code - gaby" in resultado
        assert resultado.endswith("__FIN_IMAGEN__")

    @patch("herramientas.vision._obtener_ventana_activa")
    @patch("herramientas.vision._capturar_pantalla_cruda")
    def test_ver_pantalla_sin_ventana_activa(self, mock_captura, mock_ventana):
        mock_ventana.return_value = ""
        mock_captura.return_value = Image.new("RGB", (100, 100), color=(255, 255, 255))

        resultado = ver_pantalla()

        assert resultado.startswith("__IMAGEN_PANTALLA__:")
        assert "__VENTANA__:" not in resultado
        assert resultado.endswith("__FIN_IMAGEN__")


class TestGuardarCapturaPantalla:
    """Pruebas de guardar_captura_pantalla en disco."""

    @patch("herramientas.vision._capturar_pantalla_cruda")
    def test_guardar_captura_en_directorio_temporal(self, mock_captura):
        mock_captura.return_value = Image.new("RGB", (800, 600), color=(120, 180, 240))
        with tempfile.TemporaryDirectory() as temp_dir:
            resultado = guardar_captura_pantalla("test_screenshot.png", carpeta=temp_dir)
            ruta_esperada = os.path.join(temp_dir, "test_screenshot.png")

            assert "guardada exitosamente" in resultado
            assert os.path.exists(ruta_esperada)
            assert os.path.getsize(ruta_esperada) > 0

            # Verificar que es una imagen válida legible
            with Image.open(ruta_esperada) as img:
                assert img.size[0] > 0
                assert img.size[1] > 0


class TestRegistroVision:
    """Pruebas de mapeo y esquemas para LLM."""

    def test_herramientas_registradas_en_mapa(self):
        assert "ver_pantalla" in TOOLS_MAP
        assert "guardar_captura_pantalla" in TOOLS_MAP

    def test_esquemas_registrados(self):
        nombres = [e["function"]["name"] for e in DEFINICION_HERRAMIENTAS]
        assert "ver_pantalla" in nombres
        assert "guardar_captura_pantalla" in nombres


class TestIntercepcionCerebro:
    """Pruebas de que cerebro intercepta ver_pantalla adecuadamente."""

    def test_intercepcion_marcador_pantalla(self):
        from cerebro import GabyAgent

        agent = GabyAgent.__new__(GabyAgent)
        agent.messages = []
        agent._verificar_seguridad = MagicMock(return_value=True)
        agent._generar_respuesta_vision = MagicMock()

        # Simular tool call de ver_pantalla
        fake_b64 = "aW1hZ2VuX2RlX3BydWViYQ=="
        resultado_fake = f"__IMAGEN_PANTALLA__:{fake_b64}__VENTANA__:Chrome YouTube__FIN_IMAGEN__"

        with patch.dict("cerebro.HERRAMIENTAS_MAP", {"ver_pantalla": lambda **kw: resultado_fake}):
            ret = agent._procesar_y_ejecutar_herramientas([{
                "function": {
                    "name": "ver_pantalla",
                    "arguments": {"pregunta": "¿Qué video hay?"}
                }
            }])

            assert ret is True
            agent._generar_respuesta_vision.assert_called_once_with(
                imagen_b64=fake_b64,
                pregunta="¿Qué video hay?",
                origen="pantalla",
                titulo_ventana="Chrome YouTube"
            )
