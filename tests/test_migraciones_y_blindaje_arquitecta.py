"""
tests/test_migraciones_y_blindaje_arquitecta.py — Pruebas del reductor de migraciones SQL,
filtrado determinista en `razonar_arquitectura_profunda` y guardia estricta en modo Arquitecta.
"""
from pathlib import Path
from unittest.mock import MagicMock, patch

import cerebro
from cerebro import GabyAgent
from core.hechos_proyecto import extraer_hechos_proyecto
from core.migraciones_sql import (
    descubrir_archivos_migraciones_sql,
    detectar_riesgos_migracion_sql,
    reducir_migraciones_ddl,
)
from core.narrativa_arquitectura import filtrar_dictamen_arquitectura_profunda
from core.verificador import (
    podar_oraciones_no_respaldadas,
    verificar_respuesta_contra_evidencia,
)
from core.verificador_documentos import evaluar_consistencia_artefactos
from herramientas.arquitectura import razonar_arquitectura_profunda
from herramientas.modelador_datos import auditar_esquema_sql


# =============================================================================
# 1. REDUCTOR DETERMINISTA DE MIGRACIONES SQL (SUBCARPETAS + ALTER/DROP + RIESGOS)
# =============================================================================
def test_descubrimiento_ordenado_y_reduccion_secuencial_migraciones(tmp_path: Path):
    mig_dir = tmp_path / "db" / "migration"
    mig_dir.mkdir(parents=True)

    # Orden numérico: V1, V2, V10 (y un rollback ignorado)
    (mig_dir / "V1__init.sql").write_text(
        """
        CREATE TABLE organizaciones (
            id BIGINT PRIMARY KEY,
            codigo VARCHAR(40) UNIQUE NOT NULL
        );
        CREATE TABLE registros_operativos (
            id BIGINT PRIMARY KEY,
            org_id INT NOT NULL,
            obsoleto_tmp TEXT
        );
        """,
        encoding="utf-8",
    )
    (mig_dir / "V2__alter_fk_and_type.sql").write_text(
        """
        ALTER TABLE registros_operativos
            ALTER COLUMN org_id TYPE BIGINT,
            DROP COLUMN obsoleto_tmp,
            ADD COLUMN monto_total NUMERIC(12,2) DEFAULT 0 NOT NULL,
            ADD CONSTRAINT fk_reg_org FOREIGN KEY (org_id) REFERENCES organizaciones(id) ON DELETE RESTRICT;
        CREATE INDEX idx_registros_org_id ON registros_operativos (org_id);
        """,
        encoding="utf-8",
    )
    (mig_dir / "V10__rename_and_hazard.sql").write_text(
        """
        ALTER TABLE registros_operativos RENAME COLUMN monto_total TO importe_neto;
        ALTER TABLE registros_operativos ADD COLUMN codigo_lote VARCHAR(20) NOT NULL;
        """,
        encoding="utf-8",
    )
    (mig_dir / "V10__rollback.down.sql").write_text(
        "DROP TABLE registros_operativos; DROP TABLE organizaciones;",
        encoding="utf-8",
    )

    encontrados = descubrir_archivos_migraciones_sql(tmp_path)
    nombres = [p.name for p in encontrados]
    assert nombres == [
        "V1__init.sql",
        "V2__alter_fk_and_type.sql",
        "V10__rename_and_hazard.sql",
    ]

    hechos = extraer_hechos_proyecto(tmp_path, nombre_proyecto="DemoMig")
    tablas = {t["nombre"]: t for t in hechos["tablas_bd"]}
    assert "organizaciones" in tablas
    assert "registros_operativos" in tablas

    reg_t = tablas["registros_operativos"]
    cols_reg = {c["nombre"]: c for c in reg_t["columnas"]}
    assert "obsoleto_tmp" not in cols_reg
    assert "monto_total" not in cols_reg
    assert "importe_neto" in cols_reg
    assert "codigo_lote" in cols_reg
    assert cols_reg["org_id"]["tipo"] == "bigint"
    assert reg_t["fks"]["org_id"] == "organizaciones"

    # Como V2 corrigió `org_id` de INT a BIGINT igual que `organizaciones.id` (BIGINT),
    # el verificador cruzado de artefactos debe dar OK en integridad_fk_tablas.
    consistencia = evaluar_consistencia_artefactos({"tablas": hechos["tablas_bd"]}, ruta_dir=tmp_path)
    casilla_fk = next(c for c in consistencia["casillas"] if c["id"] == "integridad_fk_tablas")
    assert casilla_fk["estado"] == "OK"
    assert consistencia["errores"] == []

    # Auditar directamente la carpeta reconstruye el ER final y reporta riesgos en caliente
    reporte_sql = auditar_esquema_sql(str(tmp_path))
    assert "[AUDITORÍA DE ESQUEMA SQL]" in reporte_sql
    seccion_er = reporte_sql.split("Diagrama ER Reconstruido:")[-1]
    assert "importe_neto" in seccion_er
    assert "obsoleto_tmp" not in seccion_er
    # `org_id` tiene FK e índice creado en V2 -> 0 falsos positivos de FK/índice faltante
    assert "'registros_operativos.org_id' parece llave foránea" not in reporte_sql
    assert "'registros_operativos.org_id' no tiene índice" not in reporte_sql
    # Detecta riesgos reales de migración en vivo (ALTER TYPE, DROP COLUMN, ADD NOT NULL sin DEFAULT)
    assert "[RIESGO MIGRACIÓN]" in reporte_sql
    assert "registros_operativos.obsoleto_tmp" in reporte_sql
    assert "codigo_lote NOT NULL" in reporte_sql


