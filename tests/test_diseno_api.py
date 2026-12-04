# =============================================================================
# tests/test_diseno_api.py — Pruebas del Diseñador y Auditor de Contratos API
# =============================================================================
import json
from pathlib import Path

import pytest

import herramientas
from herramientas.diseno_api import (
    auditar_contrato_api,
    disenar_contrato_api,
    DEFINICION_HERRAMIENTAS,
    TOOLS_MAP,
)


def test_disenar_contrato_api_genera_openapi_postman_y_markdown(tmp_path: Path):
    """Verifica la creación completa de OpenAPI 3.1.0, Postman v2.1 y Markdown."""
    res = disenar_contrato_api(
        nombre_api="Sistema Reservas",
        recursos="usuarios, canchas, reservas, pagos",
        version="v1",
        ruta_destino=str(tmp_path),
        incluir_postman=True,
    )
    assert "[OK] Contrato de API RESTful generado exitosamente" in res
    assert "20 endpoints" in res

    ruta_oa = tmp_path / "openapi_sistema_reservas.json"
    ruta_pm = tmp_path / "postman_sistema_reservas.json"
    ruta_md = tmp_path / "Contrato_API_sistema_reservas.md"

    assert ruta_oa.exists()
    assert ruta_pm.exists()
    assert ruta_md.exists()

    # Validar estructura OpenAPI 3.1.0
    oa_data = json.loads(ruta_oa.read_text(encoding="utf-8"))
    assert oa_data["openapi"] == "3.1.0"
    assert "/api/v1/usuarios" in oa_data["paths"]
    assert "/api/v1/reservas/{id}" in oa_data["paths"]
    assert "BearerAuth" in oa_data["components"]["securitySchemes"]
    assert "Usuario" in oa_data["components"]["schemas"]

    # Validar estructura Postman v2.1.0
    pm_data = json.loads(ruta_pm.read_text(encoding="utf-8"))
    assert "v2.1.0" in pm_data["info"]["schema"]
    assert len(pm_data["item"]) == 4

    # Validar documentación Markdown
    md_text = ruta_md.read_text(encoding="utf-8")
    assert "sequenceDiagram" in md_text
    assert "| `POST` | `/api/v1/reservas` |" in md_text


def test_auditar_contrato_limpio_obtiene_excelente(tmp_path: Path):
    """Audita el contrato generado por Gaby y comprueba que obtiene 100/100."""
    disenar_contrato_api(
        nombre_api="Ecommerce",
        recursos="productos, ordenes",
        ruta_destino=str(tmp_path),
    )
    reporte = auditar_contrato_api(str(tmp_path / "openapi_ecommerce.json"))
    assert "100/100 (EXCELENTE)" in reporte
    assert "[OK] Contrato 100% RESTful" in reporte


def test_auditar_contrato_detecta_antipatrones_rest():
    """Verifica que el auditor detecta verbos en URLs y recursos en singular."""
    espec_mala = "/api/v1/getUsers, /api/v1/crear_pedido, /api/v1/cliente/{id}"
    reporte = auditar_contrato_api(espec_mala)
    assert "[AUDITORÍA DE CONTRATO API]" in reporte
    assert "[ANTIPATRÓN REST]" in reporte
    assert "getUsers" in reporte
    assert "crear_pedido" in reporte
    assert "[CONVENCIÓN REST]" in reporte
    assert "cliente" in reporte


def test_auditar_json_sin_auth_ni_201():
    """Verifica alertas cuando falta seguridad JWT y código 201 en POST."""
    spec_incompleta = json.dumps({
        "openapi": "3.1.0",
        "paths": {
            "/api/v1/productos": {
                "post": {
                    "responses": {"200": {"description": "OK"}}
                }
            }
        }
    })
    reporte = auditar_contrato_api(spec_incompleta)
    assert "[SEGURIDAD]" in reporte
    assert "[ESTÁNDAR HTTP]" in reporte
    assert "[VALIDACIÓN]" in reporte


def test_validacion_parametros_vacios():
    """Verifica respuesta de error limpia ante entradas vacías."""
    assert "[ERROR]" in disenar_contrato_api("", "usuarios")
    assert "[ERROR]" in disenar_contrato_api("mi_api", "   ")
    assert "[ERROR]" in auditar_contrato_api("   ")


def test_registro_en_herramientas_init():
    """Verifica el registro de diseno_api en el mapa unificado."""
    assert "disenar_contrato_api" in TOOLS_MAP
    assert "auditar_contrato_api" in TOOLS_MAP
    assert "disenar_contrato_api" in herramientas.HERRAMIENTAS_MAP
    assert "auditar_contrato_api" in herramientas.HERRAMIENTAS_MAP
    nombres = [s["function"]["name"] for s in DEFINICION_HERRAMIENTAS]
    assert "disenar_contrato_api" in nombres
    assert "auditar_contrato_api" in nombres


