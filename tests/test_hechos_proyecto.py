import json
from pathlib import Path

from core.hechos_proyecto import (
    construir_mermaid_er_desde_hechos,
    extraer_bloques_codigo_md,
    extraer_hechos_proyecto,
)


def test_extraer_sql_y_openapi_yaml_desde_bloques_markdown(tmp_path: Path):
    md_content = """# Especificacion de Artefactos Sinteticos

Texto introductorio del documento.

## 1. Esquema de Datos

```sql
CREATE TABLE zyx_nodos (
    id bigint PRIMARY KEY,
    codigo_alfa varchar(64) NOT NULL UNIQUE,
    rol text NOT NULL CHECK (rol IN ('operador_alfa', 'visor_beta'))
);

CREATE TABLE qwe_eventos (
    id bigint PRIMARY KEY,
    nodo_id bigint NOT NULL REFERENCES zyx_nodos(id),
    magnitud numeric(10,2) NOT NULL CHECK (magnitud >= 0)
);
```

## 2. Contrato OpenAPI en YAML

```yaml
openapi: 3.1.0
info:
  title: API Sintetica Canario
  version: 1.0.0
paths:
  /api/v1/zyx-nodos:
    get:
      summary: Listar nodos sinteticos
      tags: [ZyxNodos]
      parameters:
        - name: cursor
      responses:
        '200':
          description: Lista de nodos
    post:
      summary: Registrar nodo sintetico
      tags: [ZyxNodos]
      requestBody:
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ZyxNodoInput'
      responses:
        '201':
          description: Creado
        '409':
          description: Conflicto de codigo_alfa
components:
  schemas:
    ZyxNodoInput:
      type: object
      required: [codigo_alfa, rol]
      properties:
        codigo_alfa:
          type: string
        rol:
          type: string
```
"""
    (tmp_path / "diseno_sistema.md").write_text(md_content, encoding="utf-8")

    bloques = extraer_bloques_codigo_md(md_content, archivo_origen="diseno_sistema.md")
    assert [b["lenguaje"] for b in bloques] == ["sql", "yaml"]
    assert bloques[0]["linea_inicio"] == 8
    assert bloques[1]["linea_inicio"] == 24

    hechos = extraer_hechos_proyecto(tmp_path)

    # 1. Tablas extraídas del bloque ```sql dentro de diseno_sistema.md
    nombres_tablas = [t["nombre"] for t in hechos["tablas_bd"]]
    assert nombres_tablas == ["zyx_nodos", "qwe_eventos"]
    t_nodos = hechos["tablas_bd"][0]
    t_eventos = hechos["tablas_bd"][1]
    assert t_nodos["origen"] == {"archivo": "diseno_sistema.md", "linea": 8}
    assert t_eventos["origen"] == {"archivo": "diseno_sistema.md", "linea": 14}
    assert t_eventos["fks"] == {"nodo_id": "zyx_nodos"}

    col_codigo = next(c for c in t_nodos["columnas"] if c["nombre"] == "codigo_alfa")
    assert col_codigo["tag"] == "UK"
    assert col_codigo["origen"] == {"archivo": "diseno_sistema.md", "linea": 10}

    # 2. Roles extraídos con su archivo y línea
    assert hechos["roles_reales"] == ["operador_alfa", "visor_beta"]
    assert hechos["roles_detalle"][0] == {
        "rol": "operador_alfa",
        "origen": {"archivo": "diseno_sistema.md", "linea": 11},
    }

    # 3. Endpoints y schemas extraídos del bloque ```yaml dentro de diseno_sistema.md
    assert len(hechos["endpoints_api"]) == 2
    ep_get = next(e for e in hechos["endpoints_api"] if e["metodo"] == "GET")
    ep_post = next(e for e in hechos["endpoints_api"] if e["metodo"] == "POST")
    assert ep_get["ruta"] == "/api/v1/zyx-nodos"
    assert ep_get["parametros"] == ["cursor"]
    assert ep_get["codigos_respuesta"] == ["200"]
    assert ep_get["origen"]["archivo"] == "diseno_sistema.md"
    assert ep_get["origen"]["linea"] >= 29

    assert ep_post["ruta"] == "/api/v1/zyx-nodos"
    assert ep_post["schema_ref"] == "ZyxNodoInput"
    assert ep_post["codigos_respuesta"] == ["201", "409"]
    assert ep_post["origen"]["archivo"] == "diseno_sistema.md"

    assert len(hechos["schemas_api"]) == 1
    sc = hechos["schemas_api"][0]
    assert sc["nombre"] == "ZyxNodoInput"
    assert sc["requeridos"] == ["codigo_alfa", "rol"]
    assert {p["nombre"] for p in sc["propiedades"]} == {"codigo_alfa", "rol"}
    assert sc["origen"]["archivo"] == "diseno_sistema.md"

    # 4. Diagrama ER determinista desde los hechos extraídos del .md
    mermaid_er = construir_mermaid_er_desde_hechos(hechos)
    assert mermaid_er is not None
    assert "ZYX_NODOS {" in mermaid_er
    assert "QWE_EVENTOS {" in mermaid_er
    assert 'ZYX_NODOS ||--o{ QWE_EVENTOS : "nodo_id"' in mermaid_er


