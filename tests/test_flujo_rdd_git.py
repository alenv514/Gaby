# =============================================================================
# tests/test_flujo_rdd_git.py — Pruebas para Suite de Skills Senior (RDD, PRs, Triaje y Políglota)
# =============================================================================
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest

from herramientas.arquitectura import (
    auditar_arquitectura_proyecto,
    generar_hoja_ruta_refactor,
)
from herramientas.github_service import (
    preparar_rama_trabajo,
    commitear_unidad_trabajo,
    crear_pull_request_github,
    planificar_prs_encadenados,
)
from herramientas.revisor_codigo import (
    diagnosticar_error_codigo,
    verificar_evidencia_defecto,
    triaje_sistemico_issues,
    obtener_ultimo_recibo_rdd,
)
from herramientas import HERRAMIENTAS_MAP, DEFINICION_HERRAMIENTAS


class TestPrepararRamaTrabajo:
    """Pruebas del gestor de ramas de trabajo aisladas (branch-pr)."""

    def test_directorio_sin_git_retorna_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = preparar_rama_trabajo("refactor/seguridad", ruta_proyecto=tmpdir)
            assert "[ERROR]" in res
            assert "no es un repositorio Git" in res

    def test_creacion_y_cambio_de_rama_aislada(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            kw = {"cwd": tmpdir, "capture_output": True, "text": True, "check": True}
            subprocess.run(["git", "init"], **kw)
            subprocess.run(["git", "config", "user.name", "Test User"], **kw)
            subprocess.run(["git", "config", "user.email", "test@example.com"], **kw)
            (p / "README.md").write_text("# Repo Demo\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], **kw)
            subprocess.run(["git", "commit", "-m", "init: commit inicial"], **kw)

            # 1. Crear rama nueva
            res1 = preparar_rama_trabajo("refactor/seguridad", ruta_proyecto=tmpdir)
            assert "[OK] Rama aislada creada y activada" in res1
            assert "refactor/seguridad" in res1

            # Verificar que Git esté en esa rama
            rama_act = subprocess.run(["git", "branch", "--show-current"], **kw).stdout.strip()
            assert rama_act in ("refactor-seguridad", "refactor/seguridad")

            # 2. Si ya estamos en la rama, no falla y lo confirma
            res2 = preparar_rama_trabajo("refactor/seguridad", ruta_proyecto=tmpdir)
            assert "[OK] Ya te encuentras en la rama de trabajo aislada" in res2


class TestCommitearUnidadTrabajo:
    """Pruebas para commits atómicos por unidad de trabajo (work-unit-commits)."""

    def test_commit_atomico_solo_incluye_archivos_especificados(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            kw = {"cwd": tmpdir, "capture_output": True, "text": True, "check": True}
            subprocess.run(["git", "init"], **kw)
            subprocess.run(["git", "config", "user.name", "Test User"], **kw)
            subprocess.run(["git", "config", "user.email", "test@example.com"], **kw)
            (p / "base.txt").write_text("base\n", encoding="utf-8")
            subprocess.run(["git", "add", "base.txt"], **kw)
            subprocess.run(["git", "commit", "-m", "chore: base"], **kw)

            # Creamos 2 archivos modificados
            (p / "seguridad.cs").write_text("// correccion de seguridad\n", encoding="utf-8")
            (p / "otro_archivo.txt").write_text("cambio sucio no relacionado\n", encoding="utf-8")

            # Commiteamos SOLO seguridad.cs
            res = commitear_unidad_trabajo(
                archivos=["seguridad.cs"],
                tipo_commit="sec",
                mensaje="eliminar credenciales de appsettings",
                ruta_proyecto=tmpdir,
            )

            assert "[OK] Commit atómico registrado con éxito" in res
            assert "sec: eliminar credenciales de appsettings" in res

            # Verificar el working tree: otro_archivo.txt debe permanecer sin commitear (untracked)
            status = subprocess.run(["git", "status", "--porcelain"], **kw).stdout
            assert "?? otro_archivo.txt" in status
            assert "seguridad.cs" not in status

    def test_commit_sin_cambios_informa_limpio(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            kw = {"cwd": tmpdir, "capture_output": True, "text": True, "check": True}
            subprocess.run(["git", "init"], **kw)
            subprocess.run(["git", "config", "user.name", "Test User"], **kw)
            subprocess.run(["git", "config", "user.email", "test@example.com"], **kw)
            (p / "archivo.txt").write_text("contenido\n", encoding="utf-8")
            subprocess.run(["git", "add", "archivo.txt"], **kw)
            subprocess.run(["git", "commit", "-m", "init"], **kw)

            res = commitear_unidad_trabajo(
                archivos="archivo.txt",
                tipo_commit="fix",
                mensaje="cambio redundante",
                ruta_proyecto=tmpdir,
            )
            assert "[INFO]" in res
            assert "Ninguno de los archivos especificados" in res


class TestDiagnosticoPoliglotaYTransporteRDD:
    """Pruebas para diagnóstico multilingüe (C#, Java, PHP) y transporte de recibos RDD."""

    def test_diagnostico_causa_raiz_csharp_blazor(self):
        traceback_csharp = (
            "System.NullReferenceException: Object reference not set to an instance of an object.\n"
            "   at Blazor.Pages.Sales.SaveDraft() in C:\\Proyectos\\PuntoVenta\\Blazor\\Pages\\Sales.razor:line 1808\n"
            "   at Microsoft.AspNetCore.Components.ComponentBase.CallStateHasChangedOnAsyncCompletion()"
        )
        res = diagnosticar_error_codigo(traceback_csharp)
        assert "[DIAGNÓSTICO DE ERROR TÉCNICO]" in res
        assert "NullReferenceException" in res
        assert "Línea 1808" in res

    def test_diagnostico_causa_raiz_java_y_php(self):
        tb_java = (
            "java.lang.NullPointerException: Cannot invoke \"Servicio.procesar()\" because \"this.servicio\" is null\n"
            "    at com.empresa.app.CursoController.inscribir(CursoController.java:42)"
        )
        res_java = diagnosticar_error_codigo(tb_java)
        assert "NullPointerException" in res_java
        assert "CursoController.java" in res_java
        assert "Línea 42" in res_java

        tb_php = "Fatal error: Uncaught PDOException: SQLSTATE[42S02]: Base table not found in C:\\xampp\\htdocs\\models\\database.php on line 19"
        res_php = diagnosticar_error_codigo(tb_php)
        assert "PDOException" in res_php
        assert "Línea 19" in res_php

    def test_verificar_evidencia_rdd_y_transporte_memoria(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res_exito = verificar_evidencia_defecto(
                comando_test='python -c "print(\'2 passed\'); exit(0)"',
                ruta_proyecto=tmpdir,
            )
            assert "RECIBO DE EVIDENCIA RDD" in res_exito
            assert "[PASÓ / VERIFICADO]" in res_exito

            recibo = obtener_ultimo_recibo_rdd(tmpdir)
            assert recibo is not None
            assert recibo["exito"] is True
            assert "2 passed" in recibo["evidencia"]

            res_fallo = verificar_evidencia_defecto(
                comando_test='python -c "print(\'AssertionError: Expected 5 but got 1\'); exit(1)"',
                ruta_proyecto=tmpdir,
            )
            assert "[FALLÓ / REGRESIÓN]" in res_fallo


class TestMotorPoliglotaPHPJava:
    """Verifica que PHP y Java generen auditorías y hojas de ruta específicas sin alucinar .NET ni incluir librerías de terceros."""

    def test_hoja_ruta_php_excluye_fpdf_easyui_y_detecta_sqli(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            (p / "index.php").write_text("<?php require 'controllers/controller.php'; ?>\n", encoding="utf-8")
            (p / "models").mkdir()
            (p / "models" / "database.php").write_text(
                "<?php\n$pdo = new PDO('mysql:host=localhost;dbname=acad', 'root', 'secreto123');\n",
                encoding="utf-8",
            )
            (p / "models" / "agregar_estudiante.php").write_text(
                "<?php\n$sql = \"SELECT * FROM estudiantes WHERE id = \" . $_GET['id'];\n",
                encoding="utf-8",
            )
            # Simular librerías de terceros enormes (EasyUI y FPDF) que DEBEN ser ignoradas
            (p / "assets" / "jquery").mkdir(parents=True)
            (p / "assets" / "jquery" / "jquery.easyui.min.js").write_text("// line\n" * 4000, encoding="utf-8")
            (p / "assets" / "fpdf186").mkdir(parents=True)
            (p / "assets" / "fpdf186" / "fpdf.php").write_text("<?php\n" + "// line\n" * 2000, encoding="utf-8")

            res = generar_hoja_ruta_refactor(ruta_proyecto=tmpdir, subir_a_github=False)
            assert "[OK]" in res
            assert "Estrategia de Refactorización PHP / MVC" in res

            plan_md = (p / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")
            assert "PDO" in plan_md
            assert "fpdf.php" not in plan_md
            assert "easyui" not in plan_md
            assert "Sales.razor" not in plan_md
            assert "dotnet user-secrets" not in plan_md
            assert "agregar_estudiante.php" in plan_md

    def test_hoja_ruta_java_detecta_sqli_y_maven(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            (p / "pom.xml").write_text("<project></project>\n", encoding="utf-8")
            src = p / "src" / "main" / "java" / "com" / "demo"
            src.mkdir(parents=True)
            (src / "AlumnoController.java").write_text(
                'package com.demo;\n'
                '@RestController\n'
                'public class AlumnoController {\n'
                '    public void buscar(String id) {\n'
                '        stmt.executeQuery("SELECT * FROM alumnos WHERE id = " + id);\n'
                '    }\n'
                '}\n',
                encoding="utf-8",
            )
            res = generar_hoja_ruta_refactor(ruta_proyecto=tmpdir, subir_a_github=False)
            assert "[OK]" in res
            assert "Java" in res
            plan_md = (p / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")
            assert "PreparedStatement" in plan_md
            assert "mvn test" in plan_md


class TestTriajeYPRsConGates:
    """Pruebas para triaje_sistemico_issues, planificar_prs_encadenados y crear_pull_request_github."""

    def test_triaje_sistemico_detecta_alcance_y_gate_humano(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            (p / "models").mkdir()
            (p / "models" / "a.php").write_text("<?php // script a\n", encoding="utf-8")
            (p / "models" / "b.php").write_text("<?php // script b\n", encoding="utf-8")

            res = triaje_sistemico_issues(
                "Los modelos en models/ son scripts procedurales sueltos y requieren migrar esquema y contrato a clases POO",
                ruta_proyecto=tmpdir,
            )
            assert "[TRIAJE SISTÉMICO Y RESOLUCIÓN DE CAUSA RAÍZ]" in res
            assert "SISTÉMICO / ARQUITECTÓNICO" in res
            assert "[REQUIERE AUTORIZACIÓN HUMANA]" in res

    def test_planificar_prs_encadenados(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = planificar_prs_encadenados("Refactorizar capa de modelos y seguridad SQL", ruta_proyecto=tmpdir)
            assert "[PLAN DE PULL REQUESTS ENCADENADOS (CHAINED-PR / STACKED PRs)]" in res
            assert "chain/01-seguridad-config" in res
            assert "chain/02-modelos-datos" in res

    @patch("herramientas.github_service._obtener_credenciales_github", return_value=("ghp_fake_token_123456", "alenv514"))
    @patch("herramientas.github_service.requests.post")
    def test_crear_pull_request_github_incluye_gates_y_recibo_rdd(self, mock_post, _mock_creds):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            kw = {"cwd": tmpdir, "capture_output": True, "text": True, "check": True}
            subprocess.run(["git", "init"], **kw)
            subprocess.run(["git", "config", "user.name", "Test"], **kw)
            subprocess.run(["git", "config", "user.email", "test@test.com"], **kw)
            (p / "app.py").write_text("print('ok')\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], **kw)
            subprocess.run(["git", "commit", "-m", "feat: base"], **kw)
            subprocess.run(["git", "checkout", "-b", "fix/seguridad"], **kw)

            # Generar recibo RDD previo
            verificar_evidencia_defecto(comando_test='python -c "print(\'5 passed\'); exit(0)"', ruta_proyecto=tmpdir)

            mock_resp = MagicMock()
            mock_resp.status_code = 201
            mock_resp.json.return_value = {
                "number": 12,
                "title": "fix(sec): parametrizar consultas",
                "html_url": "https://github.com/alenv514/demo/pull/12",
            }
            mock_post.return_value = mock_resp

            res = crear_pull_request_github(
                titulo="fix(sec): parametrizar consultas",
                rama_destino="master",
                resumen_causa_raiz="Se reemplazó concatenación directa por sentencias preparadas.",
                ruta_proyecto=tmpdir,
            )
            assert "[OK] Pull Request #12 creado exitosamente" in res
            body_enviado = mock_post.call_args.kwargs["json"]["body"]
            assert "Gate 1: Resumen Ejecutivo y Causa Raíz" in body_enviado
            assert "Gate 2: Evidencia de Pruebas RDD" in body_enviado
            assert "[PASÓ / VERIFICADO]" in body_enviado
            assert "Gate 4: Plan de Rollback" in body_enviado


class TestRegistroHerramientasFlujoRDD:
    """Verifica que todas las herramientas de la suite estén en el catálogo global."""

    def test_herramientas_registradas_en_mapa_y_schemas(self):
        esperadas = {
            "preparar_rama_trabajo",
            "commitear_unidad_trabajo",
            "verificar_evidencia_defecto",
            "triaje_sistemico_issues",
            "crear_pull_request_github",
            "planificar_prs_encadenados",
        }
        assert esperadas.issubset(set(HERRAMIENTAS_MAP.keys()))
        nombres_schemas = {s["function"]["name"] for s in DEFINICION_HERRAMIENTAS}
        assert esperadas.issubset(nombres_schemas)


class TestRazonamientoProfundoYReactMultipaso:
    """Pruebas para razonar_arquitectura_profunda, Red Team Gate, lecciones aprendidas y ReAct multi-paso."""

    def test_red_team_gate_limpia_contaminacion_de_stack(self):
        from herramientas.arquitectura import _validar_coherencia_documento_arquitectura

        borrador_contaminado = (
            "# Plan PHP\n"
            "Usar Prisma ORM con ADO.NET e ILogger.\n"
        )
        sin_hechos, corr_vacia = _validar_coherencia_documento_arquitectura(borrador_contaminado, "PHP / MVC")
        assert corr_vacia == []
        assert "[AUTO-CRÍTICA ARQUITECTÓNICA SUPERADA" not in sin_hechos

        hechos_php = {
            "tiene_manifiesto": True,
            "stack_verificado": "PHP / PDO",
            "dependencias_reales": ["pdo"],
            "dependencias_ausentes": ["Prisma ORM", "ADO.NET", "ILogger"],
        }
        limpio, correcciones = _validar_coherencia_documento_arquitectura(
            borrador_contaminado, "PHP / PDO", hechos=hechos_php
        )
        assert len(correcciones) == 3
        assert "Prisma ORM" not in limpio
        assert "ADO.NET" not in limpio
        assert "ILogger" not in limpio

    def test_registrar_leccion_y_razonar_arquitectura_profunda(self, tmp_path, monkeypatch):
        import herramientas.arquitectura as arq
        monkeypatch.setattr(arq, "_RUTA_LECCIONES", tmp_path / "lecciones_test.json")

        res_lec = arq.registrar_leccion_arquitectura(
            titulo="Separar modelos de vistas en PHP",
            error_evitado="Llamar scripts SQL desde vistas HTML",
            regla_aprendida="Usar siempre clases Modelo con PDO::prepare",
            stack="php",
        )
        assert "[OK] Lección arquitectónica" in res_lec

        (tmp_path / "index.php").write_text("<?php echo 'ok'; ?>\n", encoding="utf-8")
        with patch("core.motor_llm.razonar_con_ia") as mock_r1:
            mock_r1.return_value = {
                "razonamiento": "Evaluando acoplamiento y seguridad PDO...",
                "conclusion": "1. EVIDENCIA: Proyecto PHP.\n4. DICTAMEN: Usar Front Controller y Modelos POO.",
                "modelo_usado": "deepseek-reasoner",
            }
            res_raz = arq.razonar_arquitectura_profunda(
                "¿Cómo desacoplar los scripts sueltos de models/ sin romper las vistas actuales?",
                ruta_proyecto=str(tmp_path),
            )
            assert "[RAZONAMIENTO ARQUITECTÓNICO PROFUNDO — PRIMEROS PRINCIPIOS]" in res_raz
            assert "deepseek-reasoner" in res_raz
            assert "DICTAMEN: Usar Front Controller" in res_raz

    def test_react_multipaso_encadena_herramientas_en_modo_arquitecta(self):
        from core.agente import GabyAgent

        agente = GabyAgent.__new__(GabyAgent)
        agente.model = "test"
        agente.messages = [{"role": "system", "content": "Eres Gaby."}]
        agente._capsulas_activas = {}
        agente._max_turns = 10

        respuestas_llm = [
            # Paso 1: Gaby decide primero consultar estado git
            {
                "message": {
                    "content": "",
                    "tool_calls": [{"function": {"name": "estado_git_proyectos", "arguments": {"ruta_proyecto": "."}}}],
                }
            },
            # Paso 2: Tras ver el resultado, encadena una segunda herramienta (consultar plantillas)
            {
                "message": {
                    "content": "",
                    "tool_calls": [{"function": {"name": "consultar_plantillas_arquitectura", "arguments": {}}}],
                }
            },
            # Paso 3: Ya tiene toda la evidencia y emite su síntesis final
            {
                "message": {
                    "content": "Alen, ya revisé el repositorio y las plantillas; te recomiendo Monolito Modular.",
                    "tool_calls": [],
                }
            },
        ]

        with patch("core.agente.chat_con_ia", side_effect=respuestas_llm) as mock_chat, \
             patch.object(agente, "_emitir_voz") as mock_voz, \
             patch.object(agente, "_emitir_ui_mensaje"):
            agente.enviar_mensaje("Audita la arquitectura del repositorio y dime qué plantilla usar")
            assert mock_chat.call_count == 3
            mock_voz.assert_called_once()
            assert "Monolito Modular" in mock_voz.call_args[0][0]

    def test_conmutacion_automatica_chat_vs_reasoner_segun_contexto(self):
        from core.agente import GabyAgent

        agente = GabyAgent.__new__(GabyAgent)
        agente.model = "test"
        agente.messages = [{"role": "system", "content": "Eres Gaby."}]
        agente._capsulas_activas = {}
        agente._max_turns = 10

        with patch("core.agente.chat_con_ia", return_value={"message": {"content": "El clima está soleado, Alen.", "tool_calls": []}}) as mock_chat, \
             patch.object(agente, "_emitir_voz"), \
             patch.object(agente, "_emitir_ui_mensaje"):
            # 1. Charla de clima / Spotify -> usar_reasoner=False (deepseek-chat)
            agente.enviar_mensaje("Hola Gaby, ¿cómo está el clima hoy?")
            assert mock_chat.call_args.kwargs["usar_reasoner"] is False

            # 2. Tema de arquitectura -> usar_reasoner=True (deepseek-reasoner)
            agente.enviar_mensaje("Gaby, revisemos la arquitectura y el código de mi proyecto")
            assert mock_chat.call_args.kwargs["usar_reasoner"] is True

    def test_pilar1_dependencias_manifiesto_y_grafo_poliglota(self, tmp_path):
        from herramientas.arquitectura import _analizar_metricas_completas_proyecto

        # Crear composer.json y archivos PHP acoplados a conexion.php
        (tmp_path / "composer.json").write_text(
            '{"require": {"php": "^8.1", "firebase/php-jwt": "^6.0", "vlucas/phpdotenv": "^5.5"}}',
            encoding="utf-8",
        )
        (tmp_path / "conexion.php").write_text("<?php $pdo = null; ?>\n", encoding="utf-8")
        (tmp_path / "guardar.php").write_text("<?php require_once 'conexion.php'; ?>\n", encoding="utf-8")
        (tmp_path / "editar.php").write_text("<?php include 'conexion.php'; ?>\n", encoding="utf-8")

        datos = _analizar_metricas_completas_proyecto(tmp_path)
        m = datos["m"]
        assert any("composer:firebase/php-jwt" in d for d in m["dependencias_manifiesto"])
        assert any("conexion (2 conexiones en grafo)" in h for h in m["hotspots_acoplamiento"])

    def test_pilar4_verificar_sintaxis_y_linter_y_fallback_rdd(self, tmp_path):
        from herramientas.revisor_codigo import (
            verificar_sintaxis_y_linter,
            verificar_evidencia_defecto,
            obtener_ultimo_recibo_rdd,
        )

        # 1. Código PHP limpio -> pasa sintaxis y fallback de verificar_evidencia_defecto emite recibo RDD
        archivo_ok = tmp_path / "Controlador.php"
        archivo_ok.write_text(
            "<?php\nclass Controlador {\n    public function index() {\n        return true;\n    }\n}\n",
            encoding="utf-8",
        )
        res_ok = verificar_sintaxis_y_linter(str(tmp_path))
        assert "[SINTAXIS Y LINTER OK]" in res_ok

        # Fallback automático en proyecto sin PHPUnit
        res_ev = verificar_evidencia_defecto(ruta_proyecto=str(tmp_path))
        assert "[SINTAXIS Y LINTER OK]" in res_ev
        recibo = obtener_ultimo_recibo_rdd(str(tmp_path))
        assert recibo is not None
        assert recibo["exito"] is True

        # 2. Código PHP con llave sin cerrar -> detecta error de sintaxis estructural
        archivo_roto = tmp_path / "Roto.php"
        archivo_roto.write_text(
            "<?php\nfunction roto() {\n    if (true) {\n        echo 'falta cerrar llave';\n}\n",
            encoding="utf-8",
        )
        res_fail = verificar_sintaxis_y_linter(str(tmp_path), archivo_especifico="Roto.php")
        assert "[ERROR DE SINTAXIS DETECTADO]" in res_fail
        assert "Roto.php" in res_fail

    def test_motor_universal_golang_y_lenguaje_arbitrario(self, tmp_path):
        from herramientas.arquitectura import (
            auditar_arquitectura_proyecto,
            generar_hoja_ruta_refactor,
            generar_blueprint_arquitectura,
        )
        from herramientas.revisor_codigo import verificar_sintaxis_y_linter

        # 1. Crear proyecto en Go (Golang) con go.mod, main.go y handler.go
        dir_go = tmp_path / "servicio-pagos-go"
        dir_go.mkdir()
        (dir_go / "go.mod").write_text(
            "module github.com/alen/pagos\n\ngo 1.22\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.9.1\n\tgorm.io/gorm v1.25.7\n)\n",
            encoding="utf-8",
        )
        (dir_go / "main.go").write_text(
            'package main\nimport "github.com/alen/pagos/handler"\nfunc main() {\n\t_ = handler.Iniciar()\n}\n',
            encoding="utf-8",
        )
        (dir_go / "handler.go").write_text(
            'package handler\nimport "fmt"\nfunc Iniciar() error {\n\tq := fmt.Sprintf("SELECT * FROM pagos WHERE id = %s", "1")\n\t_ = q\n\treturn nil\n}\n',
            encoding="utf-8",
        )

        rep_aud = auditar_arquitectura_proyecto(str(dir_go))
        assert "Go (Golang)" in rep_aud or "Go (2 archivos)" in rep_aud
        assert "go:github.com/gin-gonic/gin" in rep_aud

        res_plan = generar_hoja_ruta_refactor(str(dir_go), subir_a_github=False)
        assert "[OK]" in res_plan
        md_go = (dir_go / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")
        assert "Go (Golang)" in md_go
        assert "go test ./..." in md_go
        assert "pytest" not in md_go
        assert "FastAPI" not in md_go

        res_bp = generar_blueprint_arquitectura(
            nombre_proyecto="servicio-pagos-go",
            componentes="Handler, Main",
            ruta_destino=str(dir_go),
            subir_a_github=False,
        )
        assert "Go (Golang)" in res_bp
        bp_text = (dir_go / "Blueprint_servicio-pagos-go.md").read_text(encoding="utf-8")
        assert "Handler" in bp_text
        assert "pytest" not in bp_text

        # Linter Go detecta `_ = handler.Iniciar()` y `fmt.Sprintf("SELECT ...")`
        res_lint_go = verificar_sintaxis_y_linter(str(dir_go))
        assert "Error de Go ignorado silenciosamente" in res_lint_go
        assert "Riesgo SQL Injection en Go por `fmt.Sprintf`" in res_lint_go

        # 2. Proyecto en C++ (sin plantilla fija previa) -> infiere C++ dinámicamente sin caer en Python/pytest
        dir_cpp = tmp_path / "motor-fisico-cpp"
        (dir_cpp / "engine").mkdir(parents=True)
        (dir_cpp / "engine" / "core.cpp").write_text("#include <iostream>\nint main() { return 0; }\n", encoding="utf-8")
        generar_hoja_ruta_refactor(str(dir_cpp), subir_a_github=False)
        md_cpp = (dir_cpp / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")
        assert "C++" in md_cpp
        assert "pytest" not in md_cpp

        # 3. Proyecto Java con jquery-3.6.0.js suelto (sin .min.js) y bundle /*! MIT License */ en webapp/js/
        dir_java_mix = tmp_path / "java-webapp-jquery"
        (dir_java_mix / "src" / "main" / "java").mkdir(parents=True)
        (dir_java_mix / "src" / "main" / "webapp" / "js").mkdir(parents=True)
        (dir_java_mix / "src" / "main" / "java" / "App.java").write_text("public class App {}\n", encoding="utf-8")
        (dir_java_mix / "src" / "main" / "webapp" / "js" / "jquery-3.6.0.js").write_text("// jQuery\n" * 950, encoding="utf-8")
        (dir_java_mix / "src" / "main" / "webapp" / "js" / "custom-vendor-lib.js").write_text(
            "/*! CustomWidget v2.0 | (c) 2025 MIT License */\n" + ("var a = 1;\n" * 900),
            encoding="utf-8",
        )
        generar_hoja_ruta_refactor(str(dir_java_mix), subir_a_github=False)
        md_java_mix = (dir_java_mix / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")
        assert "jquery-3.6.0.js" not in md_java_mix
        assert "custom-vendor-lib.js" not in md_java_mix

    def test_facturas_sri_excluye_xsd_autogenerado_y_detecta_tls_semaphore_stampede_y_fases_coherentes(self, tmp_path):
        """Verifica los 3 puntos reales de FacturasSRI:
        1) Ignora archivos con <auto-generated> / XmlSchemaClassGenerator (Factura.cs, NotaCredito.cs).
        2) Detecta bypass TLS (ServerCertificateCustomValidationCallback => true), SemaphoreSlim(1, 1) estático,
           Cache Stampede en GetOrSetAsync y sobre-inyección de dependencias en constructores (>=7 deps).
        3) La Sección 2 (Fases) es 100% coherente con la Sección 1 (no ordena git rm --cached obj/ bin/ si Git está limpio
           y cita los archivos reales detectados).
        """
        dir_sri = tmp_path / "FacturasSRI"
        dir_sri.mkdir(parents=True)
        (dir_sri / "FacturasSRI.sln").write_text("\n", encoding="utf-8")

        # 1. Archivos autogenerados por XSD (>2500 líneas) -> DEBEN ser ignorados
        (dir_sri / "Factura.cs").write_text(
            "//------------------------------------------------------------------------------\n"
            "// <auto-generated>\n"
            "//     This code was generated by a tool (XmlSchemaClassGenerator).\n"
            "// </auto-generated>\n"
            "//------------------------------------------------------------------------------\n"
            + ("public class FacturaLinea {}\n" * 1200),
            encoding="utf-8",
        )
        (dir_sri / "NotaCredito.cs").write_text(
            "// <auto-generated />\n[GeneratedCodeAttribute(\"XmlSchemaClassGenerator\", \"2.0\")]\n"
            + ("public class NotaLinea {}\n" * 1000),
            encoding="utf-8",
        )

        # 2. Program.cs con bypass TLS global
        (dir_sri / "Program.cs").write_text(
            "using System.Net.Http;\n"
            "var handler = new HttpClientHandler();\n"
            "handler.ServerCertificateCustomValidationCallback = (sender, cert, chain, sslPolicyErrors) => true;\n",
            encoding="utf-8",
        )

        # 3. InvoiceService.cs (God Service >800 líneas, 8 deps en constructor, SemaphoreSlim(1, 1) estático y catch null)
        (dir_sri / "InvoiceService.cs").write_text(
            "using System.Threading;\n"
            "public class InvoiceService {\n"
            "    private static readonly SemaphoreSlim _lock = new SemaphoreSlim(1, 1);\n"
            "    public InvoiceService(IDb a, IXml b, ISign c, ISri d, IPdf e, IEmail f, ILog g, ICache h) {}\n"
            "    public object Crear() { try { return null; } catch { return null; } }\n"
            + ("    // linea de servicio\n" * 850)
            + "}\n",
            encoding="utf-8",
        )

        # 4. DataCacheService.cs con GetOrSetAsync sin lock asíncrono (Cache Stampede)
        (dir_sri / "DataCacheService.cs").write_text(
            "using System.Threading.Tasks;\n"
            "public class DataCacheService {\n"
            "    public async Task<T> GetOrSetAsync<T>(string key) { return default; }\n"
            "}\n",
            encoding="utf-8",
        )

        # 5. CreateInvoice.razor (>300 líneas UI)
        (dir_sri / "CreateInvoice.razor").write_text(
            "@page \"/invoices/create\"\n" + ("<div>fila</div>\n" * 450),
            encoding="utf-8",
        )

        generar_hoja_ruta_refactor(str(dir_sri), subir_a_github=False)
        md = (dir_sri / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")

        # 1. XSD autogenerados excluidos de deuda técnica
        assert "Factura.cs" not in md
        assert "NotaCredito.cs" not in md

        # 2. Problemas reales de arquitectura detectados con archivo y línea
        assert "Program.cs:3" in md
        assert "ServerCertificateCustomValidationCallback" in md
        assert "InvoiceService.cs:3" in md
        assert "SemaphoreSlim(1, 1)" in md
        assert "8 dependencias en el constructor" in md
        assert "DataCacheService.cs:3" in md
        assert "Cache Stampede" in md

        # 3. Coherencia entre Sección 1 y Sección 2 (sin git rm --cached falso y con nombres reales en fases)
        assert "git rm -r --cached obj/ bin/" not in md
        assert "HIGIENE GIT VERIFICADA" in md
        assert "InvoiceService.cs" in md
        assert "CreateInvoice.razor" in md




