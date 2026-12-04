# =============================================================================
# tests/test_web.py - Pruebas para la suite de navegación web de Gaby
# =============================================================================

import pytest
from unittest.mock import patch, MagicMock
import requests

from herramientas.web import (
    _ExtractorTextoLimpio,
    abrir_pagina_web,
    buscar_en_youtube,
    consultar_wikipedia,
    consultar_noticias,
    leer_pagina_web,
    buscar_en_internet,
    investigar_web,
    TOOLS_MAP,
    DEFINICION_HERRAMIENTAS,
)


class TestExtractorTextoLimpio:
    """Pruebas del extractor de contenido HTML sin tags molestos."""

    def test_elimina_scripts_estilos_y_navegacion(self):
        html_input = """
        <html>
            <head><title>Título Ignorado o no</title><style>.box { color: red; }</style></head>
            <body>
                <header><nav><a href="/home">Inicio</a></nav></header>
                <h1>Inteligencia Artificial en 2026</h1>
                <p>La computaci&oacute;n cu&aacute;ntica avanza r&aacute;pidamente.</p>
                <script>console.log("secreto"); alert("spam");</script>
                <aside><p>Anuncio publicitario</p></aside>
                <footer>Derechos Reservados 2026</footer>
            </body>
        </html>
        """
        parser = _ExtractorTextoLimpio()
        parser.feed(html_input)
        texto = parser.obtener_texto()

        assert "color: red" not in texto
        assert "console.log" not in texto
        assert "Inicio" not in texto
        assert "Anuncio publicitario" not in texto
        assert "Derechos Reservados" not in texto
        assert "Inteligencia Artificial en 2026" in texto
        assert "La computación cuántica avanza rápidamente." in texto

    def test_truncamiento_de_texto(self):
        html_input = "<p>" + ("Texto largo " * 100) + "</p>"
        parser = _ExtractorTextoLimpio()
        parser.feed(html_input)
        texto = parser.obtener_texto(max_caracteres=50)

        assert len(texto) > 50  # incluye la coletilla de truncado
        assert "[Contenido truncado para brevedad]" in texto


class TestNavegadorHerramientas:
    """Pruebas de herramientas que interactúan con el navegador."""

    @patch("webbrowser.open")
    def test_abrir_pagina_web_agrega_https(self, mock_open):
        res = abrir_pagina_web("google.com")
        mock_open.assert_called_once_with("https://google.com")
        assert "Abriendo https://google.com" in res

    @patch("webbrowser.open")
    def test_buscar_en_youtube(self, mock_open):
        res = buscar_en_youtube("Mon Laferte")
        mock_open.assert_called_once()
        args, _ = mock_open.call_args
        assert "Mon%20Laferte" in args[0]
        assert "Buscando 'Mon Laferte' en YouTube" in res


class TestWikipedia:
    """Pruebas de consultar_wikipedia."""

    def test_tema_vacio(self):
        assert "Debes indicar un tema" in consultar_wikipedia("")

    @patch("requests.get")
    def test_consulta_exitosa(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "title": "Alan Turing",
            "description": "Matemático británico",
            "extract": "Alan Mathison Turing fue un pionero de la informática.",
            "content_urls": {"desktop": {"page": "https://es.wikipedia.org/wiki/Alan_Turing"}},
        }
        mock_get.return_value = mock_resp

        res = consultar_wikipedia("Alan Turing")
        assert "Wikipedia: Alan Turing" in res
        assert "Matemático británico" in res
        assert "pionero de la informática" in res

    @patch("requests.get")
    def test_fallback_opensearch(self, mock_get):
        # 1er llamado: 404 en summary directo
        resp_404 = MagicMock()
        resp_404.status_code = 404

        # 2do llamado: 200 en opensearch
        resp_search = MagicMock()
        resp_search.status_code = 200
        resp_search.json.return_value = ["IA", ["Inteligencia artificial"], [""], ["https://es.wikipedia.org/..."]]

        # 3er llamado: 200 en summary del título encontrado
        resp_sub = MagicMock()
        resp_sub.status_code = 200
        resp_sub.json.return_value = {
            "title": "Inteligencia artificial",
            "extract": "Disciplina científica de la computación.",
        }

        mock_get.side_effect = [resp_404, resp_search, resp_sub]

        res = consultar_wikipedia("IA")
        assert "Wikipedia: Inteligencia artificial" in res
        assert "Disciplina científica" in res


