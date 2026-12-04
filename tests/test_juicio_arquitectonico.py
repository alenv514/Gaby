# =============================================================================
# tests/test_juicio_arquitectonico.py — Suite del Motor de Juicio Arquitectónico
# =============================================================================
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from core.juicio_arquitectonico import (
    construir_walking_skeleton_y_fitness_functions,
    diagnosticar_drivers_faltantes,
    evaluar_localidad_cambio,
    evaluar_matriz_decision_arquitectura,
    generar_escenarios_calidad_atam,
)
from core.modelo_proyecto import cargar_modelo_proyecto, crear_modelo_vacio
from core.verificador_documentos import verificar_documento_contra_modelo
from herramientas.arquitectura import (
    generar_blueprint_arquitectura,
    gestionar_fase_proyecto_arquitectura,
    materializar_proyecto_scaffolding,
    razonar_arquitectura_profunda,
    registrar_decision_arquitectura,
)


def _crear_proyecto_con_esquema(base_dir: Path, nombre: str, prefijo: str) -> Path:
    base_dir.mkdir(parents=True, exist_ok=True)
    (base_dir / "pyproject.toml").write_text(
        f'[project]\nname = "{nombre.lower()}"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    t_maestra = f"{prefijo}_catalogos"
    t_detalle = f"{prefijo}_operaciones"
    (base_dir / f"schema_{prefijo}.sql").write_text(
        f"CREATE TABLE {t_maestra} (\n"
        f"    id BIGINT PRIMARY KEY,\n"
        f"    codigo_{prefijo} VARCHAR(30) UNIQUE NOT NULL\n"
        f");\n"
        f"CREATE TABLE {t_detalle} (\n"
        f"    id BIGINT PRIMARY KEY,\n"
        f"    catalogo_id BIGINT NOT NULL REFERENCES {t_maestra}(id) ON DELETE RESTRICT,\n"
        f"    cantidad_neta NUMERIC(10,2) NOT NULL CHECK (cantidad_neta > 0)\n"
        f");\n",
        encoding="utf-8",
    )
    (base_dir / f"openapi_{prefijo}.json").write_text(
        json.dumps({
            "openapi": "3.1.0",
            "info": {"title": nombre, "version": "1.0.0"},
            "paths": {
                f"/api/v1/{prefijo}-operaciones": {
                    "post": {
                        "requestBody": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": f"#/components/schemas/{prefijo.capitalize()}Operacion"}
                                }
                            }
                        },
                        "responses": {"201": {"description": "Creado"}},
                    }
                }
            },
            "components": {
                "schemas": {
                    f"{prefijo.capitalize()}Operacion": {
                        "type": "object",
                        "properties": {
                            "catalogo_id": {"type": "integer"},
                            "cantidad_neta": {"type": "number"},
                        },
                    }
                }
            },
        }),
        encoding="utf-8",
    )
    return base_dir