def test_extraer_archivos_sueltos_y_md_combinados_con_trazabilidad(tmp_path: Path):
    (tmp_path / "01_base.sql").write_text(
        "CREATE TABLE mst_cajas (\n"
        "    id bigint PRIMARY KEY,\n"
        "    etiqueta varchar(50) NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )
    (tmp_path / "openapi_cajas.json").write_text(
        json.dumps({
            "openapi": "3.1.0",
            "info": {"title": "Cajas API", "version": "1.0.0"},
            "paths": {
                "/api/v1/mst-cajas": {
                    "get": {
                        "summary": "Listar cajas",
                        "responses": {"200": {"description": "OK"}},
                    }
                }
            },
            "components": {
                "schemas": {
                    "MstCaja": {
                        "type": "object",
                        "required": ["etiqueta"],
                        "properties": {"etiqueta": {"type": "string"}},
                    }
                }
            },
        }, indent=2),
        encoding="utf-8",
    )
    (tmp_path / "estado_diseno.json").write_text(
        json.dumps({
            "nombre_proyecto": "CajasSynth",
            "reglas_negocio": [
                "1. Toda mst_caja requiere etiqueta única.",
            ],
        }, indent=2),
        encoding="utf-8",
    )
    (tmp_path / "02_ampliacion.md").write_text(
        "# Ampliacion en Markdown\n\n"
        "```sql\n"
        "ALTER TABLE mst_cajas ADD COLUMN capacidad_max integer;\n"
        "```\n\n"
        "| Método | Ruta | Descripción | Códigos |\n"
        "| :--- | :--- | :--- | :--- |\n"
        "| `DELETE` | `/api/v1/mst-cajas/{id}` | Eliminar caja | `204 No Content`, `404 Not Found` |\n",
        encoding="utf-8",
    )

    hechos = extraer_hechos_proyecto(tmp_path)

    assert len(hechos["tablas_bd"]) == 1
    tabla = hechos["tablas_bd"][0]
    assert tabla["nombre"] == "mst_cajas"
    assert tabla["origen"] == {"archivo": "01_base.sql", "linea": 1}

    col_etiqueta = next(c for c in tabla["columnas"] if c["nombre"] == "etiqueta")
    col_cap = next(c for c in tabla["columnas"] if c["nombre"] == "capacidad_max")
    assert col_etiqueta["origen"] == {"archivo": "01_base.sql", "linea": 3}
    assert col_cap["origen"] == {"archivo": "02_ampliacion.md", "linea": 4}

    rutas_eps = {(e["metodo"], e["ruta"]): e["origen"] for e in hechos["endpoints_api"]}
    assert rutas_eps[("GET", "/api/v1/mst-cajas")]["archivo"] == "openapi_cajas.json"
    assert rutas_eps[("DELETE", "/api/v1/mst-cajas/{id}")] == {"archivo": "02_ampliacion.md", "linea": 9}

    assert len(hechos["reglas_negocio"]) == 1
    assert hechos["reglas_negocio"][0]["origen"]["archivo"] == "estado_diseno.json"

    tipos_fuentes = {(f["tipo"], f["identificador"]): f["archivo"] for f in hechos["registro_fuentes"]}
    assert tipos_fuentes[("tabla", "mst_cajas")] == "01_base.sql"
    assert tipos_fuentes[("columna", "mst_cajas.capacidad_max")] == "02_ampliacion.md"
    assert tipos_fuentes[("endpoint", "GET /api/v1/mst-cajas")] == "openapi_cajas.json"
    assert tipos_fuentes[("endpoint", "DELETE /api/v1/mst-cajas/{id}")] == "02_ampliacion.md"
    assert tipos_fuentes[("schema_api", "MstCaja")] == "openapi_cajas.json"
    assert tipos_fuentes[("regla_negocio", "R-01")] == "estado_diseno.json"


def test_extraer_tablas_desde_mermaid_er_en_md_cuando_no_hay_sql(tmp_path: Path):
    (tmp_path / "arquitectura_previa.md").write_text(
        "# Borrador ER\n\n"
        "```mermaid\n"
        "erDiagram\n"
        "    KLM_ORBITAS {\n"
        "        bigint id PK\n"
        "        string identificador UK\n"
        "    }\n"
        "    KLM_SATELITES {\n"
        "        bigint id PK\n"
        "        bigint orbita_id FK\n"
        "    }\n"
        '    KLM_ORBITAS ||--o{ KLM_SATELITES : "orbita_id"\n'
        "```\n",
        encoding="utf-8",
    )

    hechos = extraer_hechos_proyecto(tmp_path)
    assert [t["nombre"] for t in hechos["tablas_bd"]] == ["KLM_ORBITAS", "KLM_SATELITES"]
    assert hechos["tablas_bd"][0]["origen"] == {"archivo": "arquitectura_previa.md", "linea": 5}
    assert hechos["tablas_bd"][1]["fks"] == {"orbita_id": "klm_orbitas"}


def test_modelo_proyecto_esquema_versionado_y_validacion():
    from core.modelo_proyecto import (
        VERSION_ESQUEMA_MODELO,
        crear_modelo_vacio,
        validar_modelo_proyecto,
    )

    m = crear_modelo_vacio("ProyectoCanario")
    ok, errores = validar_modelo_proyecto(m)
    assert ok is True
    assert errores == []
    assert m["version_esquema"] == VERSION_ESQUEMA_MODELO

    # Inyectar errores de esquema y comprobar que el validador los detecta
    invalido = dict(m)
    invalido["version_esquema"] = "0.1"
    invalido["tablas"] = [{"nombre": "t_sin_origen", "columnas": [{"nombre": "id"}]}]
    invalido["endpoints"] = [{"metodo": "GET", "ruta": "ruta_sin_barra"}]
    ok_inv, errs_inv = validar_modelo_proyecto(invalido)
    assert ok_inv is False
    assert any("version_esquema" in e for e in errs_inv)
    assert any("origen.archivo" in e for e in errs_inv)
    assert any("iniciando con '/'" in e for e in errs_inv)


def test_modelo_proyecto_se_genera_y_actualiza_al_cierre_de_cada_fase_aprobada(tmp_path: Path):
    from core.modelo_proyecto import (
        NOMBRE_ARCHIVO_MODELO,
        cargar_modelo_proyecto,
        validar_modelo_proyecto,
    )
    from herramientas.arquitectura import gestionar_fase_proyecto_arquitectura

    # Fase 1: Reglas de negocio + aprobación
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="NexoAlfa",
        accion="iniciar",
        contenido=(
            "1. Cada vtx_unidad tiene codigo_vtx único.\n"
            "2. Solo el rol gestor_vtx puede cambiar estado a inactivo."
        ),
        ruta_destino=str(tmp_path),
    )
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="NexoAlfa",
        accion="aprobar_fase",
        fase=1,
        ruta_destino=str(tmp_path),
    )

    ruta_mod = tmp_path / NOMBRE_ARCHIVO_MODELO
    assert ruta_mod.is_file()
    m1 = cargar_modelo_proyecto(tmp_path, actualizar_desde_disco=False)
    ok1, errs1 = validar_modelo_proyecto(m1)
    assert ok1 is True, errs1
    assert m1["fases_aprobadas"] == [1]
    assert len(m1["reglas_negocio_detalle"]) == 2
    assert m1["reglas_negocio_detalle"][0]["id"] == "R-01"

    # Fase 2: Entidades + aprobación
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="NexoAlfa",
        accion="avanzar",
        fase=2,
        contenido=(
            "| Entidad | Atributos | Estados |\n"
            "| :--- | :--- | :--- |\n"
            "| vtx_unidades | id, codigo_vtx, estado | activo, inactivo |\n"
            "| vtx_pulsos | id, unidad_id, lectura | registrado |\n"
        ),
        ruta_destino=str(tmp_path),
    )
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="NexoAlfa",
        accion="aprobar_fase",
        fase=2,
        ruta_destino=str(tmp_path),
    )
    m2 = cargar_modelo_proyecto(tmp_path, actualizar_desde_disco=False)
    assert m2["fases_aprobadas"] == [1, 2]
    assert [e["nombre"] for e in m2["entidades"]] == ["vtx_unidades", "vtx_pulsos"]

    # Fase 3: Roles y permisos + aprobación
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="NexoAlfa",
        accion="avanzar",
        fase=3,
        contenido=(
            "- gestor_vtx: crear_unidad, desactivar_unidad\n"
            "- lector_vtx: consultar_pulsos"
        ),
        ruta_destino=str(tmp_path),
    )
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="NexoAlfa",
        accion="aprobar_fase",
        fase=3,
        ruta_destino=str(tmp_path),
    )
    m3 = cargar_modelo_proyecto(tmp_path, actualizar_desde_disco=False)
    assert m3["fases_aprobadas"] == [1, 2, 3]
    assert {r["rol"] for r in m3["roles_permisos"]} == {"gestor_vtx", "lector_vtx"}

    # Fase 4 y 5: SQL DDL y OpenAPI YAML al cerrar fases 4 y 5
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="NexoAlfa",
        accion="avanzar",
        fase=4,
        contenido=(
            "```sql\n"
            "CREATE TABLE vtx_unidades (\n"
            "    id bigint PRIMARY KEY,\n"
            "    codigo_vtx varchar(40) NOT NULL UNIQUE,\n"
            "    estado varchar(20) NOT NULL\n"
            ");\n"
            "CREATE TABLE vtx_pulsos (\n"
            "    id bigint PRIMARY KEY,\n"
            "    unidad_id bigint NOT NULL REFERENCES vtx_unidades(id),\n"
            "    lectura numeric(10,2) NOT NULL\n"
            ");\n"
            "```"
        ),
        ruta_destino=str(tmp_path),
    )
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="NexoAlfa",
        accion="aprobar_fase",
        fase=4,
        ruta_destino=str(tmp_path),
    )
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="NexoAlfa",
        accion="avanzar",
        fase=5,
        contenido=(
            "```yaml\n"
            "openapi: 3.1.0\n"
            "info:\n"
            "  title: NexoAlfa API\n"
            "  version: 1.0.0\n"
            "paths:\n"
            "  /api/v1/vtx-unidades:\n"
            "    get:\n"
            "      summary: Listar unidades vtx\n"
            "      responses:\n"
            "        '200':\n"
            "          description: OK\n"
            "    post:\n"
            "      summary: Crear unidad vtx\n"
            "      responses:\n"
            "        '201':\n"
            "          description: Creado\n"
            "```"
        ),
        ruta_destino=str(tmp_path),
    )
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="NexoAlfa",
        accion="aprobar_fase",
        fase=5,
        ruta_destino=str(tmp_path),
    )

    m5 = cargar_modelo_proyecto(tmp_path, actualizar_desde_disco=False)
    ok5, errs5 = validar_modelo_proyecto(m5)
    assert ok5 is True, errs5
    assert m5["fases_aprobadas"] == [1, 2, 3, 4, 5]
    assert [t["nombre"] for t in m5["tablas"]] == ["vtx_unidades", "vtx_pulsos"]
    assert [(e["metodo"], e["ruta"]) for e in m5["endpoints"]] == [
        ("GET", "/api/v1/vtx-unidades"),
        ("POST", "/api/v1/vtx-unidades"),
    ]


def test_contrato_informacion_faltante_fixture_incompleto_sin_modelo_datos(tmp_path: Path):
    """
    Cambio C / Aceptación #3:
    Un fixture incompleto en disco (tiene reglas en .md y OpenAPI YAML, pero NO tiene modelo de datos:
    cero tablas SQL, cero erDiagram y cero entidades) debe detener a los generadores con un mensaje
    claro ([ERROR] [INFORMACIÓN FALTANTE] No definido) sin caer en plantillas de dominio ni generar documento.
    """
    from herramientas.arquitectura import (
        ejecutar_red_team_arquitectura,
        generar_blueprint_arquitectura,
        planificar_qa_y_equipo_arquitectura,
    )
    from herramientas.diseno_api import disenar_contrato_api
    from herramientas.modelador_datos import disenar_modelo_er

    (tmp_path / "01_reglas_negocio.md").write_text(
        "# Reglas del Proyecto\n"
        "1. Toda operacion requiere autorizacion previa.\n"
        "2. No se permiten eliminaciones fisicas.\n",
        encoding="utf-8",
    )
    (tmp_path / "openapi_borrador.yaml").write_text(
        "openapi: 3.1.0\n"
        "info:\n"
        "  title: BorradorSinBD\n"
        "  version: 1.0.0\n"
        "paths:\n"
        "  /api/v1/elementos:\n"
        "    get:\n"
        "      summary: Listar elementos\n"
        "      responses:\n"
        "        '200':\n"
        "          description: OK\n",
        encoding="utf-8",
    )

    # 1. Modelo ER: se detiene y no genera archivos
    res_er = disenar_modelo_er(
        nombre_sistema="ProyIncompleto",
        entidades="",
        ruta_destino=str(tmp_path),
    )
    assert "[ERROR]" in res_er
    assert "[INFORMACIÓN FALTANTE]" in res_er
    assert "no definido" in res_er.lower()
    assert not (tmp_path / "Modelo_Datos_proyincompleto.md").exists()
    assert not (tmp_path / "schema_proyincompleto.sql").exists()

    # 2. Contrato API (sin recursos ni modelo de datos en el fixture): se detiene y no genera archivos
    res_api = disenar_contrato_api(
        nombre_api="ProyIncompleto",
        recursos="",
        ruta_destino=str(tmp_path),
    )
    assert "[ERROR]" in res_api
    assert "[INFORMACIÓN FALTANTE]" in res_api
    assert "no definido" in res_api.lower()
    assert not (tmp_path / "Contrato_API_proyincompleto.md").exists()

    # 3. Blueprint (incluso si la descripción menciona palabras tentadoras de otros dominios): se detiene y NO genera documento
    res_bp = generar_blueprint_arquitectura(
        nombre_proyecto="ProyIncompleto",
        descripcion="Sistema con camiones refrigerados, riego agrícola, facturas SRI y citas médicas.",
        ruta_destino=str(tmp_path),
        subir_a_github=False,
    )
    assert "[ERROR]" in res_bp
    assert "[INFORMACIÓN FALTANTE]" in res_bp
    assert "no definido" in res_bp.lower()
    assert not (tmp_path / "Blueprint_ProyIncompleto.md").exists()

    # 4. Red Team y Matriz QA/Equipo sobre fixture incompleto sin modelo de datos: se detienen sin usar comp_default
    res_rt = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(tmp_path))
    assert "[ERROR]" in res_rt
    assert "[INFORMACIÓN FALTANTE]" in res_rt

    res_qa = planificar_qa_y_equipo_arquitectura(
        nombre_proyecto="ProyIncompleto",
        ruta_proyecto=str(tmp_path),
    )
    assert "[ERROR]" in res_qa
    assert "[INFORMACIÓN FALTANTE]" in res_qa


