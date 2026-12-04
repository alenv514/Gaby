# =============================================================================
# tests/test_arquitectura.py — Pruebas para la Suite de Arquitecta de Software
# =============================================================================
import os
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest

import herramientas.arquitectura as arq
from herramientas.arquitectura import (
    auditar_arquitectura_proyecto,
    registrar_decision_arquitectura,
    consultar_decisiones_arquitectura,
    generar_blueprint_arquitectura,
    generar_hoja_ruta_refactor,
    estado_git_proyectos,
    TOOLS_MAP,
    DEFINICION_HERRAMIENTAS,
)
from herramientas import (
    HERRAMIENTAS_MAP as GLOBAL_MAP,
    DEFINICION_HERRAMIENTAS as GLOBAL_SCHEMAS,
)


class TestAuditoriaArquitectura:
    """Pruebas del analizador estático y AST de arquitectura."""

    def test_directorio_inexistente(self):
        res = auditar_arquitectura_proyecto("C:/ruta_totalmente_inexistente_xyz_999")
        assert "[ERROR]" in res

    def test_proyecto_limpio_obtiene_excelente(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            (p / "pyproject.toml").write_text("[project]\nname='demo'", encoding="utf-8")
            (p / "servicio.py").write_text(
                "def sumar(a: int, b: int) -> int:\n    return a + b\n",
                encoding="utf-8",
            )
            res = auditar_arquitectura_proyecto(tmpdir, umbral_lineas=300)
            assert "AUDITORÍA ARQUITECTÓNICA" in res
            assert "EXCELENTE" in res
            assert "PyProject" in res

    def test_detecta_god_objects_ciclos_y_code_smells_ast(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)

            # 1. Módulo A y Módulo B con dependencia circular directa (mod_a <-> mod_b)
            (p / "mod_a.py").write_text("import mod_b\ndef fa():\n    pass\n", encoding="utf-8")
            (p / "mod_b.py").write_text("import mod_a\ndef fb():\n    pass\n", encoding="utf-8")

            # 2. Archivo monolítico con función de muchos args y except silencioso
            lineas_relleno = "\n".join([f"X_{i} = {i}" for i in range(820)])
            codigo_complejo = (
                "def funcion_con_muchos_parametros(a, b, c, d, e, f, g, h):\n"
                "    try:\n"
                "        return a + b\n"
                "    except Exception:\n"
                "        pass\n\n"
                + lineas_relleno
            )
            (p / "monolito.py").write_text(codigo_complejo, encoding="utf-8")

            res = auditar_arquitectura_proyecto(tmpdir, umbral_lineas=300)
            assert "ARCHIVOS MONOLÍTICOS CRÍTICOS" in res
            assert "monolito.py" in res
            assert "DEPENDENCIAS CIRCULARES DETECTADAS" in res
            assert "mod_a <-> mod_b" in res
            assert "Exceso de parámetros" in res
            assert "funcion_con_muchos_parametros" in res
            assert "MANEJO DE ERRORES" in res

    def test_auditoria_typescript_detecta_acoplamiento_prisma_y_headers_inseguros(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            (p / "package.json").write_text('{"name": "bus-monorepo"}', encoding="utf-8")
            (p / "turbo.json").write_text("{}", encoding="utf-8")
            (p / "apps").mkdir()
            (p / "services" / "ticket-api" / "src" / "controllers").mkdir(parents=True)
            (p / "services" / "ticket-api" / "prisma").mkdir(parents=True)
            (p / "services" / "ticket-api" / "prisma" / "schema.prisma").write_text("model Ticket { id Int @id }", encoding="utf-8")

            # Ignorar archivos .d.ts autogenerados
            (p / "index.d.ts").write_text("\n".join(["export type X = string;"] * 900), encoding="utf-8")

            # Controlador Express acoplado a Prisma y confiando en req.body.total y X-User-Role
            ctrl = p / "services" / "ticket-api" / "src" / "controllers" / "compra.controller.ts"
            ctrl.write_text(
                "export async function comprar(req: any, res: any) {\n"
                "  const role = req.headers['x-user-role'];\n"
                "  const total = req.body.total;\n"
                "  const item = await prisma.boleto.create({ data: { total } });\n"
                "  try { doSomething(); } catch (e) {}\n"
                "  return res.json(item);\n"
                "}\n",
                encoding="utf-8",
            )

            res = auditar_arquitectura_proyecto(tmpdir, umbral_lineas=300)
            assert "Turborepo Monorepo" in res
            assert "Prisma ORM" in res
            assert "index.d.ts" not in res
            assert "Controlador acoplado directo a Prisma sin Service Layer" in res
            assert "Confía en cálculo financiero enviado por el cliente en req.body" in res
            assert "Uso de cabecera manipulable X-User-Role" in res

    def test_cambio_8_auditoria_codigo_reglas_datos_rls_error_ignorado_y_tests(self):
        """
        Cambio 8: Detectores declarativos en habilidades/reglas_auditoria_codigo.json
        detectan brechas RLS en SQL, errores ignorados multi-lenguaje y ausencia de tests,
        y dejan de dispararse cuando el proyecto corrige esos hallazgos.
        """
        import json
        from core.auditoria_reglas_codigo import evaluar_reglas_auditoria_codigo

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)

            # 1. Proyecto vulnerable: SQL multi-tenant sin RLS, errores ignorados en Python/TS/Go y sin tests
            malo = root / "repo_vulnerable"
            (malo / "migrations").mkdir(parents=True)
            (malo / "migrations" / "001_init.sql").write_text(
                "CREATE TABLE cuentas_espacio (\n"
                "    id UUID PRIMARY KEY,\n"
                "    tenant_id UUID NOT NULL,\n"
                "    nombre VARCHAR(80) NOT NULL\n"
                ");\n",
                encoding="utf-8",
            )
            (malo / "app.py").write_text(
                "def cargar():\n"
                "    try:\n"
                "        return 1 / 0\n"
                "    except Exception:\n"
                "        return None\n",
                encoding="utf-8",
            )
            (malo / "cliente.ts").write_text(
                "export async function enviar(fn: () => Promise<void>) {\n"
                "  await fn().catch(() => {});\n"
                "}\n",
                encoding="utf-8",
            )
            (malo / "worker.go").write_text(
                "package main\n"
                "func procesar(f func() (int, error)) {\n"
                "    val, _ := f()\n"
                "    _ = val\n"
                "}\n",
                encoding="utf-8",
            )

            ev_malo = evaluar_reglas_auditoria_codigo(malo)
            assert ev_malo["resumen_categorias"]["rls"] == 1
            assert ev_malo["resumen_categorias"]["error_ignorado"] >= 3
            assert ev_malo["resumen_categorias"]["ausencia_tests"] == 1
            ids_malo = {h["id"] for h in ev_malo["hallazgos"]}
            assert {"AUD-RLS-01", "AUD-ERR-01", "AUD-ERR-02", "AUD-ERR-03", "AUD-TST-01"}.issubset(ids_malo)
            assert any("cuentas_espacio" in h["mensaje"] for h in ev_malo["hallazgos"] if h["id"] == "AUD-RLS-01")
            assert any(h["ubicacion"] == "app.py:4" for h in ev_malo["hallazgos"] if h["id"] == "AUD-ERR-01")
            assert any(h["ubicacion"] == "cliente.ts:2" for h in ev_malo["hallazgos"] if h["id"] == "AUD-ERR-02")
            assert any(h["ubicacion"] == "worker.go:3" for h in ev_malo["hallazgos"] if h["id"] == "AUD-ERR-03")

            rep_aud = auditar_arquitectura_proyecto(str(malo))
            assert "[AUDITORÍA POR REGLAS DE DATOS (RLS / ERRORES / TESTS)]:" in rep_aud
            assert "[AUD-RLS-01]" in rep_aud
            assert "[AUD-ERR-01]" in rep_aud
            assert "[AUD-TST-01]" in rep_aud
            assert "[RECOMENDACIÓN:" in rep_aud

            # 2. Proyecto sano: SQL con ENABLE ROW LEVEL SECURITY + CREATE POLICY, manejo real de errores y tests presentes
            sano = root / "repo_limpio"
            (sano / "db").mkdir(parents=True)
            (sano / "tests").mkdir(parents=True)
            (sano / "db" / "schema.sql").write_text(
                "CREATE TABLE cuentas_espacio (\n"
                "    id UUID PRIMARY KEY,\n"
                "    tenant_id UUID NOT NULL\n"
                ");\n"
                "ALTER TABLE cuentas_espacio ENABLE ROW LEVEL SECURITY;\n"
                "CREATE POLICY pol_tenant ON cuentas_espacio USING (true);\n",
                encoding="utf-8",
            )
            (sano / "app.py").write_text(
                "import logging\n"
                "def cargar():\n"
                "    try:\n"
                "        return 10\n"
                "    except ValueError as err:\n"
                "        logging.error('fallo: %s', err)\n"
                "        raise\n",
                encoding="utf-8",
            )
            (sano / "tests" / "test_app.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

            ev_sano = evaluar_reglas_auditoria_codigo(sano)
            assert ev_sano["resumen_categorias"]["rls"] == 0
            assert ev_sano["resumen_categorias"]["error_ignorado"] == 0
            assert ev_sano["resumen_categorias"]["ausencia_tests"] == 0
            assert ev_sano["hallazgos"] == []

            # 3. Extensibilidad basada en datos: directorio de reglas JSON custom funciona sin tocar Python
            hab_custom = root / "hab_custom"
            hab_custom.mkdir()
            (hab_custom / "custom.json").write_text(
                json.dumps({
                    "version": "1.0",
                    "categoria": "error_ignorado",
                    "reglas_codigo": [{
                        "id": "AUD-CUSTOM-PY",
                        "categoria": "error_ignorado",
                        "severidad": "ALTA",
                        "titulo": "Uso prohibido de llamada custom",
                        "tipo": "regex_multilinea",
                        "extensiones": [".py"],
                        "patron": r"llamada_insegura\(",
                        "recomendacion": "Reemplazar llamada_insegura.",
                    }],
                }),
                encoding="utf-8",
            )
            proy_cust = root / "proy_cust"
            proy_cust.mkdir()
            (proy_cust / "mod.py").write_text("x = llamada_insegura()\n", encoding="utf-8")
            ev_cust = evaluar_reglas_auditoria_codigo(proy_cust, habilidades_dir=hab_custom)
            assert [h["id"] for h in ev_cust["hallazgos"]] == ["AUD-CUSTOM-PY"]
            assert ev_cust["hallazgos"][0]["ubicacion"] == "mod.py:1"


class TestMemoriaADRs:
    """Pruebas de registro y consulta atómica de Architecture Decision Records (ADRs)."""

    def test_registrar_y_consultar_adrs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_adr_path = Path(tmpdir) / "decisiones_test.json"
            with patch.object(arq, "_RUTA_ADRS", fake_adr_path):
                # Consulta inicial vacía
                vacio = consultar_decisiones_arquitectura()
                assert "Aún no hay decisiones" in vacio

                # Registrar primer ADR
                r1 = registrar_decision_arquitectura(
                    proyecto="Gaby",
                    titulo="Refactorización a Monolito Modular",
                    decision="Separar cerebro.py en el paquete core/",
                    contexto="cerebro.py superaba las 1300 líneas",
                    alternativas="Microservicios (descartado por latencia)",
                    consecuencias="Alta cohesión y 277 tests pasando",
                )
                assert "[OK] [ADR-001]" in r1

                # Registrar segundo ADR en el mismo proyecto
                r2 = registrar_decision_arquitectura(
                    proyecto="gaby",
                    titulo="Uso de AST nativo para auditoría",
                    decision="Usar módulo ast de la stdlib de Python",
                )
                assert "[OK] [ADR-002]" in r2

                # Consultar por proyecto específico
                consulta_proy = consultar_decisiones_arquitectura("Gaby")
                assert "ADR-001" in consulta_proy
                assert "ADR-002" in consulta_proy
                assert "Monolito Modular" in consulta_proy

                # Consultar resumen general
                resumen = consultar_decisiones_arquitectura("")
                assert "Gaby: 2 decisiones registradas" in resumen

    def test_validacion_campos_obligatorios_adr(self):
        assert "[ERROR]" in registrar_decision_arquitectura("", "Titulo", "Decision")
        assert "[ERROR]" in registrar_decision_arquitectura("Proyecto", "", "Decision")


class TestGeneradorBlueprints:
    """Pruebas del generador de Blueprints y diagramas Mermaid."""

    @pytest.mark.parametrize("patron", [
        "monolito_modular",
        "clean_architecture",
        "mvc",
        "event_driven",
        "microservicios",
    ])
    def test_generar_blueprint_todos_los_patrones(self, patron):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = generar_blueprint_arquitectura(
                nombre_proyecto="Sistema Académico UTA",
                patron=patron,
                descripcion="Plataforma de gestión de matrículas y horarios.",
                componentes="Autenticación, Matrículas, Horarios, Reportes PDF",
                ruta_destino=tmpdir,
            )
            assert "[OK] Blueprint de arquitectura generado" in res
            archivo_creado = Path(tmpdir) / "Blueprint_Sistema_Académico_UTA.md"
            assert archivo_creado.exists()

            contenido = archivo_creado.read_text(encoding="utf-8")
            assert "```mermaid" in contenido
            assert "graph TD" in contenido
            assert "Matrículas" in contenido
            assert "Evaluación de Trade-offs" in contenido

    def test_generar_blueprint_typescript_monorepo_bff_sin_contaminacion_python_ni_nodos_rotos(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = generar_blueprint_arquitectura(
                nombre_proyecto="ProyectoMonorepoTS",
                patron="monorepo_microservicios_bff",
                stack="typescript",
                descripcion="Monorepo multipaquete con gateway.",
                componentes=(
                    "apps/frontend-web (UI Web), "
                    "apps/api-gateway (BFF Central), "
                    "services/core-api (controllers, services, repo), "
                    "packages/contracts (DTOs)"
                ),
                ruta_destino=tmpdir,
            )
            assert "[OK] Blueprint de arquitectura generado" in res
            archivo = Path(tmpdir) / "Blueprint_ProyectoMonorepoTS.md"
            contenido = archivo.read_text(encoding="utf-8")

            # Cero contaminacion de Python ni inventos de Prisma ORM
            assert "app.py" not in contenido
            assert "main.py" not in contenido
            assert "except: pass" not in contenido
            assert "Prisma ORM" not in contenido
            assert "typescript" in contenido.lower()

            # Parentesis con comas internas NO deben partirse en nodos separados
            assert "services/core-api (controllers, services, repo)" in contenido
            # Frontends van al Gateway, no directo a DB
            assert "FE1 -->|Transporte| GW2" in contenido
            assert "FE1 --> DB" not in contenido


class TestEstadoGitProyectos:
    """Pruebas del vigilante de repositorios Git."""

    def test_estado_git_en_repositorio_actual(self):
        res = estado_git_proyectos("gaby")
        assert "ESTADO DE REPOSITORIOS GIT" in res
        assert "gaby" in res.lower()

    def test_estado_git_en_carpeta_sin_git(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = estado_git_proyectos(tmpdir)
            assert "No se encontró un repositorio Git" in res


class TestRegistroHerramientasArquitectura:
    """Verifica que las 5 herramientas estén registradas globalmente."""

    def test_cinco_herramientas_en_mapa_local_y_global(self):
        esperadas = {
            "auditar_arquitectura_proyecto",
            "registrar_decision_arquitectura",
            "consultar_decisiones_arquitectura",
            "generar_blueprint_arquitectura",
            "estado_git_proyectos",
        }
        assert esperadas.issubset(set(TOOLS_MAP.keys()))
        assert esperadas.issubset(set(GLOBAL_MAP.keys()))

        nombres_esquemas = {s["function"]["name"] for s in GLOBAL_SCHEMAS}
        assert esperadas.issubset(nombres_esquemas)


class TestAuditoriaCsharpDotnetYSeguridad:
    """Pruebas para análisis estático C#/.razor, higiene de repo y escaneo de secretos."""

    def test_analisis_csharp_ignora_obj_bin_y_detecta_razor_y_smells(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            
            # Archivo legítimo .razor grande
            razor_file = base / "Sales.razor"
            razor_lines = ["@page \"/sales\""] + ["<div>Linea</div>"] * 850
            razor_file.write_text("\n".join(razor_lines), encoding="utf-8")

            # Archivos en obj/ y bin/ (deben ser completamente ignorados en la métrica de deuda)
            obj_dir = base / "obj" / "Debug" / "net8.0"
            obj_dir.mkdir(parents=True, exist_ok=True)
            (obj_dir / "Sales.razor.g.cs").write_text("// generado por compilador\n" * 1200, encoding="utf-8")

            # Archivo C# con smells: inyección directa de IRepository y catch vacío
            controller = base / "SalesController.cs"
            controller.write_text(
                "public class SalesController {\n"
                "    private readonly IRepository<Sale> _repo;\n"
                "    public SalesController(IRepository<Sale> repo) { _repo = repo; }\n"
                "    public void Guardar() {\n"
                "        try { _repo.Save(); } catch { return null; }\n"
                "    }\n"
                "}\n",
                encoding="utf-8"
            )

            res = auditar_arquitectura_proyecto(tmpdir, umbral_lineas=800)

            # Debe detectar Sales.razor como archivo crítico > 800 líneas
            assert "Sales.razor" in res
            assert "851" in res  # líneas del razor
            # NO debe incluir el archivo generado en obj/
            assert "Sales.razor.g.cs" not in res
            # Smells C# detectados
            assert "SalesController.cs (Controlador inyecta un repositorio" in res
            assert "devuelven un valor por defecto sin registrar" in res

    def test_seguridad_detecta_secretos_en_appsettings_y_token_git(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)

            # Archivo fuente para que auditar_arquitectura_proyecto proceda
            (base / "Program.cs").write_text("Console.WriteLine(\"Hello World\");\n", encoding="utf-8")

            # appsettings.json con secretos expuestos
            appsettings = base / "appsettings.json"
            appsettings.write_text(
                '{\n'
                '  "Jwt": { "Secret": "MiSuperClaveSecretaDeMasDe32CaracteresQueNoDebeEstarAqui" },\n'
                '  "Smtp": { "Password": "Password123!" },\n'
                '  "ConnectionStrings": { "Default": "Server=localhost;Database=db;User=sa;Password=secret;" }\n'
                '}\n',
                encoding="utf-8"
            )

            # .git/config simulado con token en url
            git_dir = base / ".git"
            git_dir.mkdir()
            (git_dir / "config").write_text(
                '[remote "origin"]\n'
                '    url = https://ghp_1234567890abcdefghijklmnopqrstuvwxyz@github.com/user/repo.git\n',
                encoding="utf-8"
            )

            res = auditar_arquitectura_proyecto(tmpdir)

            assert "[SEGURIDAD - SEVERIDAD 1]" in res
            assert "appsettings.json" in res
            assert "Secret" in res or "Password" in res
            assert ".git/config" in res
            assert "credencial/token embebido" in res

    def test_blueprint_dotnet_con_publicacion_git_mock(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # Simulamos que es repo git
            (Path(tmpdir) / ".git").mkdir()

            with patch("herramientas.github_service.publicar_archivo_en_repo_github") as mock_pub:
                mock_pub.return_value = {
                    "ok": True,
                    "accion": "push",
                    "mensaje": "Publicado con éxito en origin/main",
                    "commit": "abc1234"
                }

                res = generar_blueprint_arquitectura(
                    nombre_proyecto="PuntoVenta_POS",
                    stack="dotnet",
                    descripcion="Sistema POS modular con Clean Architecture en C# y Blazor",
                    componentes="Api (Clean Arch WebApi), BlazorClient (UI WASM), Core (Dominio), Infrastructure (EF Core)",
                    ruta_destino=tmpdir,
                    subir_a_github=True
                )

                assert "[OK] Blueprint de arquitectura generado" in res
                assert "Publicación en GitHub:" in res
                mock_pub.assert_called_once()


class TestHojaRutaRefactorProfesional:
    """Pruebas para el Planificador de Hoja de Ruta de Refactorización Profesional."""

    def test_generar_hoja_ruta_crea_markdown_con_6_fases_y_dod(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)

            # 1. Crear Sales.razor monolítico (>800 líneas)
            (base / "Sales.razor").write_text("@page \"/sales\"\n" + "<div>L</div>\n" * 850, encoding="utf-8")

            # 2. Crear appsettings con secreto
            (base / "appsettings.json").write_text('{"Jwt": {"Secret": "ClaveSecreta12345678901234567890"}}', encoding="utf-8")

            # 3. Crear controller acoplado
            (base / "OrdersController.cs").write_text(
                "public class OrdersController {\n"
                "    private readonly IRepository<Order> _repo;\n"
                "    public OrdersController(IRepository<Order> repo) { _repo = repo; }\n"
                "}\n",
                encoding="utf-8"
            )

            res = generar_hoja_ruta_refactor(ruta_proyecto=tmpdir, subir_a_github=False)

            assert "[OK] Hoja de Ruta de Refactorización Profesional generada exitosamente" in res
            doc_path = base / "PLAN_REFACTORIZACION_PROFESIONAL.md"
            assert doc_path.exists()

            contenido = doc_path.read_text(encoding="utf-8")
            # Verificar las 6 fases estructuradas por severidad real y Ley de Feathers
            assert "Fase 1: Seguridad" in contenido
            assert "Fase 2: Red de Seguridad de Tests" in contenido
            assert "Fase 3: Integridad" in contenido
            assert "Fase 4: Desacoplamiento de Capas" in contenido
            assert "Fase 5: Higiene" in contenido
            assert "Fase 6: Descomposición de Monolitos UI" in contenido

            # Verificar Criterios de Aceptación (DoD) y protocolo Git
            assert "Criterio de Terminado (Definition of Done)" in contenido
            assert "Plan de Rollback" in contenido
            assert "git checkout -b" in contenido
            assert "git commit -m" in contenido

            # Monolito Sales.razor detectado
            assert "Sales.razor" in contenido

    def test_hoja_ruta_feathers_law_y_advertencia_concurrencia_dotnet(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            (base / "TestApp.sln").write_text("\n", encoding="utf-8")
            (base / "InvoiceService.cs").write_text(
                "using System.Threading;\n"
                "public class InvoiceService {\n"
                "    private static readonly SemaphoreSlim _lock = new SemaphoreSlim(1, 1);\n"
                "    public void Crear() {}\n"
                + ("    // linea\n" * 850)
                + "}\n",
                encoding="utf-8"
            )

            res = generar_hoja_ruta_refactor(ruta_proyecto=tmpdir, subir_a_github=False)
            assert "[OK]" in res
            doc = (base / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")

            # 1. Feathers' Law: Tests antes de tocar persistencia
            idx_fase2 = doc.find("Fase 2: Red de Seguridad de Tests")
            idx_fase3 = doc.find("Fase 3: Integridad del Negocio y Persistencia")
            idx_fase4 = doc.find("Fase 4: Desacoplamiento de Capas")
            assert idx_fase2 != -1 and idx_fase3 != -1 and idx_fase4 != -1
            assert idx_fase2 < idx_fase3 < idx_fase4

            # 2. Advertencia contextual sobre SemaphoreSlim y concurrencia
            assert "Gobernanza de Bloqueos" in doc
            assert "SELECT ... FOR UPDATE" in doc
            assert "UNIQUE" in doc
            assert "Ley de Feathers" in doc

    def test_herramienta_registrada_en_mapas(self):
        assert "generar_hoja_ruta_refactor" in arq.TOOLS_MAP
        assert "generar_hoja_ruta_refactor" in GLOBAL_MAP

    def test_blueprint_event_driven_dotnet_mermaid_desacoplado_y_sin_prisma(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = generar_blueprint_arquitectura(
                nombre_proyecto="SmartCity_Test",
                patron="event_driven",
                stack="dotnet",
                descripcion="Plataforma distribuida orientada a eventos.",
                componentes=(
                    "Capa de ingesta y gateway, "
                    "Bus de eventos y mensajería, "
                    "Dominio Alfa, "
                    "Dominio Beta, "
                    "Seguridad, identidad y observabilidad"
                ),
                ruta_destino=tmpdir,
                subir_a_github=False,
            )
            assert "[OK]" in res
            bp_path = Path(tmpdir) / "Blueprint_SmartCity_Test.md"
            assert bp_path.exists()
            doc = bp_path.read_text(encoding="utf-8")

            # 1. El Gateway publica al Bus de Eventos y los dominios se suscriben al Bus (no acoplados por JWT directo)
            assert "-->|Publica Eventos|" in doc
            assert "==>|Suscripción Asíncrona|" in doc
            assert "-->|JWT Verificado|" not in doc

            # 2. Cero contaminación de Prisma ORM ni Blazor WASM ni nombres inventados
            assert "Prisma ORM" not in doc
            assert "Blazor WASM" not in doc

            # 3. 'Seguridad, identidad y observabilidad' no se rompe en dos nodos separados
            assert '["Seguridad, identidad y observabilidad"]' in doc
            assert '["identidad y observabilidad"]' not in doc

    def test_lecciones_semilla_incluyen_lec006_y_lec007(self):
        lecciones = arq._cargar_lecciones_arquitectura()
        ids = {lec.get("id") for lec in lecciones}
        assert "LEC-006" in ids
        assert "LEC-007" in ids

    def test_blueprint_multi_diagramas_suite_completa(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            res = generar_blueprint_arquitectura(
                nombre_proyecto="PlataformaCanario",
                patron="event_driven",
                stack="dotnet",
                descripcion="Sistema modular con multiples diagramas neutros.",
                componentes="Ingesta, BusEventos, ModuloAlfa, ModuloBeta",
                ruta_destino=tmpdir,
                subir_a_github=False,
            )
            assert "[OK]" in res
            doc = (Path(tmpdir) / "Blueprint_PlataformaCanario.md").read_text(encoding="utf-8")

            # Verificar la presencia de los 5 diagramas neutros y la tabla de contratos con contenido estructural no vacío
            import re

            bloques_mermaid = re.findall(r"```mermaid\s*(.*?)```", doc, flags=re.DOTALL)
            assert len(bloques_mermaid) == 5
            for idx_b, bloque in enumerate(bloques_mermaid, 1):
                lineas_no_vacias = [l for l in bloque.splitlines() if l.strip()]
                assert len(lineas_no_vacias) >= 4, f"Diagrama Mermaid #{idx_b} demasiado vacío"

            assert "## 2. Diagrama de Arquitectura de Componentes (Mermaid)" in doc
            assert "graph TD" in bloques_mermaid[0]
            assert "-->" in bloques_mermaid[0]

            assert "## 3. Topología de Interconexión y Matriz de Comunicación entre Servicios" in doc
            assert "flowchart LR" in bloques_mermaid[1]
            assert "-->" in bloques_mermaid[1]
            assert "| Componente Origen | Componente Destino | Protocolo / Puerto |" in doc
            assert "Ingesta" in doc and "BusEventos" in doc

            assert "## 4. Ciclo de Vida y Diagrama de Secuencia (Mermaid)" in doc
            assert "sequenceDiagram" in bloques_mermaid[2]
            assert "participant " in bloques_mermaid[2]
            assert "->>" in bloques_mermaid[2]

            assert "## 5. Modelo de Datos y Diagrama Entidad-Relación (Mermaid)" in doc
            assert "erDiagram" in bloques_mermaid[3]
            assert "MODULOALFA {" in bloques_mermaid[3]
            assert "MODULOBETA {" in bloques_mermaid[3]

            assert "## 6. Flujo Operativo y Toma de Decisiones (Mermaid)" in doc
            assert "flowchart TD" in bloques_mermaid[4]
            assert "-->" in bloques_mermaid[4]

            for placeholder in ("DISPOSITIVO_IOT", "telemetry.ingested.v1", "USUARIOS ||--o{ USUARIO_ROLES", "POST /api/v1/operaciones"):
                assert placeholder not in doc


class TestKotlinSeniorArchitect:
    """Pruebas para capacidades de análisis estático, blueprints, hojas de ruta y diagnósticos en Kotlin."""

    def test_analizar_codigo_kotlin_detecta_sqli_y_antipatrones(self):
        from herramientas.arquitectura import _analizar_codigo_kotlin
        with tempfile.TemporaryDirectory() as tmpdir:
            kt_file = Path(tmpdir) / "UserRepository.kt"
            codigo_kt = (
                "package com.empresa.app.repository\n\n"
                "import kotlinx.coroutines.GlobalScope\n"
                "import kotlinx.coroutines.launch\n\n"
                "class UserRepository {\n"
                "    val apiKey = \"sk-1234567890abcdef123456\"\n"
                "    fun buscarUsuario(email: String) {\n"
                "        val sql = \"SELECT * FROM users WHERE email = '$email'\"\n"
                "        val a = email!!\n"
                "        val b = a!!\n"
                "        val c = b!!\n"
                "    }\n"
                "    fun ejecutarAsync() {\n"
                "        GlobalScope.launch {\n"
                "            println(\"Corriendo en scope global\")\n"
                "        }\n"
                "    }\n"
                "    suspend fun dormirTarea() {\n"
                "        Thread.sleep(1000)\n"
                "    }\n"
                "    fun atraparVacio() {\n"
                "        try {\n"
                "            println(1 / 0)\n"
                "        } catch (e: Exception) {}\n"
                "    }\n"
                "}\n"
            )
            kt_file.write_text(codigo_kt, encoding="utf-8")
            res = _analizar_codigo_kotlin(kt_file, "UserRepository.kt")

            # Validar detección de SQLi y secretos
            seguridad_str = " ".join(res["seguridad"])
            assert "SQLi" in seguridad_str or "SQL" in seguridad_str
            assert "Credencial" in seguridad_str or "clave" in seguridad_str

            # Validar detección de antipatrones Kotlin
            calidad_str = " ".join(res["calidad"])
            assert "Null-Safety" in calidad_str or "!!" in calidad_str
            assert "GlobalScope" in calidad_str
            assert "Thread.sleep" in calidad_str
            assert res["catch_vacios"] >= 1

    def test_blueprint_y_hoja_ruta_kotlin(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            res_bp = generar_blueprint_arquitectura(
                nombre_proyecto="KotlinKtorService",
                stack="kotlin",
                descripcion="Microservicio reactivo con rutas declaradas.",
                componentes="ApiRoutes, CasosUso, RepositorioDatos, ClienteHttp",
                ruta_destino=tmpdir,
                subir_a_github=False,
            )
            assert "[OK]" in res_bp
            doc_bp = (p / "Blueprint_KotlinKtorService.md").read_text(encoding="utf-8")

            assert "kotlin" in doc_bp.lower()
            assert "ApiRoutes" in doc_bp and "CasosUso" in doc_bp
            assert "Prisma ORM" not in doc_bp

            # Crear proyecto simulado Kotlin en disco para hoja de ruta
            (p / "build.gradle.kts").write_text('plugins { kotlin("jvm") version "1.9.0" }', encoding="utf-8")
            src_dir = p / "src" / "main" / "kotlin"
            src_dir.mkdir(parents=True, exist_ok=True)
            (src_dir / "Main.kt").write_text("fun main() { println(\"Hola Kotlin\") }", encoding="utf-8")

            res_hr = generar_hoja_ruta_refactor(
                ruta_proyecto=tmpdir,
                subir_a_github=False,
            )
            assert "[OK] Hoja de Ruta de Refactorización" in res_hr
            doc_hr = (p / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")
            assert "Estrategia de Refactorización Kotlin" in doc_hr
            assert "./gradlew test" in doc_hr

    def test_diagnosticar_error_y_linter_kotlin(self):
        from herramientas.revisor_codigo import diagnosticar_error_codigo, verificar_sintaxis_y_linter
        traceback_kt = (
            'Exception in thread "main" kotlin.KotlinNullPointerException\n'
            '    at com.empresa.app.service.UserService.findUser(UserService.kt:42)\n'
            '    at com.empresa.app.MainKt.main(Main.kt:15)\n'
        )
        diag = diagnosticar_error_codigo(traceback_kt)
        assert "KotlinNullPointerException" in diag
        assert "UserService.kt" in diag
        assert "Línea 42" in diag
        assert "operador de aserción no nula '!!'" in diag

        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            # Archivo con llaves desbalanceadas
            (p / "Broken.kt").write_text("class Broken { fun error() { ", encoding="utf-8")
            res_lint = verificar_sintaxis_y_linter(ruta_proyecto=tmpdir)
            assert "[ERROR DE SINTAXIS DETECTADO]" in res_lint
            assert "Broken.kt" in res_lint


class TestStackEnterpriseSenior:
    """Pruebas para Flutter/Dart, Angular/Ionic, Node.js y PostgreSQL a nivel Senior."""

    def test_analisis_flutter_dart_detecta_leaks_y_async_gap(self):
        from herramientas.arquitectura import _analizar_codigo_flutter_dart
        with tempfile.TemporaryDirectory() as tmpdir:
            dart_file = Path(tmpdir) / "user_profile_page.dart"
            codigo_dart = (
                "import 'package:flutter/material.dart';\n"
                "import 'package:http/http.dart' as http;\n\n"
                "class UserProfileState extends State<UserProfilePage> {\n"
                "    final nameController = TextEditingController();\n"
                "    final animController = AnimationController();\n\n"
                "    Future<void> actualizarPerfil() async {\n"
                "        await Future.delayed(Duration(seconds: 1));\n"
                "        setState(() {\n"
                "            print('Actualizado');\n"
                "        });\n"
                "    }\n\n"
                "    @override\n"
                "    Widget build(BuildContext context) {\n"
                "        final temp = TextEditingController();\n"
                "        return Scaffold(body: Container());\n"
                "    }\n"
                "}\n"
            )
            dart_file.write_text(codigo_dart, encoding="utf-8")
            res = _analizar_codigo_flutter_dart(dart_file, "user_profile_page.dart")

            alertas_str = " ".join(res["alertas_antipatron"])
            assert "Fuga de Memoria Flutter" in alertas_str or "dispose()" in alertas_str
            assert "StateError Flutter" in alertas_str or "mounted" in alertas_str
            assert "Rendimiento Crítico" in alertas_str or "build()" in alertas_str

    def test_analisis_angular_ionic_detecta_fugas_rxjs_y_dom(self):
        from herramientas.arquitectura import _analizar_codigo_angular_ionic
        with tempfile.TemporaryDirectory() as tmpdir:
            ts_file = Path(tmpdir) / "profile.component.ts"
            codigo_ts = (
                "import { Component, OnInit } from '@angular/core';\n"
                "import { HttpClient } from '@angular/common/http';\n\n"
                "@Component({ selector: 'app-profile', template: '' })\n"
                "export class ProfileComponent implements OnInit {\n"
                "    constructor(private http: HttpClient) {}\n"
                "    ngOnInit() {\n"
                "        this.http.get('/api/users').subscribe(res => console.log(res));\n"
                "        document.getElementById('my-btn');\n"
                "        localStorage.setItem('token', 'mi_secreto_plano');\n"
                "    }\n"
                "}\n"
            )
            ts_file.write_text(codigo_ts, encoding="utf-8")
            res = _analizar_codigo_angular_ionic(ts_file, "profile.component.ts")

            alertas_str = " ".join(res["alertas_antipatron"])
            seguridad_str = " ".join(res["seguridad"])
            acopl_str = " ".join(res["acoplamiento_bd"])

            assert "Fuga de Memoria RxJS" in alertas_str or "takeUntilDestroyed" in alertas_str
            assert "Manipulación Directa del DOM" in alertas_str
            assert "Token JWT" in seguridad_str or "Web Storage" in seguridad_str
            assert "Acoplamiento Componente-HTTP" in acopl_str

    def test_blueprints_y_hojas_ruta_flutter_angular_node(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)

            # 1. Blueprint neutro respeta stack explicito sin plantillas fijas de dominio ni Prisma ORM
            for nombre, st, comps in (
                ("AppCanarioA", "flutter", "Ingreso, Consulta, Notificador"),
                ("PortalCanarioB", "angular", "Acceso, Tramites, Perfil"),
                ("ServicioCanarioC", "node postgres", "AuthAPI, Recursos, Reportes"),
            ):
                res_bp = generar_blueprint_arquitectura(
                    nombre_proyecto=nombre,
                    stack=st,
                    descripcion="Proyecto de prueba.",
                    componentes=comps,
                    ruta_destino=str(p / nombre),
                    subir_a_github=False,
                )
                assert "[OK]" in res_bp
                doc_bp = (p / nombre / f"Blueprint_{nombre}.md").read_text(encoding="utf-8")
                assert st in doc_bp
                assert "PrismaService" not in doc_bp
                assert "Prisma ORM" not in doc_bp

            # 2. Hojas de ruta para Flutter y Angular reales en disco (analisis estatico)
            (p / "flutter_proj").mkdir()
            (p / "flutter_proj" / "pubspec.yaml").write_text("name: app_demo\n", encoding="utf-8")
            (p / "flutter_proj" / "main.dart").write_text("void main() {}", encoding="utf-8")
            res_hr_flutter = generar_hoja_ruta_refactor(ruta_proyecto=str(p / "flutter_proj"), subir_a_github=False)
            assert "Estrategia de Refactorización Flutter" in res_hr_flutter

            (p / "angular_proj").mkdir()
            (p / "angular_proj" / "angular.json").write_text("{}", encoding="utf-8")
            (p / "angular_proj" / "package.json").write_text('{"name": "app"}', encoding="utf-8")
            (p / "angular_proj" / "main.ts").write_text("console.log('app');", encoding="utf-8")
            res_hr_angular = generar_hoja_ruta_refactor(ruta_proyecto=str(p / "angular_proj"), subir_a_github=False)
            assert "Estrategia de Refactorización Angular" in res_hr_angular

    def test_blueprint_y_hoja_ruta_respetan_manifiesto_real_sin_inventar_dependencias(self):
        """Cambio 6: Con manifiestos reales en disco (Node+pg, Flutter, Kotlin, Angular), Blueprint y Hoja de Ruta reflejan stack y persistencia reales sin inventar ORMs ausentes."""
        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)

            # Node.js con Express y pg (SIN prisma ni TypeORM)
            dir_node = p / "node_pg_real"
            dir_node.mkdir()
            (dir_node / "package.json").write_text(
                '{"name": "servicio-alfa", "dependencies": {"express": "^4.19.0", "pg": "^8.12.0"}}',
                encoding="utf-8",
            )
            res_bp_node = generar_blueprint_arquitectura(
                nombre_proyecto="ServicioNodeReal",
                stack="auto",
                componentes="ControladorBase, RepositorioSQL",
                ruta_destino=str(dir_node),
                subir_a_github=False,
            )
            assert "[OK]" in res_bp_node
            doc_node = (dir_node / "Blueprint_ServicioNodeReal.md").read_text(encoding="utf-8")
            assert "Express.js" in doc_node and "PostgreSQL (pg)" in doc_node
            assert "Pool pg" in doc_node
            assert "Prisma ORM" not in doc_node and "TypeORM" not in doc_node

            # Flutter + Dart con pubspec.yaml
            dir_flt = p / "flutter_real"
            dir_flt.mkdir()
            (dir_flt / "pubspec.yaml").write_text("name: modulo_movil\ndependencies:\n  flutter:\n    sdk: flutter\n", encoding="utf-8")
            (dir_flt / "main.dart").write_text("void main() {}", encoding="utf-8")
            res_bp_flt = generar_blueprint_arquitectura(
                nombre_proyecto="MovilReal",
                stack="auto",
                componentes="PantallaInicio, EstadoLocal",
                ruta_destino=str(dir_flt),
                subir_a_github=False,
            )
            assert "[OK]" in res_bp_flt
            doc_flt = (dir_flt / "Blueprint_MovilReal.md").read_text(encoding="utf-8")
            assert "Flutter / Dart" in doc_flt
            assert "Prisma ORM" not in doc_flt
            res_hr_flt = generar_hoja_ruta_refactor(ruta_proyecto=str(dir_flt), subir_a_github=False)
            assert "Estrategia de Refactorización Flutter" in res_hr_flt
            doc_hr_flt = (dir_flt / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")
            assert "flutter test" in doc_hr_flt

    def test_diagnostico_tracebacks_dart_angular_node_postgres(self):
        from herramientas.revisor_codigo import diagnosticar_error_codigo

        # 1. Error de Flutter / Dart
        tb_dart = (
            'Unhandled exception:\n'
            'StateError: Bad state: setState() called after dispose(): UserProfileState\n'
            '#0 UserProfileState.actualizarPerfil (package:app/features/user_profile.dart:45:7)\n'
            '#1 _RootZone.runUnary (dart:async/zone.dart:1400:54)\n'
        )
        diag_dart = diagnosticar_error_codigo(tb_dart)
        assert "StateError" in diag_dart
        assert "user_profile.dart" in diag_dart
        assert "Línea 45" in diag_dart

        # 2. Error de Angular
        tb_ng = (
            'ERROR Error: Uncaught (in promise): NullInjectorError: R3InjectorError(AppModule)[UserService -> UserService]:\n'
            '  NullInjectorError: No provider for UserService!\n'
            '    at NullInjector.get (core.mjs:1234:25)\n'
        )
        diag_ng = diagnosticar_error_codigo(tb_ng)
        assert "NullInjectorError" in diag_ng
        assert "No provider for Service" in diag_ng or "providedIn" in diag_ng

        # 3. Código de error PostgreSQL (unique violation)
        tb_pg = (
            'error: duplicate key value violates unique constraint "users_email_key"\n'
            '  code: "23505", table: "users", constraint: "users_email_key"'
        )
        diag_pg = diagnosticar_error_codigo(tb_pg)
        assert "23505" in diag_pg
        assert "Violación de restricción única en PostgreSQL" in diag_pg


class TestRedTeamContextualUniversal:
    """Pruebas del Motor Adversarial Red Team Contextual y Universal para múltiples dominios."""

    def test_vectores_dominio_cambian_segun_contexto_del_proyecto(self):
        import json
        from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio
        from herramientas.arquitectura import ejecutar_red_team_arquitectura

        rt = ejecutar_red_team_arquitectura(
            objetivo_o_ruta="ProyectoCanarioRT",
            descripcion_contexto="Sistema con modulos declarados explicitamente.",
            componentes="EntidadUno, EntidadDos",
            stack="No especificado",
        )
        assert "nucleo_estructural" in rt
        assert "EntidadUno" in rt and "EntidadDos" in rt
        assert "Matriz ATAM" in rt
        for prohibido in ("EXCLUDE USING gist", "cupos = cupos - 1", "concurrencia_agenda", "[OK]"):
            assert prohibido not in rt

        # Cambio 6: Comparación diferencial de dos topologías estructuralmente distintas en modelo_proyecto.json
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            proy_x = root / "topologia_x"
            proy_y = root / "topologia_y"
            proy_x.mkdir()
            proy_y.mkdir()

            mod_x = crear_modelo_vacio("TopologiaX")
            mod_x["tablas"] = [
                {"nombre": "kx_bovedas", "columnas": [{"nombre": "id", "tipo": "uuid", "tag": "PK", "origen": {"archivo": "x.sql", "linea": 1}}, {"nombre": "saldo", "tipo": "numeric(12,2)", "tag": "", "origen": {"archivo": "x.sql", "linea": 2}}], "fks": {}, "fk_on_delete": {}, "origen": {"archivo": "x.sql", "linea": 1}},
                {"nombre": "kx_partidas", "columnas": [{"nombre": "id", "tipo": "uuid", "tag": "PK", "origen": {"archivo": "x.sql", "linea": 4}}, {"nombre": "boveda_id", "tipo": "uuid", "tag": "FK", "origen": {"archivo": "x.sql", "linea": 5}}], "fks": {"boveda_id": "kx_bovedas"}, "fk_on_delete": {"boveda_id": "CASCADE"}, "origen": {"archivo": "x.sql", "linea": 4}},
            ]
            mod_x["endpoints"] = [{"metodo": "POST", "ruta": "/api/v1/kx-partidas", "tags": ["KxPartidas"], "origen": {"archivo": "x.yaml", "linea": 1}}]
            (proy_x / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(mod_x, indent=2), encoding="utf-8")

            mod_y = crear_modelo_vacio("TopologiaY")
            mod_y["tablas"] = [
                {"nombre": "ky_bitacora_plana", "columnas": [{"nombre": "detalle", "tipo": "text", "tag": "", "origen": {"archivo": "y.sql", "linea": 1}}], "fks": {}, "fk_on_delete": {}, "origen": {"archivo": "y.sql", "linea": 1}},
            ]
            mod_y["endpoints"] = [{"metodo": "GET", "ruta": "/api/v1/ky-bitacora-plana", "tags": ["KyBitacora"], "origen": {"archivo": "y.yaml", "linea": 1}}]
            (proy_y / NOMBRE_ARCHIVO_MODELO).write_text(json.dumps(mod_y, indent=2), encoding="utf-8")

            rt_x = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(proy_x))
            rt_y = ejecutar_red_team_arquitectura(objetivo_o_ruta=str(proy_y))

            assert "Matriz ATAM" in rt_x and "Matriz ATAM" in rt_y
            assert "[RECOMENDACIÓN]" in rt_x and "[RECOMENDACIÓN]" in rt_y
            assert "kx_partidas" in rt_x and "ky_bitacora_plana" not in rt_x
            assert "ky_bitacora_plana" in rt_y and "kx_partidas" not in rt_y
            assert "BP-REL-02" in rt_x and "BP-API-01" in rt_x
            assert "BP-REL-06" not in rt_x
            assert "BP-REL-06" in rt_y and "BP-REL-02" not in rt_y and "BP-API-01" not in rt_y
            assert "[RED TEAM GATE APROBADO" in rt_x and "[RED TEAM GATE APROBADO" in rt_y

    def test_auditoria_cruzada_detecta_contradicciones_md_sql_openapi(self):
        from herramientas.arquitectura import ejecutar_red_team_arquitectura

        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            (p / "package.json").write_text(
                '{"name": "canario-cruzado", "dependencies": {"express": "^4.19.0", "pg": "^8.12.0"}}',
                encoding="utf-8",
            )
            (p / "Blueprint_Roto.md").write_text(
                "# Proyecto Demo\nPersistencia basada en Prisma ORM sobre PostgreSQL.\n",
                encoding="utf-8",
            )
            (p / "schema_roto.sql").write_text(
                "CREATE TABLE modulo_raiz (\n"
                "  id UUID PRIMARY KEY\n"
                ");\n"
                "CREATE TABLE modulo_a (\n"
                "  id BIGINT PRIMARY KEY,\n"
                "  raiz_id BIGINT NOT NULL REFERENCES modulo_raiz(id) ON DELETE CASCADE,\n"
                "  ref_id INTEGER REFERENCES pk_tabla_inexistente(id)\n"
                ");\n",
                encoding="utf-8",
            )
            (p / "openapi_roto.json").write_text("{json_invalido", encoding="utf-8")

            res = ejecutar_red_team_arquitectura(objetivo_o_ruta=tmpdir, stack="typescript")
            assert "ALERTA RED TEAM" in res
            assert "pk_tabla_inexistente" in res
            assert "modulo_a.raiz_id" in res
            assert "| **Referencias FK entre tablas** | [FALLO] |" in res
            assert "JSON inválido en contrato de API" in res
            assert "[RECOMENDACIÓN]" in res

    def test_planificar_qa_regresion_y_asignacion_devs_github(self):
        from herramientas.arquitectura import generar_blueprint_arquitectura, planificar_qa_y_equipo_arquitectura

        with tempfile.TemporaryDirectory() as tmpdir:
            res_bp = generar_blueprint_arquitectura(
                nombre_proyecto="ProyectoCanarioQA",
                patron="monolito_modular",
                stack="Python",
                componentes="ModuloAlfa, ModuloBeta, ModuloGamma",
                equipo_github="dev_uno, dev_dos, dev_tres",
                ruta_destino=tmpdir,
                subir_a_github=False,
            )
            assert "[OK]" in res_bp
            bp_txt = (Path(tmpdir) / "Blueprint_ProyectoCanarioQA.md").read_text(encoding="utf-8")
            assert "## 11. Gobernanza QA y Asignación de Equipo" in bp_txt
            for dev in ("@dev_uno", "@dev_dos", "@dev_tres"):
                assert dev in bp_txt
            for mod_nom in ("ModuloAlfa", "ModuloBeta", "ModuloGamma"):
                assert mod_nom in bp_txt

            res_qa = planificar_qa_y_equipo_arquitectura(
                nombre_proyecto="ProyectoCanarioQA",
                componentes="ModuloAlfa, ModuloBeta, ModuloGamma",
                equipo_github="dev_uno, dev_dos, dev_tres",
                ruta_blueprint_md=str(Path(tmpdir) / "Blueprint_ProyectoCanarioQA.md"),
            )
            assert "[OK] Matriz de Regresión QA y Asignación de Desarrolladores (GitHub)" in res_qa
            assert "Blueprint actualizado en disco" in res_qa
            for dev in ("@dev_uno", "@dev_dos", "@dev_tres"):
                assert dev in res_qa
            assert "Regresión" in res_qa

            # Sin desarrolladores indicados: declara "No definido" sin inventar handles
            res_sin_devs = planificar_qa_y_equipo_arquitectura(
                nombre_proyecto="ProyectoCanarioQA",
                componentes="ModuloAlfa",
                equipo_github="",
            )
            assert "No definido" in res_sin_devs
            assert "alenv514" not in res_sin_devs

    def test_selector_inteligente_patron_arquitectura_auto(self):
        from herramientas.arquitectura import _seleccionar_patron_arquitectura_inteligente

        with tempfile.TemporaryDirectory() as tmpdir:
            p = Path(tmpdir)
            (p / "apps").mkdir()
            (p / "services").mkdir()
            elegido_mono, matriz_mono = _seleccionar_patron_arquitectura_inteligente(
                patron="auto",
                carpeta=p,
                nombre_proyecto="ProyectoMonorepo",
                descripcion="Sistema multi-servicio",
                componentes="",
                stack="auto",
            )
            assert elegido_mono == "monorepo_microservicios_bff"
            assert "Matriz de Decisión Arquitectónica" in matriz_mono

        for patron_arg, esperado in (
            ("event_driven", "event_driven"),
            ("clean_architecture", "clean_architecture"),
            ("mvc", "mvc"),
            ("auto", "monolito_modular"),
        ):
            elegido, _ = _seleccionar_patron_arquitectura_inteligente(
                patron=patron_arg,
                carpeta=None,
                nombre_proyecto="ProyectoCanario",
                descripcion="",
                componentes="ModA, ModB",
                stack="auto",
            )
            assert elegido == esperado


class TestAntiAlucinacionYContaminacionCruzada:
    """Verifica el blindaje total contra alucinaciones y contaminación entre dominios (SRI vs IoT/Agro vs Citas vs Buses)."""

    def test_blueprint_facturacion_sri_csharp_blazor_sin_contaminacion_agro_ni_prisma(self, tmp_path):
        from herramientas.arquitectura import generar_blueprint_arquitectura

        res = generar_blueprint_arquitectura(
            nombre_proyecto="ModuloComprobantes",
            descripcion="Sistema para gestion de emisores y comprobantes fiscales con firma digital.",
            stack="C# / .NET / Blazor",
            patron="monolito_modular",
            componentes="Autenticacion, Emisores, Comprobantes, Firma, Clientes",
            equipo_github="dev_alfa, dev_beta",
            ruta_destino=str(tmp_path),
            subir_a_github=False,
        )
        assert "[OK]" in res
        archivo_md = tmp_path / "Blueprint_ModuloComprobantes.md"
        assert archivo_md.exists()
        doc = archivo_md.read_text(encoding="utf-8")

        for palabra in ("esp32", "valvula", "riego", "finca", "timescaledb", "cultivo", "services/bus-api", "turborepo", "prisma orm", "alenv514"):
            assert palabra not in doc.lower(), f"Contaminacion detectada: '{palabra}'"

        assert "C# / .NET / Blazor" in doc
        assert "EMISORES {" in doc
        assert "COMPROBANTES {" in doc
        assert "PUNTOS_EMISION" not in doc
        assert "@dev_alfa" in doc and "@dev_beta" in doc

    def test_blueprint_universal_salud_hospital_core(self, tmp_path):
        """Verifica estructura neutra coherente con entidades declaradas sin placeholders."""
        from herramientas.arquitectura import generar_blueprint_arquitectura

        res = generar_blueprint_arquitectura(
            nombre_proyecto="ClinicaCanario",
            descripcion="Gestion de pacientes, camas y admisiones.",
            stack="Python / FastAPI",
            patron="monolito_modular",
            componentes="Pacientes, Medicos, Camas, Admisiones",
            equipo_github="dev1, dev2",
            ruta_destino=str(tmp_path),
            subir_a_github=False,
        )
        assert "[OK]" in res
        doc = (tmp_path / "Blueprint_ClinicaCanario.md").read_text(encoding="utf-8")

        assert "USUARIOS ||--o{ USUARIO_ROLES" not in doc
        assert "POST /api/v1/operaciones" not in doc
        for p in ("esp32", "finca", "riego", "timescaledb", "xades", "sri", "turborepo"):
            assert p not in doc.lower(), f"Contaminacion inesperada: '{p}'"

        assert "PACIENTES {" in doc
        assert "CAMAS {" in doc
        assert "MEDICOS {" in doc
        assert "Pacientes" in doc

    def test_blueprint_universal_crypto_exchange(self, tmp_path):
        """Verifica estructura neutra sin contaminacion cruzada para proyecto de activos digitales."""
        from herramientas.arquitectura import generar_blueprint_arquitectura

        res = generar_blueprint_arquitectura(
            nombre_proyecto="PlataformaActivos",
            descripcion="Gestion de cuentas, ordenes y conciliacion.",
            stack="Go / PostgreSQL",
            patron="monolito_modular",
            componentes="Cuentas, Ordenes, Conciliacion, Movimientos",
            equipo_github="dev_uno, dev_dos",
            ruta_destino=str(tmp_path),
            subir_a_github=False,
        )
        assert "[OK]" in res
        doc = (tmp_path / "Blueprint_PlataformaActivos.md").read_text(encoding="utf-8")

        assert "USUARIOS ||--o{ USUARIO_ROLES" not in doc
        assert "POST /api/v1/operaciones" not in doc
        for p in ("esp32", "finca", "riego", "sri", "xades", "paciente", "hospital"):
            assert p not in doc.lower(), f"Contaminacion inesperada: '{p}'"

        assert "CUENTAS {" in doc
        assert "ORDENES {" in doc
        assert "BILLETERAS" not in doc

    def test_blueprint_universal_logistica_almacen(self, tmp_path):
        """Verifica estructura neutra para dominio de inventario y distribucion."""
        from herramientas.arquitectura import generar_blueprint_arquitectura

        res = generar_blueprint_arquitectura(
            nombre_proyecto="LogiTrack",
            descripcion="Plataforma de bodegas, inventario y envios.",
            stack="Java / Spring Boot",
            patron="monolito_modular",
            componentes="Almacenes, Pallets, Envios, Rutas",
            equipo_github="logi_lead, spring_dev",
            ruta_destino=str(tmp_path),
            subir_a_github=False,
        )
        assert "[OK]" in res
        doc = (tmp_path / "Blueprint_LogiTrack.md").read_text(encoding="utf-8")

        assert "USUARIOS ||--o{ USUARIO_ROLES" not in doc
        assert "POST /api/v1/operaciones" not in doc
        for p in ("esp32", "finca", "riego", "sri", "xades", "paciente", "crypto", "billetera"):
            assert p not in doc.lower(), f"Contaminacion inesperada: '{p}'"

        assert "ALMACENES {" in doc
        assert "PALLETS {" in doc
        assert "ENVIOS {" in doc

    def test_blueprint_agrocooperativa_con_modulo_facturacion_sin_contaminacion_sri(self, tmp_path):
        """Verifica que un proyecto agropecuario con módulo 'facturación' B2B jamás reciba diagramas ni reglas del SRI Ecuador."""
        from herramientas.arquitectura import generar_blueprint_arquitectura

        res = generar_blueprint_arquitectura(
            nombre_proyecto="AgroCooperativa",
            descripcion="Plataforma para cooperativa B2B que transforma excedentes agrícolas en conservas y las vende con contratos anuales a hospitales y colegios, liquidando beneficios a agricultores.",
            stack="auto",
            patron="auto",
            componentes="recepción y pesaje, almacén de materia prima, producción y recetas, calidad y trazabilidad, catálogo de productos, clientes B2B, contratos anuales, pedidos y expedición, facturación, reparto de beneficios, auditoría",
            ruta_destino=str(tmp_path),
            subir_a_github=False,
        )
        assert "[OK]" in res
        archivo_md = tmp_path / "Blueprint_AgroCooperativa.md"
        assert archivo_md.exists()
        doc = archivo_md.read_text(encoding="utf-8")

        # CERO contaminación de SRI Ecuador, XAdES-BES, SOAP ni Puntos de Emisión en cooperativa agrícola
        doc_sin_perfil_github = doc[:doc.find("### 11.2")] if "### 11.2" in doc else doc
        assert "sri" not in doc_sin_perfil_github.lower(), "Contaminación SRI detectada en diagramas o arquitectura de AgroCooperativa"
        for p in ("xades", "soap", "puntos_emision", "sri_ws", "p12", "pkcs"):
            assert p not in doc.lower(), f"Contaminación SRI detectada en AgroCooperativa: '{p}'"

        # Stack no debe contener 'auto Plataforma...'
        assert "auto Plataforma" not in doc

    def test_planificar_qa_con_stack_auto_y_descripcion_larga_no_contamina_tabla(self, tmp_path):
        """Verifica que planificar_qa_y_equipo_arquitectura con stack='auto' sin manifiesto no invente stack ni inyecte la descripcion."""
        from herramientas.arquitectura import planificar_qa_y_equipo_arquitectura

        res = planificar_qa_y_equipo_arquitectura(
            nombre_proyecto="CooperativaAlfa",
            componentes="pesaje, almacen, recetas, contratos",
            stack="auto Descripcion larga de prueba que no debe filtrarse en tablas",
            ruta_destino=str(tmp_path),
        )
        assert "[OK]" in res
        assert "auto Descripcion" not in res
        assert "pesaje" in res
        assert "almac" in res.lower()
        assert "alenv514" not in res
        assert "Prisma ORM" not in res

    def test_propiedades_neutras_aislamiento_multidominio_y_coherencia_diagramas(self, tmp_path):
        """Cambio 6: Tres dominios disjuntos verifican coherencia estructural de diagramas, reparto de equipo, cero placeholders y cero fuga cruzada mutua."""
        from herramientas.arquitectura import generar_blueprint_arquitectura

        dominios = [
            {
                "nombre": "NucleoOrbital",
                "stack": "Rust / PostgreSQL",
                "componentes": "Satelites, Telemetria, Efemerides, Orbitas",
                "devs": "orbita_lead, rust_dev",
                "tokens": ["SATELITES", "TELEMETRIA", "EFEMERIDES", "ORBITAS"],
            },
            {
                "nombre": "RedFerroviaria",
                "stack": "Go / PostgreSQL",
                "componentes": "Locomotoras, Vias, Despachos, Estaciones",
                "devs": "rail_lead, go_dev",
                "tokens": ["LOCOMOTORAS", "VIAS", "DESPACHOS", "ESTACIONES"],
            },
            {
                "nombre": "ArchivoNotarial",
                "stack": "Java / Spring Boot",
                "componentes": "Folios, Escrituras, Otorgantes, Sellos",
                "devs": "notaria_lead, java_dev",
                "tokens": ["FOLIOS", "ESCRITURAS", "OTORGANTES", "SELLOS"],
            },
        ]

        docs = {}
        for d in dominios:
            carp = tmp_path / d["nombre"]
            res = generar_blueprint_arquitectura(
                nombre_proyecto=d["nombre"],
                descripcion=f"Plataforma modular para {d['componentes']}.",
                stack=d["stack"],
                patron="monolito_modular",
                componentes=d["componentes"],
                equipo_github=d["devs"],
                ruta_destino=str(carp),
                subir_a_github=False,
            )
            assert "[OK]" in res
            doc = (carp / f"Blueprint_{d['nombre']}.md").read_text(encoding="utf-8")
            docs[d["nombre"]] = doc

            assert "USUARIOS ||--o{ USUARIO_ROLES" not in doc
            assert "POST /api/v1/operaciones" not in doc
            assert d["stack"] in doc
            assert "Matriz ATAM" in doc
            assert "sequenceDiagram" in doc and "participant " in doc
            for tok in d["tokens"]:
                assert f"{tok} {{" in doc
            for dev in [x.strip() for x in d["devs"].split(",")]:
                assert f"@{dev}" in doc

        # Cero fuga mutua entre los 3 dominios disjuntos
        for actual in dominios:
            doc_lower = docs[actual["nombre"]].lower()
            for otro in dominios:
                if otro["nombre"] == actual["nombre"]:
                    continue
                for tok_ajeno in otro["tokens"]:
                    assert tok_ajeno.lower() not in doc_lower, (
                        f"Fuga cruzada: '{tok_ajeno}' de {otro['nombre']} apareció en {actual['nombre']}"
                    )

class TestProtocoloArquitecturaModular:
    """Pruebas unitarias para el Protocolo Maestro de Arquitectura Modular por Turnos y la herramienta gestionar_fase_proyecto_arquitectura."""

    def test_iniciar_proyecto_fase_1_compuerta(self, tmp_path):
        from herramientas.arquitectura import gestionar_fase_proyecto_arquitectura
        res = gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="iniciar",
            contenido="1. Un paciente no puede tener dos citas activas a la misma hora.\n2. No se borra historial médico.",
            ruta_destino=str(tmp_path),
        )
        assert "[OK]" in res
        assert "COMPUERTA DE GOBERNANZA ACTIVA" in res
        assert (tmp_path / "estado_diseno.json").exists()

    def test_bloqueo_avance_sin_aprobacion_humana(self, tmp_path):
        from herramientas.arquitectura import gestionar_fase_proyecto_arquitectura
        gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="iniciar",
            contenido="1. Regla 1",
            ruta_destino=str(tmp_path),
        )
        res = gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="avanzar",
            fase=2,
            contenido="| Pacientes | Admin | No | No | N/A |",
            ruta_destino=str(tmp_path),
        )
        assert "[BLOQUEO DE GOBERNANZA]" in res
        assert "aprobación explícita de Alen" in res

    def test_flujo_aprobacion_y_avance_fase_2(self, tmp_path):
        from herramientas.arquitectura import gestionar_fase_proyecto_arquitectura
        gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="iniciar",
            contenido="1. Regla 1",
            ruta_destino=str(tmp_path),
        )
        res_aprob = gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="aprobar_fase",
            fase=1,
            contenido="Aprobado por Alen",
            ruta_destino=str(tmp_path),
        )
        assert "[OK]" in res_aprob
        res_av = gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="avanzar",
            fase=2,
            contenido="| Pacientes | Personal Médico | Sí | No | Registros Médicos |",
            ruta_destino=str(tmp_path),
        )
        assert "[OK]" in res_av

    def test_validador_lista_rechazo_detecta_antipatrones(self, tmp_path):
        from herramientas.arquitectura import gestionar_fase_proyecto_arquitectura
        contenido_invalido = "fecha_cita VARCHAR(50)\nmonto_pago TEXT\nON DELETE CASCADE auditoria"
        res = gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="validar_lista_rechazo",
            contenido=contenido_invalido,
            ruta_destino=str(tmp_path),
        )
        assert "[RECHAZO ENCONTRADO]" in res
        assert "Regla 1" in res
        assert "Regla 3" in res

    def test_matriz_consistencia_cruzada(self, tmp_path):
        from herramientas.arquitectura import gestionar_fase_proyecto_arquitectura
        gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="iniciar",
            contenido="1. Los pacientes deben firmar consentimiento.\n2. Los médicos registran diagnósticos.",
            ruta_destino=str(tmp_path),
        )
        res = gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="validar_consistencia",
            ruta_destino=str(tmp_path),
        )
        assert "Matriz de Consistencia Cruzada" in res
        assert "Veredicto de Consistencia" in res

    def test_generar_informe_verificacion_evidencia_real(self, tmp_path):
        from herramientas.arquitectura import gestionar_fase_proyecto_arquitectura
        gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="iniciar",
            ruta_destino=str(tmp_path),
        )
        res = gestionar_fase_proyecto_arquitectura(
            nombre_proyecto="ClinicaSalud",
            accion="generar_informe",
            contenido="Verificado: pytest tests/test_clinica.py pasó 10/10.\nNo verificado: Cluster PostgreSQL en Kubernetes.\nProblema: Migración de datos legados.",
            ruta_destino=str(tmp_path),
        )
        assert "Informe de Verificación de Arquitectura" in res
        assert "1. Verificado (Con Evidencia Ejecutada)" in res
        assert "2. No Verificado (Entorno Faltante / Simulado)" in res
        assert "3. Problemas Conocidos y Puntos Abiertos" in res
    def test_blueprint_friotrack_telemetria_sin_contaminacion_agro(self, tmp_path):
        """Verifica que el modo neutro genere un Blueprint unicamente con los componentes declarados,
        sin inventar vectores de dominio ni contaminar con terminos ajenos."""
        from herramientas.arquitectura import (
            _inferir_vectores_dominio_red_team,
            generar_blueprint_arquitectura,
        )

        desc = (
            "Sistema de monitoreo de unidades con ingesta periodica, evaluacion de reglas "
            "y emision de alertas operativas."
        )

        vectores = _inferir_vectores_dominio_red_team(desc, ["Unidades", "Sensores"])
        assert vectores == ["nucleo_estructural"]

        res = generar_blueprint_arquitectura(
            nombre_proyecto="MonitorCanario",
            descripcion=desc,
            stack="auto",
            patron="event_driven",
            componentes="Unidades, Ingesta, Reglas, Alertas",
            ruta_destino=str(tmp_path),
            subir_a_github=False,
        )
        assert "[OK]" in res
        archivo_md = tmp_path / "Blueprint_MonitorCanario.md"
        assert archivo_md.exists()
        doc = archivo_md.read_text(encoding="utf-8")

        assert "Arquitectura Orientada a Eventos" in doc
        assert "UNIDADES {" in doc
        assert "ALERTAS {" in doc
        for termino_ajeno in ("finca", "fincas", "riego", "valvula", "humedad_min", "esp32", "camiones", "excursiones_termicas"):
            assert termino_ajeno not in doc.lower(), f"Termino inesperado no declarado: '{termino_ajeno}'"

    def test_blueprint_nextjs_supabase_umarket_sin_alucinaciones(self, tmp_path):
        """Verifica que un proyecto Next.js 16 + React 19 + Supabase con supabase_schema.sql
        use las tecnologías, tablas y roles reales sin alucinar Médico, Angular, NestJS, Prisma ni ILogger."""
        import json
        (tmp_path / "src" / "app").mkdir(parents=True, exist_ok=True)
        (tmp_path / "src" / "app" / "page.tsx").write_text("export default function Page() { return <main>U-Market</main>; }\n", encoding="utf-8")
        (tmp_path / "package.json").write_text(
            json.dumps({
                "name": "u-market",
                "scripts": {"dev": "next dev", "build": "next build", "lint": "eslint"},
                "dependencies": {
                    "next": "16.2.10",
                    "react": "19.2.4",
                    "@supabase/supabase-js": "^2.110.1",
                    "@supabase/ssr": "^0.12.0",
                },
                "devDependencies": {"typescript": "^5"},
            }),
            encoding="utf-8",
        )
        (tmp_path / "supabase_schema.sql").write_text(
            """
            CREATE TABLE IF NOT EXISTS public.profiles (
              id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
              full_name text,
              role text NOT NULL DEFAULT 'buyer' CHECK (role IN ('buyer', 'seller', 'moderator', 'admin')),
              created_at timestamptz NOT NULL DEFAULT now()
            );
            CREATE TABLE IF NOT EXISTS public.listings (
              id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
              seller_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
              title text NOT NULL,
              price numeric(10, 2) NOT NULL CHECK (price >= 0)
            );
            CREATE TABLE IF NOT EXISTS public.reports (
              id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
              listing_id uuid NOT NULL REFERENCES public.listings(id) ON DELETE CASCADE,
              reporter_id uuid NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
              reason text NOT NULL
            );
            """,
            encoding="utf-8",
        )

        desc = (
            "Marketplace universitario UTA en Next.js 16 (App Router) con categorías de tecnología, "
            "libros, salud y bienestar estudiantil."
        )
        res = generar_blueprint_arquitectura(
            nombre_proyecto="u-market",
            descripcion=desc,
            componentes="Autenticacion_Supabase, Listings, Admin_Panel, Almacenamiento_S3",
            ruta_destino=str(tmp_path),
            subir_a_github=False,
        )
        assert "[OK]" in res
        doc = (tmp_path / "Blueprint_u-market.md").read_text(encoding="utf-8")

        # 1. Stack real extraído de package.json
        assert "Next.js 16 (App Router)" in doc
        assert "React 19" in doc
        assert "Supabase" in doc

        # 2. Cero alucinaciones de tecnologías ausentes o actores clínicos
        assert "Médico" not in doc and "Admisión" not in doc
        assert "Angular / NestJS" not in doc
        assert "Prisma ORM" not in doc
        assert "ILogger" not in doc

        # 3. Diagrama ER construido desde las tablas reales de supabase_schema.sql (no carpetas)
        assert "PROFILES {" in doc
        assert "LISTINGS {" in doc
        assert "REPORTS {" in doc
        assert "ADMIN_PANEL {" not in doc
        assert "ALMACENAMIENTO_S3 {" not in doc

        # 4. Verificar también Hoja de Ruta sobre el mismo proyecto (con monolito UI >800 líneas)
        lineas_ui_grandes = "\n".join(f"  const linea_{i} = {i};" for i in range(850))
        (tmp_path / "src" / "app" / "admin_page.tsx").write_text(
            f"export default function AdminPage() {{\n{lineas_ui_grandes}\n  return <div>Admin</div>;\n}}\n",
            encoding="utf-8",
        )
        res_hr = generar_hoja_ruta_refactor(ruta_proyecto=str(tmp_path), subir_a_github=False)
        assert "[OK]" in res_hr
        doc_hr = (tmp_path / "PLAN_REFACTORIZACION_PROFESIONAL.md").read_text(encoding="utf-8")
        assert "Prisma ORM" not in doc_hr
        assert "ILogger" not in doc_hr
        assert "secuenciales fiscales" not in doc_hr
        assert "reserva del secuencial" not in doc_hr
        assert "Prioridad Principal de Refactorización — Deuda Técnica #1 Activa" in doc_hr
        assert "Descomponer los servicios monolíticos de backend detectados (`supabase_schema.sql`)" not in doc_hr

    def test_blueprint_springboot_java_mysql_respeta_manifiesto(self, tmp_path):
        """Verifica que un proyecto Java 21 + Spring Boot + MySQL respete su pom.xml y @Entity reales."""
        (tmp_path / "pom.xml").write_text(
            """<project>
                <properties><java.version>21</java.version></properties>
                <dependencies>
                    <dependency><artifactId>spring-boot-starter-data-jpa</artifactId></dependency>
                    <dependency><artifactId>spring-boot-starter-thymeleaf</artifactId></dependency>
                    <dependency><artifactId>mysql-connector-j</artifactId></dependency>
                </dependencies>
            </project>""",
            encoding="utf-8",
        )
        ent_dir = tmp_path / "src" / "main" / "java" / "com" / "uta"
        ent_dir.mkdir(parents=True, exist_ok=True)
        (ent_dir / "Estudiante.java").write_text(
            "package com.uta;\n@Entity\npublic class Estudiante {\n  private Integer id;\n  private String estCedula;\n  private String estNombre;\n}\n",
            encoding="utf-8",
        )
        res = generar_blueprint_arquitectura(
            nombre_proyecto="SistemaEstudiantesUTA",
            ruta_destino=str(tmp_path),
            subir_a_github=False,
        )
        assert "[OK]" in res
        doc = (tmp_path / "Blueprint_SistemaEstudiantesUTA.md").read_text(encoding="utf-8")
        assert "Java 21" in doc and "Spring Boot" in doc and "MySQL" in doc
        assert "ESTUDIANTE {" in doc
        assert "estCedula" in doc
        assert "Prisma ORM" not in doc
        assert "ILogger" not in doc