def test_detectar_riesgos_migracion_sql_directo():
    bloques = [
        ("001_init.sql", "CREATE TABLE nodos (id BIGINT PRIMARY KEY);", 1),
        (
            "002_peligrosa.sql",
            "ALTER TABLE nodos ADD COLUMN etiqueta VARCHAR(50) NOT NULL;\n"
            "ALTER TABLE nodos ALTER COLUMN id TYPE INT;\n"
            "DROP TABLE tabla_antigua;",
            1,
        ),
    ]
    riesgos = detectar_riesgos_migracion_sql(bloques)
    unido = "\n".join(riesgos)
    assert "nodos.etiqueta NOT NULL" in unido
    assert "cambia tipo de `nodos.id`" in unido
    assert "DROP TABLE tabla_antigua" in unido


# =============================================================================
# 2. FILTRO DETERMINISTA EN `razonar_arquitectura_profunda`
# =============================================================================
def test_filtrar_dictamen_arquitectura_profunda_poda_invenciones_y_conserva_propuestas(tmp_path: Path):
    modelo = {
        "nombre_proyecto": "SistemaControl",
        "tablas": [
            {
                "nombre": "cuentas_activas",
                "columnas": [{"nombre": "id", "tipo": "bigint", "tag": "PK"}, {"nombre": "saldo", "tipo": "numeric", "tag": ""}],
            }
        ],
        "endpoints": [{"metodo": "POST", "ruta": "/api/v1/cuentas-activas"}],
    }
    texto_ia = (
        "1. EVIDENCIA REAL Y RESTRICCIONES:\n"
        "- La tabla `cuentas_activas.saldo` registra los importes actuales.\n"
        "- Actualmente `tabla_fantasma.campo_inventado` procesa lotes en `/api/v1/ruta-falsa`.\n\n"
        "2. MATRIZ DE 3 ALTERNATIVAS:\n"
        "- Opción B: mantener `cuentas_activas` en un despliegue cohesivo.\n"
        "- Usar el módulo existente `sincronizador_inexistente` para replicar.\n"
        "- [PROPUESTA] Introducir tabla `eventos_salida` para patrón outbox transaccional.\n"
    )
    res = filtrar_dictamen_arquitectura_profunda(
        texto_ia,
        modelo,
        nombre_proyecto="SistemaControl",
        carpeta_log=tmp_path,
        fallback_determinista="FALLBACK",
    )
    assert res["uso_fallback"] is False
    assert "`cuentas_activas.saldo`" in res["texto"]
    assert "[PROPUESTA] Introducir tabla `eventos_salida`" in res["texto"]
    assert "tabla_fantasma" not in res["texto"]
    assert "/api/v1/ruta-falsa" not in res["texto"]
    assert "sincronizador_inexistente" not in res["texto"]
    assert len(res["lineas_podadas"]) == 2


def test_razonar_arquitectura_profunda_integra_filtro_anti_alucinacion(tmp_path: Path):
    (tmp_path / "gestor_base.py").write_text("def procesar():\n    return True\n", encoding="utf-8")
    (tmp_path / "esquema.sql").write_text(
        "CREATE TABLE registros_base (id BIGINT PRIMARY KEY, estado VARCHAR(20));",
        encoding="utf-8",
    )

    salida_ia_contaminada = {
        "conclusion": (
            "1. EVIDENCIA REAL Y RESTRICCIONES:\n"
            "- El módulo `gestor_base` opera sobre la tabla `registros_base.estado`.\n"
            "- La tabla actual `auditoria_fantasma.token_secreto` tiene cuello de botella.\n\n"
            "4. DICTAMEN ARQUITECTÓNICO RECOMENDADO:\n"
            "- [PROPUESTA] Añadir índice compuesto sobre `registros_base` y cola `trabajos_pendientes`."
        ),
        "modelo_usado": "deepseek-reasoner",
    }
    with patch("core.motor_llm.razonar_con_ia", return_value=salida_ia_contaminada):
        salida = razonar_arquitectura_profunda("¿Cómo escalar el procesamiento?", ruta_proyecto=str(tmp_path))

    assert "gestor_base" in salida
    assert "registros_base.estado" in salida
    assert "[PROPUESTA] Añadir índice compuesto" in salida
    assert "auditoria_fantasma" not in salida


