"""
tests/test_aceptacion_arquitectura.py — Suite de Aceptación (Criterios 1–5 + Registro JSONL).

Valida con fixtures sintéticos generados por el propio test que ningún generador
de arquitectura arrastre términos de dominio ajenos, que dos dominios disjuntos
jamás se contaminen entre sí, que los fixtures incompletos detengan la entrega,
que las inconsistencias hagan fallar las casillas reales, y que herramientas/*.py
y core/*.py estén libres de literales de dominio usando la lista de datos externa.
"""
import json
from pathlib import Path
import random
import re

import pytest

_RUTA_FIXTURE_TERMINOS = Path(__file__).resolve().parent / "fixtures" / "terminos_dominio_prohibidos.json"


def _cargar_terminos_prohibidos() -> dict:
    return json.loads(_RUTA_FIXTURE_TERMINOS.read_text(encoding="utf-8"))


def _crear_proyecto_sintetico(
    base_dir: Path,
    *,
    nombre_proyecto: str,
    tabla_padre: str,
    tabla_hija: str,
    col_uk: str,
    col_fk: str,
    col_valor: str,
    rol: str,
    regla_texto: str,
    ruta_endpoint: str,
    schema_nombre: str,
) -> Path:
    """Construye un proyecto sintético completo con entidades erDiagram en .md, OpenAPI YAML y manifiesto Python."""
    base_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "pyproject.toml").write_text(
        f'[project]\nname = "{nombre_proyecto.lower()}"\nversion = "0.1.0"\ndependencies = ["fastapi"]\n',
        encoding="utf-8",
    )
    (base_dir / "01_especificacion.md").write_text(
        f"# Especificación de {nombre_proyecto}\n\n"
        f"## Reglas de Negocio\n"
        f"1. {regla_texto}\n\n"
        f"## Roles\n"
        f"- **{rol}**: leer, crear\n\n"
        f"## Entidades Base\n"
        f"```mermaid\n"
        f"erDiagram\n"
        f"    {tabla_padre} {{\n"
        f"        bigint id PK\n"
        f"        varchar {col_uk} UK\n"
        f"    }}\n"
        f"    {tabla_hija} {{\n"
        f"        bigint id PK\n"
        f"        bigint {col_fk} FK\n"
        f"        numeric {col_valor}\n"
        f"    }}\n"
        f"    {tabla_padre} ||--o{{ {tabla_hija} : \"{col_fk}\"\n"
        f"```\n",
        encoding="utf-8",
    )
    (base_dir / "openapi_diseno.yaml").write_text(
        "openapi: 3.1.0\n"
        "info:\n"
        f"  title: {nombre_proyecto}\n"
        "  version: 1.0.0\n"
        "paths:\n"
        f"  {ruta_endpoint}:\n"
        "    post:\n"
        f"      summary: Crear en {tabla_hija}\n"
        "      requestBody:\n"
        "        required: true\n"
        "        content:\n"
        "          application/json:\n"
        "            schema:\n"
        f"              $ref: '#/components/schemas/{schema_nombre}'\n"
        "      responses:\n"
        "        '201':\n"
        "          description: Creado\n"
        "components:\n"
        "  schemas:\n"
        f"    {schema_nombre}:\n"
        "      type: object\n"
        "      properties:\n"
        f"        {col_fk}:\n"
        "          type: integer\n"
        f"        {col_valor}:\n"
        "          type: number\n",
        encoding="utf-8",
    )
    return base_dir