def test_contrato_informacion_faltante_carpeta_vacia_sin_argumentos(tmp_path: Path):
    """Verifica que en una carpeta vacía sin argumentos ningún generador caiga en plantillas por defecto."""
    from herramientas.arquitectura import (
        generar_blueprint_arquitectura,
        generar_hoja_ruta_refactor,
        planificar_qa_y_equipo_arquitectura,
    )

    res_bp = generar_blueprint_arquitectura(
        nombre_proyecto="ProyectoVacio",
        ruta_destino=str(tmp_path),
        subir_a_github=False,
    )
    assert "[ERROR]" in res_bp
    assert "[INFORMACIÓN FALTANTE]" in res_bp
    assert not (tmp_path / "Blueprint_ProyectoVacio.md").exists()

    res_hr = generar_hoja_ruta_refactor(ruta_proyecto=str(tmp_path), subir_a_github=False)
    assert "[INFORMACIÓN FALTANTE]" in res_hr
    assert not (tmp_path / "PLAN_REFACTORIZACION_PROFESIONAL.md").exists()

    res_qa = planificar_qa_y_equipo_arquitectura(
        nombre_proyecto="ProyectoVacio",
        ruta_destino=str(tmp_path),
    )
    assert "[ERROR]" in res_qa
    assert "[INFORMACIÓN FALTANTE]" in res_qa


def test_esqueleto_neutro_cambio_d_cero_literales_dominio(tmp_path: Path):
    """Verifica Cambio D: cero literales de dominio en generadores/core y salida neutra en fixture canario."""
    import re
    from herramientas.modelador_datos import disenar_modelo_er
    from herramientas.diseno_api import disenar_contrato_api
    from herramientas.arquitectura import (
        ejecutar_red_team_arquitectura,
        generar_blueprint_arquitectura,
        planificar_qa_y_equipo_arquitectura,
    )

    raiz = Path(__file__).resolve().parent.parent
    archivos_motor = [
        raiz / "herramientas" / "modelador_datos.py",
        raiz / "herramientas" / "diseno_api.py",
        raiz / "herramientas" / "arquitectura.py",
        raiz / "core" / "hechos_proyecto.py",
        raiz / "core" / "modelo_proyecto.py",
        raiz / "core" / "verificador_documentos.py",
    ]
    terminos_prohibidos = [
        "finca", "fincas", "riego", "actuador", "actuadores", "valvula", "valvulas",
        "humedad_min", "esp32", "xades", "peluqueria", "barberia", "turnoya",
        "friotrack", "camiones", "billetera", "pallet", "bus-api", "ticket-api",
        "alenv514", "AGRO-9821-X", "clinica_veterinaria", "EstudianteModel",
        "CreditNoteService", "btree_gist", "timescaledb", "saltos fiscales",
        "SOAP/HTTP del SRI", "Desktop/PuntoVenta",
    ]
    rx = re.compile(r"\b(" + "|".join(re.escape(t) for t in terminos_prohibidos) + r")\b", re.IGNORECASE)
    for arch in archivos_motor:
        hits = rx.findall(arch.read_text(encoding="utf-8"))
        assert not hits, f"Literales de dominio residuales en {arch.name}: {sorted(set(hits))}"

    # Fixture canario sintetico sin plantilla de dominio
    res_er = disenar_modelo_er(
        nombre_sistema="CanarioNeutro",
        entidades="zyx_nodos(id PK, codigo UK, creado_en); qwert_items(id PK, nodo_id FK->zyx_nodos, valor)",
        ruta_destino=str(tmp_path),
    )
    assert "[OK]" in res_er
    sql = (tmp_path / "schema_canarioneutro.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS zyx_nodos" in sql
    assert "CREATE TABLE IF NOT EXISTS qwert_items" in sql

    res_api = disenar_contrato_api(
        nombre_api="CanarioNeutro",
        recursos="zyx_nodos, qwert_items",
        ruta_destino=str(tmp_path),
    )
    assert "[OK]" in res_api
    oa_text = (tmp_path / "openapi_canarioneutro.json").read_text(encoding="utf-8")
    assert "/api/v1/zyx-nodos" in oa_text
    assert "/api/v1/qwert-items" in oa_text
    assert "/auth/register" not in oa_text

    res_bp = generar_blueprint_arquitectura(
        nombre_proyecto="CanarioNeutro",
        componentes="ZyxNodos, QwertItems",
        ruta_destino=str(tmp_path),
        subir_a_github=False,
    )
    assert "[OK]" in res_bp
    bp = (tmp_path / "Blueprint_CanarioNeutro.md").read_text(encoding="utf-8")
    assert "ZYXNODOS {" in bp or "ZYX_NODOS {" in bp
    assert "QWERTITEMS {" in bp or "QWERT_ITEMS {" in bp
    assert "[AUTO-CRÍTICA ARQUITECTÓNICA SUPERADA" not in bp
    assert "alenv514" not in bp

    res_rt = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(tmp_path))
    assert "[ALERTA RED TEAM" in res_rt or "[RED TEAM GATE" in res_rt
    assert "nucleo_estructural" in res_rt
    assert "- [OK]" not in res_rt

    res_qa = planificar_qa_y_equipo_arquitectura(
        nombre_proyecto="CanarioNeutro",
        ruta_proyecto=str(tmp_path),
    )
    assert "[OK]" in res_qa
    assert "No definido: no se especificaron miembros del equipo" in res_qa


def test_cambio_e1_er_y_api_derivados_desde_modelo_proyecto_json(tmp_path: Path):
    """Verifica Cambio E.1: modelador_datos y diseno_api leen tablas, tipos, endpoints y schemas de modelo_proyecto.json."""
    from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio, validar_modelo_proyecto
    from herramientas.modelador_datos import disenar_modelo_er
    from herramientas.diseno_api import disenar_contrato_api

    modelo = crear_modelo_vacio("CanarioE1", "Sistema sintetico dirigido por modelo JSON.")
    modelo["roles_permisos"] = [
        {"rol": "OperadorZeta", "permisos": ["leer", "crear"], "origen": {"archivo": "diseno.md", "linea": 10}},
    ]
    modelo["tablas"] = [
        {
            "nombre": "krypto_cuentas",
            "columnas": [
                {"nombre": "id", "tipo": "uuid", "tag": "PK", "origen": {"archivo": "modelo_base.sql", "linea": 2}},
                {"nombre": "codigo_alfa", "tipo": "varchar(40)", "tag": "UK", "origen": {"archivo": "modelo_base.sql", "linea": 3}},
                {"nombre": "activo", "tipo": "boolean", "tag": "", "origen": {"archivo": "modelo_base.sql", "linea": 4}},
            ],
            "fks": {},
            "checks": ["char_length(codigo_alfa) >= 3"],
            "origen": {"archivo": "modelo_base.sql", "linea": 1},
        },
        {
            "nombre": "lote_asignaciones",
            "columnas": [
                {"nombre": "id", "tipo": "uuid", "tag": "PK", "origen": {"archivo": "modelo_base.sql", "linea": 8}},
                {"nombre": "cuenta_id", "tipo": "bigint", "tag": "FK", "origen": {"archivo": "modelo_base.sql", "linea": 9}},
                {"nombre": "cuota_limite", "tipo": "numeric(10,2)", "tag": "", "origen": {"archivo": "modelo_base.sql", "linea": 10}},
            ],
            "fks": {"cuenta_id": "krypto_cuentas"},
            "checks": [],
            "origen": {"archivo": "modelo_base.sql", "linea": 7},
        },
    ]
    modelo["endpoints"] = [
        {
            "metodo": "GET",
            "ruta": "/api/v1/krypto-cuentas",
            "resumen": "Consultar cuentas registradas",
            "tags": ["KryptoCuentas"],
            "parametros": ["cursor"],
            "codigos_respuesta": ["200", "401"],
            "schema_ref": "",
            "origen": {"archivo": "spec_api.yaml", "linea": 5},
        },
        {
            "metodo": "POST",
            "ruta": "/api/v1/lote-asignaciones/{id}/cerrar",
            "resumen": "Cerrar lote declarado",
            "tags": ["LoteAsignaciones"],
            "parametros": [],
            "codigos_respuesta": ["200", "409"],
            "schema_ref": "LoteAsignacion",
            "origen": {"archivo": "spec_api.yaml", "linea": 14},
        },
    ]
    modelo["registro_fuentes"] = [
        {"tipo": "tabla", "identificador": "krypto_cuentas", "archivo": "modelo_base.sql", "linea": 1},
        {"tipo": "endpoint", "identificador": "GET /api/v1/krypto-cuentas", "archivo": "spec_api.yaml", "linea": 5},
    ]
    ok_val, errs = validar_modelo_proyecto(modelo)
    assert ok_val, errs
    (tmp_path / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(modelo, indent=2), encoding="utf-8")

    # 1. ER y SQL DDL derivados sin pasar `entidades` por argumento
    res_er = disenar_modelo_er(
        nombre_sistema="CanarioE1",
        entidades="",
        motor_sql="postgresql",
        ruta_destino=str(tmp_path),
    )
    assert "[OK]" in res_er
    sql = (tmp_path / "schema_canarioe1.sql").read_text(encoding="utf-8")
    md_er = (tmp_path / "Modelo_Datos_canarioe1.md").read_text(encoding="utf-8")

    assert "CREATE TABLE IF NOT EXISTS krypto_cuentas" in sql
    assert "id UUID PRIMARY KEY" in sql
    assert "codigo_alfa VARCHAR(40) NOT NULL UNIQUE" in sql
    assert "CONSTRAINT chk_krypto_cuentas_1 CHECK (char_length(codigo_alfa) >= 3)" in sql
    assert "CREATE TABLE IF NOT EXISTS lote_asignaciones" in sql
    assert "cuota_limite NUMERIC(10,2)" in sql
    assert "FOREIGN KEY (cuenta_id) REFERENCES krypto_cuentas(id)" in sql
    assert "modelo_base.sql" in md_er

    # 2. Contrato de API derivado estrictamente de modelo_proyecto.json sin pasar `recursos`
    res_api = disenar_contrato_api(
        nombre_api="CanarioE1",
        recursos="",
        ruta_destino=str(tmp_path),
    )
    assert "[OK]" in res_api
    oa = json.loads((tmp_path / "openapi_canarioe1.json").read_text(encoding="utf-8"))
    md_api = (tmp_path / "Contrato_API_canarioe1.md").read_text(encoding="utf-8")

    # Solo existen los endpoints declarados en modelo_proyecto.json (sin CRUD extra inventado)
    assert set(oa["paths"].keys()) == {"/api/v1/krypto-cuentas", "/api/v1/lote-asignaciones/{id}/cerrar"}
    assert list(oa["paths"]["/api/v1/krypto-cuentas"].keys()) == ["get"]
    assert list(oa["paths"]["/api/v1/lote-asignaciones/{id}/cerrar"].keys()) == ["post"]
    # Schema de tabla real preservado en components.schemas
    sc_lote = oa["components"]["schemas"]["LoteAsignacion"]
    assert "cuota_limite" in sc_lote["properties"]
    assert sc_lote["properties"]["cuota_limite"]["type"] == "number"
    assert "OperadorZeta" in md_api
    assert "spec_api.yaml" in md_api


