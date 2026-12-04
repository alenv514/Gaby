# =============================================================================
# tests/test_documentos.py — Pruebas unitarias para generación de documentos
# =============================================================================
import os
import json
import tempfile
import pytest

from herramientas.documentos import (
    crear_documento_word,
    crear_hoja_excel,
    crear_documento_pdf,
    _ruta_final,
)


def test_ruta_final_con_y_sin_extension():
    with tempfile.TemporaryDirectory() as tmp_dir:
        r1 = _ruta_final("mi_informe", tmp_dir, ".docx")
        assert r1.endswith("mi_informe.docx")

        r2 = _ruta_final("mi_informe.docx", tmp_dir, ".docx")
        assert r2.endswith("mi_informe.docx")
        assert not r2.endswith(".docx.docx")


def test_crear_documento_word():
    with tempfile.TemporaryDirectory() as tmp_dir:
        contenido = (
            "# Título Principal\n"
            "Párrafo de introducción sobre el proyecto.\n"
            "## Sección 1: Objetivos\n"
            "- Objetivo A: Alta calidad\n"
            "- Objetivo B: Máxima robustez\n"
            "Texto final de cierre."
        )
        res = crear_documento_word(
            nombre_archivo="prueba_doc",
            titulo="Informe de Prueba",
            contenido=contenido,
            ruta_destino=tmp_dir,
        )
        assert "exitosamente" in res
        ruta_esperada = os.path.join(tmp_dir, "prueba_doc.docx")
        assert os.path.exists(ruta_esperada)
        assert os.path.getsize(ruta_esperada) > 0


def test_crear_hoja_excel_listas():
    with tempfile.TemporaryDirectory() as tmp_dir:
        encabezados = ["Nombre", "Rol", "Horas"]
        filas = [
            ["Alen", "Desarrollador", 40],
            ["Gaby", "Asistente Virtual", 168],
        ]
        res = crear_hoja_excel(
            nombre_archivo="prueba_excel",
            nombre_hoja="Equipo",
            encabezados=encabezados,
            filas=filas,
            ruta_destino=tmp_dir,
        )
        assert "exitosamente" in res
        ruta_esperada = os.path.join(tmp_dir, "prueba_excel.xlsx")
        assert os.path.exists(ruta_esperada)
        assert os.path.getsize(ruta_esperada) > 0


def test_crear_hoja_excel_json_strings():
    with tempfile.TemporaryDirectory() as tmp_dir:
        encabezados_json = json.dumps(["Producto", "Precio", "Stock"])
        filas_json = json.dumps([
            ["Laptop", 1200, 5],
            ["Mouse", 25, 50],
        ])
        res = crear_hoja_excel(
            nombre_archivo="inventario",
            nombre_hoja="Stock",
            encabezados=encabezados_json,
            filas=filas_json,
            ruta_destino=tmp_dir,
        )
        assert "exitosamente" in res
        ruta_esperada = os.path.join(tmp_dir, "inventario.xlsx")
        assert os.path.exists(ruta_esperada)
        assert os.path.getsize(ruta_esperada) > 0


def test_crear_documento_pdf():
    with tempfile.TemporaryDirectory() as tmp_dir:
        contenido = (
            "## Resumen Ejecutivo\n"
            "Este es un documento generado de forma nativa por Gaby.\n"
            "Permite dar formato estructurado con subtitulos y viñetas.\n"
            "- Funcionalidad A probada\n"
            "- Funcionalidad B confirmada\n"
            "# Conclusión\n"
            "Todo operando correctamente."
        )
        res = crear_documento_pdf(
            nombre_archivo="reporte_gaby",
            titulo="Reporte Oficial Gaby",
            contenido=contenido,
            ruta_destino=tmp_dir,
        )
        assert "exitosamente" in res
        ruta_esperada = os.path.join(tmp_dir, "reporte_gaby.pdf")
        assert os.path.exists(ruta_esperada)
        assert os.path.getsize(ruta_esperada) > 0


def test_ruta_final_bloquea_path_traversal_y_protegidos():
    with tempfile.TemporaryDirectory() as tmp_dir:
        for malicioso in ("../../escape", "..\\..\\escape", "subcarpeta/escape", ".env", "config.json"):
            with pytest.raises(ValueError):
                _ruta_final(malicioso, tmp_dir, ".docx")

        res = crear_documento_word(
            nombre_archivo="../../fuera_de_carpeta",
            titulo="Intento Escape",
            contenido="Prueba",
            ruta_destino=tmp_dir,
        )
        assert "error" in res.lower()
        assert not os.path.exists(os.path.join(os.path.dirname(tmp_dir), "fuera_de_carpeta.docx"))