def test_matriz_multicriterio_selecciona_los_6_patrones_segun_drivers_reales(tmp_path: Path):
    """Verifica que la matriz multi-criterio elija cada uno de los 6 patrones según las restricciones reales."""
    # 1. MVC: 1 desarrollador, baja concurrencia local, CRUD simple con 2 entidades
    m_mvc = crear_modelo_vacio("PortalSimple")
    m_mvc["drivers_arquitectura"] = {
        "tamano_equipo": "1_dev",
        "escala_concurrencia": "baja_local",
        "invariantes_criticos": ["alcance_crud_simple"],
        "presupuesto_operativo": "minimo_un_proceso",
        "ejes_de_cambio": ["interfaz_presentacion"],
        "confirmado_humano": True,
    }
    ev_mvc = evaluar_matriz_decision_arquitectura(patron="auto", modelo=m_mvc, componentes="Equipos")
    assert ev_mvc["patron_elegido"] == "mvc"
    assert ev_mvc["puntajes"]["microservicios"] < 0

    # 2. Clean Architecture: operación offline + aislamiento de dominio + adaptadores externos cambiantes
    m_clean = crear_modelo_vacio("NucleoAislado")
    m_clean["drivers_arquitectura"] = {
        "tamano_equipo": "equipo_pequeno_2_5",
        "escala_concurrencia": "media_transaccional",
        "invariantes_criticos": ["aislamiento_dominio", "operacion_offline"],
        "presupuesto_operativo": "minimo_un_proceso",
        "ejes_de_cambio": ["integraciones_externas", "reglas_dominio"],
        "confirmado_humano": True,
    }
    ev_clean = evaluar_matriz_decision_arquitectura(patron="auto", modelo=m_clean, componentes="Sincronizacion, Dominio")
    assert ev_clean["patron_elegido"] == "clean_architecture"

    # 3. Event-Driven: baja latencia de eventos + crecimiento de consumidores asíncronos
    m_ev = crear_modelo_vacio("MotorEventos")
    m_ev["drivers_arquitectura"] = {
        "tamano_equipo": "equipo_pequeno_2_5",
        "escala_concurrencia": "media_transaccional",
        "invariantes_criticos": ["baja_latencia_eventos"],
        "presupuesto_operativo": "moderado_nube_administrada",
        "ejes_de_cambio": ["volumen_eventos"],
        "confirmado_humano": True,
    }
    ev_ed = evaluar_matriz_decision_arquitectura(patron="auto", modelo=m_ev, componentes="Ingesta, ConsumidorAlerta")
    assert ev_ed["patron_elegido"] == "event_driven"

    # 4. Monolito Modular: equipo pequeño/unitario + transacciones ACID fuertes entre módulos
    m_mod = crear_modelo_vacio("SistemaTransaccional")
    m_mod["drivers_arquitectura"] = {
        "tamano_equipo": "1_dev",
        "escala_concurrencia": "media_transaccional",
        "invariantes_criticos": ["transacciones_acid", "idempotencia"],
        "presupuesto_operativo": "minimo_un_proceso",
        "ejes_de_cambio": ["reglas_dominio"],
        "confirmado_humano": True,
    }
    ev_mod = evaluar_matriz_decision_arquitectura(patron="auto", modelo=m_mod, componentes="Catalogo, Despacho, Auditoria")
    assert ev_mod["patron_elegido"] == "monolito_modular"

    # 5. Microservicios: múltiples equipos + alta concurrencia distribuida + presupuesto orquestado
    m_micro = crear_modelo_vacio("PlataformaDistribuida")
    m_micro["drivers_arquitectura"] = {
        "tamano_equipo": "multi_equipo_6_mas",
        "escala_concurrencia": "alta_distribuida",
        "invariantes_criticos": ["idempotencia"],
        "presupuesto_operativo": "alto_orquestado",
        "ejes_de_cambio": ["integraciones_externas"],
        "confirmado_humano": True,
    }
    ev_micro = evaluar_matriz_decision_arquitectura(patron="auto", modelo=m_micro, componentes="Identidad, Busqueda, Despacho")
    assert ev_micro["patron_elegido"] == "microservicios"

    # 6. Monorepo con BFF: topología física apps/ + services/ en disco
    dir_mono = tmp_path / "monorepo_fisico"
    (dir_mono / "apps").mkdir(parents=True)
    (dir_mono / "services").mkdir(parents=True)
    ev_mono = evaluar_matriz_decision_arquitectura(patron="auto", carpeta=dir_mono, modelo=crear_modelo_vacio("Mono"))
    assert ev_mono["patron_elegido"] == "monorepo_microservicios_bff"

    # Advertencia explícita si 1_dev fuerza microservicios contra las restricciones
    ev_forzado = evaluar_matriz_decision_arquitectura(patron="microservicios", modelo=m_mvc, componentes="Equipos")
    assert ev_forzado["patron_elegido"] == "microservicios"
    assert "ADVERTENCIA DE TRADE-OFF ARQUITECTÓNICO" in ev_forzado["advertencia_tradeoff"]