def test_cambio_e1_er_y_api_desde_entidades_fase2_sin_sql(tmp_path: Path):
    """Si modelo_proyecto.json solo tiene entidades aprobadas (Fase 2), ER y API derivan de ellas."""
    from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio
    from herramientas.modelador_datos import disenar_modelo_er
    from herramientas.diseno_api import disenar_contrato_api

    modelo = crear_modelo_vacio("CanarioFase2")
    modelo["entidades"] = [
        {
            "nombre": "xeno_permisos",
            "atributos": ["clave", "prioridad"],
            "estados": ["activo", "revocado"],
            "origen": {"archivo": "estado_diseno.json#fase_2", "linea": 1},
        }
    ]
    (tmp_path / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(modelo, indent=2), encoding="utf-8")

    res_er = disenar_modelo_er(nombre_sistema="CanarioFase2", ruta_destino=str(tmp_path))
    assert "[OK]" in res_er
    sql = (tmp_path / "schema_canariofase2.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS xeno_permisos" in sql
    assert "estado VARCHAR(60) NOT NULL" in sql
    assert "CHECK (estado IN ('activo', 'revocado'))" in sql

    res_api = disenar_contrato_api(nombre_api="CanarioFase2", ruta_destino=str(tmp_path))
    assert "[OK]" in res_api
    oa = json.loads((tmp_path / "openapi_canariofase2.json").read_text(encoding="utf-8"))
    assert "/api/v1/xeno-permisos" in oa["paths"]
    assert "clave" in oa["components"]["schemas"]["XenoPermiso"]["properties"]
    assert oa["components"]["schemas"]["XenoPermiso"]["properties"]["estado"]["enum"] == ["activo", "revocado"]


def test_cambio_e2_blueprint_y_patron_citan_hechos_desde_modelo_proyecto_json(tmp_path: Path):
    """Verifica Cambio E.2: Blueprint, seleccion de patron y los 5 diagramas leen y citan hechos de modelo_proyecto.json."""
    from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio, validar_modelo_proyecto
    from herramientas.arquitectura import generar_blueprint_arquitectura, generar_hoja_ruta_refactor

    modelo = crear_modelo_vacio("CanarioE2", "Plataforma canaria para trazabilidad de hechos.")
    modelo["stack"] = {
        "verificado": "Python / SQLite",
        "dependencias_presentes": ["sqlite3"],
        "dependencias_ausentes": [],
        "cliente_datos_label": "SQLite3 Nativo",
        "scripts": {},
        "tiene_manifiesto": True,
        "manifiestos_leidos": ["pyproject.toml"],
    }
    modelo["reglas_negocio"] = ["1. Toda asignacion exige nodo activo."]
    modelo["reglas_negocio_detalle"] = [
        {"id": "R-01", "texto": "Toda asignacion exige nodo activo.", "origen": {"archivo": "reglas.md", "linea": 2}},
    ]
    modelo["roles_permisos"] = [
        {"rol": "AuditorX", "permisos": ["consultar", "cerrar"], "origen": {"archivo": "reglas.md", "linea": 6}},
    ]
    modelo["tablas"] = [
        {
            "nombre": "zephir_nodos",
            "columnas": [
                {"nombre": "id", "tipo": "bigint", "tag": "PK", "origen": {"archivo": "schema_e2.sql", "linea": 2}},
                {"nombre": "codigo_k9", "tipo": "string", "tag": "UK", "origen": {"archivo": "schema_e2.sql", "linea": 3}},
            ],
            "fks": {},
            "origen": {"archivo": "schema_e2.sql", "linea": 1},
        },
        {
            "nombre": "omega_eventos",
            "columnas": [
                {"nombre": "id", "tipo": "bigint", "tag": "PK", "origen": {"archivo": "schema_e2.sql", "linea": 7}},
                {"nombre": "nodo_id", "tipo": "bigint", "tag": "FK", "origen": {"archivo": "schema_e2.sql", "linea": 8}},
            ],
            "fks": {"nodo_id": "zephir_nodos"},
            "origen": {"archivo": "schema_e2.sql", "linea": 6},
        },
    ]
    modelo["endpoints"] = [
        {
            "metodo": "POST",
            "ruta": "/api/v1/omega-eventos",
            "resumen": "Registrar evento omega",
            "tags": ["OmegaEventos"],
            "parametros": [],
            "codigos_respuesta": ["201", "409"],
            "schema_ref": "OmegaEvento",
            "origen": {"archivo": "api_e2.yaml", "linea": 4},
        },
        {
            "metodo": "GET",
            "ruta": "/api/v1/zephir-nodos/{id}",
            "resumen": "Consultar nodo zephir",
            "tags": ["ZephirNodos"],
            "parametros": ["id"],
            "codigos_respuesta": ["200", "404"],
            "schema_ref": "",
            "origen": {"archivo": "api_e2.yaml", "linea": 12},
        },
    ]
    modelo["registro_fuentes"] = [
        {"tipo": "tabla", "identificador": "zephir_nodos", "archivo": "schema_e2.sql", "linea": 1},
        {"tipo": "endpoint", "identificador": "POST /api/v1/omega-eventos", "archivo": "api_e2.yaml", "linea": 4},
    ]
    ok_val, errs = validar_modelo_proyecto(modelo)
    assert ok_val, errs
    (tmp_path / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(modelo, indent=2), encoding="utf-8")

    # Invocacion solo con ruta del proyecto (sin pasar componentes, descripcion ni stack)
    res_bp = generar_blueprint_arquitectura(
        nombre_proyecto="CanarioE2",
        ruta_destino=str(tmp_path),
        subir_a_github=False,
    )
    assert "[OK]" in res_bp
    doc = (tmp_path / "Blueprint_CanarioE2.md").read_text(encoding="utf-8")

    # 1. Justificacion del patron cita hechos reales del modelo JSON
    assert "Hechos del Modelo Citados" in doc
    assert "2 tabla(s) (zephir_nodos, omega_eventos)" in doc
    assert "2 endpoint(s)" in doc
    assert "1 regla(s) de negocio" in doc
    assert "1 rol(es) (AuditorX)" in doc
    assert "Python / SQLite" in doc
    assert "schema_e2.sql" in doc and "api_e2.yaml" in doc

    # 2. Diagramas y contratos construidos deterministamente desde el modelo JSON
    assert "POST /api/v1/omega-eventos" in doc
    assert "GET /api/v1/zephir-nodos/{id}" in doc
    assert "AuditorX" in doc
    assert "SQLite3 Nativo" in doc
    assert "ZEPHIR_NODOS {" in doc
    assert "OMEGA_EVENTOS {" in doc
    assert "R-01: Toda asignacion exige nodo activo." in doc

    # 3. Hoja de ruta también cita hechos del modelo JSON cuando hay codigo fuente en disco
    (tmp_path / "modulo_canario.py").write_text("def ejecutar():\n    return 1\n", encoding="utf-8")
    res_hr = generar_hoja_ruta_refactor(str(tmp_path), subir_a_github=False)
    assert "[OK]" in res_hr
    doc_hr = (tmp_path / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")
    assert "2 tablas | 2 endpoints" in doc_hr
    assert "schema_e2.sql" in doc_hr


def test_cambio_e3_red_team_qa_y_equipo_derivados_desde_modelo_proyecto_json(tmp_path: Path):
    """Verifica Cambio E.3: Red Team, vectores de riesgo, matriz QA y asignacion de equipo derivados de Capa 2."""
    from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio, validar_modelo_proyecto
    from herramientas.arquitectura import (
        _inferir_vectores_dominio_red_team,
        ejecutar_red_team_arquitectura,
        generar_blueprint_arquitectura,
        planificar_qa_y_equipo_arquitectura,
    )

    dir_modelo = tmp_path / "proy_e3"
    dir_modelo.mkdir()

    modelo = crear_modelo_vacio("CanarioE3", "Sistema sintetico para verificacion de Red Team, QA y equipo.")
    modelo["stack"] = {
        "verificado": "Python / SQLite",
        "dependencias_presentes": [],
        "dependencias_ausentes": [],
        "cliente_datos_label": "SQLite3 Nativo",
        "scripts": {},
        "tiene_manifiesto": True,
        "manifiestos_leidos": ["pyproject.toml"],
    }
    modelo["roles_permisos"] = [
        {"rol": "InspectorQ", "permisos": ["leer", "crear"], "origen": {"archivo": "diseno_e3.md", "linea": 2}},
    ]
    modelo["reglas_negocio"] = ["Toda insercion en delta_registros exige registro activo en sigma_nucleos."]
    modelo["reglas_negocio_detalle"] = [
        {
            "id": "R-01",
            "texto": "Toda insercion en delta_registros exige registro activo en sigma_nucleos.",
            "origen": {"archivo": "reglas_e3.md", "linea": 3},
        }
    ]
    modelo["tablas"] = [
        {
            "nombre": "sigma_nucleos",
            "columnas": [
                {"nombre": "id", "tipo": "bigint", "tag": "PK", "origen": {"archivo": "schema_e3.sql", "linea": 1}},
                {"nombre": "codigo_u", "tipo": "varchar(40)", "tag": "UK", "origen": {"archivo": "schema_e3.sql", "linea": 2}},
            ],
            "fks": {},
            "checks": [],
            "origen": {"archivo": "schema_e3.sql", "linea": 1},
        },
        {
            "nombre": "delta_registros",
            "columnas": [
                {"nombre": "id", "tipo": "bigint", "tag": "PK", "origen": {"archivo": "schema_e3.sql", "linea": 6}},
                {"nombre": "sigma_id", "tipo": "bigint", "tag": "FK", "origen": {"archivo": "schema_e3.sql", "linea": 7}},
                {"nombre": "valor", "tipo": "numeric(10,2)", "tag": "", "origen": {"archivo": "schema_e3.sql", "linea": 8}},
            ],
            "fks": {"sigma_id": "sigma_nucleos"},
            "checks": ["valor >= 0"],
            "origen": {"archivo": "schema_e3.sql", "linea": 6},
        },
        {
            "nombre": "tau_catalogos",
            "columnas": [
                {"nombre": "id", "tipo": "bigint", "tag": "PK", "origen": {"archivo": "schema_e3.sql", "linea": 11}},
                {"nombre": "etiqueta", "tipo": "varchar(50)", "tag": "", "origen": {"archivo": "schema_e3.sql", "linea": 12}},
            ],
            "fks": {},
            "checks": [],
            "origen": {"archivo": "schema_e3.sql", "linea": 11},
        },
    ]
    modelo["entidades"] = [
        {
            "nombre": "sigma_nucleos",
            "atributos": ["id", "codigo_u"],
            "estados": ["CREADO", "ACTIVO"],
            "origen": {"archivo": "diseno_e3.md", "linea": 5},
        }
    ]
    modelo["endpoints"] = [
        {
            "metodo": "POST",
            "ruta": "/api/v1/delta-registros",
            "resumen": "Crear delta",
            "tags": ["DeltaRegistros"],
            "tabla_destino": "delta_registros",
            "parametros": [],
            "codigos_respuesta": ["201"],
            "schema_ref": "",
            "origen": {"archivo": "api_e3.yaml", "linea": 4},
        },
        {
            "metodo": "GET",
            "ruta": "/api/v1/tau-catalogos",
            "resumen": "Listar tau",
            "tags": ["TauCatalogos"],
            "tabla_destino": "tau_catalogos",
            "parametros": [],
            "codigos_respuesta": ["200"],
            "schema_ref": "",
            "origen": {"archivo": "api_e3.yaml", "linea": 12},
        },
    ]
    modelo["registro_fuentes"] = [
        {"tipo": "tabla", "identificador": "delta_registros", "archivo": "schema_e3.sql", "linea": 6},
        {"tipo": "endpoint", "identificador": "POST /api/v1/delta-registros", "archivo": "api_e3.yaml", "linea": 4},
    ]
    ok_val, errs = validar_modelo_proyecto(modelo)
    assert ok_val, errs
    (dir_modelo / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(modelo, indent=2), encoding="utf-8")

    # 1. Los vectores solo dependen del modelo JSON, nunca de palabras sueltas en texto libre
    assert _inferir_vectores_dominio_red_team("pagos agenda finca citas", []) == ["nucleo_estructural"]
    vectores_mod = _inferir_vectores_dominio_red_team("texto neutro", [], modelo=modelo)
    for vec_esp in (
        "nucleo_estructural",
        "integridad_referencial",
        "unicidad_y_consistencia_datos",
        "superficie_api",
        "control_acceso_roles",
        "maquina_estados",
        "invariantes_reglas_negocio",
    ):
        assert vec_esp in vectores_mod

    # 2. Red Team deriva escenarios, blindaje y ATAM desde el modelo sin falsos [OK]
    res_rt = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(dir_modelo))
    assert "[RED TEAM GATE APROBADO" in res_rt
    assert "- [OK]" not in res_rt
    for esperado in (
        "delta_registros.sigma_id",
        "sigma_nucleos",
        "codigo_u",
        "valor >= 0",
        "POST /api/v1/delta-registros",
        "InspectorQ",
        "CREADO -> ACTIVO",
        "R-01: Toda insercion en delta_registros exige registro activo en sigma_nucleos.",
        "integridad_referencial",
        "control_acceso_roles",
    ):
        assert esperado in res_rt

    # 3. Red Team es Nivel 0 (solo lectura): sobre carpeta con SQL sin JSON no escribe modelo_proyecto.json
    dir_solo_lectura = tmp_path / "proy_readonly"
    dir_solo_lectura.mkdir()
    (dir_solo_lectura / "solo_ro.sql").write_text(
        "CREATE TABLE k_uno (id INTEGER PRIMARY KEY);\nCREATE TABLE k_dos (id INTEGER PRIMARY KEY, u_id INTEGER REFERENCES k_uno(id));\n",
        encoding="utf-8",
    )
    res_rt_ro = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(dir_solo_lectura))
    assert "k_dos.u_id" in res_rt_ro
    assert not (dir_solo_lectura / NOMBRE_ARCHIVO_MODELO).exists()

    # 4. QA y equipo diferencian componentes criticos, de lectura y sin respaldo del modelo
    res_qa = planificar_qa_y_equipo_arquitectura(
        nombre_proyecto="CanarioE3",
        ruta_proyecto=str(dir_modelo),
        componentes="delta_registros, tau_catalogos, ModuloFantasma",
        equipo_github="dev_alfa, dev_beta",
    )
    assert "[OK]" in res_qa
    assert "| **delta_registros** | Crítico (Integridad/Mutación) | Sí — Obligatoria |" in res_qa
    assert "| **tau_catalogos** | Medio (Lectura/Estructura) | Sí — Recomendada |" in res_qa
    assert "| **ModuloFantasma** | No clasificado | Pendiente de definición |" in res_qa
    assert "@dev_alfa" in res_qa and "@dev_beta" in res_qa
    assert "Peso en modelo:" in res_qa

    # 5. Blueprint integra Secciones 10 y 11 alimentadas desde modelo_proyecto.json
    res_bp = generar_blueprint_arquitectura(
        nombre_proyecto="CanarioE3",
        componentes="delta_registros, tau_catalogos",
        equipo_github="dev_alfa, dev_beta",
        ruta_destino=str(dir_modelo),
        subir_a_github=False,
    )
    assert "[OK]" in res_bp
    doc_bp = (dir_modelo / "Blueprint_CanarioE3.md").read_text(encoding="utf-8")
    assert "delta_registros.sigma_id" in doc_bp
    assert "Crítico (Integridad/Mutación)" in doc_bp
    assert "@dev_alfa" in doc_bp