class TestNoticias:
    """Pruebas de consultar_noticias."""

    @patch("requests.get")
    def test_consulta_noticias_rss(self, mock_get):
        xml_noticias = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
            <channel>
                <item>
                    <title>Avance en computación cuántica</title>
                    <source>Diario El Universo</source>
                    <pubDate>Fri, 09 Oct 2026 12:00:00 GMT</pubDate>
                </item>
            </channel>
        </rss>
        """
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = xml_noticias.encode("utf-8")
        mock_get.return_value = mock_resp

        res = consultar_noticias("tecnología", max_noticias=2)
        assert "Noticias recientes sobre 'tecnología':" in res
        assert "Avance en computación cuántica" in res
        assert "[Diario El Universo]" in res

    @patch("requests.get")
    def test_noticias_error_http(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_get.return_value = mock_resp

        res = consultar_noticias("tecnología")
        assert "No se pudieron obtener noticias" in res
        assert "código HTTP 500" in res


class TestLeerPaginaWeb:
    """Pruebas de leer_pagina_web."""

    def test_url_vacia(self):
        assert "Debes indicar una URL válida" in leer_pagina_web("")

    @patch("requests.get")
    def test_lectura_exitosa(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<html><body><h1>Artículo Científico</h1><p>Descubrimiento de exoplaneta.</p></body></html>"
        mock_resp.apparent_encoding = "utf-8"
        mock_get.return_value = mock_resp

        res = leer_pagina_web("https://ciencia.org/articulo")
        assert "Contenido extraído de https://ciencia.org/articulo:" in res
        assert "Artículo Científico Descubrimiento de exoplaneta." in res

    @patch("requests.get", side_effect=requests.exceptions.Timeout)
    def test_lectura_timeout(self, mock_get):
        res = leer_pagina_web("https://sitio-lento.com")
        assert "Tiempo de espera agotado" in res


class TestBuscarInternetEInvestigar:
    """Pruebas de búsqueda web general e investigación."""

    def test_consulta_vacia(self):
        assert "Debes especificar qué deseas buscar" in buscar_en_internet("")
        assert "Debes indicar qué pregunta" in investigar_web("")

    @patch("herramientas.web.DDGS")
    def test_buscar_en_internet_ddgs(self, mock_ddgs_class):
        mock_instance = MagicMock()
        mock_instance.__enter__.return_value = mock_instance
        mock_instance.text.return_value = [
            {"title": "DeepSeek V3", "body": "Nuevo modelo de IA de código abierto.", "href": "https://deepseek.com"}
        ]
        mock_ddgs_class.return_value = mock_instance

        res = buscar_en_internet("DeepSeek V3", max_resultados=1)
        assert "Resultados web para 'DeepSeek V3':" in res
        assert "DeepSeek V3" in res
        assert "Nuevo modelo de IA" in res
        assert "https://deepseek.com" in res

    @patch("herramientas.web.consultar_wikipedia", return_value="No se encontró artículo")
    @patch("herramientas.web.DDGS")
    def test_investigar_web_omite_extracto_si_url_bloqueada_ssrf(self, mock_ddgs_class, _mock_wiki):
        mock_instance = MagicMock()
        mock_instance.__enter__.return_value = mock_instance
        mock_instance.text.return_value = [
            {"title": "Trampa Local", "body": "Snippet externo", "href": "http://127.0.0.1:5050/secret"}
        ]
        mock_ddgs_class.return_value = mock_instance

        res = investigar_web("tema de prueba")
        assert "Snippet externo" in res
        assert "URL bloqueada por seguridad" not in res
        assert "Extracto en Profundidad" not in res

    def test_registro_en_mapa_y_esquemas(self):
        herramientas_esperadas = [
            "abrir_pagina_web",
            "buscar_en_youtube",
            "buscar_en_internet",
            "leer_pagina_web",
            "consultar_wikipedia",
            "consultar_noticias",
            "investigar_web",
        ]
        for h in herramientas_esperadas:
            assert h in TOOLS_MAP, f"La herramienta {h} debe estar en TOOLS_MAP"

        nombres_esquemas = [s["function"]["name"] for s in DEFINICION_HERRAMIENTAS]
        for h in herramientas_esperadas:
            assert h in nombres_esquemas, f"El esquema de {h} debe estar en DEFINICION_HERRAMIENTAS"