def test_fase_0_gobernanza_drivers_y_fitness_functions_en_fase_10(tmp_path: Path):
    """Verifica Fase 0 (preguntas de descubrimiento y registrar_drivers) y Fase 10 con Fitness Functions reales."""
    proy_dir = _crear_proyecto_con_esquema(tmp_path / "proy_gob", "SistemaEquiposLab", "eq")
    (proy_dir / "servicio_eq.py").write_text("def verificar_cupo() -> bool:\n    return True\n", encoding="utf-8")

    # Iniciar sin drivers muestra descubrimiento de Fase 0
    res_ini = gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="SistemaEquiposLab",
        accion="iniciar",
        contenido="1. Ningun registro en eq_operaciones puede superar el limite autorizado.",
        ruta_destino=str(proy_dir),
    )
    assert "[OK]" in res_ini
    assert "DESCUBRIMIENTO FASE 0" in res_ini

    # Registrar drivers Fase 0
    res_drv = gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="SistemaEquiposLab",
        accion="registrar_drivers",
        contenido=(
            "Equipo: 1 solo desarrollador. Uso local con baja concurrencia. "
            "Presupuesto minimo en un solo proceso. CRUD simple. Cambian las vistas de interfaz."
        ),
        ruta_destino=str(proy_dir),
    )
    assert "[OK] Drivers arquitectónicos (Fase 0) registrados" in res_drv
    assert "`mvc`" in res_drv

    modelo = cargar_modelo_proyecto(proy_dir, actualizar_desde_disco=False)
    assert modelo["drivers_arquitectura"]["tamano_equipo"] == "1_dev"
    assert modelo["drivers_arquitectura"]["confirmado_humano"] is True
    assert 0 in modelo["fases_aprobadas"]

    res_cons = gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="SistemaEquiposLab",
        accion="consultar",
        ruta_destino=str(proy_dir),
    )
    assert "Fase 0" in res_cons
    assert "Drivers Arquitectónicos (Fase 0)" in res_cons

    res_inf = gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="SistemaEquiposLab",
        accion="generar_informe",
        ruta_destino=str(proy_dir),
    )
    assert "Fitness Function [integridad_fk_tablas]" in res_inf
    assert "Fitness Function [FF-01 Aciclicidad AST]: [OK]" in res_inf


