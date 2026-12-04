# =============================================================================
# tests/test_aplicaciones.py — Pruebas del motor inteligente de aplicaciones
# =============================================================================
import pytest
from unittest.mock import patch, MagicMock

from herramientas.sistema import (
    _quitar_tildes,
    _limpiar_query_usuario,
    _indexar_aplicaciones_sistema,
    abrir_aplicacion,
)


def test_quitar_tildes():
    assert _quitar_tildes("Cálculadóra") == "calculadora"
    assert _quitar_tildes("MÚSICA") == "musica"
    assert _quitar_tildes("  Árbol  ") == "arbol"


def test_limpiar_query_usuario():
    assert _limpiar_query_usuario("el bloc de notas") == "bloc de notas"
    assert _limpiar_query_usuario("la calculadora") == "calculadora"
    assert _limpiar_query_usuario("abre mi whatsapp") == "whatsapp"
    assert _limpiar_query_usuario("inicia el visual studio code") == "visual studio code"
    assert _limpiar_query_usuario('"spotify"') == "spotify"
    assert _limpiar_query_usuario("abre la cámara") == "camara"


def test_abrir_aplicacion_vacia():
    resultado = abrir_aplicacion("")
    assert "especifica" in resultado.lower()


@patch("herramientas.sistema.os.startfile")
def test_abrir_aplicacion_exacta(mock_startfile):
    with patch("herramientas.sistema._indexar_aplicaciones_sistema") as mock_idx:
        mock_idx.return_value = {
            "whatsapp": {"nombre": "WhatsApp", "destino": "shell:AppsFolder\\WhatsApp_id", "tipo": "uwp"}
        }
        res = abrir_aplicacion("WhatsApp")
        assert "exitosamente" in res
        assert "WhatsApp" in res
        mock_startfile.assert_called_once_with("shell:AppsFolder\\WhatsApp_id")


@patch("herramientas.sistema.os.startfile")
def test_abrir_aplicacion_con_articulo_y_verbo(mock_startfile):
    with patch("herramientas.sistema._indexar_aplicaciones_sistema") as mock_idx:
        mock_idx.return_value = {
            "whatsapp": {"nombre": "WhatsApp", "destino": "shell:AppsFolder\\WhatsApp_id", "tipo": "uwp"}
        }
        res = abrir_aplicacion("abre mi whatsapp")
        assert "exitosamente" in res
        assert "WhatsApp" in res
        mock_startfile.assert_called_once_with("shell:AppsFolder\\WhatsApp_id")


@patch("herramientas.sistema.os.path.exists", return_value=True)
@patch("herramientas.sistema.os.startfile")
def test_abrir_aplicacion_sinonimo(mock_startfile, mock_exists):
    with patch("herramientas.sistema._indexar_aplicaciones_sistema") as mock_idx:
        mock_idx.return_value = {
            "visual studio code": {"nombre": "Visual Studio Code", "destino": "C:\\Code.exe", "tipo": "lnk"}
        }
        res = abrir_aplicacion("vscode")
        assert "exitosamente" in res
        assert "Visual Studio Code" in res
        mock_startfile.assert_called_once_with("C:\\Code.exe")


@patch("herramientas.sistema.os.startfile")
def test_abrir_aplicacion_difusa(mock_startfile):
    with patch("herramientas.sistema._indexar_aplicaciones_sistema") as mock_idx:
        mock_idx.return_value = {
            "spotify": {"nombre": "Spotify", "destino": "spotify:", "tipo": "protocolo"}
        }
        res = abrir_aplicacion("spotifi")
        assert "exitosamente" in res
        assert "Spotify" in res


def test_abrir_aplicacion_no_encontrada_con_sugerencias():
    with patch("herramientas.sistema._indexar_aplicaciones_sistema") as mock_idx:
        mock_idx.return_value = {
            "discord": {"nombre": "Discord", "destino": "discord.exe", "tipo": "lnk"},
            "spotify": {"nombre": "Spotify", "destino": "spotify.exe", "tipo": "lnk"},
        }
        res = abrir_aplicacion("spotlight")
        # Debe sugerir Spotify o indicar que no se encontró
        assert "⚠️" in res