def test_aceptacion_1_fixture_canario_aleatorio_sin_sustantivos_ajenos(tmp_path: Path):
    """Aceptación #1: identificadores aleatorios aparecen en cada documento sin literales de dominio ajenos."""
    from core.verificador_documentos import verificar_documento_contra_modelo
    from core.modelo_proyecto import cargar_modelo_proyecto
    from herramientas.arquitectura import (
        ejecutar_red_team_arquitectura,
        generar_blueprint_arquitectura,
        planificar_qa_y_equipo_arquitectura,
    )
    from herramientas.diseno_api import disenar_contrato_api
    from herramientas.modelador_datos import disenar_modelo_er

    rng = random.Random(20261118)
    pref_a = "".join(rng.choices("bcdfghjklmnpqrstvwxyz", k=6))
    pref_b = "".join(rng.choices("bcdfghjklmnpqrstvwxyz", k=6))
    suf = str(rng.randint(100, 999))

    t_padre = f"{pref_a}_nucleos_{suf}"
    t_hija = f"{pref_b}_eventos_{suf}"
    c_uk = f"{pref_a}_clave_{suf}"
    c_fk = f"{pref_a}_id"
    c_val = f"{pref_b}_medida_{suf}"
    rol_c = f"Operador_{pref_a.upper()}_{suf}"
    schema_c = f"{pref_b.capitalize()}Evento{suf}"
    ruta_ep = f"/api/v1/{pref_b}-eventos-{suf}"
    regla_c = f"Todo registro en {t_hija} requiere referencia valida en {t_padre}."

    proy_dir = _crear_proyecto_sintetico(
        tmp_path / "canario_aleatorio",
        nombre_proyecto=f"Canario_{suf}",
        tabla_padre=t_padre,
        tabla_hija=t_hija,
        col_uk=c_uk,
        col_fk=c_fk,
        col_valor=c_val,
        rol=rol_c,
        regla_texto=regla_c,
        ruta_endpoint=ruta_ep,
        schema_nombre=schema_c,
    )

    res_er = disenar_modelo_er(nombre_sistema=f"Canario_{suf}", ruta_destino=str(proy_dir))
    res_api = disenar_contrato_api(nombre_api=f"Canario_{suf}", ruta_destino=str(proy_dir))
    res_bp = generar_blueprint_arquitectura(
        nombre_proyecto=f"Canario_{suf}",
        ruta_destino=str(proy_dir),
        subir_a_github=False,
    )
    res_rt = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(proy_dir))
    res_qa = planificar_qa_y_equipo_arquitectura(
        nombre_proyecto=f"Canario_{suf}",
        ruta_proyecto=str(proy_dir),
        equipo_github=f"dev_{pref_a}, dev_{pref_b}",
    )

    assert "[OK]" in res_er
    assert "[OK]" in res_api
    assert "[OK]" in res_bp
    assert "[RED TEAM GATE APROBADO" in res_rt
    assert "[OK]" in res_qa

    modelo = cargar_modelo_proyecto(proy_dir, actualizar_desde_disco=False)
    er_txt = (proy_dir / f"Modelo_Datos_canario_{suf}.md").read_text(encoding="utf-8")
    sql_txt = (proy_dir / f"schema_canario_{suf}.sql").read_text(encoding="utf-8")
    oa_txt = (proy_dir / f"openapi_canario_{suf}.json").read_text(encoding="utf-8")
    bp_txt = (proy_dir / f"Blueprint_Canario_{suf}.md").read_text(encoding="utf-8")

    # Todos los identificadores canarios están presentes en los artefactos generados
    assert t_padre in er_txt and t_hija in er_txt
    assert f"CREATE TABLE IF NOT EXISTS {t_padre}" in sql_txt
    assert f"CREATE TABLE IF NOT EXISTS {t_hija}" in sql_txt
    assert ruta_ep in oa_txt and schema_c in oa_txt
    assert t_padre in bp_txt and t_hija in bp_txt and ruta_ep in bp_txt and rol_c in bp_txt
    assert "[RECOMENDACIÓN]" in bp_txt and "[RECOMENDACIÓN]" in res_rt
    assert t_hija in res_rt and t_padre in res_rt and regla_c in res_rt
    assert t_hija in res_qa and f"@dev_{pref_a}" in res_qa

    # Ningún sustantivo ajeno al modelo aparece en identificadores ni términos prohibidos
    terminos = _cargar_terminos_prohibidos()
    rx_proh = re.compile(
        r"\b(" + "|".join(re.escape(t) for t in terminos["terminos_globales"] + terminos["terminos_motor_arquitectura"]) + r")\b",
        re.IGNORECASE,
    )
    for nombre_doc, doc in (
        ("ER", er_txt),
        ("SQL", sql_txt),
        ("OpenAPI", oa_txt),
        ("Blueprint", bp_txt),
        ("RedTeam", res_rt),
        ("QA", res_qa),
    ):
        assert not rx_proh.findall(doc), f"Termino prohibido encontrado en {nombre_doc}: {rx_proh.findall(doc)}"
        ok_v, errs_v, _ = verificar_documento_contra_modelo(doc, modelo)
        assert ok_v, f"Identificador no respaldado en {nombre_doc}: {errs_v}"