def test_disenar_contrato_api_turnoya_corrige_todos_los_hallazgos_auditoria(tmp_path: Path):
    """
    Verifica que el Contrato de API y OpenAPI en modo neutro:
    - Construya la tabla Markdown directamente de spec_oa['paths'] sin inyectar rutas de dominio
    - Modele exclusivamente los recursos y operaciones declarados
    - Documente esquemas de error estructurados (ErrorEnvelope)
    """
    res = disenar_contrato_api(
        nombre_api="ApiCanario",
        recursos="alpha_items, beta_records",
        version="v1",
        ruta_destino=str(tmp_path),
        incluir_postman=True,
    )
    assert "[OK]" in res
    md_text = (tmp_path / "Contrato_API_apicanario.md").read_text(encoding="utf-8")
    oa_data = json.loads((tmp_path / "openapi_apicanario.json").read_text(encoding="utf-8"))

    for path_req in (
        "/api/v1/alpha-items",
        "/api/v1/alpha-items/{id}",
        "/api/v1/beta-records",
        "/api/v1/beta-records/{id}",
    ):
        assert path_req in oa_data["paths"]
        assert path_req in md_text

    # Cero inyeccion de endpoints de otros dominios
    for path_prohibido in (
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/negocios/cercanos",
        "/api/v1/citas/mis-citas",
        "/api/v1/pagos/{id}/reembolsar",
        "/api/v1/fincas",
        "/api/v1/facturas",
    ):
        assert path_prohibido not in oa_data["paths"]
        assert path_prohibido not in md_text

    assert "ErrorEnvelope" in md_text
    assert "ErrorEnvelope" in oa_data["components"]["schemas"]
    assert (tmp_path / "postman_apicanario.json").exists()