def test_puente_razonamiento_adr_blueprint_y_verificador_capa_3(tmp_path: Path, monkeypatch):
    """Conecta razonar_arquitectura_profunda(persistir_adr=True) -> modelo_proyecto.json -> Blueprint verificado."""
    import herramientas.arquitectura as arq

    monkeypatch.setattr(arq, "_RUTA_ADRS", tmp_path / "adrs_aislados.json")
    monkeypatch.setattr(arq, "_RUTA_LECCIONES", tmp_path / "lecciones_aisladas.json")

    proy_dir = _crear_proyecto_con_esquema(tmp_path / "proy_puente", "MotorSincronia", "ms")

    with patch("core.motor_llm.razonar_con_ia") as mock_r1:
        mock_r1.return_value = {
            "razonamiento": "Evaluando aislamiento de adaptadores y reglas...",
            "conclusion": (
                "1. EVIDENCIA REAL Y RESTRICCIONES:\n"
                "   - Tablas verificadas `ms_catalogos` y `ms_operaciones`.\n"
                "2. MATRIZ DE 3 ALTERNATIVAS Y TRADE-OFFS ATAM:\n"
                "   - [PROPUESTA] Opción B con separación de puertos.\n"
                "3. PASE DE AUTO-CRÍTICA (RED TEAM CONTEXTUAL):\n"
                "   - Proteger `ms_operaciones` con transacción.\n"
                "4. DICTAMEN ARQUITECTÓNICO RECOMENDADO:\n"
                "   - [PROPUESTA] Adoptar `clean_architecture` para aislar las reglas de adaptadores externos."
            ),
            "modelo_usado": "deepseek-reasoner",
        }
        res_raz = razonar_arquitectura_profunda(
            "¿Qué patrón conviene si necesitamos aislar ms_operaciones de adaptadores externos?",
            ruta_proyecto=str(proy_dir),
            persistir_adr=True,
        )

    assert "ADR Sellado en Modelo: [ADR-001] patrón `clean_architecture`" in res_raz
    modelo_post_adr = cargar_modelo_proyecto(proy_dir, actualizar_desde_disco=False)
    assert len(modelo_post_adr["decisiones_adr"]) == 1
    assert modelo_post_adr["decisiones_adr"][0]["patron_recomendado"] == "clean_architecture"

    # Ahora generar_blueprint_arquitectura con patron='auto' hereda el ADR-001 automáticamente
    res_bp = generar_blueprint_arquitectura(
        nombre_proyecto="MotorSincronia",
        patron="auto",
        ruta_destino=str(proy_dir),
        subir_a_github=False,
    )
    assert "[OK]" in res_bp
    assert "Clean Architecture" in res_bp

    bp_txt = (proy_dir / "Blueprint_MotorSincronia.md").read_text(encoding="utf-8")
    assert "Decisión Arquitectónica Vigente (`ADR-001`)" in bp_txt
    assert "### 8.1 Trade-offs Contextuales y Gatillo de Evolución" in bp_txt
    assert "### 8.2 Escenarios de Atributos de Calidad Medibles (ATAM)" in bp_txt
    assert "### 8.3 Prueba de Localidad del Cambio (Modificabilidad)" in bp_txt
    assert "### 9.2 Walking Skeleton (Primer Flujo Vertical Crítico a Construir)" in bp_txt
    assert "### 9.3 Fitness Functions (Funciones de Aptitud Verificables)" in bp_txt
    assert "ms_operaciones" in bp_txt and "/api/v1/ms-operaciones" in bp_txt

    modelo_final = cargar_modelo_proyecto(proy_dir, actualizar_desde_disco=False)
    ok_capa3, errs_capa3, _ = verificar_documento_contra_modelo(bp_txt, modelo_final)
    assert ok_capa3, f"Errores Capa 3 en Blueprint enriquecido: {errs_capa3}"


def test_aislamiento_total_drivers_y_adrs_entre_dos_proyectos(tmp_path: Path, monkeypatch):
    """Garantiza cero contaminación de drivers o ADRs entre dos proyectos distintos."""
    import herramientas.arquitectura as arq

    monkeypatch.setattr(arq, "_RUTA_ADRS", tmp_path / "adrs_aislados.json")

    dir_alfa = _crear_proyecto_con_esquema(tmp_path / "alfa", "ProyAlfa", "pa")
    dir_beta = _crear_proyecto_con_esquema(tmp_path / "beta", "ProyBeta", "pb")

    registrar_decision_arquitectura(
        proyecto="ProyAlfa",
        titulo="Bus asíncrono Alfa",
        decision="Adoptar event_driven para pa_operaciones.",
        patron_recomendado="event_driven",
        ruta_proyecto=str(dir_alfa),
    )
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="ProyBeta",
        accion="registrar_drivers",
        contenido="1 desarrollador, baja concurrencia, CRUD simple, un solo proceso.",
        ruta_destino=str(dir_beta),
    )

    assert "[OK]" in generar_blueprint_arquitectura(nombre_proyecto="ProyAlfa", patron="auto", ruta_destino=str(dir_alfa))
    assert "[OK]" in generar_blueprint_arquitectura(nombre_proyecto="ProyBeta", patron="auto", ruta_destino=str(dir_beta))

    bp_alfa = (dir_alfa / "Blueprint_ProyAlfa.md").read_text(encoding="utf-8")
    bp_beta = (dir_beta / "Blueprint_ProyBeta.md").read_text(encoding="utf-8")

    assert "Event-Driven" in bp_alfa
    assert "MVC" in bp_beta
    assert "pa_operaciones" not in bp_beta and "Bus asíncrono Alfa" not in bp_beta
    assert "pb_operaciones" not in bp_alfa