def test_aceptacion_2_dos_dominios_disjuntos_cero_contaminacion_cruzada(tmp_path: Path):
    """Aceptación #2: salidas del segundo dominio no contienen identificadores del primero y viceversa."""
    from herramientas.arquitectura import (
        ejecutar_red_team_arquitectura,
        generar_blueprint_arquitectura,
        planificar_qa_y_equipo_arquitectura,
    )
    from herramientas.diseno_api import disenar_contrato_api
    from herramientas.modelador_datos import disenar_modelo_er

    dir_a = _crear_proyecto_sintetico(
        tmp_path / "dominio_alfa",
        nombre_proyecto="ProyAstrolabio",
        tabla_padre="qx_observatorios",
        tabla_hija="qy_efemerides",
        col_uk="qx_codigo_cielo",
        col_fk="observatorio_id",
        col_valor="azimut_grado",
        rol="AstronomoAlfa",
        regla_texto="Cada qy_efemerides requiere qx_observatorios vigente.",
        ruta_endpoint="/api/v1/qy-efemerides",
        schema_nombre="QyEfemeride",
    )
    dir_b = _crear_proyecto_sintetico(
        tmp_path / "dominio_beta",
        nombre_proyecto="ProyHidraulica",
        tabla_padre="kz_embalses",
        tabla_hija="kw_caudales",
        col_uk="kz_clave_presa",
        col_fk="embalse_id",
        col_valor="litro_segundo",
        rol="OperadorBeta",
        regla_texto="Todo registro en kw_caudales valida kz_embalses activo.",
        ruta_endpoint="/api/v1/kw-caudales",
        schema_nombre="KwCaudal",
    )

    # Generar suite completa primero en A y luego en B (en el mismo proceso para detectar cualquier estado residual)
    assert "[OK]" in disenar_modelo_er(nombre_sistema="ProyAstrolabio", ruta_destino=str(dir_a))
    assert "[OK]" in disenar_contrato_api(nombre_api="ProyAstrolabio", ruta_destino=str(dir_a))
    assert "[OK]" in generar_blueprint_arquitectura(nombre_proyecto="ProyAstrolabio", ruta_destino=str(dir_a), subir_a_github=False)
    rt_a = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(dir_a))
    qa_a = planificar_qa_y_equipo_arquitectura(nombre_proyecto="ProyAstrolabio", ruta_proyecto=str(dir_a), equipo_github="dev_alfa_astro")

    assert "[OK]" in disenar_modelo_er(nombre_sistema="ProyHidraulica", ruta_destino=str(dir_b))
    assert "[OK]" in disenar_contrato_api(nombre_api="ProyHidraulica", ruta_destino=str(dir_b))
    assert "[OK]" in generar_blueprint_arquitectura(nombre_proyecto="ProyHidraulica", ruta_destino=str(dir_b), subir_a_github=False)
    rt_b = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(dir_b))
    qa_b = planificar_qa_y_equipo_arquitectura(nombre_proyecto="ProyHidraulica", ruta_proyecto=str(dir_b), equipo_github="dev_beta_hidro")

    corpus_a = "\n".join([
        (dir_a / "schema_proyastrolabio.sql").read_text(encoding="utf-8"),
        (dir_a / "openapi_proyastrolabio.json").read_text(encoding="utf-8"),
        (dir_a / "Blueprint_ProyAstrolabio.md").read_text(encoding="utf-8"),
        rt_a,
        qa_a,
    ])
    corpus_b = "\n".join([
        (dir_b / "schema_proyhidraulica.sql").read_text(encoding="utf-8"),
        (dir_b / "openapi_proyhidraulica.json").read_text(encoding="utf-8"),
        (dir_b / "Blueprint_ProyHidraulica.md").read_text(encoding="utf-8"),
        rt_b,
        qa_b,
    ])

    ids_a = (
        "qx_observatorios", "qy_efemerides", "qx_codigo_cielo", "observatorio_id",
        "azimut_grado", "AstronomoAlfa", "qy-efemerides", "QyEfemeride", "dev_alfa_astro",
    )
    ids_b = (
        "kz_embalses", "kw_caudales", "kz_clave_presa", "embalse_id",
        "litro_segundo", "OperadorBeta", "kw-caudales", "KwCaudal", "dev_beta_hidro",
    )

    for ident in ids_a:
        assert ident in corpus_a, f"Falta identificador propio A: {ident}"
        assert ident not in corpus_b, f"Contaminación cruzada A->B detectada: {ident}"

    for ident in ids_b:
        assert ident in corpus_b, f"Falta identificador propio B: {ident}"
        assert ident not in corpus_a, f"Contaminación cruzada B->A detectada: {ident}"