def test_cambio_f_verificador_documentos_bloquea_identificadores_no_respaldados(tmp_path: Path, monkeypatch):
    """Verifica Cambio F: verificador post-generación acepta documentos respaldados y bloquea cualquier identificador ajeno."""
    from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio, validar_modelo_proyecto
    from core.verificador_documentos import verificar_documento_contra_modelo
    from herramientas.arquitectura import generar_blueprint_arquitectura
    from herramientas.diseno_api import disenar_contrato_api
    from herramientas.modelador_datos import disenar_modelo_er

    modelo = crear_modelo_vacio("CanarioF", "Proyecto sintetico verificador.")
    modelo["roles_permisos"] = [
        {"rol": "RolVigila", "permisos": ["leer", "crear"], "origen": {"archivo": "diseno.md", "linea": 1}},
    ]
    modelo["tablas"] = [
        {
            "nombre": "omega_nodos",
            "columnas": [{"nombre": "id", "tipo": "bigint", "tag": "PK", "origen": {"archivo": "s.sql", "linea": 1}}],
            "fks": {},
            "checks": [],
            "origen": {"archivo": "s.sql", "linea": 1},
        },
        {
            "nombre": "theta_registros",
            "columnas": [
                {"nombre": "id", "tipo": "bigint", "tag": "PK", "origen": {"archivo": "s.sql", "linea": 4}},
                {"nombre": "omega_id", "tipo": "bigint", "tag": "FK", "origen": {"archivo": "s.sql", "linea": 5}},
            ],
            "fks": {"omega_id": "omega_nodos"},
            "checks": [],
            "origen": {"archivo": "s.sql", "linea": 4},
        },
    ]
    modelo["endpoints"] = [
        {
            "metodo": "POST",
            "ruta": "/api/v1/theta-registros",
            "resumen": "Crear theta",
            "tags": ["ThetaRegistros"],
            "tabla_destino": "theta_registros",
            "parametros": [],
            "codigos_respuesta": ["201"],
            "schema_ref": "ThetaRegistro",
            "origen": {"archivo": "api.yaml", "linea": 3},
        },
    ]
    modelo["schemas_api"] = [
        {"nombre": "ThetaRegistro", "campos": ["id", "omega_id"], "origen": {"archivo": "api.yaml", "linea": 10}},
    ]
    ok_val, errs_val = validar_modelo_proyecto(modelo)
    assert ok_val, errs_val

    # 1. Documento válido alineado 100% con el modelo pasa sin errores
    doc_valido = (
        "```mermaid\nerDiagram\n    OMEGA_NODOS {\n        int id PK\n    }\n"
        "    THETA_REGISTROS {\n        int id PK\n    }\n"
        '    OMEGA_NODOS ||--o{ THETA_REGISTROS : "omega_id"\n```\n'
        "```mermaid\nsequenceDiagram\n    actor Actor as RolVigila\n"
        "    Actor->>+Entrada: POST /api/v1/theta-registros\n```\n"
        "```sql\nCREATE TABLE IF NOT EXISTS omega_nodos (id BIGINT PRIMARY KEY);\n"
        "CREATE TABLE IF NOT EXISTS theta_registros (id BIGINT PRIMARY KEY, omega_id BIGINT REFERENCES omega_nodos(id));\n```\n"
        "### 11.1 Matriz de Decisión de Pruebas de Regresión\n"
        "| **theta_registros** | Crítico | Sí |\n"
    )
    ok_doc, errs_doc, _ = verificar_documento_contra_modelo(doc_valido, modelo)
    assert ok_doc, errs_doc

    # 2. Documento contaminado por cada categoría falla y detalla el identificador no respaldado
    casos_contaminados = [
        ("tabla_sql", "```sql\nCREATE TABLE tabla_fantasma (id INT PRIMARY KEY);\n```", "tabla_fantasma"),
        ("entidad_er", "```mermaid\nerDiagram\n    ENTIDAD_AJENA {\n        int id PK\n    }\n```", "ENTIDAD_AJENA"),
        ("modelo_dominio", "## 3. Modelos de Dominio\n```python\nclass ModeloInvasor:\n    pass\n```", "ModeloInvasor"),
        ("endpoint", "- Ruta: POST `/api/v1/pagos-inventados`", "/api/v1/pagos-inventados"),
        ("schema_api", '{"$ref": "#/components/schemas/SchemaInventado"}', "SchemaInventado"),
        ("rol", "```mermaid\nsequenceDiagram\n    actor Actor as RolInvasor\n```", "RolInvasor"),
        ("componente_o_modulo", "### 11.1 Matriz de Decisión\n| **ModuloInvasor** | Alto | Sí |\n", "ModuloInvasor"),
        ("referencia_fk_red_team", "- **[Integridad Referencial — `tabla_x.col_id` -> `tabla_y`]:** fallo", "tabla_x"),
    ]
    for cat_esp, fragmento, token_esp in casos_contaminados:
        ok_bad, errs_bad, _ = verificar_documento_contra_modelo(fragmento, modelo)
        assert not ok_bad, f"Debió bloquear categoría {cat_esp}: {fragmento}"
        assert any(cat_esp in e and token_esp in e for e in errs_bad), errs_bad

    # 3. Integración end-to-end: si un generador emite un identificador no respaldado, se bloquea y NO escribe archivos
    dir_er = tmp_path / "er_block"
    dir_er.mkdir()
    (dir_er / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(modelo), encoding="utf-8")
    monkeypatch.setattr(
        "herramientas.modelador_datos._generar_sql_ddl",
        lambda *_a, **_kw: "CREATE TABLE tabla_inyectada (id INT PRIMARY KEY);",
    )
    res_er_block = disenar_modelo_er(nombre_sistema="CanarioF", ruta_destino=str(dir_er))
    assert "[VERIFICACIÓN DE DOCUMENTO BLOQUEADA]" in res_er_block
    assert "tabla_inyectada" in res_er_block
    assert not (dir_er / "schema_canariof.sql").exists()
    assert not (dir_er / "Modelo_Datos_canariof.md").exists()

    dir_api = tmp_path / "api_block"
    dir_api.mkdir()
    (dir_api / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(modelo), encoding="utf-8")
    monkeypatch.setattr(
        "herramientas.diseno_api._construir_openapi_desde_endpoints_modelo",
        lambda *_a, **_kw: {
            "openapi": "3.1.0",
            "paths": {"/api/v1/ruta-inyectada": {"get": {"responses": {"200": {"description": "OK"}}}}},
            "components": {"schemas": {"SchemaInyectado": {"type": "object"}}},
        },
    )
    res_api_block = disenar_contrato_api(nombre_api="CanarioF", ruta_destino=str(dir_api))
    assert "[VERIFICACIÓN DE DOCUMENTO BLOQUEADA]" in res_api_block
    assert "/api/v1/ruta-inyectada" in res_api_block
    assert not (dir_api / "openapi_canariof.json").exists()
    assert not (dir_api / "Contrato_API_canariof.md").exists()

    dir_bp = tmp_path / "bp_block"
    dir_bp.mkdir()
    (dir_bp / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(modelo), encoding="utf-8")
    monkeypatch.setattr(
        "herramientas.arquitectura._construir_mermaid_interconexion",
        lambda *_a, **_kw: (
            'flowchart LR\n    subgraph MODS ["M"]\n        M9["ModuloInyectadoBP"]\n    end',
            "| O | D | P | C | R |\n| :--- | :--- | :--- | :--- | :--- |\n| - | - | - | - | - |",
        ),
    )
    res_bp_block = generar_blueprint_arquitectura(
        nombre_proyecto="CanarioF",
        ruta_destino=str(dir_bp),
        subir_a_github=False,
    )
    assert "[VERIFICACIÓN DE DOCUMENTO BLOQUEADA]" in res_bp_block
    assert "ModuloInyectadoBP" in res_bp_block
    assert not (dir_bp / "Blueprint_CanarioF.md").exists()