def test_scaffolding_auto_y_fitness_functions_ejecutables_detectan_violacion_capas(tmp_path: Path):
    """Verifica que test_fitness_arquitectura.py pase en los 4 patrones y falle si se rompe una frontera."""
    # 1. Proyecto con Fase 0 que pide Clean Architecture y se materializa en la misma carpeta con patron='auto'
    dir_base = tmp_path / "espacio_auto"
    dir_proy_previo = dir_base / "nucleo_hexagonal"
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="nucleo_hexagonal",
        accion="registrar_drivers",
        contenido="Equipo pequeño 2 a 5 personas, operacion offline, aislamiento de dominio, adaptadores externos.",
        ruta_destino=str(dir_proy_previo),
    )
    res_sc = materializar_proyecto_scaffolding(
        nombre_proyecto="nucleo_hexagonal",
        patron="auto",
        ruta_destino=str(dir_base),
        componentes="ordenes",
        inicializar_git=False,
    )
    assert "[OK]" in res_sc
    assert "Patrón: clean_architecture" in res_sc
    assert (dir_proy_previo / "tests" / "test_fitness_arquitectura.py").is_file()

    # Ejecutar pytest real sobre el proyecto generado -> debe pasar smoke + fitness
    proc_ok = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=str(dir_proy_previo),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc_ok.returncode == 0, f"Falló pytest en scaffolding limpio: {proc_ok.stdout}\n{proc_ok.stderr}"

    # Introducir una violación arquitectónica real: domain importa infrastructure
    arch_dominio = dir_proy_previo / "domain" / "models.py"
    arch_dominio.write_text(
        arch_dominio.read_text(encoding="utf-8") + "\nimport infrastructure.repositories\n",
        encoding="utf-8",
    )
    proc_fail = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/test_fitness_arquitectura.py"],
        cwd=str(dir_proy_previo),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc_fail.returncode != 0
    assert "Violaciones de frontera arquitectónica" in (proc_fail.stdout + proc_fail.stderr)

    # Verificar que los otros 3 patrones también pasan sus Fitness Functions al 100%
    for pat in ("mvc", "event_driven", "monolito_modular"):
        nom_p = f"proy_{pat}"
        res_p = materializar_proyecto_scaffolding(
            nombre_proyecto=nom_p,
            patron=pat,
            ruta_destino=str(tmp_path),
            componentes="alfa, beta",
            inicializar_git=False,
        )
        assert "[OK]" in res_p
        proc_p = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=str(tmp_path / nom_p),
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert proc_p.returncode == 0, f"Falló fitness en patrón {pat}: {proc_p.stdout}\n{proc_p.stderr}"