def test_aceptacion_3_fixture_incompleto_sin_modelo_datos_detiene_todos_generadores(tmp_path: Path):
    """Aceptación #3: fixture sin modelo de datos detiene a los generadores con error claro sin generar documentos."""
    from herramientas.arquitectura import (
        ejecutar_red_team_arquitectura,
        generar_blueprint_arquitectura,
        planificar_qa_y_equipo_arquitectura,
    )
    from herramientas.diseno_api import disenar_contrato_api
    from herramientas.modelador_datos import disenar_modelo_er

    (tmp_path / "01_reglas.md").write_text("# Reglas\n1. Operacion controlada.\n", encoding="utf-8")
    (tmp_path / "openapi_solo.yaml").write_text(
        "openapi: 3.1.0\ninfo:\n  title: Solo\n  version: 1.0.0\npaths:\n  /api/v1/items:\n    get:\n      responses:\n        '200':\n          description: OK\n",
        encoding="utf-8",
    )

    for fn_res in (
        disenar_modelo_er(nombre_sistema="SinDatos", ruta_destino=str(tmp_path)),
        disenar_contrato_api(nombre_api="SinDatos", ruta_destino=str(tmp_path)),
        generar_blueprint_arquitectura(nombre_proyecto="SinDatos", ruta_destino=str(tmp_path), subir_a_github=False),
        ejecutar_red_team_arquitectura(objetivo_o_ruta=str(tmp_path)),
        planificar_qa_y_equipo_arquitectura(nombre_proyecto="SinDatos", ruta_proyecto=str(tmp_path)),
    ):
        assert "[ERROR]" in fn_res and "[INFORMACIÓN FALTANTE]" in fn_res

    for salida in (
        "Modelo_Datos_sindatos.md",
        "schema_sindatos.sql",
        "openapi_sindatos.json",
        "Contrato_API_sindatos.md",
        "Blueprint_SinDatos.md",
    ):
        assert not (tmp_path / salida).exists()


