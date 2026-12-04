"""
Pruebas de regresión para el blindaje de diagramas Mermaid, bloqueo de dependencias
ausentes en nodos, cierre de auto-aprobación circular (Domain Map) y casilla de
trazabilidad componente -> dominio en `gaby_arquitecta`.
"""
import json
from pathlib import Path

from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio
from core.verificador_documentos import (
    NOMBRE_ARCHIVO_REGISTRO_JSONL,
    evaluar_consistencia_artefactos,
    extraer_identificadores_documento,
    verificar_documento_contra_modelo,
)
from herramientas.arquitectura import (
    _construir_mermaid_actividades,
    generar_blueprint_arquitectura,
    gestionar_fase_proyecto_arquitectura,
)


def test_extractor_mermaid_graph_td_y_formas_variadas_sin_falsos_positivos_actividades():
    """Extrae nodos de `graph TD` y `flowchart LR` en múltiples formas e ignora diagramas de actividades."""
    flujo_actividades = _construir_mermaid_actividades(
        nombre_proy="ProyDemo",
        patron_key="monolito_modular",
        lista_comp=["Ordenes"],
        modelo={
            "endpoints": [{"metodo": "POST", "ruta": "/api/v1/ordenes"}],
            "reglas_negocio": ["Validar cupo antes de registrar orden."],
            "tablas": [{"nombre": "ordenes"}],
        },
    )
    doc = (
        "## Diagrama 1\n"
        "```mermaid\n"
        "graph TD\n"
        '    CLIENT["Cliente"] --> ENTRY["Capa de Entrada"]\n'
        '    subgraph "Componentes (ProyDemo)"\n'
        '        SVC1["Ordenes (API)"]\n'
        '        BUS1{{"DespachadorEventos"}}\n'
        '        COLA([ColaInterna])\n'
        "    end\n"
        '    SVC1 -->|Transporte| BUS1\n'
        '    DB[("Pool pg (SQL Parametrizado)")]\n'
        "```\n\n"
        "## Diagrama 5\n"
        f"```mermaid\n{flujo_actividades}\n```\n"
    )
    extraidos = extraer_identificadores_documento(doc)
    flujo = extraidos["componentes_flujo"]
    assert "Ordenes (API)" in flujo
    assert "DespachadorEventos" in flujo
    assert "ColaInterna" in flujo
    assert "Pool pg (SQL Parametrizado)" in flujo
    # No debe capturar títulos de subgraph ni pasos operativos del diagrama de actividades
    assert "Componentes (ProyDemo)" not in flujo
    assert not any("Rechazar solicitud" in x or "Ejecutar operación" in x for x in flujo)


def test_sequencediagram_separa_actor_vs_participant_y_bloquea_participante_ajeno():
    """Separa `actor` (roles) de `participant` (componentes/tablas/capas) y bloquea participantes inventados."""
    modelo = crear_modelo_vacio("ProySec")
    modelo["stack"]["cliente_datos_label"] = "Pool pg (SQL Parametrizado)"
    modelo["roles_permisos"] = [
        {"rol": "OperadorRuta", "permisos": ["crear"], "origen": {"archivo": "spec.md", "linea": 1}},
    ]
    modelo["tablas"] = [
        {
            "nombre": "despachos",
            "columnas": [{"nombre": "id", "tipo": "uuid", "origen": {"archivo": "s.sql", "linea": 1}}],
            "origen": {"archivo": "s.sql", "linea": 1},
        }
    ]

    doc_ok = (
        "```mermaid\n"
        "sequenceDiagram\n"
        "    actor Actor as OperadorRuta\n"
        "    participant Entrada as Capa de Entrada\n"
        "    participant Modulo as despachos\n"
        "    participant Persistencia as Pool pg (SQL Parametrizado)\n"
        "    Actor->>Entrada: POST /api/v1/despachos\n"
        "```\n"
    )
    ok, errs, ext = verificar_documento_contra_modelo(doc_ok, modelo)
    assert ok is True, errs
    assert ext["roles"] == ["OperadorRuta"]
    assert "despachos" in ext["participantes_secuencia"]

    doc_bad = doc_ok.replace(
        "participant Modulo as despachos",
        "participant Modulo as PasarelaExternaFantasma",
    )
    ok_bad, errs_bad, _ = verificar_documento_contra_modelo(doc_bad, modelo)
    assert ok_bad is False
    assert any("participante_secuencia" in e and "PasarelaExternaFantasma" in e for e in errs_bad)


