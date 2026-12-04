# =============================================================================
# tests/test_rutas_archivos.py — Pruebas de resolución de rutas y manipulación
# =============================================================================
import os
import pytest
from pathlib import Path
from unittest.mock import patch

from herramientas.sistema import (
    _resolver_ruta,
    _simplificar_nombre_archivo,
    _localizar_archivo_existente,
    escribir_archivo,
    leer_archivo,
    abrir_archivo,
    borrar_archivo,
)


def test_resolver_ruta_usuario_inventado():
    # Cuando la IA inventa 'C:\Users\Alen\Desktop\HolaMundo.txt'
    res = _resolver_ruta(r"C:\Users\Alen\Desktop\HolaMundo.txt")
    esperado = str(Path.home() / "Desktop" / "HolaMundo.txt")
    assert res == esperado


def test_resolver_ruta_escritorio_espanol():
    # Cuando la IA usa 'Escritorio' en vez de 'Desktop'
    res = _resolver_ruta(r"C:\Users\Alen\Escritorio\HolaMundo.txt")
    esperado = str(Path.home() / "Desktop" / "HolaMundo.txt")
    assert res == esperado


def test_resolver_ruta_relativa_escritorio():
    res = _resolver_ruta("Escritorio/notas.txt")
    esperado = str(Path.home() / "Desktop" / "notas.txt")
    assert res == esperado


def test_resolver_ruta_solo_nombre_archivo():
    # Por defecto debe colocarlo en el Escritorio
    res = _resolver_ruta("HolaMundo.txt")
    esperado = str(Path.home() / "Desktop" / "HolaMundo.txt")
    assert res == esperado


def test_simplificar_nombre_archivo():
    assert _simplificar_nombre_archivo("HolaMundo.txt") == "holamundo.txt"
    assert _simplificar_nombre_archivo("hola mundo.txt") == "holamundo.txt"
    assert _simplificar_nombre_archivo("Hola_Mundo.txt") == "holamundo.txt"
    assert _simplificar_nombre_archivo("Hóla Múndo.txt") == "holamundo.txt"


def test_ciclo_vida_archivo_con_ruta_inventada():
    # Probar que escribir en C:\Users\Alen\Desktop\test_gaby_tmp.txt funciona de verdad
    ruta_inventada = r"C:\Users\Alen\Desktop\test_gaby_tmp.txt"
    contenido = "public class Test { public static void main(String[] args) {} }"

    # 1. Escribir
    res_escribir = escribir_archivo(ruta_inventada, contenido)
    assert "guardado exitosamente" in res_escribir

    ruta_real = str(Path.home() / "Desktop" / "test_gaby_tmp.txt")
    assert os.path.exists(ruta_real)

    # 2. Leer
    res_leer = leer_archivo(ruta_inventada)
    assert "public class Test" in res_leer

    # 3. Localizar con variación de espacios ('test gaby tmp.txt')
    ruta_con_espacios = r"C:\Users\Alen\Desktop\test gaby tmp.txt"
    localizada = _localizar_archivo_existente(_resolver_ruta(ruta_con_espacios))
    assert localizada == ruta_real

    # 4. Borrar limpiando la prueba
    res_borrar = borrar_archivo(ruta_real, enviar_papelera=False)
    assert not os.path.exists(ruta_real)


def test_resolver_ruta_relativa_cwd():
    cwd_actual = Path.cwd().resolve()
    assert Path(_resolver_ruta(".")).resolve() == cwd_actual
    assert Path(_resolver_ruta("./herramientas")).resolve() == (cwd_actual / "herramientas").resolve()
    assert Path(_resolver_ruta("..")).resolve() == cwd_actual.parent.resolve()


def test_ruta_estado_diseno_usa_resolver_ruta(tmp_path, monkeypatch):
    from herramientas import arquitectura as mod_arq

    monkeypatch.setattr("herramientas.sistema._obtener_carpeta_base_usuario", lambda *_a, **_k: tmp_path)
    ruta_estado = mod_arq._ruta_estado_diseno("MiProyecto", "Escritorio/MiProyecto")
    assert ruta_estado == tmp_path / "MiProyecto" / "estado_diseno.json"
    assert ruta_estado.parent.exists()


def test_auditar_contrato_api_archivo_inexistente_y_rutas_inline(tmp_path):
    from herramientas.diseno_api import DEFINICION_HERRAMIENTAS as API_SCHEMAS, auditar_contrato_api

    faltante = tmp_path / "no_existe_openapi.json"
    res_err = auditar_contrato_api(str(faltante))
    assert res_err.startswith("[ERROR]")
    assert "no existe" in res_err

    res_inline = auditar_contrato_api("GET /api/v1/usuarios\nPOST /api/v1/crearPedido")
    assert "[AUDITORÍA DE CONTRATO API]" in res_inline
    assert "crearPedido" in res_inline

    schema_disenar = next(s["function"] for s in API_SCHEMAS if s["function"]["name"] == "disenar_contrato_api")
    assert schema_disenar["parameters"]["required"] == ["nombre_api"]


def test_modelador_datos_fk_referencia_pk_real():
    from herramientas.modelador_datos import (
        DEFINICION_HERRAMIENTAS as ER_SCHEMAS,
        _generar_sql_ddl,
        _parsear_especificacion_entidades,
    )

    entidades = _parsear_especificacion_entidades(
        "categorias(codigo VARCHAR(20) PK, nombre VARCHAR(100)); "
        "productos(id_producto INT PK, categoria_codigo FK -> categorias)"
    )
    ddl = _generar_sql_ddl(entidades, "postgresql")
    assert "FOREIGN KEY (categoria_codigo) REFERENCES categorias(codigo)" in ddl

    schema_er = next(s["function"] for s in ER_SCHEMAS if s["function"]["name"] == "disenar_modelo_er")
    assert schema_er["parameters"]["required"] == ["nombre_sistema"]