def test_cambio_g_casillas_verificacion_calculadas_y_deteccion_inconsistencia(tmp_path: Path):
    """Verifica Cambio G / Aceptación #4: casillas [OK]/[FALLO] se calculan realmente y detectan inconsistencias entre artefactos."""
    from herramientas.arquitectura import (
        ejecutar_red_team_arquitectura,
        generar_blueprint_arquitectura,
        gestionar_fase_proyecto_arquitectura,
    )

    # 1. Fixture consistente entre SQL + OpenAPI JSON + reglas
    dir_ok = tmp_path / "canario_g_ok"
    dir_ok.mkdir()
    (dir_ok / "schema_ok.sql").write_text(
        "CREATE TABLE alfa_unidades (\n"
        "  id BIGINT PRIMARY KEY,\n"
        "  codigo VARCHAR(30) UNIQUE\n"
        ");\n"
        "CREATE TABLE beta_movimientos (\n"
        "  id BIGINT PRIMARY KEY,\n"
        "  alfa_id BIGINT REFERENCES alfa_unidades(id),\n"
        "  cantidad NUMERIC(10,2) NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )
    (dir_ok / "openapi_ok.json").write_text(
        json.dumps({
            "openapi": "3.1.0",
            "info": {"title": "CanarioG OK", "version": "1.0.0"},
            "paths": {
                "/api/v1/beta-movimientos": {
                    "post": {
                        "summary": "Registrar movimiento beta",
                        "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/BetaMovimiento"}}}},
                        "responses": {"201": {"description": "Creado"}},
                    }
                }
            },
            "components": {
                "schemas": {
                    "BetaMovimiento": {
                        "type": "object",
                        "properties": {
                            "alfa_id": {"type": "integer"},
                            "cantidad": {"type": "number"},
                        },
                    }
                }
            },
        }),
        encoding="utf-8",
    )

    res_rt_ok = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(dir_ok))
    assert "[RED TEAM GATE APROBADO" in res_rt_ok
    assert "| **Referencias FK entre tablas** | [OK] |" in res_rt_ok
    assert "| **Contratos OpenAPI y referencias de esquemas** | [OK] |" in res_rt_ok
    assert "| **Coherencia de tipos SQL <-> OpenAPI** | [OK] |" in res_rt_ok
    assert "[FALLO]" not in res_rt_ok

    res_bp_ok = generar_blueprint_arquitectura(
        nombre_proyecto="CanarioG_OK",
        ruta_destino=str(dir_ok),
        subir_a_github=False,
    )
    assert "[OK]" in res_bp_ok
    bp_ok_txt = (dir_ok / "Blueprint_CanarioG_OK.md").read_text(encoding="utf-8")
    assert "| **Referencias FK entre tablas** | [OK] |" in bp_ok_txt
    assert "| **Coherencia de tipos SQL <-> OpenAPI** | [OK] |" in bp_ok_txt

    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="CanarioG_OK",
        accion="iniciar",
        contenido="1. Todo movimiento beta_movimientos exige alfa_unidades valida.",
        ruta_destino=str(dir_ok),
    )
    res_cons_ok = gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="CanarioG_OK",
        accion="validar_consistencia",
        ruta_destino=str(dir_ok),
    )
    assert "| **Coherencia de tipos SQL <-> OpenAPI** | [OK] |" in res_cons_ok
    assert "[OK] Consistencia completa verificada" in res_cons_ok

    # 2. Fixture con inconsistencia deliberada entre artefactos (FK faltante + tipo SQL NUMERIC vs OpenAPI boolean + $ref roto)
    dir_bad = tmp_path / "canario_g_fallo"
    dir_bad.mkdir()
    (dir_bad / "schema_roto.sql").write_text(
        "CREATE TABLE beta_movimientos (\n"
        "  id BIGINT PRIMARY KEY,\n"
        "  alfa_id BIGINT REFERENCES tabla_no_declarada(id),\n"
        "  cantidad NUMERIC(10,2) NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )
    (dir_bad / "openapi_inconsistente.json").write_text(
        json.dumps({
            "openapi": "3.1.0",
            "info": {"title": "CanarioG Fallo", "version": "1.0.0"},
            "paths": {
                "/api/v1/beta-movimientos": {
                    "post": {
                        "summary": "Registrar movimiento beta",
                        "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/BetaMovimiento"}}}},
                        "responses": {"201": {"description": "Creado"}},
                    }
                },
                "/api/v1/beta-movimientos/{id}": {
                    "get": {
                        "responses": {
                            "200": {"description": "OK", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/SchemaAusente"}}}}
                        }
                    }
                },
            },
            "components": {
                "schemas": {
                    "BetaMovimiento": {
                        "type": "object",
                        "properties": {
                            "alfa_id": {"type": "integer"},
                            "cantidad": {"type": "boolean"},
                        },
                    }
                }
            },
        }),
        encoding="utf-8",
    )

    res_rt_bad = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(dir_bad))
    assert "[ALERTA RED TEAM" in res_rt_bad
    assert "| **Referencias FK entre tablas** | [FALLO] |" in res_rt_bad
    assert "| **Contratos OpenAPI y referencias de esquemas** | [FALLO] |" in res_rt_bad
    assert "| **Coherencia de tipos SQL <-> OpenAPI** | [FALLO] |" in res_rt_bad
    assert "tabla_no_declarada" in res_rt_bad
    assert "SchemaAusente" in res_rt_bad
    assert "Inconsistencia de tipos en `beta_movimientos.cantidad`" in res_rt_bad

    res_bp_bad = generar_blueprint_arquitectura(
        nombre_proyecto="CanarioG_Fallo",
        ruta_destino=str(dir_bad),
        subir_a_github=False,
    )
    assert "[OK]" in res_bp_bad
    bp_bad_txt = (dir_bad / "Blueprint_CanarioG_Fallo.md").read_text(encoding="utf-8")
    assert "| **Referencias FK entre tablas** | [FALLO] |" in bp_bad_txt
    assert "| **Coherencia de tipos SQL <-> OpenAPI** | [FALLO] |" in bp_bad_txt
    assert "Inconsistencia de tipos en `beta_movimientos.cantidad`" in bp_bad_txt

    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="CanarioG_Fallo",
        accion="iniciar",
        contenido="1. Toda operacion en beta_movimientos valida cantidad.",
        ruta_destino=str(dir_bad),
    )
    res_cons_bad = gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="CanarioG_Fallo",
        accion="validar_consistencia",
        ruta_destino=str(dir_bad),
    )
    assert "[FALLO]" in res_cons_bad
    assert "Inconsistencias detectadas entre artefactos" in res_cons_bad