def test_propiedades_neutras_contrato_api_paridad_operaciones_y_errores(tmp_path: Path):
    """
    Cambio 6: Sustituye en propiedades neutras las garantías de contrato API:
    - Paridad 1:1 exacta entre OpenAPI paths, filas de tabla Markdown y Postman
    - Respeto estricto de operaciones declaradas (sin CRUD forzado cuando se restringen ops)
    - Ausencia de discordancia gramatical ('Crear nuevo ...')
    - Códigos HTTP 401/403/404/409/422 referenciando #/components/schemas/ErrorEnvelope
    - Mapeo fiel de endpoints estáticos, de acción y no-CRUD desde modelo_proyecto.json sin rutas inventadas
    """
    import re
    from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio

    dir_ops = tmp_path / "ops_restringidas"
    res = disenar_contrato_api(
        nombre_api="ApiPropiedades",
        recursos="alpha_auditorias(listar); beta_eventos(listar, crear, obtener); gama_alertas(listar, obtener)",
        version="v1",
        ruta_destino=str(dir_ops),
        incluir_postman=True,
    )
    assert "[OK]" in res
    md_txt = (dir_ops / "Contrato_API_apipropiedades.md").read_text(encoding="utf-8")
    oa_data = json.loads((dir_ops / "openapi_apipropiedades.json").read_text(encoding="utf-8"))
    pm_data = json.loads((dir_ops / "postman_apipropiedades.json").read_text(encoding="utf-8"))

    paths = oa_data["paths"]
    # 1. Respeto estricto a operaciones restringidas (sin CRUD indebido)
    assert list(paths["/api/v1/alpha-auditorias"].keys()) == ["get"]
    assert "/api/v1/alpha-auditorias/{id}" not in paths
    assert set(paths["/api/v1/beta-eventos"].keys()) == {"get", "post"}
    assert list(paths["/api/v1/beta-eventos/{id}"].keys()) == ["get"]
    assert "put" not in paths["/api/v1/beta-eventos/{id}"]
    assert "delete" not in paths["/api/v1/beta-eventos/{id}"]
    assert list(paths["/api/v1/gama-alertas"].keys()) == ["get"]
    assert list(paths["/api/v1/gama-alertas/{id}"].keys()) == ["get"]
    assert "post" not in paths["/api/v1/gama-alertas"]

    # 2. Concordancia neutra en resúmenes sin 'Crear nuevo <recurso>'
    assert "Crear nuevo " not in md_txt
    assert "Crear registro de beta evento" in md_txt

    # 3. Paridad 1:1 entre spec_oa['paths'], tabla Markdown y requests de Postman
    pares_oa = {(m.upper(), r) for r, metodos in paths.items() for m in metodos}
    filas_md = {
        (m, r)
        for m, r in re.findall(r"^\|\s*`(GET|POST|PUT|PATCH|DELETE)`\s*\|\s*`([^`]+)`\s*\|", md_txt, re.MULTILINE)
    }
    assert pares_oa == filas_md
    total_pm_reqs = sum(len(folder.get("item") or []) for folder in pm_data.get("item") or [])
    assert total_pm_reqs == len(pares_oa)

    # 4. Códigos de error HTTP estructurados apuntando a ErrorEnvelope
    post_resps = paths["/api/v1/beta-eventos"]["post"]["responses"]
    for code in ("201", "400", "401", "403", "409", "422"):
        assert code in post_resps
    for code in ("400", "401", "403", "409", "422"):
        assert post_resps[code]["content"]["application/json"]["schema"]["$ref"] == "#/components/schemas/ErrorEnvelope"
    assert "409" in md_txt and "403" in md_txt

    # 5. Contrato derivado de modelo_proyecto.json con rutas estáticas antes que {id}, acciones y sin CRUD inventado
    dir_mod = tmp_path / "modelo_endpoints"
    dir_mod.mkdir()
    mod = crear_modelo_vacio("ApiDesdeModelo")
    mod["roles_permisos"] = [
        {"rol": "OperadorLote", "permisos": ["leer", "confirmar"], "origen": {"archivo": "r.md", "linea": 1}},
    ]
    mod["tablas"] = [
        {
            "nombre": "omega_lotes",
            "columnas": [
                {"nombre": "id", "tipo": "uuid", "tag": "PK", "origen": {"archivo": "s.sql", "linea": 1}},
                {"nombre": "codigo", "tipo": "varchar(40)", "tag": "UK", "origen": {"archivo": "s.sql", "linea": 2}},
                {"nombre": "activo", "tipo": "boolean", "tag": "", "origen": {"archivo": "s.sql", "linea": 3}},
            ],
            "fks": {},
            "origen": {"archivo": "s.sql", "linea": 1},
        }
    ]
    mod["endpoints"] = [
        {"metodo": "POST", "ruta": "/api/v1/sesiones/login", "tags": ["Sesiones"], "origen": {"archivo": "api.md", "linea": 1}},
        {"metodo": "GET", "ruta": "/api/v1/omega-lotes/resumen", "tags": ["Omega Lotes"], "origen": {"archivo": "api.md", "linea": 2}},
        {"metodo": "GET", "ruta": "/api/v1/omega-lotes", "tags": ["Omega Lotes"], "origen": {"archivo": "api.md", "linea": 3}},
        {"metodo": "POST", "ruta": "/api/v1/omega-lotes", "tags": ["Omega Lotes"], "origen": {"archivo": "api.md", "linea": 4}},
        {"metodo": "GET", "ruta": "/api/v1/omega-lotes/{id}", "tags": ["Omega Lotes"], "origen": {"archivo": "api.md", "linea": 5}},
        {"metodo": "POST", "ruta": "/api/v1/omega-lotes/{id}/confirmar", "tags": ["Omega Lotes"], "origen": {"archivo": "api.md", "linea": 6}},
    ]
    (dir_mod / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(mod, indent=2), encoding="utf-8")

    res_mod = disenar_contrato_api(nombre_api="ApiDesdeModelo", recursos="", ruta_destino=str(dir_mod))
    assert "[OK]" in res_mod
    oa_mod = json.loads((dir_mod / "openapi_apidesdemodelo.json").read_text(encoding="utf-8"))
    md_mod = (dir_mod / "Contrato_API_apidesdemodelo.md").read_text(encoding="utf-8")
    rutas_mod = list(oa_mod["paths"].keys())

    assert "/api/v1/sesiones/{id}" not in oa_mod["paths"]
    assert "put" not in oa_mod["paths"]["/api/v1/omega-lotes/{id}"]
    assert "delete" not in oa_mod["paths"]["/api/v1/omega-lotes/{id}"]
    assert "/api/v1/omega-lotes/{id}/confirmar" in oa_mod["paths"]
    assert rutas_mod.index("/api/v1/omega-lotes/resumen") < rutas_mod.index("/api/v1/omega-lotes/{id}")
    assert oa_mod["components"]["schemas"]["OmegaLote"]["properties"]["id"]["format"] == "uuid"
    assert "OperadorLote" in md_mod

    reporte_ops = auditar_contrato_api(str(dir_ops / "openapi_apipropiedades.json"))
    assert "100/100 (EXCELENTE)" in reporte_ops

    reporte_mod = auditar_contrato_api(str(dir_mod / "openapi_apidesdemodelo.json"))
    for tag_err in ("[SEGURIDAD]", "[ESTÁNDAR HTTP]", "[VALIDACIÓN]", "[ANTIPATRÓN REST]"):
        assert tag_err not in reporte_mod