def test_aceptacion_4_fixture_inconsistente_marca_casilla_fallo(tmp_path: Path):
    """Aceptación #4: inconsistencia deliberada entre SQL y OpenAPI hace fallar casillas calculadas en Blueprint y Red Team."""
    from herramientas.arquitectura import ejecutar_red_team_arquitectura, generar_blueprint_arquitectura

    (tmp_path / "schema_conflicto.sql").write_text(
        "CREATE TABLE pq_maestros (id BIGINT PRIMARY KEY, clave_m VARCHAR(20) UNIQUE);\n"
        "CREATE TABLE pq_detalles (\n"
        "  id BIGINT PRIMARY KEY,\n"
        "  maestro_id BIGINT REFERENCES pq_inexistente(id),\n"
        "  total_n NUMERIC(10,2) NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )
    (tmp_path / "openapi_conflicto.json").write_text(
        json.dumps({
            "openapi": "3.1.0",
            "info": {"title": "Conflicto", "version": "1.0.0"},
            "paths": {
                "/api/v1/pq-detalles": {
                    "post": {
                        "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/PqDetalle"}}}},
                        "responses": {"201": {"description": "OK"}},
                    }
                }
            },
            "components": {
                "schemas": {
                    "PqDetalle": {
                        "type": "object",
                        "properties": {
                            "maestro_id": {"type": "integer"},
                            "total_n": {"type": "boolean"},
                        },
                    }
                }
            },
        }),
        encoding="utf-8",
    )

    rt = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(tmp_path))
    assert "[ALERTA RED TEAM" in rt
    assert "| **Referencias FK entre tablas** | [FALLO] |" in rt
    assert "| **Coherencia de tipos SQL <-> OpenAPI** | [FALLO] |" in rt
    assert "pq_inexistente" in rt
    assert "Inconsistencia de tipos en `pq_detalles.total_n`" in rt

    bp_res = generar_blueprint_arquitectura(nombre_proyecto="ProyConflicto", ruta_destino=str(tmp_path), subir_a_github=False)
    assert "[OK]" in bp_res
    bp_txt = (tmp_path / "Blueprint_ProyConflicto.md").read_text(encoding="utf-8")
    assert "| **Referencias FK entre tablas** | [FALLO] |" in bp_txt
    assert "| **Coherencia de tipos SQL <-> OpenAPI** | [FALLO] |" in bp_txt


def test_aceptacion_4b_fk_uuid_vs_bigint_marca_casilla_fallo(tmp_path: Path):
    """Cambio 3: Fixture con FK BIGINT apuntando a PK UUID (y viceversa) debe dar [FALLO] en casillas."""
    from core.modelo_proyecto import obtener_modelo_para_generador
    from core.verificador_documentos import evaluar_consistencia_artefactos
    from herramientas.arquitectura import ejecutar_red_team_arquitectura, generar_blueprint_arquitectura

    dir_sql = tmp_path / "sql_mismatch"
    dir_sql.mkdir()
    (dir_sql / "schema_mismatch.sql").write_text(
        "CREATE TABLE ra_raices (\n"
        "  id UUID PRIMARY KEY,\n"
        "  clave_r VARCHAR(40) UNIQUE NOT NULL\n"
        ");\n"
        "CREATE TABLE rb_ramas (\n"
        "  id UUID PRIMARY KEY,\n"
        "  raiz_id BIGINT NOT NULL REFERENCES ra_raices(id) ON DELETE RESTRICT\n"
        ");\n",
        encoding="utf-8",
    )

    modelo = obtener_modelo_para_generador(dir_sql, nombre_proyecto="MismatchSQL", persistir=False)
    ev = evaluar_consistencia_artefactos(modelo, ruta_dir=dir_sql)
    casilla_fk = next(c for c in ev["casillas"] if c["id"] == "integridad_fk_tablas")
    assert casilla_fk["estado"] == "FALLO"
    assert any("rb_ramas.raiz_id" in e and "bigint" in e and "uuid" in e for e in casilla_fk["errores"])

    rt = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(dir_sql))
    assert "[ALERTA RED TEAM" in rt
    assert "| **Referencias FK entre tablas** | [FALLO] |" in rt
    assert "rb_ramas.raiz_id" in rt

    bp_res = generar_blueprint_arquitectura(nombre_proyecto="MismatchSQL", ruta_destino=str(dir_sql), subir_a_github=False)
    assert "[OK]" in bp_res
    bp_txt = (dir_sql / "Blueprint_MismatchSQL.md").read_text(encoding="utf-8")
    assert "| **Referencias FK entre tablas** | [FALLO] |" in bp_txt

    # También debe fallar cuando el CREATE TABLE vive solo en bloque SQL de un archivo .md
    dir_md = tmp_path / "md_mismatch"
    dir_md.mkdir()
    (dir_md / "01_especificacion.md").write_text(
        "## Esquema\n```sql\n"
        "CREATE TABLE rc_entidades (id BIGINT PRIMARY KEY);\n"
        "CREATE TABLE rd_items (id BIGINT PRIMARY KEY, ent_id UUID NOT NULL REFERENCES rc_entidades(id));\n"
        "```\n",
        encoding="utf-8",
    )
    ev_md = evaluar_consistencia_artefactos({}, ruta_dir=dir_md)
    casilla_md = next(c for c in ev_md["casillas"] if c["id"] == "integridad_fk_tablas")
    assert casilla_md["estado"] == "FALLO"
    assert any("rd_items.ent_id" in e and "uuid" in e and "bigint" in e for e in casilla_md["errores"])