# =============================================================================
# 3. GUARDIA CERO-EVIDENCIA Y PODA ESTRICTA AISLADAS A MODO ARQUITECTA
# =============================================================================
def test_modo_estricto_detecta_archivos_y_cifras_sin_evidencia_pero_modo_normal_no_bloquea_charla():
    msg_usr = "Analiza la arquitectura del repositorio"
    resp_memoria = "El repositorio tiene 48 archivos, 6,200 líneas y usa controlador_oculto.py."

    # En modo conversacional normal sin evidencia, solo se vigilan acciones fingidas
    normal = verificar_respuesta_contra_evidencia(resp_memoria, evidencia=[], mensaje_usuario=msg_usr, modo_estricto=False)
    assert normal["valido"] is True

    # En modo estricto (Arquitecta), citar archivos o conteos sin haber corrido herramientas falla
    estricto = verificar_respuesta_contra_evidencia(resp_memoria, evidencia=[], mensaje_usuario=msg_usr, modo_estricto=True)
    assert estricto["valido"] is False
    unido = " | ".join(estricto["hallazgos"])
    assert "controlador_oculto.py" in unido
    assert "48 archivos" in unido


def test_guardia_paso1_en_modo_arquitecta_fuerza_lectura_real_antes_de_afirmar_datos():
    agente = GabyAgent.__new__(GabyAgent)
    agente.messages = [{"role": "system", "content": "prompt"}]
    agente._capsulas_activas = {}
    agente._max_turns = 5
    agente._thinking = MagicMock()
    agente._inyectar_system_prompt = MagicMock()
    agente._recortar_historial = MagicMock()

    # Paso 1: el modelo intenta responder de memoria inventando 99 archivos y modulo_falso.py sin tool_calls.
    # Paso 2 (tras guardia): invoca auditar_arquitectura_proyecto.
    # Paso 3: responde con los datos reales (12 archivos y 340 líneas).
    secuencia_llm = [
        {
            "message": {
                "content": "El proyecto tiene 99 archivos en modulo_falso.py.",
                "tool_calls": [],
            },
            "modelo_usado": "deepseek-reasoner",
        },
        {
            "message": {
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "auditar_arquitectura_proyecto",
                            "arguments": {"ruta_proyecto": "."},
                        }
                    }
                ],
            },
            "modelo_usado": "deepseek-reasoner",
        },
        {
            "message": {
                "content": "El proyecto auditado tiene 12 archivos y 340 líneas.",
                "tool_calls": [],
            },
            "modelo_usado": "deepseek-reasoner",
        },
    ]

    with patch("core.agente.chat_con_ia", side_effect=secuencia_llm) as mock_chat, \
         patch.dict(cerebro.HERRAMIENTAS_MAP, {"auditar_arquitectura_proyecto": lambda **kw: "Escala: 12 archivos | 340 líneas."}), \
         patch.object(cerebro, "_decir"), \
         patch.object(cerebro, "_ui_mensaje") as mock_ui:
        resp_final = agente.enviar_mensaje("audita la arquitectura de este repositorio")

    assert mock_chat.call_count == 3
    assert "12 archivos" in resp_final
    assert "99 archivos" not in resp_final
    assert "modulo_falso.py" not in resp_final
    assert "AVISO DEL VERIFICADOR" not in mock_ui.call_args[0][1]


def test_poda_oraciones_no_respaldadas_elimina_dato_inventado_en_modo_arquitecta():
    evidencia = [
        {
            "herramienta": "auditar_arquitectura_proyecto",
            "argumentos": {"ruta_proyecto": "."},
            "estado": "ok",
            "resultado_completo": "Escala: 10 archivos | 500 líneas.",
            "ruta_spill": "",
            "origen": "principal",
        }
    ]
    texto_mixto = "El proyecto cuenta con 10 archivos verificados. Además contiene 8,900 líneas en nucleo_fantasma.py."
    verif = verificar_respuesta_contra_evidencia(texto_mixto, evidencia=evidencia, modo_estricto=True)
    assert verif["valido"] is False

    podado = podar_oraciones_no_respaldadas(texto_mixto, verif["hallazgos"], evidencia)
    assert "10 archivos verificados" in podado
    assert "8,900" not in podado
    assert "nucleo_fantasma.py" not in podado

    # Verificar extremo a extremo en _publicar_respuesta con _modo_arquitecta_turno = True
    agente = GabyAgent.__new__(GabyAgent)
    agente.messages = [{"role": "user", "content": "audita la arquitectura"}]
    agente._modo_arquitecta_turno = True
    agente._evidencia_turno = evidencia
    agente._resultados_turno = evidencia

    with patch("core.agente.chat_con_ia", return_value={"message": {"content": texto_mixto, "tool_calls": []}}), \
         patch.object(cerebro, "_decir"), \
         patch.object(cerebro, "_ui_mensaje") as mock_ui:
        agente._publicar_respuesta(texto_mixto)

    enviado_ui = mock_ui.call_args[0][1]
    cuerpo_sin_aviso = enviado_ui.split("⚠️ [AVISO DEL VERIFICADOR")[0]
    assert "10 archivos verificados" in cuerpo_sin_aviso
    assert "nucleo_fantasma.py" not in cuerpo_sin_aviso
    assert "8,900" not in cuerpo_sin_aviso
    assert "AVISO DEL VERIFICADOR" in enviado_ui