def test_cambio_7_openapi_deduplica_tablas_y_propaga_pk_uuid_a_parametros(tmp_path: Path):
    """
    Cambio 7:
    - Empareja entidades plurales/compuestas (`registros_activos`) con su tabla SQL real (`registro_activo`)
      sin duplicar schemas vacíos con `id: integer`.
    - Ignora metadatos/schemas basura (`Entidad`, `Pk`, `Campo`) aunque provengan de un modelo legado.
    - Propaga `pk_tipo='uuid'` y `id UUID` hacia el parámetro de ruta `{id}` en OpenAPI (`type=string, format=uuid`).
    """
    from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio

    # 1. Caso con tabla SQL (UUID) + entidad plural compuesta + endpoint `{id}`
    dir_sql = tmp_path / "oa_uuid_tabla"
    dir_sql.mkdir()
    mod = crear_modelo_vacio("ApiUuidTabla")
    mod["tablas"] = [
        {
            "nombre": "registro_activo",
            "columnas": [
                {"nombre": "id", "tipo": "uuid", "tag": "PK", "origen": {"archivo": "s.sql", "linea": 1}},
                {"nombre": "codigo", "tipo": "varchar(30)", "tag": "UK", "origen": {"archivo": "s.sql", "linea": 2}},
            ],
            "fks": {},
            "origen": {"archivo": "s.sql", "linea": 1},
        }
    ]
    mod["entidades"] = [
        {"nombre": "registros_activos", "pk_tipo": "uuid", "atributos": [], "estados": ["borrador", "activo"], "origen": {"archivo": "e.md", "linea": 1}},
        {"nombre": "Entidad", "atributos": [], "estados": [], "origen": {"archivo": "e.md", "linea": 2}},
        {"nombre": "Pk", "atributos": [], "estados": [], "origen": {"archivo": "e.md", "linea": 3}},
        {"nombre": "Campo", "atributos": [], "estados": [], "origen": {"archivo": "e.md", "linea": 4}},
    ]
    mod["schemas_api"] = [
        {"nombre": "RegistrosActivo", "propiedades": [{"nombre": "id", "tipo": "integer"}], "requeridos": [], "origen": {"archivo": "old_openapi.json", "linea": 1}},
        {"nombre": "Entidad", "propiedades": [{"nombre": "id", "tipo": "integer"}], "requeridos": [], "origen": {"archivo": "old_openapi.json", "linea": 2}},
    ]
    mod["endpoints"] = [
        {"metodo": "GET", "ruta": "/api/v1/registros-activos/{id}", "tags": ["Registros Activos"], "origen": {"archivo": "a.yaml", "linea": 1}},
    ]
    (dir_sql / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(mod, indent=2), encoding="utf-8")

    res_ep = disenar_contrato_api(nombre_api="ApiUuidTabla", recursos="", ruta_destino=str(dir_sql))
    assert "[OK]" in res_ep
    oa_ep = json.loads((dir_sql / "openapi_apiuuidtabla.json").read_text(encoding="utf-8"))
    schemas_ep = oa_ep["components"]["schemas"]
    assert "RegistroActivo" in schemas_ep
    assert "RegistrosActivo" not in schemas_ep
    for basura in ("Entidad", "Pk", "Campo"):
        assert basura not in schemas_ep
    assert schemas_ep["RegistroActivo"]["properties"]["id"]["format"] == "uuid"
    assert schemas_ep["RegistroActivo"]["properties"]["estado"]["enum"] == ["borrador", "activo"]
    param_id_ep = oa_ep["paths"]["/api/v1/registros-activos/{id}"]["get"]["parameters"][0]
    assert param_id_ep["schema"] == {"type": "string", "format": "uuid"}

    # 2. Caso Fase 2 sin SQL aún, con `pk_tipo='uuid'` y generación desde `recursos`
    dir_f2 = tmp_path / "oa_uuid_fase2"
    dir_f2.mkdir()
    mod_f2 = crear_modelo_vacio("ApiUuidFase2")
    mod_f2["entidades"] = [
        {"nombre": "lote_eventos", "pk_tipo": "uuid", "atributos": ["titulo"], "estados": [], "origen": {"archivo": "f2.md", "linea": 1}},
    ]
    (dir_f2 / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(mod_f2, indent=2), encoding="utf-8")
    res_f2 = disenar_contrato_api(nombre_api="ApiUuidFase2", recursos="lote_eventos", ruta_destino=str(dir_f2))
    assert "[OK]" in res_f2
    oa_f2 = json.loads((dir_f2 / "openapi_apiuuidfase2.json").read_text(encoding="utf-8"))
    assert oa_f2["components"]["schemas"]["LoteEvento"]["properties"]["id"]["format"] == "uuid"
    param_id_f2 = oa_f2["paths"]["/api/v1/lote-eventos/{id}"]["get"]["parameters"][0]
    assert param_id_f2["schema"] == {"type": "string", "format": "uuid"}