def test_cambio_4_buenas_practicas_json_estructurales_bajo_demanda(tmp_path: Path, monkeypatch):
    """
    Cambio 4: Verifica que las buenas prácticas vivan en habilidades/*.json, se carguen bajo demanda,
    evalúen condiciones estructurales del modelo (nunca dominio) y emitan salida [RECOMENDACIÓN].
    """
    import importlib
    import core.practicas_modelo as pm
    from core.modelo_proyecto import crear_modelo_vacio

    # 1. Al importar/recargar core.practicas_modelo no se leen archivos habilidades/*.json hasta invocarlo
    lecturas_json = []
    orig_read_text = Path.read_text

    def _spy_read_text(self, *args, **kwargs):
        if self.suffix.lower() == ".json" and self.parent.name == "habilidades" and not self.name.startswith("."):
            lecturas_json.append(self.name)
        return orig_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _spy_read_text)
    importlib.reload(pm)
    assert lecturas_json == []

    # 2. Modelo A: tiene FK con CASCADE, autorreferencia, endpoint mutante y SIN roles -> dispara solo esas condiciones
    mod_a = crear_modelo_vacio("CanarioPracticasA")
    mod_a["tablas"] = [
        {
            "nombre": "alfa_nodos",
            "columnas": [
                {"nombre": "id", "tipo": "uuid", "tag": "PK", "origen": {"archivo": "a.sql", "linea": 1}},
                {"nombre": "padre_id", "tipo": "uuid", "tag": "FK", "on_delete": "CASCADE", "origen": {"archivo": "a.sql", "linea": 2}},
            ],
            "fks": {"padre_id": "alfa_nodos"},
            "fk_on_delete": {"padre_id": "CASCADE"},
            "checks": [],
            "origen": {"archivo": "a.sql", "linea": 1},
        }
    ]
    mod_a["endpoints"] = [
        {"metodo": "POST", "ruta": "/api/v1/alfa-nodos", "tags": ["AlfaNodos"], "origen": {"archivo": "a.yaml", "linea": 1}},
    ]

    recs_a = pm.evaluar_buenas_practicas_modelo(mod_a)
    ids_a = {r["id"] for r in recs_a}
    assert {"BP-REL-01", "BP-REL-02", "BP-REL-05", "BP-API-01", "BP-API-02"}.issubset(ids_a)
    assert "BP-API-03" not in ids_a
    assert "BP-REL-06" not in ids_a
    assert len(lecturas_json) >= 2  # Carga bajo demanda ejecutada recién al invocar

    lineas_a = pm.formatear_recomendaciones_practicas(recs_a)
    assert lineas_a and all(l.startswith("- [RECOMENDACIÓN]") for l in lineas_a)
    texto_a = "\n".join(lineas_a)
    assert "alfa_nodos.padre_id" in texto_a
    assert "POST /api/v1/alfa-nodos" in texto_a

    # 3. Modelo B: con roles y sin CASCADE -> apaga fk_con_cascade y superficie_sin_roles, activa endpoints_y_roles
    mod_b = crear_modelo_vacio("CanarioPracticasB")
    mod_b["roles_permisos"] = [
        {"rol": "OperadorBeta", "permisos": ["crear"], "origen": {"archivo": "r.md", "linea": 1}},
    ]
    mod_b["tablas"] = [
        {
            "nombre": "beta_lotes",
            "columnas": [
                {"nombre": "id", "tipo": "bigint", "tag": "PK", "origen": {"archivo": "b.sql", "linea": 1}},
                {"nombre": "clave", "tipo": "varchar", "tag": "UK", "origen": {"archivo": "b.sql", "linea": 2}},
            ],
            "fks": {},
            "checks": [],
            "origen": {"archivo": "b.sql", "linea": 1},
        }
    ]
    mod_b["endpoints"] = [
        {"metodo": "GET", "ruta": "/api/v1/beta-lotes", "tags": ["BetaLotes"], "origen": {"archivo": "b.yaml", "linea": 1}},
    ]

    recs_b = pm.evaluar_buenas_practicas_modelo(mod_b)
    ids_b = {r["id"] for r in recs_b}
    assert "BP-REL-03" in ids_b
    assert "BP-API-03" in ids_b
    assert "BP-REL-02" not in ids_b
    assert "BP-API-02" not in ids_b
    assert "BP-REL-05" not in ids_b

    # 4. Extensibilidad declarativa en habilidades/*.json personalizado
    dir_custom = tmp_path / "hab_custom"
    dir_custom.mkdir()
    (dir_custom / ".uso_habilidades.json").write_text('{"ignored": true}', encoding="utf-8")
    (dir_custom / "regla_custom.json").write_text(
        json.dumps({
            "version": "1.0",
            "categoria": "custom",
            "reglas": [{
                "id": "BP-CUSTOM-01",
                "titulo": "Tabla sin PK detectada",
                "condicion_estructural": {"tipo": "tablas_sin_pk", "minimo": 1},
                "recomendacion": "Agregar PRIMARY KEY explícita.",
            }],
        }),
        encoding="utf-8",
    )
    mod_sin_pk = crear_modelo_vacio("SinPK")
    mod_sin_pk["tablas"] = [
        {"nombre": "huerfana_tmp", "columnas": [{"nombre": "dato", "tipo": "string", "tag": "", "origen": {"archivo": "x.sql", "linea": 1}}], "fks": {}, "origen": {"archivo": "x.sql", "linea": 1}}
    ]
    recs_c = pm.evaluar_buenas_practicas_modelo(mod_sin_pk, habilidades_dir=dir_custom)
    assert [r["id"] for r in recs_c] == ["BP-CUSTOM-01"]
    assert "`huerfana_tmp`" in pm.formatear_recomendaciones_practicas(recs_c)[0]


def test_cambio_5_narrativa_propuesta_y_rechazo_citas_inexistentes(tmp_path: Path, monkeypatch):
    """
    Cambio 5: El modelo redacta escenarios citando identificadores del modelo;
    el verificador rechaza citas inexistentes (tabla, columna o endpoint) y todo
    escenario aprobado sale etiquetado `[PROPUESTA]`.
    """
    from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio
    from core.narrativa_arquitectura import generar_escenarios_riesgo_narrativa
    from core.verificador_documentos import NOMBRE_ARCHIVO_REGISTRO_JSONL
    from herramientas.arquitectura import ejecutar_red_team_arquitectura

    proy = tmp_path / "canario_narrativa"
    proy.mkdir()
    mod = crear_modelo_vacio("CanarioNarrativa")
    mod["roles_permisos"] = [
        {"rol": "OperadorZ", "permisos": ["crear"], "origen": {"archivo": "r.md", "linea": 1}},
    ]
    mod["tablas"] = [
        {
            "nombre": "zx_cuentas",
            "columnas": [
                {"nombre": "id", "tipo": "uuid", "tag": "PK", "origen": {"archivo": "s.sql", "linea": 1}},
                {"nombre": "clave_z", "tipo": "varchar(20)", "tag": "UK", "origen": {"archivo": "s.sql", "linea": 2}},
            ],
            "fks": {},
            "origen": {"archivo": "s.sql", "linea": 1},
        },
        {
            "nombre": "zw_asientos",
            "columnas": [
                {"nombre": "id", "tipo": "uuid", "tag": "PK", "origen": {"archivo": "s.sql", "linea": 5}},
                {"nombre": "cuenta_id", "tipo": "uuid", "tag": "FK", "origen": {"archivo": "s.sql", "linea": 6}},
                {"nombre": "monto", "tipo": "numeric(10,2)", "tag": "", "origen": {"archivo": "s.sql", "linea": 7}},
            ],
            "fks": {"cuenta_id": "zx_cuentas"},
            "origen": {"archivo": "s.sql", "linea": 5},
        },
    ]
    mod["endpoints"] = [
        {"metodo": "POST", "ruta": "/api/v1/zw-asientos", "tags": ["ZwAsientos"], "origen": {"archivo": "a.yaml", "linea": 1}},
    ]
    (proy / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(mod, indent=2), encoding="utf-8")

    salida_llm = "\n".join([
        "- Concurrencia en `POST /api/v1/zw-asientos`: reintentos pueden duplicar filas si `zw_asientos.cuenta_id` no valida existencia previa en `zx_cuentas`.",
        "- Columna falsa en `zw_asientos.columna_inventada`: puede corromper el registro al guardar.",
        "- Tabla fantasma `tabla_fantasma` y ruta `POST /api/v1/ruta-fantasma` sin control de acceso.",
        "- Riesgo genérico sin mencionar identificadores concretos de persistencia ni endpoints.",
        "- Escalada por `OperadorZ`: posible colisión de unicidad sobre `zx_cuentas.clave_z`.",
    ])

    monkeypatch.setattr(
        "core.motor_llm.razonar_con_ia",
        lambda *_a, **_kw: {"razonamiento": "ok", "conclusion": salida_llm, "modelo_usado": "mock-llm"},
    )

    res = generar_escenarios_riesgo_narrativa("CanarioNarrativa", mod, carpeta_log=proy)
    assert res["estado"] == "parcial_rechazado"
    assert len(res["aprobados"]) == 2
    assert len(res["rechazados"]) == 3
    assert all(l.startswith("- [PROPUESTA] ") for l in res["lineas_md"])

    txt_aprobado = "\n".join(res["lineas_md"])
    assert "zw_asientos.cuenta_id" in txt_aprobado
    assert "zx_cuentas.clave_z" in txt_aprobado
    assert "columna_inventada" not in txt_aprobado
    assert "tabla_fantasma" not in txt_aprobado
    assert "/api/v1/ruta-fantasma" not in txt_aprobado

    # Verificar registro de rechazo en JSONL
    reg_lineas = [
        json.loads(l)
        for l in (proy / NOMBRE_ARCHIVO_REGISTRO_JSONL).read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    assert any(r["generador"] == "narrativa_red_team" and "columna_inventada" in " ".join(r["errores"]) for r in reg_lineas)

    # End-to-end dentro de ejecutar_red_team_arquitectura(incluir_narrativa=True)
    rt = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(proy), incluir_narrativa=True)
    assert "### F. Escenarios de Riesgo Narrativos ([PROPUESTA])" in rt
    assert "- [PROPUESTA] Concurrencia en `POST /api/v1/zw-asientos`" in rt
    assert "se rechazaron 3 escenario(s) con citas inexistentes" in rt
    assert "columna_inventada" not in rt
    assert "tabla_fantasma" not in rt