def test_aceptacion_1b_er_no_altera_sql_existente_en_dos_dominios_y_copia_real(tmp_path: Path):
    """Cambio 1 Aceptación: con SQL ya existente (.sql y .md) en dos dominios o copia de proyecto real, ER valida sin alterar."""
    import hashlib
    import shutil
    from herramientas.modelador_datos import disenar_modelo_er

    dom_a = tmp_path / "dom_alfa_sql"
    dom_a.mkdir()
    sql_a = (
        "CREATE TABLE xv_estaciones (id UUID PRIMARY KEY, codigo VARCHAR(20) UNIQUE NOT NULL);\n"
        "CREATE TABLE xw_lecturas (id UUID PRIMARY KEY, estacion_id UUID NOT NULL REFERENCES xv_estaciones(id) ON DELETE RESTRICT);\n"
        "CREATE INDEX idx_xw_estacion ON xw_lecturas(estacion_id);\n"
    )
    f_a = dom_a / "schema_alfa.sql"
    f_a.write_text(sql_a, encoding="utf-8")
    sha_a = hashlib.sha256(f_a.read_bytes()).hexdigest()

    res_a = disenar_modelo_er(nombre_sistema="DomAlfa", ruta_destino=str(dom_a))
    assert "[OK]" in res_a and "[VALIDACIÓN DE MODELO ER EXISTENTE]" in res_a
    assert hashlib.sha256(f_a.read_bytes()).hexdigest() == sha_a
    assert not (dom_a / "schema_domalfa.sql").exists()

    dom_b = tmp_path / "dom_beta_md"
    dom_b.mkdir()
    md_b = (
        "# Dominio Beta\n```sql\n"
        "CREATE TABLE yv_cuentas (id BIGINT PRIMARY KEY);\n"
        "CREATE TABLE yw_movs (id BIGINT PRIMARY KEY, cuenta_id BIGINT NOT NULL REFERENCES yv_cuentas(id) ON DELETE RESTRICT);\n"
        "```\n"
    )
    f_b = dom_b / "espec_beta.md"
    f_b.write_text(md_b, encoding="utf-8")
    sha_b = hashlib.sha256(f_b.read_bytes()).hexdigest()

    res_b = disenar_modelo_er(nombre_sistema="DomBeta", ruta_destino=str(dom_b))
    assert "[VALIDACIÓN DE MODELO ER EXISTENTE" in res_b
    assert hashlib.sha256(f_b.read_bytes()).hexdigest() == sha_b
    assert not (dom_b / "schema_dombeta.sql").exists()

    # Copia aislada de SQL de proyecto real (Desktop/MediCampo si existe) o esquema equivalente con FK incompatibles
    ruta_medicampo_sql = Path.home() / "Desktop" / "MediCampo" / "schema_medicampo.sql"
    dir_real = tmp_path / "copia_proyecto_prueba"
    dir_real.mkdir()
    f_real = dir_real / "schema_prueba.sql"
    if ruta_medicampo_sql.is_file():
        shutil.copy2(ruta_medicampo_sql, f_real)
    else:
        f_real.write_text(
            "CREATE TABLE raiz_t (id UUID PRIMARY KEY);\n"
            "CREATE TABLE hija_t (id UUID PRIMARY KEY, raiz_id BIGINT NOT NULL REFERENCES raiz_t(id));\n",
            encoding="utf-8",
        )
    sha_real = hashlib.sha256(f_real.read_bytes()).hexdigest()

    res_real = disenar_modelo_er(nombre_sistema="ProyectoPrueba", ruta_destino=str(dir_real))
    assert "[VALIDACIÓN DE MODELO ER EXISTENTE — CON FALLOS]" in res_real
    assert "[FALLO]" in res_real
    assert hashlib.sha256(f_real.read_bytes()).hexdigest() == sha_real
    assert not (dir_real / "schema_proyectoprueba.sql").exists()