def test_regresion_5_hallazgos_prueba_en_vivo(tmp_path: Path, monkeypatch):
    """
    Verifica los 5 hallazgos reales detectados en prueba en vivo (de forma 100% genérica):
    1. Tabla Fase 0 con cláusula negada ('Prohibido múltiples equipos') no pisa equipo_pequeno_2_5,
       y drivers_arquitectura explícito en JSON tiene prioridad sobre historial_fases['fase_0'].
    2. Extracción de reglas RN-XX bajo sub-encabezados ### en .md + aprobar_fase sin contaminar reglas + validar_consistencia.
    3. PYTHONHASHSEED corrupto en os.environ no rompe verificar_evidencia_defecto.
    4. Dictamen ADR multilínea completo + rechazo de borrador interno en inglés ('Is that inventing? Fine.').
    5. disenar_contrato_api genera /auth/login, /auth/logout, /auth/me (sin /auths/{id}) y solo lectura en reportes/bitacora.
    """
    import herramientas.arquitectura as arq
    from core.narrativa_arquitectura import parsear_escenarios_narrativa
    from herramientas.diseno_api import auditar_contrato_api, disenar_contrato_api
    from herramientas.revisor_codigo import verificar_evidencia_defecto

    monkeypatch.setattr(arq, "_RUTA_ADRS", tmp_path / "adrs_reg.json")
    monkeypatch.setattr(arq, "_RUTA_LECCIONES", tmp_path / "lec_reg.json")

    proy = tmp_path / "proy_vivo"
    proy.mkdir()

    # (2) Especificación Markdown con ## A. Reglas de Negocio y subcategorías ### + viñetas **RN-01**
    (proy / "01_reglas_negocio.md").write_text(
        "# Especificación Formal\n\n"
        "## A. Reglas de Negocio numeradas\n\n"
        "### Control de Unidades\n"
        "- **RN-01** Toda unidad en `unidades` posee `codigo_serie` único e inmutable (`/api/v1/unidades`).\n"
        "- **RN-02** Todo movimiento en `despachos` exige referencia activa hacia `unidades` (`/api/v1/despachos`).\n\n"
        "### Auditoría\n"
        "- **RN-03** La tabla `bitacora_eventos` es inmutable (`/api/v1/bitacora`).\n",
        encoding="utf-8",
    )
    (proy / "schema_vivo.sql").write_text(
        "CREATE TABLE unidades (id BIGINT PRIMARY KEY, codigo_serie VARCHAR(40) UNIQUE NOT NULL);\n"
        "CREATE TABLE despachos (id BIGINT PRIMARY KEY, unidad_id BIGINT NOT NULL REFERENCES unidades(id) ON DELETE RESTRICT);\n"
        "CREATE TABLE bitacora_eventos (id BIGINT PRIMARY KEY, accion VARCHAR(40) NOT NULL);\n",
        encoding="utf-8",
    )

    # (1) Tabla Fase 0 con negación explícita 'Prohibido repartir servicios entre múltiples equipos'
    tabla_f0 = (
        "| Driver | Restricción | Consecuencia |\n"
        "|---|---|---|\n"
        "| Equipo | Equipo pequeño de 3 desarrolladores | Prohibido repartir servicios entre múltiples equipos; un solo artefacto. |\n"
        "| Concurrencia | Concurrencia media transaccional | Control por fila. |\n"
        "| Presupuesto | Un solo proceso en servidor local | Descartado clúster distribuido. |\n"
        "| Invariantes | Transacciones ACID e idempotencia con operación offline | Sincronización posterior. |\n"
        "| Ejes de cambio | Reglas de negocio y adaptadores externos | Puertos explícitos. |\n"
    )
    res_f0 = gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="ProyVivo",
        accion="registrar_drivers",
        contenido=tabla_f0,
        ruta_destino=str(proy),
    )
    assert "[OK]" in res_f0
    mod_1 = cargar_modelo_proyecto(proy, actualizar_desde_disco=False)
    assert mod_1["drivers_arquitectura"]["tamano_equipo"] == "equipo_pequeno_2_5"
    assert "reglas_dominio" in mod_1["drivers_arquitectura"]["ejes_de_cambio"]

    # Si se ajusta manualmente drivers_arquitectura en modelo_proyecto.json, reconstruir no lo sobrescribe
    raw_mod = json.loads((proy / "modelo_proyecto.json").read_text(encoding="utf-8"))
    raw_mod["drivers_arquitectura"]["tamano_equipo"] = "1_dev"
    (proy / "modelo_proyecto.json").write_text(json.dumps(raw_mod, indent=2), encoding="utf-8")

    # Aprobar fase 1 con nota corta meta NO contamina reglas_negocio y conserva las 3 RN del .md
    gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="ProyVivo",
        accion="aprobar_fase",
        fase=1,
        contenido="Fase 1 APROBADA sin cambios.",
        ruta_destino=str(proy),
    )
    mod_2 = cargar_modelo_proyecto(proy, actualizar_desde_disco=True)
    assert mod_2["drivers_arquitectura"]["tamano_equipo"] == "1_dev"
    assert len(mod_2["reglas_negocio"]) == 3
    assert all("RN-0" in r for r in mod_2["reglas_negocio"])

    # (5) Contrato API sin /auths/{id} ni DELETE en bitacora/reportes, con puntaje 100/100
    res_api = disenar_contrato_api(
        nombre_api="ProyVivo",
        recursos="auth, unidades, despachos, bitacora, reportes",
        ruta_destino=str(proy),
    )
    assert "[OK]" in res_api
    oa = json.loads((proy / "openapi_proyvivo.json").read_text(encoding="utf-8"))
    assert "/api/v1/auth/login" in oa["paths"]
    assert "/api/v1/auth/logout" in oa["paths"]
    assert "/api/v1/auth/me" in oa["paths"]
    assert "/api/v1/auths" not in oa["paths"]
    assert "delete" not in oa["paths"]["/api/v1/bitacora"]
    assert "delete" not in oa["paths"]["/api/v1/reportes"]
    assert "100/100 (EXCELENTE)" in auditar_contrato_api(str(proy / "openapi_proyvivo.json"))

    # Validar consistencia cruzada refrescando desde disco -> las 3 RN encuentran su tabla y endpoint
    res_cons = gestionar_fase_proyecto_arquitectura(
        nombre_proyecto="ProyVivo",
        accion="validar_consistencia",
        ruta_destino=str(proy),
    )
    assert "[OK] Consistencia completa verificada" in res_cons

    # (4) Dictamen ADR multilínea completo + filtro de monólogo en inglés
    borrador_sucio = (
        "- [PROPUESTA] Idempotency gap: Wait endpoints only auth? Is that inventing? It's proposing. Fine.\n"
        "- [PROPUESTA] Colisión concurrente en `despachos.unidad_id` sobre `POST /api/v1/despachos`. Mitigación: índice único parcial y respuesta HTTP 409.\n"
    )
    limpios = parsear_escenarios_narrativa(borrador_sucio)
    assert len(limpios) == 1
    assert "despachos.unidad_id" in limpios[0]

    with patch("core.motor_llm.razonar_con_ia") as mock_r1:
        mock_r1.return_value = {
            "razonamiento": "ok",
            "conclusion": (
                "1. EVIDENCIA REAL Y RESTRICCIONES:\n"
                "   - Regla `RN-01` sobre `codigo_serie` en `unidades` y `despachos`.\n"
                "2. MATRIZ DE 3 ALTERNATIVAS Y TRADE-OFFS ATAM:\n"
                "   - Opción A MVC descartada; Opción B Monolito Modular óptima.\n"
                "3. PASE DE AUTO-CRÍTICA (RED TEAM CONTEXTUAL):\n"
                "   - Evitar doble asignación en `despachos`.\n"
                "4. DICTAMEN ARQUITECTÓNICO RECOMENDADO:\n"
                "   - [PROPUESTA] Adoptar `monolito_modular` en un único proceso.\n"
                "   - [PROPUESTA] Garantizar exclusividad mediante índice único parcial en `despachos` sin extensiones externas."
            ),
            "modelo_usado": "deepseek-reasoner",
        }
        razonar_arquitectura_profunda(
            "Definir arquitectura para unidades y despachos",
            ruta_proyecto=str(proy),
            persistir_adr=True,
        )

    mod_3 = cargar_modelo_proyecto(proy, actualizar_desde_disco=False)
    adr_dec = mod_3["decisiones_adr"][-1]["decision"]
    assert "Adoptar `monolito_modular`" in adr_dec
    assert "índice único parcial" in adr_dec

    # ATAM-01 prioriza endpoint de dominio (no /auth/login)
    esc_atam = generar_escenarios_calidad_atam(mod_3, "monolito_modular")
    assert "/auth/" not in esc_atam[0]["estimulo"]

    # (3) Subproceso pytest funciona incluso si PYTHONHASHSEED está corrupto en os.environ
    dir_sc_parent = tmp_path / "sc_hash"
    materializar_proyecto_scaffolding(
        nombre_proyecto="demo_hash",
        patron="monolito_modular",
        ruta_destino=str(dir_sc_parent),
        componentes="unidades, despachos",
        inicializar_git=False,
    )
    monkeypatch.setenv("PYTHONHASHSEED", "99999999999999999999")
    recibo = verificar_evidencia_defecto(ruta_proyecto=str(dir_sc_parent / "demo_hash"))
    assert "[PASÓ / VERIFICADO]" in recibo