def test_cambio_7_extractores_universales_entidades_roles_y_diagramas_sin_prosa(tmp_path: Path):
    """
    Cambio 7:
    - Fase 2 no extrae metadatos descriptivos (`Entidad`, `Entidades`, `PK`, `Campos`, `Ciclo de vida`) como entidades ni schemas.
    - Fase 3 y secciones `.md` extraen roles reales (`1. **OPERADOR_BASE** (desc)`) y filtran prosa, sub-bullets,
      matrices de acceso por entidad y códigos `RN-xx`.
    - Los diagramas Mermaid y secciones de Blueprint no filtran prosa en `EXT[...]`.
    """
    from core.modelo_proyecto import (
        construir_y_guardar_modelo_proyecto,
        extraer_datos_estructurados_de_fase,
    )
    from herramientas.arquitectura import generar_blueprint_arquitectura

    cont_f2 = (
        "## Fase 2 — Dominios y Entidades\n"
        "- Entidades: `nodo_raiz`, `muestra_activa`.\n"
        "- PK: UUID v4 generada en cliente.\n"
        "- **Campos**: codigo, valor_numerico, estado.\n"
        "- Ciclo de vida: BORRADOR -> VALIDADO.\n"
        "- **PK**: clave primaria global.\n"
        "- **Entidad**: `registro_aux`.\n"
        "| Entidad | Campos | Estados |\n"
        "| :--- | :--- | :--- |\n"
        "| `Pk` | falso | no |\n"
        "| `Campo` | falso | no |\n"
    )
    d2 = extraer_datos_estructurados_de_fase(2, cont_f2)
    nombres_ent = [e["nombre"].lower() for e in d2["entidades"]]
    assert set(nombres_ent) == {"nodo_raiz", "muestra_activa", "registro_aux"}
    for basura in ("entidad", "entidades", "pk", "campos", "campo", "ciclo"):
        assert basura not in nombres_ent

    cont_f3 = (
        "## Fase 3 — Roles y Permisos\n\n"
        "### Roles del sistema\n"
        "1. **OPERADOR_Z** (rol principal)\n"
        "   - Acceso a módulo de lectura. NO puede editar valores históricos: solo registrar anexos.\n"
        "2. **AUDITOR_Z** (solo lectura)\n"
        "   - Consulta trazas e historial.\n\n"
        "### Matriz de acceso por entidad\n"
        "- `nodo_raiz`: OPERADOR_Z R, AUDITOR_Z R.\n"
        "- **RN-09**: El `nodo_id` del token manda sobre toda consulta.\n"
    )
    d3 = extraer_datos_estructurados_de_fase(3, cont_f3)
    roles_f3 = [r["rol"] for r in d3["roles_permisos"]]
    assert roles_f3 == ["OPERADOR_Z", "AUDITOR_Z"]
    assert any("solo registrar anexos" in p for p in d3["roles_permisos"][0]["permisos"])

    # También con artefactos .md + .sql reales en disco, Blueprint hereda roles limpios en Mermaid
    proy = tmp_path / "canario_cambio7"
    proy.mkdir()
    (proy / "01_especificacion.md").write_text(
        cont_f3
        + "\n```sql\n"
        + "CREATE TABLE nodo_raiz (id UUID PRIMARY KEY, codigo VARCHAR(30) UNIQUE NOT NULL);\n"
        + "CREATE TABLE muestra_activa (id UUID PRIMARY KEY, raiz_id UUID NOT NULL REFERENCES nodo_raiz(id) ON DELETE RESTRICT);\n"
        + "```\n",
        encoding="utf-8",
    )
    # Simular estado legado previo contaminado que debe purgarse al sincronizar
    (proy / "estado_diseno.json").write_text(
        json.dumps({
            "version_esquema": "1.0",
            "nombre_proyecto": "CanarioCambio7",
            "fase_actual": 3,
            "fases_aprobadas": [1, 2, 3],
            "entidades": [{"nombre": "Entidad", "atributos": [], "estados": [], "origen": {"archivo": "estado_diseno.json#fase_2", "linea": 1}}],
            "roles_permisos": [
                {"rol": "Acceso a reportes. NO puede editar valores: solo anexos.", "permisos": [], "origen": {"archivo": "estado_diseno.json#fase_3", "linea": 2}},
                {"rol": "RN-09", "permisos": ["regla"], "origen": {"archivo": "estado_diseno.json#fase_3", "linea": 3}},
            ],
            "historial_fases": {
                "fase_2": {"contenido": cont_f2, "aprobada": True},
                "fase_3": {"contenido": cont_f3, "aprobada": True},
            },
        }, indent=2),
        encoding="utf-8",
    )

    mod = construir_y_guardar_modelo_proyecto(proy, nombre_proyecto="CanarioCambio7")
    assert {r["rol"] for r in mod["roles_permisos"]} == {"OPERADOR_Z", "AUDITOR_Z"}
    assert "Entidad" not in {e["nombre"] for e in mod["entidades"]}

    res_bp = generar_blueprint_arquitectura(
        nombre_proyecto="CanarioCambio7",
        stack="Python / FastAPI",
        componentes="Ingesta, Trazabilidad",
        ruta_destino=str(proy),
        subir_a_github=False,
    )
    assert "[OK]" in res_bp
    bp_txt = (proy / "Blueprint_CanarioCambio7.md").read_text(encoding="utf-8")
    assert 'EXT["OPERADOR_Z, AUDITOR_Z"]' in bp_txt
    assert "NO puede editar valores" not in bp_txt
    assert "RN-09" not in bp_txt


def test_cambio_9_reglas_negocio_con_rutas_no_autobloquean_red_team_ni_blueprint(tmp_path: Path):
    """
    Cambio 9:
    - Cuando una regla de negocio del usuario cita literalmente `POST /auth/login` mientras
      el contrato OpenAPI usa `/api/v1/auth/login`, Red Team y Blueprint no se auto-bloquean al
      repetir dicha regla, pero rutas inventadas siguen bloqueadas en Capa 3.
    - Stubs huérfanos heredados en `estado_diseno.json['schemas_api']` cuyo archivo OpenAPI no está
      en disco se purgan cuando existen tablas físicas, sin ocultar inconsistencias reales en disco.
    """
    from core.modelo_proyecto import NOMBRE_ARCHIVO_ESTADO, construir_y_guardar_modelo_proyecto
    from core.verificador_documentos import evaluar_consistencia_artefactos, verificar_documento_contra_modelo
    from herramientas.arquitectura import ejecutar_red_team_arquitectura, generar_blueprint_arquitectura

    proy = tmp_path / "canario_cambio9"
    proy.mkdir()
    (proy / "schema_canario9.sql").write_text(
        "CREATE TABLE kq_sesiones (\n"
        "  id UUID PRIMARY KEY,\n"
        "  clave_sesion VARCHAR(40) UNIQUE NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )
    (proy / NOMBRE_ARCHIVO_ESTADO).write_text(
        json.dumps({
            "version_esquema": "1.0",
            "nombre_proyecto": "CanarioCambio9",
            "fase_actual": 5,
            "fases_aprobadas": [1, 2, 3, 4, 5],
            "reglas_negocio": [
                "1. Autenticación previa contra POST /auth/login obligatoria.",
                "2. Cada sesión en kq_sesiones requiere clave_sesion única.",
            ],
            "endpoints": [
                {"metodo": "POST", "ruta": "/api/v1/auth/login", "tags": ["Sesiones"], "origen": {"archivo": "api.yaml", "linea": 1}},
                {"metodo": "GET", "ruta": "/api/v1/kq-sesiones", "tags": ["Sesiones"], "origen": {"archivo": "api.yaml", "linea": 2}},
            ],
            "schemas_api": [
                {"nombre": "KqSesione", "propiedades": [{"nombre": "id", "tipo": "integer"}], "requeridos": [], "origen": {"archivo": "openapi_viejisimo.json", "linea": 1}},
            ],
            "roles_permisos": [
                {"rol": "OperadorQ", "permisos": ["leer"], "origen": {"archivo": "r.md", "linea": 1}},
            ],
        }, indent=2),
        encoding="utf-8",
    )

    mod = construir_y_guardar_modelo_proyecto(proy, nombre_proyecto="CanarioCambio9")
    assert mod["schemas_api"] == []  # stub huérfano purgado al no haber openapi_viejisimo.json en disco

    ev = evaluar_consistencia_artefactos(mod, ruta_dir=proy)
    casillas_id = {c["id"]: c["estado"] for c in ev["casillas"]}
    assert casillas_id["integridad_fk_tablas"] == "OK"
    assert "coherencia_tipos_sql_openapi" not in casillas_id

    rt = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(proy))
    assert "[VERIFICACIÓN DE DOCUMENTO BLOQUEADA]" not in rt
    assert "POST /auth/login" in rt
    assert "[RED TEAM GATE" in rt

    bp = generar_blueprint_arquitectura(
        nombre_proyecto="CanarioCambio9",
        stack="Python / FastAPI",
        componentes="Sesiones, Token",
        ruta_destino=str(proy),
        subir_a_github=False,
    )
    assert "[OK]" in bp
    assert "[VERIFICACIÓN DE DOCUMENTO BLOQUEADA]" not in bp

    # Ruta verdaderamente inventada SIGUE bloqueando Capa 3, y strict_endpoints_modelo bloquea /auth/login en OpenAPI
    ok_inv, errs_inv, _ = verificar_documento_contra_modelo("Invoca POST /api/v1/ruta-alucinada ahora.", mod)
    assert ok_inv is False
    assert any("/api/v1/ruta-alucinada" in e for e in errs_inv)

    ok_strict, errs_strict, _ = verificar_documento_contra_modelo(
        "POST /auth/login",
        mod,
        strict_endpoints_modelo=True,
    )
    assert ok_strict is False
    assert any("/auth/login" in e for e in errs_strict)