def test_aceptacion_5_escaneo_global_literales_herramientas_y_core():
    """Aceptación #5: escanea todo herramientas/*.py y core/*.py usando la lista mantenida en archivo JSON externo."""
    raiz = Path(__file__).resolve().parent.parent
    datos = _cargar_terminos_prohibidos()

    rx_global = re.compile(
        r"\b(" + "|".join(re.escape(t) for t in datos["terminos_globales"]) + r")\b",
        re.IGNORECASE,
    )
    rx_arch = re.compile(
        r"\b(" + "|".join(re.escape(t) for t in datos["terminos_motor_arquitectura"]) + r")\b",
        re.IGNORECASE,
    )

    archivos_todos = sorted((raiz / "herramientas").glob("*.py")) + sorted((raiz / "core").glob("*.py"))
    assert len(archivos_todos) >= 15

    for arch in archivos_todos:
        txt = arch.read_text(encoding="utf-8", errors="ignore")
        hits = rx_global.findall(txt)
        assert not hits, f"Literal de dominio global encontrado en {arch.relative_to(raiz)}: {sorted(set(hits))}"

    archivos_motor = [
        raiz / "herramientas" / "modelador_datos.py",
        raiz / "herramientas" / "diseno_api.py",
        raiz / "herramientas" / "arquitectura.py",
        raiz / "core" / "hechos_proyecto.py",
        raiz / "core" / "modelo_proyecto.py",
        raiz / "core" / "verificador_documentos.py",
        raiz / "core" / "practicas_modelo.py",
        raiz / "core" / "narrativa_arquitectura.py",
        raiz / "core" / "auditoria_reglas_codigo.py",
    ] + [p for p in sorted((raiz / "habilidades").glob("*.json")) if not p.name.startswith(".")]
    for arch in archivos_motor:
        txt = arch.read_text(encoding="utf-8", errors="ignore")
        hits = rx_arch.findall(txt)
        assert not hits, f"Literal de dominio encontrado en motor {arch.relative_to(raiz)}: {sorted(set(hits))}"
        hits_g = rx_global.findall(txt)
        assert not hits_g, f"Literal de dominio global encontrado en motor {arch.relative_to(raiz)}: {sorted(set(hits_g))}"