def test_bloqueo_tecnologias_ausentes_en_labels_mermaid_y_componentes_blueprint(tmp_path: Path):
    """Bloquea cualquier referencia a dependencias ausentes del manifiesto (ej. Redis / BullMQ) en nodos o componentes."""
    (tmp_path / "package.json").write_text(
        json.dumps({
            "name": "api-node-pg",
            "scripts": {"build": "tsc", "start": "node dist/index.js"},
            "dependencies": {"express": "^4.19.0", "pg": "^8.11.0"},
        }),
        encoding="utf-8",
    )
    (tmp_path / "schema.sql").write_text(
        "CREATE TABLE ordenes (id SERIAL PRIMARY KEY, codigo VARCHAR(30) UNIQUE NOT NULL);\n",
        encoding="utf-8",
    )

    # 1. Verificador directo rechaza nodo con `(Redis / BullMQ)` cuando el manifiesto no los tiene
    modelo = crear_modelo_vacio("ApiNodePg")
    modelo["stack"] = {
        "verificado": "Express.js + PostgreSQL (pg)",
        "dependencias_presentes": ["express", "pg"],
        "dependencias_ausentes": ["Redis", "BullMQ", "Prisma ORM"],
        "cliente_datos_label": "Pool pg (SQL Parametrizado)",
        "scripts": {"build": "tsc"},
        "tiene_manifiesto": True,
        "manifiestos_leidos": ["package.json"],
    }
    modelo["tablas"] = [
        {
            "nombre": "ordenes",
            "columnas": [{"nombre": "id", "tipo": "serial", "origen": {"archivo": "schema.sql", "linea": 1}}],
            "origen": {"archivo": "schema.sql", "linea": 1},
        }
    ]
    doc_redis = (
        "```mermaid\n"
        "graph TD\n"
        '    M1["ordenes"] --> BUS1{{"Cola Asincrona (Redis / BullMQ)"}}\n'
        "```\n"
    )
    ok_v, errs_v, _ = verificar_documento_contra_modelo(doc_redis, modelo)
    assert ok_v is False
    assert any("Redis" in e or "BullMQ" in e for e in errs_v)

    # 2. End-to-end: `generar_blueprint_arquitectura` bloquea y registra en JSONL sin crear archivo
    res_bp = generar_blueprint_arquitectura(
        nombre_proyecto="ApiNodePg",
        componentes="ordenes, ColaEventos (Redis / BullMQ)",
        ruta_destino=str(tmp_path),
        subir_a_github=False,
    )
    assert "[VERIFICACIÓN DE DOCUMENTO BLOQUEADA]" in res_bp
    assert "Redis" in res_bp or "BullMQ" in res_bp
    assert not (tmp_path / "Blueprint_ApiNodePg.md").exists()

    log_jsonl = tmp_path / NOMBRE_ARCHIVO_REGISTRO_JSONL
    assert log_jsonl.is_file()
    eventos = [json.loads(l) for l in log_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert any(ev["generador"] == "blueprint" and ev["estado"] == "bloqueado" for ev in eventos)


def test_cierre_auto_aprobacion_circular_domain_map_e_inyeccion_mermaid(tmp_path: Path):
    """Ignora `diagrama_mermaid` libre del LLM y bloquea componentes nuevos ajenos al Domain Map ya fijado."""
    (tmp_path / "schema.sql").write_text(
        "CREATE TABLE solicitudes (\n"
        "  id BIGINT PRIMARY KEY,\n"
        "  folio VARCHAR(40) UNIQUE NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )

    # Primera corrida válida: ignora `diagrama_mermaid` arbitrario y fija el Domain Map en modelo_proyecto.json
    res_ok = generar_blueprint_arquitectura(
        nombre_proyecto="PortalSolicitudes",
        componentes="Solicitudes, Autenticacion",
        diagrama_mermaid='graph TD\n    X["CajaLibreInyectadaPorLLM"] --> Y["RedisFantasma"]',
        ruta_destino=str(tmp_path),
        subir_a_github=False,
    )
    assert "[OK]" in res_ok
    bp_path = tmp_path / "Blueprint_PortalSolicitudes.md"
    bp_txt = bp_path.read_text(encoding="utf-8")
    assert "CajaLibreInyectadaPorLLM" not in bp_txt
    assert "RedisFantasma" not in bp_txt

    mod_disk = json.loads((tmp_path / NOMBRE_ARCHIVO_MODELO).read_text(encoding="utf-8"))
    nombres_dm = [c["nombre"] for c in mod_disk["componentes"]]
    assert "Solicitudes" in nombres_dm and "Autenticacion" in nombres_dm

    # Segunda corrida intentando inyectar un módulo ajeno al Domain Map: debe bloquearse sin sobrescribir el Blueprint
    res_block = generar_blueprint_arquitectura(
        nombre_proyecto="PortalSolicitudes",
        componentes="Solicitudes, Autenticacion, MotorSubastasCripto",
        ruta_destino=str(tmp_path),
        subir_a_github=False,
    )
    assert "[VERIFICACIÓN DE DOCUMENTO BLOQUEADA]" in res_block
    assert "MotorSubastasCripto" in res_block
    assert "MotorSubastasCripto" not in bp_path.read_text(encoding="utf-8")


def test_bloqueo_primera_corrida_caja_de_adorno_y_aprobacion_explicita_humana(tmp_path: Path):
    """En un proyecto con dominio en disco, rechaza cajas de adorno en primera corrida salvo aprobación humana explícita."""
    (tmp_path / "schema.sql").write_text(
        "CREATE TABLE envios (\n"
        "  id BIGINT PRIMARY KEY,\n"
        "  guia VARCHAR(32) UNIQUE NOT NULL\n"
        ");\n",
        encoding="utf-8",
    )

    # Sin aprobación humana, `TermometroDeIntencion` no tiene respaldo en tablas/reglas/archivos -> bloqueado en corrida 1
    res_ornamento = generar_blueprint_arquitectura(
        nombre_proyecto="LogisticaEnvios",
        componentes="Envios, TermometroDeIntencion",
        ruta_destino=str(tmp_path),
        subir_a_github=False,
    )
    assert "[VERIFICACIÓN DE DOCUMENTO BLOQUEADA]" in res_ornamento
    assert "TermometroDeIntencion" in res_ornamento
    assert not (tmp_path / "Blueprint_LogisticaEnvios.md").exists()

    # Si Alen aprueba explícitamente el Domain Map con `aprobar_componentes`, queda sellado y permitido
    res_aprob = gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="LogisticaEnvios",
        accion="aprobar_componentes",
        contenido="Envios, TermometroDeIntencion",
        ruta_destino=str(tmp_path),
    )
    assert "[OK] Domain Map aprobado" in res_aprob

    res_ok = generar_blueprint_arquitectura(
        nombre_proyecto="LogisticaEnvios",
        componentes="Envios, TermometroDeIntencion",
        ruta_destino=str(tmp_path),
        subir_a_github=False,
    )
    assert "[OK]" in res_ok
    assert (tmp_path / "Blueprint_LogisticaEnvios.md").is_file()


def test_casilla_trazabilidad_componentes_modelo_en_consistencia_artefactos(tmp_path: Path):
    """`evaluar_consistencia_artefactos` marca OK en componentes trazables y FALLO ante componentes huérfanos."""
    modelo = crear_modelo_vacio("ProyTraza")
    modelo["tablas"] = [
        {
            "nombre": "expedientes",
            "columnas": [{"nombre": "id", "tipo": "bigint", "origen": {"archivo": "s.sql", "linea": 1}}],
            "origen": {"archivo": "s.sql", "linea": 1},
        }
    ]
    modelo["reglas_negocio"] = ["1. Todo expediente exige validación previa."]
    modelo["componentes"] = [
        {"nombre": "Expedientes", "origen": {"archivo": "bp.md", "linea": 1}},
        {"nombre": "Autenticacion", "origen": {"archivo": "bp.md", "linea": 2}},
    ]

    ev_ok = evaluar_consistencia_artefactos(modelo, ruta_dir=tmp_path)
    por_id_ok = {c["id"]: c for c in ev_ok["casillas"]}
    assert por_id_ok["trazabilidad_componentes_modelo"]["estado"] == "OK"

    modelo["componentes"].append({"nombre": "ModuloSatelitalFantasma", "origen": {"archivo": "bp.md", "linea": 3}})
    ev_fallo = evaluar_consistencia_artefactos(modelo, ruta_dir=tmp_path)
    por_id_fallo = {c["id"]: c for c in ev_fallo["casillas"]}
    assert por_id_fallo["trazabilidad_componentes_modelo"]["estado"] == "FALLO"
    assert any("ModuloSatelitalFantasma" in e for e in ev_fallo["errores"])