def test_cambio_h_registro_generaciones_jsonl(tmp_path: Path, monkeypatch):
    """Verifica Cambio H: cada generación y bloqueo queda auditado en registro_generaciones.jsonl."""
    from core.verificador_documentos import NOMBRE_ARCHIVO_REGISTRO_JSONL
    from herramientas.arquitectura import (
        ejecutar_red_team_arquitectura,
        generar_blueprint_arquitectura,
        generar_hoja_ruta_refactor,
        planificar_qa_y_equipo_arquitectura,
    )
    from herramientas.diseno_api import disenar_contrato_api
    from herramientas.modelador_datos import disenar_modelo_er

    proy = _crear_proyecto_sintetico(
        tmp_path / "proy_jsonl",
        nombre_proyecto="CanarioH",
        tabla_padre="hx_nodos",
        tabla_hija="hy_trazas",
        col_uk="hx_codigo",
        col_fk="nodo_id",
        col_valor="puntaje_h",
        rol="AuditorH",
        regla_texto="Toda traza en hy_trazas exige hx_nodos.",
        ruta_endpoint="/api/v1/hy-trazas",
        schema_nombre="HyTraza",
    )
    (proy / "app_canario.py").write_text("def run():\n    return True\n", encoding="utf-8")

    assert "[OK]" in disenar_modelo_er(nombre_sistema="CanarioH", ruta_destino=str(proy))
    assert "[OK]" in disenar_contrato_api(nombre_api="CanarioH", ruta_destino=str(proy))
    assert "[OK]" in generar_blueprint_arquitectura(nombre_proyecto="CanarioH", ruta_destino=str(proy), subir_a_github=False)
    assert "[OK]" in generar_hoja_ruta_refactor(ruta_proyecto=str(proy), subir_a_github=False)
    assert "[OK]" in planificar_qa_y_equipo_arquitectura(nombre_proyecto="CanarioH", ruta_proyecto=str(proy), equipo_github="dev_h1")
    assert "[RED TEAM GATE" in ejecutar_red_team_arquitectura(objetivo_o_ruta=str(proy))

    # Segunda llamada sobre proyecto con SQL existente entra en modo validación y registra "validado"
    res_val = disenar_modelo_er(nombre_sistema="CanarioH", ruta_destino=str(proy))
    assert "[OK]" in res_val and "[VALIDACIÓN DE MODELO ER EXISTENTE]" in res_val

    # Registrar un evento bloqueado por Capa 3 en proyecto sin SQL previo usando entidades
    proy_block = _crear_proyecto_sintetico(
        tmp_path / "proy_jsonl_block",
        nombre_proyecto="CanarioHBlock",
        tabla_padre="hx_nodos",
        tabla_hija="hy_trazas",
        col_uk="hx_codigo",
        col_fk="nodo_id",
        col_valor="puntaje_h",
        rol="AuditorH",
        regla_texto="Toda traza en hy_trazas exige hx_nodos.",
        ruta_endpoint="/api/v1/hy-trazas",
        schema_nombre="HyTraza",
    )
    monkeypatch.setattr(
        "herramientas.modelador_datos._generar_sql_ddl",
        lambda *_a, **_kw: "CREATE TABLE tabla_ajena_jsonl (id INT PRIMARY KEY);",
    )
    res_block = disenar_modelo_er(nombre_sistema="CanarioHBlock", ruta_destino=str(proy_block))
    assert "[VERIFICACIÓN DE DOCUMENTO BLOQUEADA]" in res_block

    ruta_jsonl = proy / NOMBRE_ARCHIVO_REGISTRO_JSONL
    assert ruta_jsonl.is_file()
    entradas = [json.loads(line) for line in ruta_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(entradas) >= 7

    generadores_reg = [e["generador"] for e in entradas]
    for g in ("modelo_er", "contrato_api", "blueprint", "hoja_ruta", "qa_equipo", "red_team"):
        assert g in generadores_reg

    aprobados = [e for e in entradas if e["estado"] == "aprobado"]
    validados = [e for e in entradas if e["estado"] == "validado"]
    assert len(aprobados) >= 6
    assert len(validados) == 1
    assert all("timestamp" in e and "fuentes_modelo" in e for e in entradas)

    entradas_block = [
        json.loads(line)
        for line in (proy_block / NOMBRE_ARCHIVO_REGISTRO_JSONL).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    bloqueados = [e for e in entradas_block if e["estado"] == "bloqueado"]
    assert len(bloqueados) == 1
    assert any("tabla_ajena_jsonl" in err for err in bloqueados[0]["errores"])
