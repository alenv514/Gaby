# =============================================================================

# herramientas/_arq_hoja_ruta_y_scaffolding.py — Hoja de Ruta Feathers y Scaffolding

# =============================================================================

import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from ._arq_analisis_estatico import (
    _analizar_metricas_completas_proyecto,
    _es_carpeta_desktop_raiz,
    _inferir_ecosistema_universal,
    _resolver_directorio_proyecto,
)
from ._arq_diagramas_y_qa import (
    _descubrir_componentes_desde_repo,
    _registrar_exito_generacion,
    _validar_coherencia_documento_arquitectura,
    _verificar_y_bloquear_entrega,
)

def generar_hoja_ruta_refactor(
    ruta_proyecto: str = ".",
    nombre_archivo: str = "PLAN_REFACTORIZACION_PROFESIONAL.md",
    subir_a_github: bool = False,
) -> str:
    """Nivel de riesgo: Nivel 1 (Reversible; Nivel 2 si publica en GitHub).
    Audita el proyecto con métricas reales, clasifica las deudas técnicas por severidad estricta
    y genera una Hoja de Ruta de Refactorización Profesional en Markdown basada en la Ley de Feathers
    (arnés de pruebas antes de modificar persistencia o lógica de negocio), Criterios de Aceptación (DoD),
    riesgos, mitigaciones, plan de rollback y protocolo Git estándar.
    """
    from core.modelo_proyecto import verificar_requisitos_generador
    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not ruta_dir.exists() or not ruta_dir.is_dir():
        _, _, msg_err = verificar_requisitos_generador("hoja_ruta", argumentos={"directorio_inexistente": True})
        return f"{msg_err} ({ruta_dir})"

    datos = _analizar_metricas_completas_proyecto(ruta_dir)
    if datos.get("vacio"):
        _, _, msg_err = verificar_requisitos_generador("hoja_ruta", argumentos={"vacio": True})
        return f"[INFO] {msg_err} ('{ruta_dir.name}')"


    from core.hechos_proyecto import extraer_hechos_proyecto
    from core.modelo_proyecto import obtener_modelo_para_generador

    modelo_hr = obtener_modelo_para_generador(ruta_dir, nombre_proyecto=ruta_dir.name)
    hechos = extraer_hechos_proyecto(ruta_dir)
    m = datos["m"]
    stack_info = (
        (modelo_hr.get("stack") or {}).get("verificado")
        or hechos.get("stack_verificado")
        or ", ".join(datos["stack_info"])
    )
    total_archivos = datos["total_archivos"]
    total_lineas = datos["total_lineas"]
    puntaje = datos["puntaje"]
    es_repo_local = (ruta_dir / ".git").exists()

    # Formatear listas de hallazgos reales del proyecto
    items_seguridad = "\n".join(f"- 🚨 **Riesgo:** {s}" for s in m.get("seguridad", [])) or "- ✓ No se detectaron secretos ni riesgos críticos de seguridad inmediatos."
    items_higiene = "\n".join(f"- ⚠️ {h}" for h in m.get("higiene_git", [])) or "- ✓ Repositorio Git limpio sin artefactos de compilación rastreados."
    items_criticos = "\n".join(f"- 🛑 `{c}`" for c in m.get("criticos", [])) or "- ✓ Cero archivos monolíticos >800 líneas."
    items_alertas = "\n".join(f"- ⚠️ `{a}`" for a in m.get("alertas", [])) or "- ✓ Cero archivos en alerta >300 líneas."
    items_acoplamiento = "\n".join(f"- ⚡ `{ac}`" for ac in m.get("acoplamiento_bd", [])) or "- ✓ Capas de persistencia desacopladas o sin acoplamiento severo detectado."

    cd = m.get("catch_desglose", {})
    total_c = cd.get("total", 0)
    vacios_c = cd.get("vacios", 0)
    def_c = cd.get("default", 0)
    resumen_catch = f"{total_c} bloques `catch` en total ({vacios_c} vacíos literales, {def_c} que devuelven null/default sin registrar contexto)" if total_c else f"{m.get('excepts', 0)} bloques genéricos o silenciosos detectados."

    # Detección contextual del stack tecnológico dominante
    es_flutter = (
        any("flutter" in s.lower() or "dart" in s.lower() for s in datos["stack_info"])
        or (ruta_dir / "pubspec.yaml").exists()
        or (ruta_dir.exists() and any(ruta_dir.rglob("*.dart")))
    )
    es_angular_ionic = (not es_flutter) and (
        any("angular" in s.lower() or "ionic" in s.lower() for s in datos["stack_info"])
        or (ruta_dir / "angular.json").exists()
        or (ruta_dir / "ionic.config.json").exists()
        or (ruta_dir / "capacitor.config.ts").exists()
        or (ruta_dir / "capacitor.config.json").exists()
    )
    es_kotlin = (not es_flutter and not es_angular_ionic) and (
        any("kotlin" in s.lower() for s in datos["stack_info"])
        or (ruta_dir / "build.gradle.kts").exists()
        or (ruta_dir / "settings.gradle.kts").exists()
        or (ruta_dir.exists() and (any(ruta_dir.rglob("*.kt")) or any(ruta_dir.rglob("*.kts"))))
    )
    es_node_postgres = (not es_flutter and not es_angular_ionic and not es_kotlin) and (
        (ruta_dir / "package.json").exists() and any("postgres" in s.lower() or "pg" in s.lower() for s in datos["stack_info"])
    )
    es_php = (not es_flutter and not es_angular_ionic and not es_kotlin and not es_node_postgres) and (any("php" in s.lower() for s in datos["stack_info"]) or (ruta_dir / "composer.json").exists() or (ruta_dir / "index.php").exists())
    es_dotnet = (not es_flutter and not es_angular_ionic and not es_kotlin and not es_node_postgres) and (any(".net" in s.lower() or "c#" in s.lower() for s in datos["stack_info"]) or any(ruta_dir.glob("*.sln*")) or list(ruta_dir.glob("*/*.csproj")))
    es_ts_node = (not es_flutter and not es_angular_ionic and not es_kotlin and not es_node_postgres) and (any("typescript" in s.lower() or "node" in s.lower() for s in datos["stack_info"]) or (ruta_dir / "package.json").exists() or (ruta_dir / "tsconfig.json").exists())
    es_python = (not es_flutter and not es_angular_ionic and not es_kotlin and not es_node_postgres) and (any("python" in s.lower() or "pytest" in s.lower() for s in datos["stack_info"]) or (ruta_dir / "pyproject.toml").exists())
    es_java = (not es_flutter and not es_angular_ionic and not es_kotlin and not es_node_postgres) and (any("java" in s.lower() or "maven" in s.lower() or "gradle" in s.lower() for s in datos["stack_info"]) or (ruta_dir / "pom.xml").exists() or (ruta_dir / "build.gradle").exists())

    if es_flutter:
        titulo_fases = "Estrategia de Refactorización Flutter / Dart / Clean Architecture"
        fase1_acciones = (
            "1. Externalizar endpoints base, llaves de API y credenciales usando `--dart-define` o paquetes seguros como `flutter_dotenv` fuera de Git.\n"
            "  2. Forzar transporte HTTPS en todas las llamadas de red y aplicar certificado pinning en clientes Dio / HttpClient para mitigar ataques Man-in-the-Middle.\n"
            "  3. Validar y sanitizar entradas de usuario en `TextFormField` con validadores de esquema."
        )
        fase1_dod = "Cero API keys hardcodeadas en código Dart; tráfico de red 100% cifrado sobre HTTPS."
        fase1_rollback = "Mantener respaldo de configuración de entorno local."

        fase2_acciones = (
            "1. **Ley de Feathers (Arnés de Caracterización Obligatorio):** Configurar `flutter_test` y herramientas de mocking (`mocktail` o `mockito`) en `pubspec.yaml`.\n"
            "  2. Implementar pruebas unitarias de caracterización para UseCases, Repositorios y Blocs/Cubits existentes, congelando el comportamiento actual antes de modificar persistencia o estado.\n"
            "  3. Implementar pruebas de widget (`testWidgets`) para componentes visuales clave."
        )
        fase2_dod = "Ejecución de `flutter test` pasando al 100% como arnés de caracterización inmutable."
        fase2_rollback = "Desactivar suite de tests temporalmente."

        fase3_acciones = (
            "1. Auditar todos los StatefulWidget y controladores (`TextEditingController`, `AnimationController`, `ScrollController`) asegurando su destrucción en `dispose()` para erradicar fugas de memoria.\n"
            "  2. Proteger todas las invocaciones a `setState()` tras operaciones asíncronas (`await`) con la guarda obligatoria `if (!mounted) return;` para evitar excepciones `StateError`.\n"
            "  3. Asegurar inmutabilidad en modelos de dominio y entidades con paquetes como `freezed` o clases inmutables con `@immutable`."
        )
        fase3_dod = "Cero fugas de controladores en dispose(); todas las llamadas a setState() protegidas por if (!mounted) return."
        fase3_rollback = "Revertir cambios de controladores y persistencia en rama de respaldo."

        fase4_acciones = (
            "1. Desacoplar la capa de presentación de la capa de datos: prohibido instanciar llamadas HTTP o controladores dentro del método `Widget build()`.\n"
            "  2. Implementar gestión de estado reactiva y desacoplada mediante BLoC, Cubit o Riverpod, canalizando los eventos a través de UseCases y Repositorios inyectados bajo la suite verde de la Fase 2."
        )
        fase4_dod = "Arquitectura Clean implementada; método build() libre de efectos secundarios y llamadas HTTP directas."
        fase4_rollback = "Mantener servicios y UseCases anteriores."

        fase5_acciones = (
            "1. Blindar `.gitignore` para excluir estrictamente `build/`, `.dart_tool/`, `.flutter-plugins`, `.flutter-plugins-dependencies` y paquetes compilados.\n"
            "  2. Ejecutar `git rm -r --cached build/ .dart_tool/` si se rastrearon artefactos temporales en Git.\n"
            "  3. Auditar excepciones no controladas capturándolas con `runZonedGuarded` y logging centralizado."
        )
        fase5_dod = "git ls-files libre de binarios y cachés temporales; flutter analyze pasa con 0 errores y cero excepciones silenciadas."
        fase5_rollback = "Ninguno (operación de configuración Git)."

        fase6_acciones = (
            "1. Descomponer Widgets monolíticos (>250 líneas) en componentes modulares reutilizables y extraer estilos a un `ThemeData` centralizado.\n"
            "  2. Organizar la estructura de carpetas por módulos funcionales (`lib/features/<modulo>/{presentation, domain, data}`)."
        )
        fase6_dod = "Widgets modulares <250 líneas y árbol de carpetas Feature-First ordenado."
        fase6_rollback = "Restaurar vistas desde control de versiones."

        test_cmd_ejemplo = "flutter test"

    elif es_angular_ionic:
        titulo_fases = "Estrategia de Refactorización Angular / Ionic / Standalone"
        fase1_acciones = (
            "1. Extraer secretos y URLs de API hacia `src/environments/environment.ts` y asegurar su exclusión de repositorios públicos.\n"
            "  2. Proteger tokens JWT almacenándolos en almacenamiento seguro (Capacitor Secure Storage o cookies HttpOnly), erradicando el uso inseguro de `localStorage` en texto plano."
        )
        fase1_dod = "Cero secretos en código; tokens protegidos contra ataques XSS en almacenamiento seguro."
        fase1_rollback = "Restaurar environment local."

        fase2_acciones = (
            "1. **Ley de Feathers (Arnés de Caracterización Obligatorio):** Configurar Jasmine/Karma o Jest para pruebas unitarias en `angular.json` o `package.json`.\n"
            "  2. Implementar pruebas unitarias de caracterización para servicios `@Injectable`, guards y flujos críticos antes de alterar la lógica o el DOM."
        )
        fase2_dod = "Ejecución de `ng test` o `npm test` pasando al 100% como arnés de caracterización inmutable."
        fase2_rollback = "Desactivar suite de tests temporalmente."

        fase3_acciones = (
            "1. Erradicar fugas de memoria en suscripciones RxJS en componentes sustituyendo `.subscribe()` por el operador `takeUntilDestroyed()`, pipe `async` en plantillas o Signals de Angular.\n"
            "  2. Prohibir la manipulación directa del DOM con `document.*` o `ElementRef.nativeElement` directo; emplear enlaces de plantilla y `Renderer2` para garantizar compatibilidad SSR y seguridad."
        )
        fase3_dod = "Todas las suscripciones RxJS gestionadas con takeUntilDestroyed() o pipe async; cero manipulación directa con document.*."
        fase3_rollback = "Revertir commit de suscripciones en rama de respaldo."

        fase4_acciones = (
            "1. Migrar páginas y componentes a Standalone Components (`standalone: true`) eliminando módulos masivos obsoletos (`NgModule`).\n"
            "  2. Desacoplar vistas `ion-*` de llamadas HTTP directas canalizándolas a través de servicios `@Injectable` e interceptores globales (`HttpInterceptorFn`) bajo la suite verde."
        )
        fase4_dod = "Migración a Standalone Components completada; manejo centralizado de errores HTTP vía Interceptores."
        fase4_rollback = "Mantener enrutamiento anterior."

        fase5_acciones = (
            "1. Blindar `.gitignore` excluyendo estrictamente `node_modules/`, `dist/`, `.angular/`, `www/`, y carpetas generadas de Capacitor/Cordova (`ios/App/Pods`, `android/build/`).\n"
            "  2. Limpiar artefactos compilados rastreados con `git rm -r --cached dist/ www/`.\n"
            "  3. Auditar y corregir suscripciones con callbacks de error vacíos o silenciados."
        )
        fase5_dod = "git ls-files libre de artefactos compilados; npm run build ejecuta en limpio; cero errores silenciados."
        fase5_rollback = "Ninguno (operación de configuración Git)."

        fase6_acciones = (
            "1. Modularizar componentes y páginas Ionic dividiéndolos en submódulos de menos de 250 líneas y encapsulando estilos SCSS.\n"
            "  2. Optimizar tiempo de carga inicial aplicando carga perezosa (`loadChildren` / `loadComponent`) en todas las rutas."
        )
        fase6_dod = "Páginas modulares con lazy loading activo y bundle inicial optimizado."
        fase6_rollback = "Restaurar vistas desde control de versiones."

        test_cmd_ejemplo = "ng test" if (ruta_dir / "angular.json").exists() else "npm test"

    elif es_node_postgres:
        titulo_fases = "Estrategia de Refactorización Node.js / Express-NestJS / PostgreSQL"
        fase1_acciones = (
            "1. Mover credenciales de base de datos (`DATABASE_URL`, usuario, contraseña) y secretos JWT fuera del código hacia variables de entorno `.env` leídas con `dotenv` o ConfigService.\n"
            "  2. Erradicar vectores de SQL Injection migrando consultas dinámicas a consultas estrictamente parametrizadas con placeholders (`$1, $2` en `pg` o bindings seguros en ORM).\n"
            "  3. Blindar validación de payloads de entrada con esquemas Zod o DTOs validados con `class-validator`."
        )
        fase1_dod = "Cero consultas SQL interpoladas; validación estricta de esquemas Zod y credenciales cargadas vía .env."
        fase1_rollback = "Mantener respaldo de configuración local."

        fase2_acciones = (
            "1. **Ley de Feathers (Arnés de Caracterización Obligatorio):** Configurar Jest o Vitest junto a Supertest en `package.json`.\n"
            "  2. Construir red de pruebas de caracterización sobre los endpoints y servicios críticos antes de modificar lógica de persistencia o esquemas."
        )
        fase2_dod = "Ejecución de `npm test` pasando al 100% como arnés de caracterización inmutable."
        fase2_rollback = "Desactivar suite de tests temporalmente."

        fase3_acciones = (
            "1. Auditar esquema PostgreSQL: asegurar que todas las Foreign Keys cuenten con índices explícitos (`CREATE INDEX`) y migrar `SERIAL` al estándar `GENERATED ALWAYS AS IDENTITY`.\n"
            "  2. Implementar transacciones ACID consistentes (`BEGIN ... COMMIT/ROLLBACK`) en operaciones multi-tabla y asegurar liberación de clientes en bloques `finally` del pool de conexiones (`client.release()`).\n"
            "  3. Si existen secuencias concurrentes, aplicar bloqueo pesimista `SELECT ... FOR UPDATE` más restricción `UNIQUE` para prevenir duplicados."
        )
        fase3_dod = "Índices en todas las claves foráneas; transacciones atómicas seguras y clientes de pool siempre liberados."
        fase3_rollback = "Revertir migraciones de base de datos."

        fase4_acciones = (
            "1. Desacoplar controladores de consultas directas a PostgreSQL; estructurar capas limpias: Controller -> Service -> Repository.\n"
            "  2. Implementar middleware centralizado de manejo de errores y logging estructurado (Pino / Winston) capturando excepciones asíncronas bajo la suite verde."
        )
        fase4_dod = "Separación estricta Controller -> Service -> Repository; middleware de errores centralizado."
        fase4_rollback = "Mantener arquitectura previa."

        fase5_acciones = (
            "1. Blindar `.gitignore` excluyendo `node_modules/`, `dist/`, `.env`, logs y carpetas de cobertura.\n"
            "  2. Ejecutar `git rm -r --cached dist/ node_modules/` si se rastrearon por error.\n"
            "  3. Auditar bloques catch que devuelven null/vacíos sin registrar contexto en logger."
        )
        fase5_dod = "git ls-files libre de dependencias y artefactos compilados; npm run build compila en limpio; 0 catch silenciosos."
        fase5_rollback = "Ninguno (operación de configuración Git)."

        fase6_acciones = (
            "1. Descomponer controladores o archivos de rutas monolíticos (>250 líneas) en controladores por dominio funcional.\n"
            "  2. Organizar la arquitectura por dominios modulares con DTOs fuertemente tipados."
        )
        fase6_dod = "Archivos de menos de 250 líneas, alta cohesión por dominio y tipado estricto."
        fase6_rollback = "Restaurar controladores desde control de versiones."

        test_cmd_ejemplo = "npm test"

    elif es_kotlin:
        titulo_fases = "Estrategia de Refactorización Kotlin / Coroutines / Clean Architecture"
        fase1_acciones = (
            "1. Migrar consultas SQL con interpolación de cadenas `\"$variable\"` a queries parametrizadas con Exposed DSL/DAO, Room `@Query` o Hibernate con parámetros obligatorios.\n"
            "  2. Mover credenciales, tokens y llaves privadas a variables de entorno (`.env` o System.getenv()) leídas centralizadamente.\n"
            "  3. Validar exhaustivamente payloads de entrada en rutas Ktor o controladores Spring antes de alcanzar el dominio."
        )
        fase1_dod = "Cero consultas SQL interpoladas; credenciales cargadas vía variables de entorno sin secretos en Git."
        fase1_rollback = "Mantener respaldo de configuración local hasta verificar variables de entorno."

        fase2_acciones = (
            "1. **Ley de Feathers (Arnés de Caracterización Obligatorio):** Configurar Kotest o JUnit 5 junto a MockK en `build.gradle.kts`.\n"
            "  2. Implementar pruebas unitarias de caracterización para UseCases y servicios usando `runTest` para verificar corrutinas y flujos de forma determinista antes de modificar la persistencia."
        )
        fase2_dod = "Ejecución de `./gradlew test` pasando al 100% como arnés de caracterización inmutable."
        fase2_rollback = "Desactivar suite de tests temporalmente."

        fase3_acciones = (
            "1. Encapsular operaciones de persistencia en repositorios con transacciones atómicas (ej. `transaction {}` en Exposed o `@Transactional` en Spring/Room).\n"
            "  2. Reemplazar aserciones directas de no-nulidad `!!` por el operador seguro `?.`, el operador Elvis `?:`, o chequeos con `requireNotNull()`/`checkNotNull()`.\n"
            "  3. Asegurar integridad de datos en modelos de dominio usando data classes inmutables (`val`)."
        )
        fase3_dod = "Operaciones de BD atómicas; eliminación del riesgo de KotlinNullPointerException por '!!' en capas de negocio."
        fase3_rollback = "Revertir cambios de modelos en rama de respaldo."

        fase4_acciones = (
            "1. Desacoplar ViewModels/Controllers de llamadas directas a BD; interactuar únicamente a través de casos de uso y repositorios inyectados.\n"
            "  2. Eliminar `GlobalScope.launch/async` sustituyéndolo por concurrencia estructurada (`coroutineScope`, `viewModelScope` o scopes de ciclo de vida).\n"
            "  3. Reemplazar llamadas bloqueantes como `Thread.sleep` dentro de funciones `suspend` por `delay()`, y encapsular llamadas con `runCatching` re-lanzando `CancellationException`."
        )
        fase4_dod = "Concurrencia estructurada verificada; separación Controller/ViewModel -> Service -> Repository; cero GlobalScope."
        fase4_rollback = "Mantener servicios previos."

        fase5_acciones = (
            "1. Blindar `.gitignore` para excluir estrictamente `build/`, `.gradle/`, `.idea/`, `*.class`, `*.hprof` y artefactos compilados.\n"
            "  2. Ejecutar `git rm -r --cached build/ .gradle/` si se han rastreado binarios o cachés en el repositorio.\n"
            "  3. Auditar bloques catch que devuelven null o tragan excepciones sin loguear."
        )
        fase5_dod = "git ls-files libre de binarios compilados; ./gradlew build compila en limpio; cero excepciones silenciadas."
        fase5_rollback = "Ninguno (operación de configuración Git)."

        fase6_acciones = (
            "1. Descomponer archivos o clases Kotlin de más de 300 líneas en componentes modulares y funciones de extensión idiomáticas.\n"
            "  2. Organizar paquetes por dominio funcional (`domain`, `service`, `repository`, `controller`)."
        )
        fase6_dod = "Archivos de menos de 300 líneas, funciones idiomáticas y alta cohesión por paquete."
        fase6_rollback = "Restaurar vistas/clases desde control de versiones."

        test_cmd_ejemplo = "./gradlew test"

    elif es_php:
        titulo_fases = "Estrategia de Refactorización PHP / MVC"
        fase1_acciones = (
            "1. Migrar todas las consultas SQL concatenadas a sentencias preparadas obligatorias con PDO (`$pdo->prepare(...)` + `$stmt->execute(...)`) para eliminar vectores de SQL Injection.\n"
            "  2. Mover credenciales de conexión (host, usuario, contraseña) de `database.php` o `config.php` hacia variables de entorno fuera del control de versiones.\n"
            "  3. Sanitizar y validar los datos de entrada superglobales (`$_POST`, `$_GET`, `$_REQUEST`) usando `filter_input()` o validadores de esquema."
        )
        fase1_dod = "Cero consultas SQL concatenadas en models/ y controladores; credenciales cargadas vía variables de entorno."
        fase1_rollback = "Mantener copia de database.php legacy hasta verificar conexión exitosa."

        fase2_acciones = (
            "1. **Ley de Feathers (Arnés de Caracterización Obligatorio):** Configurar PHPUnit mediante Composer (`composer require --dev phpunit/phpunit`) o un arnés de pruebas de integración HTTP.\n"
            "  2. Implementar pruebas de caracterización sobre los flujos críticos actuales antes de reescribir o consolidar modelos."
        )
        fase2_dod = "Ejecución de `vendor/bin/phpunit` o pruebas automatizadas pasan al 100% como arnés inmutable."
        fase2_rollback = "Desactivar suite de tests temporalmente."

        fase3_acciones = (
            "1. Reemplazar scripts sueltos en `models/` por clases modelo unificadas orientadas a objetos con métodos CRUD cohesivos.\n"
            "  2. Implementar transacciones atómicas con `$pdo->beginTransaction()` y `$pdo->commit()` en operaciones multi-tabla para evitar estados inconsistentes.\n"
            "  3. Asegurar integridad referencial y claves foráneas en el motor de base de datos."
        )
        fase3_dod = "Scripts sueltos de models/ consolidados en clases cohesivas con transacciones atómicas comprobadas."
        fase3_rollback = "Revertir commit de modelos y restaurar scripts previos en rama de respaldo."

        fase4_acciones = (
            "1. Implementar un Controlador Frontal centralizado en `index.php` con un despachador o enrutador básico.\n"
            "  2. Evitar que las vistas o formularios del cliente invoquen directamente scripts sueltos en `models/` o `controllers/`. Toda petición debe fluir por `index.php?controller=...&action=...` o rutas limpias bajo la suite verde."
        )
        fase4_dod = "Navegación unificada a través del Front Controller; cero llamadas directas a scripts en models/."
        fase4_rollback = "Mantener controladores legacy."

        fase5_acciones = (
            "1. Actualizar `.gitignore` asegurando la exclusión estricta de `vendor/`, `.env`, archivos de sesión, logs y uploads temporales.\n"
            "  2. Si se han trackeado librerías de terceros en el repositorio, ejecutar `git rm -r --cached vendor/` para mantener el árbol liviano.\n"
            "  3. Auditar sentencias try/catch silenciosas y configurar manejador centralizado de errores con `set_error_handler`."
        )
        fase5_dod = "git ls-files no lista dependencias ni secretos; composer install reproduce el entorno en limpio; cero errores silenciados."
        fase5_rollback = "Ninguno (operación de configuración Git)."

        fase6_acciones = (
            "1. Descomponer las vistas PHP/HTML monolíticas en componentes reutilizables (layout principal, cabecera, navegación, pie de página, modales).\n"
            "  2. Aislar las hojas de estilo y scripts propios de las librerías vendoreadas en `assets/` (evitando modificar plugins de terceros)."
        )
        fase6_dod = "Vistas modulares y limpias; scripts propios desacoplados de assets de terceros."
        fase6_rollback = "Restaurar vistas desde control de versiones."

        test_cmd_ejemplo = "vendor/bin/phpunit"

    elif es_dotnet:
        titulo_fases = "Estrategia de Refactorización .NET / C# / Clean Architecture"
        fase1_acciones = (
            "1. Extraer contraseñas, secretos y cadenas de conexión de `appsettings*.json` hacia configuración segura fuera del repositorio (`dotnet user-secrets` o variables de entorno).\n"
            "  2. Asegurar validación estricta de certificados TLS en producción configurando `ServerCertificateCustomValidationCallback` solo en desarrollo.\n"
            "  3. Blindar los DTOs de entrada de endpoints protegidos para excluir campos de privilegio o estado administrativo.\n"
            "  4. Cargar certificados y claves privadas desde variables o almacenes seguros del entorno, nunca desde código fuente."
        )
        fase1_dod = "Cero secretos en Git; validación TLS estricta en producción; DTOs de entrada delimitados."
        fase1_rollback = "Restaurar appsettings local con configuración de entorno."

        fase2_acciones = (
            "1. **Ley de Feathers (Arnés de Caracterización Obligatorio):** Antes de modificar servicios críticos o la persistencia, crear suite de pruebas automatizadas sobre el comportamiento actual.\n"
            "  2. Cubrir con pruebas de caracterización los flujos y validaciones críticas de negocio."
        )
        fase2_dod = "dotnet test pasa al 100% como arnés de caracterización inmutable garantizando cero regresiones antes del refactor."
        fase2_rollback = "Desactivar suite de tests temporalmente."

        fase3_acciones = (
            "1. Implementar transacciones ACID consistentes (`BeginTransactionAsync()`) en operaciones multi-tabla.\n"
            "  2. Incorporar control de concurrencia optimista (`[Timestamp]` o `RowVersion`) en entidades críticas.\n"
            "  3. **Gobernanza de Bloqueos y Concurrencia:** Si se utiliza `SemaphoreSlim(1, 1)` en memoria, tener presente que solo protege una única instancia y no escala en múltiples nodos. **NO removerlo sin implementar bloqueo pesimista en base de datos** (`SELECT ... FOR UPDATE`) respaldado por una restricción `UNIQUE` para evitar registros duplicados o colisiones. El bloqueo en base de datos debe cubrir únicamente la operación crítica y liberarse antes de llamadas externas lentas."
        )
        fase3_dod = "Pruebas de persistencia garantizan transacciones consistentes, bloqueo pesimista en base de datos e integridad concurrente."
        fase3_rollback = "Revertir commit de persistencia."

        fase4_acciones = (
            "1. Descomponer servicios monolíticos aplicando el Principio de Responsabilidad Única (SRP) en sub-servicios especializados con un máximo de 4-5 dependencias por constructor.\n"
            "  2. Extraer controladores que inyectan `IRepository` o `DbContext` directo hacia una Capa de Servicios (`Service Layer`) pura.\n"
            "  3. Ejecutar la suite de pruebas de la Fase 2 tras cada refactorización puntual para asegurar que permanezca en verde."
        )
        fase4_dod = "Controladores y servicios desacoplados; clases de menos de 400 líneas con inyección de dependencias acotada; suite de tests 100% verde."
        fase4_rollback = "Mantener servicios previos."

        fase5_acciones = (
            "1. Ejecutar `git rm -r --cached obj/ bin/` para destrackear artefactos de compilación si están presentes; blindar `.gitignore` para excluir `[Bb]in/`, `[Oo]bj/`, `TestResults/` y `*.user`.\n"
            "  2. Auditar los bloques `catch` y erradicar los bloques que silencian errores o devuelven `null`/default; registrar siempre contexto en el logger (`ILogger<T>`) y centralizar respuestas de error mediante Middleware global con formato RFC 7807 (ProblemDetails)."
        )
        fase5_dod = "git ls-files reporta 0 artefactos obj/bin; cero bloques catch que traguen excepciones sin registrar contexto; compilación limpia."
        fase5_rollback = "Ninguno (operación de configuración Git)."

        fase6_acciones = (
            "1. Trocear componentes de interfaz Blazor / Razor (`.razor`) extensos (>300 líneas) en subcomponentes Razor cohesivos y reutilizables.\n"
            "  2. Extraer estado complejo hacia StateContainers o ViewModels de presentación, y modularizar estilos CSS en archivos CSS aislados (`.razor.css`)."
        )
        fase6_dod = "Componentes Razor <350 líneas con renderizado fluido y estilos CSS aislados."
        fase6_rollback = "Restaurar vistas desde control de versiones."

        test_cmd_ejemplo = "dotnet test"

    elif es_ts_node:
        st_ver_ts = hechos.get("stack_verificado") or "TypeScript / Node.js"
        cliente_ts = hechos.get("cliente_datos_label") or "capa de persistencia tipada"
        titulo_fases = f"Estrategia de Refactorización {st_ver_ts}"
        fase1_acciones = (
            "1. Mover secretos y claves de API de `.env` fuera del repositorio y configurar `.env.example`.\n"
            "  2. Centralizar la validación de sesión/JWT y políticas de acceso en el servidor o base de datos (RLS/guards), sin confiar en cabeceras ni roles manipulables en el cliente.\n"
            "  3. Aplicar validaciones de negocio (límites de precios, cuotas y permisos) en la base de datos o servidor antes de persistir."
        )
        fase1_dod = "Cero secretos en Git; validación de roles y reglas de negocio aplicada en servidor/BD."
        fase1_rollback = "Restaurar variables locales desde .env.backup."

        cmd_test_ts = "npm test" if hechos.get("tiene_script_test") else "npm run lint && npm run build"
        fase2_acciones = (
            "1. **Ley de Feathers (Arnés de Caracterización Obligatorio):** Configurar suite de pruebas automatizadas (Vitest/Playwright) y verificar compilación limpia en `package.json`.\n"
            "  2. Construir red de pruebas de caracterización sobre las rutas y casos de uso críticos antes de modificar lógica de persistencia o esquemas."
        )
        fase2_dod = f"`{cmd_test_ts}` pasa al 100% como arnés de caracterización inmutable."
        fase2_rollback = "Desactivar suite de tests temporalmente."

        fase3_acciones = (
            f"1. Asegurar operaciones atómicas y políticas de integridad referencial en `{cliente_ts}` para operaciones multi-tabla.\n"
            "  2. Validar esquemas de entrada en rutas/acciones antes de interactuar con la base de datos.\n"
            "  3. Aplicar restricciones `CHECK`, `UNIQUE` e índices compuestos en base de datos donde existan operaciones concurrentes."
        )
        fase3_dod = f"Consultas multi-tabla y reglas de dominio protegidas en `{cliente_ts}`."
        fase3_rollback = "Revertir commit de capa de datos."

        fase4_acciones = (
            "1. Extraer lógica de negocio y consultas de datos acopladas en páginas/componentes hacia servicios o módulos de dominio reutilizables.\n"
            "  2. Centralizar el manejo de errores y desacoplar dependencias bajo la verificación de la Fase 2."
        )
        fase4_dod = "Vistas y rutas desacopladas de lógica pesada; compilación y pruebas en verde."
        fase4_rollback = "Mantener arquitectura previa."

        fase5_acciones = (
            "1. Asegurar la exclusión de `node_modules/`, `dist/`, `.next/`, `coverage/` en `.gitignore`.\n"
            "  2. Destrackear dependencias si se encuentran en el historial de Git.\n"
            "  3. Auditar bloques catch que devuelven null o silencian excepciones asíncronas."
        )
        fase5_dod = "git ls-files no contiene node_modules ni dist; npm run build pasa en limpio; cero errores silenciados."
        fase5_rollback = "Ninguno (operación de configuración Git)."

        fase6_acciones = (
            "1. Descomponer componentes de frontend gigantes en submódulos modulares de menos de 300 líneas.\n"
            "  2. Consolidar estilos CSS/Tailwind duplicados y estados de formulario en hooks/componentes reutilizables."
        )
        fase6_dod = "Componentes UI modulares de menos de 300 líneas."
        fase6_rollback = "Restaurar vistas desde control de versiones."

        test_cmd_ejemplo = cmd_test_ts

    elif es_java:
        titulo_fases = "Estrategia de Refactorización Java / Capas (Controller - Service - Repository)"
        fase1_acciones = (
            "1. Reemplazar todas las consultas SQL concatenadas en `Statement` por `PreparedStatement` con parámetros enlazados (`?`) o repositorios JPA/Spring Data parametrizados.\n"
            "  2. Externalizar credenciales JDBC (`DriverManager.getConnection` o `application.properties`) hacia variables de entorno (`DB_URL`, `DB_USER`, `DB_PASSWORD`).\n"
            "  3. Validar DTOs de entrada con Jakarta Bean Validation (`@Valid`, `@NotNull`, `@Size`)."
        )
        fase1_dod = "Cero consultas SQL concatenadas; credenciales fuera del código fuente."
        fase1_rollback = "Restaurar configuración de propiedades local."

        fase2_acciones = (
            "1. **Ley de Feathers (Arnés de Caracterización Obligatorio):** Configurar JUnit 5 y Mockito en `pom.xml` o `build.gradle`.\n"
            "  2. Implementar pruebas unitarias de caracterización para la capa `Service` y repositorios antes de alterar transacciones o modelos."
        )
        fase2_dod = "Ejecución de `mvn test` o `./gradlew test` pasa al 100% como arnés de caracterización inmutable."
        fase2_rollback = "Desactivar suite de tests temporalmente."

        fase3_acciones = (
            "1. Demarcar límites transaccionales con `@Transactional` (o `connection.setAutoCommit(false)` + `commit()/rollback()`) en operaciones que alteren múltiples tablas.\n"
            "  2. Encapsular las entidades de dominio evitando exponer modelos de base de datos directamente en la capa de presentación.\n"
            "  3. Aplicar bloqueos pesimistas (`LockModeType.PESSIMISTIC_WRITE`) en entidades con riesgo de concurrencia de escritura crítica."
        )
        fase3_dod = "Operaciones críticas protegidas por transacciones ACID con rollback ante excepciones."
        fase3_rollback = "Revertir commit de capa de persistencia."

        fase4_acciones = (
            "1. Desacoplar controladores o vistas de las llamadas JDBC/JPA directas introduciendo una capa `Service` y una capa `Repository`/`DAO` claramente separadas.\n"
            "  2. Dividir clases monolíticas (>400 líneas) aplicando el Principio de Responsabilidad Única (SRP) manteniendo la suite de pruebas en verde."
        )
        fase4_dod = "Separación estricta Controller -> Service -> Repository/DAO; suite de pruebas 100% verde."
        fase4_rollback = "Mantener controladores previos."

        fase5_acciones = (
            "1. Blindar `.gitignore` excluyendo `target/`, `build/`, `.gradle/`, `.idea/`, `*.class` y archivos `.jar` compilados.\n"
            "  2. Si existen binarios `.class` o `target/` trackeados en Git, limpiarlos con `git rm -r --cached target/`.\n"
            "  3. Eliminar bloques `catch (Exception e) {}` vacíos usando un manejador centralizado (`@ControllerAdvice` o logger SLF4J)."
        )
        fase5_dod = "git ls-files libre de binarios compilados; compilación limpia con Maven/Gradle; cero catch silenciosos."
        fase5_rollback = "Ninguno (operación de configuración Git)."

        fase6_acciones = (
            "1. Modularizar componentes de presentación y vistas dividiéndolos en subcomponentes de menos de 350 líneas.\n"
            "  2. Organizar paquetes por dominio funcional o capas limpias con alta cohesión."
        )
        fase6_dod = "Clases cohesivas de menos de 350 líneas y paquetes ordenados."
        fase6_rollback = "Restaurar vistas desde control de versiones."

        test_cmd_ejemplo = "mvn test" if (ruta_dir / "pom.xml").exists() else "./gradlew test"

    else:
        eco_u = _inferir_ecosistema_universal(ruta_dir, datos["stack_info"])
        st_nom = eco_u["nombre_stack"]
        cmd_u = eco_u["comando_test"]
        git_ign = eco_u["artefactos_gitignore"]
        deps_man = ", ".join(m.get("dependencias_manifiesto", [])[:8]) or "sin dependencias externas declaradas"
        titulo_fases = f"Estrategia de Refactorización Modular ({st_nom})"
        fase1_acciones = (
            f"1. Extraer secretos, tokens y credenciales de configuración en **{st_nom}** fuera del repositorio hacia `.env` o variables de entorno del sistema.\n"
            "  2. Blindar consultas de datos y entradas externas mediante parámetros preparados y validación estricta de esquemas."
        )
        fase1_dod = "Cero secretos expuestos en código fuente; entradas validadas."
        fase1_rollback = "Restaurar configuración de entorno local."

        fase2_acciones = (
            f"1. **Ley de Feathers (Arnés de Caracterización Obligatorio):** Configurar y ejecutar la suite de pruebas nativa de **{st_nom}** (`{cmd_u}`) cubriendo los servicios y casos de uso críticos antes de modificar lógica o persistencia.\n"
            "  2. Asegurar que la suite pase al 100% como línea base inmutable."
        )
        fase2_dod = f"Ejecución de `{cmd_u}` pasando al 100% como arnés de caracterización inmutable."
        fase2_rollback = "Desactivar suite de tests temporalmente."

        fase3_acciones = (
            f"1. Asegurar integridad referencial y transacciones atómicas en la capa de persistencia del proyecto ({deps_man}).\n"
            "  2. Desacoplar las reglas de dominio de los adaptadores de base de datos o transporte HTTP y asegurar bloqueos transaccionales apropiados."
        )
        fase3_dod = "Lógica de negocio encapsulada con pruebas de consistencia y transacciones ACID."
        fase3_rollback = "Revertir commit de capa de persistencia."

        fase4_acciones = (
            "1. Implementar separación estricta de responsabilidades: Entrada/Handlers -> Servicios/Dominio -> Repositorios/Persistencia.\n"
            "  2. Dividir clases o módulos monolíticos aplicando SRP bajo la red verde de pruebas."
        )
        fase4_dod = "Handlers/Controladores desacoplados de la persistencia y suite de pruebas en verde."
        fase4_rollback = "Mantener controladores legacy."

        fase5_acciones = (
            f"1. Blindar `.gitignore` excluyendo artefactos propios de **{st_nom}** (`{git_ign}`).\n"
            "  2. Confirmar working tree limpio con `git status`.\n"
            f"  3. {eco_u['regla_errores'].strip()}"
        )
        fase5_dod = "Repositorio limpio de binarios y artefactos generados; manejo de errores trazable sin silenciamiento."
        fase5_rollback = "Ninguno (operación de configuración Git)."

        fase6_acciones = (
            "1. Descomponer los archivos monolíticos identificados en paquetes o módulos cohesivos de menos de 400 líneas respetando la estructura idiomática del lenguaje."
        )
        fase6_dod = "Módulos cohesivos (<400 líneas) con bajo acoplamiento."
        fase6_rollback = "Restaurar módulos desde control de versiones."

        test_cmd_ejemplo = cmd_u

    # =========================================================================
    # RECONCILIADOR DINÁMICO DE FASES (Coherencia 100% entre Sección 1 y Sección 2)
    # Elimina textos estáticos contradictorios e inyecta los archivos y líneas reales
    # =========================================================================
    todos_monolitos = m.get("criticos", []) + m.get("alertas", [])
    ext_ui = (".razor", ".tsx", ".jsx", ".vue", ".html", ".css", ".scss")
    ext_sql_schema = (".sql", ".prisma", ".graphql")
    archivos_sql_extensos = [x.split(" (")[0] for x in todos_monolitos if x.split(" (")[0].lower().endswith(ext_sql_schema)]
    monolitos_backend = [x.split(" (")[0] for x in todos_monolitos if not x.split(" (")[0].lower().endswith(ext_ui + ext_sql_schema)]
    monolitos_ui = [x.split(" (")[0] for x in todos_monolitos if x.split(" (")[0].lower().endswith(ext_ui)]
    criticos_ui = [x.split(" (")[0] for x in m.get("criticos", []) if x.split(" (")[0].lower().endswith(ext_ui)]

    # FASE 1: Seguridad Crítica Inmediata
    hallazgos_seg = m.get("seguridad", [])
    if hallazgos_seg:
        acciones_seg_din = [
            f"{idx}. Resolver hallazgo crítico en `{h.split(' (', 1)[0]}`: {h.split(' (', 1)[1].rstrip(')') if ' (' in h else h}."
            for idx, h in enumerate(hallazgos_seg[:6], 1)
        ]
        if es_php and any("SQLi" in h for h in hallazgos_seg):
            acciones_seg_din.append(f"{len(acciones_seg_din)+1}. Migrar consultas concatenadas a sentencias preparadas con `PDO::prepare` y parámetros enlazados.")
        elif es_java and any("SQLi" in h for h in hallazgos_seg):
            acciones_seg_din.append(f"{len(acciones_seg_din)+1}. Reemplazar `Statement` concatenado por `PreparedStatement` con parámetros `?`.")
        elif es_dotnet and any("ServerCertificateCustomValidationCallback" in h for h in hallazgos_seg):
            acciones_seg_din.append(f"{len(acciones_seg_din)+1}. Configurar validación TLS estricta en producción; condicionar el bypass exclusivamente a `builder.Environment.IsDevelopment()`.")
        fase1_acciones = "\n  ".join(acciones_seg_din)
        fase1_dod = "Riesgos críticos de la Sección 1.A cerrados (validación TLS estricta en producción, consultas parametrizadas y cero secretos expuestos)."
    else:
        fase1_acciones = (
            "1. **[✅ DIAGNÓSTICO DE SEGURIDAD LIMPIO]:** No se detectaron secretos en texto plano en archivos de configuración ni bypasses de certificados TLS/autorización activos.\n"
            "  2. **Mantenimiento Preventivo:** Conservar credenciales y claves exclusivamente en variables de entorno o gestores de secretos fuera de Git."
        )
        fase1_dod = "Verificación continua sin secretos ni bypasses TLS en el repositorio."

    # FASE 2: Red de Pruebas de Caracterización (Feathers)
    objetivos_feathers = monolitos_backend or monolitos_ui
    if objetivos_feathers:
        fase2_acciones = (
            f"1. **Ley de Feathers (Arnés de Caracterización Obligatorio):** Antes de refactorizar los módulos críticos detectados (`{', '.join(objetivos_feathers[:4])}`), asegurar la línea base ejecutable (`{test_cmd_ejemplo}`).\n"
            "  2. Garantizar que el linter, el tipado estático y la compilación/pruebas pasen al 100% antes y después de cada extracción de componente o servicio."
        )
        fase2_dod = f"Ejecución de `{test_cmd_ejemplo}` pasando al 100% como arnés de verificación inmutable garantizando cero regresiones."

    # FASE 3: Integridad de Negocio y Persistencia
    hallazgos_neg = m.get("acoplamiento_bd", [])
    tiene_semaphore_critico = any("SemaphoreSlim(1, 1)" in h or "SemaphoreSlim" in h for h in hallazgos_neg)
    if hallazgos_neg:
        acciones_neg_din = [
            f"{idx}. Atender en `{h.split(' (', 1)[0]}`: {h.split(' (', 1)[1].rstrip(')') if ' (' in h else h}."
            for idx, h in enumerate(hallazgos_neg[:6], 1)
        ]
        if tiene_semaphore_critico:
            acciones_neg_din.append(
                f"{len(acciones_neg_din)+1}. ⚠️ **Gobernanza de Bloqueos y Concurrencia:** El bloqueo con `SemaphoreSlim(1, 1)` previene colisiones en una única instancia, pero no protege despliegues multi-instancia o contenedores. **NO removerlo sin implementar bloqueo pesimista en base de datos** (`SELECT ... FOR UPDATE`) con restricción `UNIQUE` para evitar registros duplicados o colisiones concurrentes. El bloqueo en base de datos debe envolver exclusivamente la operación crítica y liberarse inmediatamente ANTES de iniciar llamadas externas lentas."
            )
        fase3_acciones = "\n  ".join(acciones_neg_din)
        fase3_dod = (
            "Pruebas de persistencia garantizan transacciones consistentes, bloqueo pesimista en base de datos e integridad concurrente."
            if tiene_semaphore_critico
            else "Operaciones de persistencia desacopladas, íntegras y protegidas por reglas de base de datos."
        )
    elif archivos_sql_extensos:
        cliente_bd = hechos.get("cliente_datos_label") or "motor de base de datos"
        fase3_acciones = (
            f"1. Organizar el esquema SQL extenso detectado (`{', '.join(archivos_sql_extensos)}`) en archivos de migración modulares y versionados (`01_tablas_base.sql`, `02_politicas_rls.sql`, `03_funciones_triggers.sql`) para facilitar el mantenimiento evolutivo.\n"
            f"  2. Mantener las invariantes de negocio aplicadas directamente en la base de datos (`CHECK`, `UNIQUE`, políticas RLS y funciones en `{cliente_bd}`)."
        )
        fase3_dod = f"Esquema `{', '.join(archivos_sql_extensos)}` modularizado en migraciones versionadas con políticas y restricciones activas."

    subtitulo_fase3 = (
        "Prevención de datos corruptos, bloqueos pesimistas en BD y consistencia concurrente."
        if tiene_semaphore_critico
        else "Prevención de datos corruptos, integridad referencial, políticas de acceso en BD y control de concurrencia."
    )
    mitigacion_fase3 = (
        "Delimitar bloqueos pesimistas estrictamente a la operación crítica en BD y liberarlos antes de llamadas externas."
        if tiene_semaphore_critico
        else "Delimitar transacciones y bloqueos estrictamente a las operaciones de escritura críticas y liberarlos antes de llamadas de red externas."
    )

    # FASE 4: Desacoplamiento de Capas y Lógica de Datos
    if monolitos_backend:
        lineas_f4 = [
            f"1. Descomponer los servicios monolíticos de backend detectados (`{', '.join(monolitos_backend[:5])}`) aplicando el Principio de Responsabilidad Única (SRP) en servicios especializados con inyección de dependencias acotada (máximo 4-5 dependencias por constructor).",
            "2. Validar que la línea base verificada en la Fase 2 continúe pasando al 100% (Green) tras cada refactorización puntual sin introducir regresiones.",
        ]
        fase4_acciones = "\n  ".join(lineas_f4)
        fase4_dod = "Controladores y servicios desacoplados; clases de menos de 400 líneas con inyección de dependencias acotada; suite de tests 100% verde."
    elif monolitos_ui:
        lineas_f4 = [
            f"1. Extraer las consultas directas a datos y la lógica de negocio incrustada dentro de los módulos de interfaz extensos (`{', '.join(monolitos_ui[:4])}`) hacia servicios o controladores dedicados.",
            f"2. Verificar con `{test_cmd_ejemplo}` que cada extracción mantenga intactos los tipos y el comportamiento actual.",
        ]
        fase4_acciones = "\n  ".join(lineas_f4)
        fase4_dod = f"Páginas y componentes (`{', '.join(monolitos_ui[:3])}`) libres de consultas directas acopladas; lógica delegada a hooks/servicios de dominio."

    # FASE 5: Higiene de Repositorio y Manejo de Errores
    hallazgos_git = m.get("higiene_git", [])
    lineas_f5 = []
    if hallazgos_git:
        lineas_f5.extend([f"{idx}. {h}." for idx, h in enumerate(hallazgos_git, 1)])
    else:
        lineas_f5.append(
            "1. **[✅ HIGIENE GIT VERIFICADA]:** El repositorio se encuentra limpio con 0 artefactos de compilación (`obj/`, `bin/`, `node_modules/`, `target/`) rastreados. Conservar el `.gitignore` actual."
        )

    if total_c > 0 and (vacios_c + def_c) > 0:
        lineas_f5.append(
            f"{len(lineas_f5)+1}. Auditar los {total_c} bloques `catch` y corregir prioritariamente los **{vacios_c + def_c} bloques que silencian errores o devuelven `null`/default** sin registrar contexto en el logger."
        )
    fase5_acciones = "\n  ".join(lineas_f5)
    fase5_dod = "Índice de Git limpio (0 artefactos rastreados) y cero bloques catch que silencien excepciones sin contexto."

    # FASE 6: Descomposición de Monolitos UI (Prioridad dinámica si es la deuda #1 del proyecto)
    es_deuda_ui_prioritaria = bool(criticos_ui) or (bool(monolitos_ui) and not bool(monolitos_backend))
    if es_deuda_ui_prioritaria:
        prioridad_fase6 = (
            "🔴 **ALTA (Prioridad Principal de Refactorización — Deuda Técnica #1 Activa)** — "
            f"Los archivos de interfaz y páginas detectados (`{', '.join(monolitos_ui[:4])}`) concentran la mayor complejidad estructural del proyecto (>700–1,300 líneas) y deben intervenirse de forma prioritaria."
        )
        severidad_tabla_f6 = "🔴 Alta (Deuda #1 Activa)"
    else:
        prioridad_fase6 = "🟢 **BAJA (Severidad 6)** — Ergonomía de desarrollo, carga diferida y componentes de presentación limpios."
        severidad_tabla_f6 = "🟢 Baja"

    if monolitos_ui:
        if es_dotnet:
            fase6_acciones = (
                f"1. Trocear las vistas Blazor/Razor y componentes de interfaz extensos detectados (`{', '.join(monolitos_ui[:6])}`) en subcomponentes Razor cohesivos de menos de 350 líneas.\n"
                "  2. Extraer estado complejo hacia StateContainers o ViewModels de presentación, y modularizar estilos CSS en archivos CSS aislados (`.razor.css`)."
            )
        else:
            fase6_acciones = (
                f"1. Trocear prioritariamente los componentes y páginas monolíticas detectadas (`{', '.join(monolitos_ui[:6])}`) en subcomponentes cohesivos por sección funcional (tablas, modales, filtros, menús y tarjetas) de menos de 300 líneas.\n"
                "  2. Extraer lógica de presentación repetida y estados de formulario hacia hooks y componentes reutilizables."
            )
        fase6_dod = f"Monolitos UI (`{', '.join(monolitos_ui[:3])}`) descompuestos en subcomponentes modulares (<300–350 líneas) con responsabilidad visual única."

    # Commit y rama stack-aware según deuda activa real
    if not hallazgos_seg and (criticos_ui or (monolitos_ui and not monolitos_backend)):
        rama_git_ejemplo = "refactor/modularizar-ui-monolitos"
        commit_sec_ejemplo = 'git commit -m "refactor(ui): descomponer monolitos de interfaz en subcomponentes y hooks de dominio"'
    elif es_dotnet:
        rama_git_ejemplo = "refactor/fase1-seguridad"
        commit_sec_ejemplo = 'git commit -m "sec(auth): asegurar validacion TLS estricta y mover credenciales a User Secrets"'
    elif es_flutter:
        rama_git_ejemplo = "refactor/fase1-seguridad"
        commit_sec_ejemplo = 'git commit -m "sec(auth): externalizar credenciales con dart-define y aplicar TLS pinning"'
    else:
        rama_git_ejemplo = "refactor/fase1-seguridad"
        commit_sec_ejemplo = 'git commit -m "sec(auth): extraer credenciales a variables de entorno y parametrizar consultas SQL"'

    etiqueta_sev_monolitos = (
        "Deuda Técnica Principal Activa — Prioridad Alta"
        if (m.get("criticos") and not hallazgos_seg)
        else "Severidad 4 a 6 — Estructural"
    )

    fuentes_mod = sorted({
        str(f.get("archivo"))
        for f in (modelo_hr.get("registro_fuentes") or [])
        if isinstance(f, dict) and f.get("archivo")
    })
    resumen_modelo_hr = (
        f"- **Artefactos del Modelo (`modelo_proyecto.json`):** "
        f"{len(modelo_hr.get('tablas') or [])} tablas | "
        f"{len(modelo_hr.get('endpoints') or [])} endpoints | "
        f"fuentes: {', '.join(f'`{x}`' for x in fuentes_mod[:6]) or 'solo código en disco'}\n"
    )

    doc = f"""# Hoja de Ruta de Refactorización Profesional: {ruta_dir.name}

- **Fecha de Auditoría:** {datetime.now().strftime('%Y-%m-%d %H:%M')}
- **Arquitecta de Software:** Gaby (Asistente de Arquitectura de Alen)
- **Stack Detectado:** {stack_info}
{resumen_modelo_hr}- **Escala Real:** {total_archivos} archivos de código fuente (excluyendo artefactos de compilación y librerías externas) | {total_lineas:,} líneas de código
- **Salud Arquitectónica Inicial:** **{puntaje}/100** *(Puntaje ponderado: 100 base - deducciones por vulnerabilidades de seguridad, monolitos >800L, acoplamiento de persistencia y excepciones silenciosas)*
- **Principio Rector:** Prioridad técnica por severidad real y Ley de Feathers (Seguridad y Arnés de Pruebas ANTES que modificaciones de persistencia o cosmética).

---

## 1. Diagnóstico Real y Métricas Verificables

Métricas correspondientes **exclusivamente al código fuente propio del proyecto** (descartando librerías de terceros en `vendor/`, `assets/`, plugins y artefactos de compilación):

### A. Seguridad y Autorización (Severidad 1 - Crítica)
{items_seguridad}

### B. Integridad de Negocio y Persistencia (Severidad 2 - Alta)
{items_acoplamiento}
- **Manejo de Errores y Excepciones:** {resumen_catch}

### C. Higiene de Repositorio y Git (Severidad 3 - Media)
{items_higiene}

### D. Monolitos y Complejidad Estructural ({etiqueta_sev_monolitos})
**Archivos Monolíticos Críticos (>800 líneas):**
{items_criticos}

**Archivos en Alerta de Tamaño (>300 líneas):**
{items_alertas}

---

## 2. Hoja de Ruta por Fases: {titulo_fases}

```mermaid
flowchart TD
    F1["Fase 1: Seguridad Crítica\n(Hotfix: TLS, credenciales y validación)"] --> F2["Fase 2: Red de Pruebas (Feathers)\n(Arnés de caracterización antes de modificar)"]
    F2 --> F3["Fase 3: Integridad & Persistencia\n(Transacciones ACID y bloqueos pesimistas en BD)"]
    F3 --> F4["Fase 4: Desacoplamiento & God Services\n(Descomposición SRP bajo suite verde)"]
    F4 --> F5["Fase 5: Higiene & Errores\n(Limpieza Git y erradicación de catch silenciosos)"]
    F5 --> F6["Fase 6: Modularización UI\n(Subcomponentes de interfaz y vistas limpias)"]
```

---

### Fase 1: Seguridad Crítica Inmediata (Hotfix)
- **Prioridad:** 🔴 **CRÍTICA (Severidad 1)** — Riesgo activo de compromiso o fuga de credenciales.
- **Acciones Técnicas:**
  {fase1_acciones}
- **Criterio de Terminado (Definition of Done):**
  - {fase1_dod}
- **Riesgo & Rollback:**
  - *Riesgo:* Fallos de autenticación o conexión si no se configuran correctamente las credenciales locales.
  - *Mitigación:* Proveer archivos de plantilla de entorno y verificar conexiones antes del despliegue.

---

### Fase 2: Red de Seguridad de Tests (Test Harness OBLIGATORIO)
- **Prioridad:** 🟠 **ALTA (Severidad 2 - Ley de Feathers)** — Sin pruebas automatizadas de caracterización, cualquier refactorización posterior corrompe el comportamiento en producción.
- **Acciones Técnicas:**
  {fase2_acciones}
- **Criterio de Terminado (Definition of Done):**
  - {fase2_dod}
- **Riesgo & Rollback:**
  - *Riesgo:* Tests inestables o que dependen de infraestructura externa.
  - *Mitigación:* Usar mocks en memoria o contenedores locales efímeros para garantizar determinismo.

---

### Fase 3: Integridad del Negocio y Persistencia
- **Prioridad:** 🟠 **ALTA (Severidad 3)** — {subtitulo_fase3}
- **Acciones Técnicas:**
  {fase3_acciones}
- **Criterio de Terminado (Definition of Done):**
  - {fase3_dod}
- **Riesgo & Rollback:**
  - *Riesgo:* Deadlocks en la base de datos si los bloqueos abarcan operaciones lentas.
  - *Mitigación:* {mitigacion_fase3}

---

### Fase 4: Desacoplamiento de Capas y God Services
- **Prioridad:** 🟡 **MEDIA (Severidad 4)** — Mantenibilidad y cumplimiento de separación de responsabilidades (SRP) bajo pruebas en verde.
- **Acciones Técnicas:**
  {fase4_acciones}
- **Criterio de Terminado (Definition of Done):**
  - {fase4_dod}
- **Riesgo & Rollback:**
  - *Riesgo:* Ruptura de contratos o inyecciones de dependencias circulares.
  - *Mitigación:* Ejecutar la suite de pruebas de la Fase 2 en cada cambio puntual.

---

### Fase 5: Higiene de Repositorio y Manejo de Errores
- **Prioridad:** 🟡 **MEDIA (Severidad 5)** — Erradicación de errores silenciosos (`catch` vacíos/null) y working tree limpio para CI/CD.
- **Acciones Técnicas:**
  {fase5_acciones}
- **Criterio de Terminado (Definition of Done):**
  - {fase5_dod}
- **Riesgo & Rollback:**
  - *Riesgo:* Excepciones previamente silenciadas que ahora emergen a la superficie.
  - *Mitigación:* Capturar mediante manejador centralizado de errores y registrar contexto en el logger estructurado del stack.

---

### Fase 6: Descomposición de Monolitos UI y Modularización de Vistas
- **Prioridad:** {prioridad_fase6}
- **Acciones Técnicas:**
  {fase6_acciones}
- **Criterio de Terminado (Definition of Done):**
  - {fase6_dod}
- **Riesgo & Rollback:**
  - *Riesgo:* Inconsistencias visuales o desalineación de estilos.
  - *Mitigación:* Validar manualmente las pantallas principales y aplicar CSS modular.

---

## 3. Matriz de Gobernanza y Criterios de Aceptación (DoD)

| Fase | Severidad | Criterio de Aceptación (DoD) | Plan de Rollback |
| :--- | :--- | :--- | :--- |
| **Fase 1: Seguridad** | 🔴 Crítica | {fase1_dod} | {fase1_rollback if 'fase1_rollback' in locals() else 'Revertir a commit anterior'} |
| **Fase 2: Red de Seguridad de Tests** | 🟠 Alta (Feathers) | {fase2_dod} | Desactivar suite de tests temporalmente |
| **Fase 3: Integridad** | 🟠 Alta | {fase3_dod} | {fase3_rollback if 'fase3_rollback' in locals() else 'Revertir commit de persistencia'} |
| **Fase 4: Desacoplamiento de Capas** | 🟡 Media | {fase4_dod} | Mantener servicios previos |
| **Fase 5: Higiene** | 🟡 Media | {fase5_dod} | Ninguno (operación de configuración Git) |
| **Fase 6: Descomposición de Monolitos UI** | {severidad_tabla_f6} | {fase6_dod} | Restaurar vistas desde control de versiones |

---

## 4. Protocolo de Ejecución con Git Estándar

Para ejecutar esta hoja de ruta de forma impecable sin alterar tu rama principal, utiliza el flujo estándar de Git:

1. **Aislar en rama de trabajo:**
   ```bash
   git checkout -b {rama_git_ejemplo}
   ```
2. **Aplicar los cambios de la fase.**
3. **Validar con pruebas:**
   ```bash
   {test_cmd_ejemplo}
   ```
4. **Registrar commit atómico por fase:**
   ```bash
   git add <archivos_modificados>
   {commit_sec_ejemplo}
   ```
5. **Avanzar ordenadamente a la siguiente fase.**
"""

    doc, _ = _validar_coherencia_documento_arquitectura(doc, stack_info, hechos=hechos)
    comp_extra_hr = _descubrir_componentes_desde_repo(ruta_dir) if not _es_carpeta_desktop_raiz(ruta_dir) else []
    err_verif_hr = _verificar_y_bloquear_entrega(
        doc,
        modelo_hr,
        extra_permitidos={"componentes": comp_extra_hr} if comp_extra_hr else None,
        generador="hoja_ruta",
        nombre_proyecto=ruta_dir.name,
        carpeta_log=ruta_dir if not _es_carpeta_desktop_raiz(ruta_dir) else None,
    )
    if err_verif_hr:
        return err_verif_hr

    nombre_limpio = nombre_archivo.strip() if nombre_archivo.strip().endswith(".md") else f"{nombre_archivo.strip()}.md"
    ruta_final = ruta_dir / nombre_limpio
    ruta_final.write_text(doc, encoding="utf-8")
    _registrar_exito_generacion(
        ruta_dir,
        generador="hoja_ruta",
        nombre_proyecto=ruta_dir.name,
        modelo=modelo_hr,
        documento=doc,
        archivos_generados=[ruta_final.name],
        stack_declarado=stack_info,
    )

    linea_publicacion = ""
    if subir_a_github and es_repo_local:
        from herramientas.github_service import publicar_archivo_en_repo_github
        res_pub = publicar_archivo_en_repo_github(
            ruta_final,
            mensaje_commit=f"docs(arch): hoja de ruta de refactorizacion profesional ({ruta_dir.name})"
        )
        linea_publicacion = f"\n- Publicación en GitHub: {res_pub}"

    return (
        f"[OK] Hoja de Ruta de Refactorización Profesional generada exitosamente en: {ruta_final}\n"
        f"- Proyecto auditado: {ruta_dir.name}\n"
        f"- Stack detectado: {stack_info}\n"
        f"- Escala real: {total_archivos} archivos | {total_lineas:,} líneas (excluidas dependencias de terceros)\n"
        f"- Salud arquitectónica inicial: {puntaje}/100\n"
        f"- Fases generadas dinámicamente según el stack real ({titulo_fases})\n"
        f"- Incluye matriz de Criterios de Aceptación (DoD), mitigaciones de riesgo y protocolo Git estándar."
        f"{linea_publicacion}"
    )

def consultar_plantillas_arquitectura() -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Consulta el catálogo de plantillas arquitectónicas."""
    return (
        "[CATÁLOGO DE PLANTILLAS ARQUITECTÓNICAS DISPONIBLES]:\n\n"
        "1. monolito_modular (Recomendada por defecto):\n"
        "   - Estructura: core/ (config, database) + modulos/<componentes> (models, services, routes) + tests/\n"
        "   - Ideal para: Aplicaciones medianas/grandes, APIs REST y sistemas con múltiples dominios.\n"
        "   - Ventaja: Fronteras limpias, fácil de testear y bajo acoplamiento sin la complejidad de microservicios.\n\n"
        "2. clean_architecture (Hexagonal / DDD):\n"
        "   - Estructura: domain/ (models, ports) + application/ (use cases) + infrastructure/ (repos) + presentation/\n"
        "   - Ideal para: Lógica de negocio crítica con máxima independencia de frameworks o bases de datos.\n"
        "   - Ventaja: Máxima inversión de dependencias y 100% testeable con mocks.\n\n"
        "3. mvc (Modelo-Vista-Controlador clásico):\n"
        "   - Estructura: models/ + views/ + controllers/ + config/ + tests/\n"
        "   - Ideal para: Apps web tradicionales, herramientas CLI o interfaces de escritorio.\n"
        "   - Ventaja: Separación directa entre datos y presentación, curva de aprendizaje inmediata.\n\n"
        "4. event_driven (Orientada a Eventos):\n"
        "   - Estructura: core/ (event_bus) + events/ + producers/ + consumers/ + tests/\n"
        "   - Ideal para: Procesamiento asíncrono, automatizaciones, colas de mensajes y arquitecturas reactivas.\n"
        "   - Ventaja: Desacoplamiento total; nuevos consumidores se añaden sin alterar productores."
    )
def _generar_archivos_base(nombre: str, desc: str, patron: str) -> Dict[str, str]:
    """Genera archivos comunes del proyecto (README, .gitignore, .env.example, requirements)."""
    readme = (
        f"# {nombre}\n\n"
        f"{desc or 'Proyecto generado automáticamente por Gaby Copiloto de Arquitectura.'}\n\n"
        f"## Arquitectura\n- **Patrón:** `{patron}`\n\n"
        "## Inicio Rápido\n```bash\n"
        "# 1. Instalar dependencias de pruebas\n"
        "pip install -r requirements.txt\n\n"
        "# 2. Ejecutar la aplicación\n"
        "python main.py\n\n"
        "# 3. Correr los tests\n"
        "pytest\n```\n"
    )
    gitignore = (
        "__pycache__/\n*.py[cod]\n*$py.class\n.venv/\nenv/\nvenv/\n"
        ".env\n*.log\n.pytest_cache/\n.coverage\nhtmlcov/\n"
    )
    env_example = "APP_ENV=development\nPORT=8000\nDEBUG=true\nSECRET_KEY=cambiar-esto-en-produccion\n"
    requirements = "pytest>=7.0.0\n"
    return {
        "README.md": readme,
        ".gitignore": gitignore,
        ".env.example": env_example,
        "requirements.txt": requirements,
    }
def _generar_archivos_monolito_modular(nombre: str, comps: List[str]) -> Dict[str, str]:
    """Genera estructura de Monolito Modular con módulos desacoplados."""
    files: Dict[str, str] = {
        "core/__init__.py": '"""Núcleo del sistema."""\n',
        "core/config.py": (
            'import os\nfrom dataclasses import dataclass\n\n'
            '@dataclass\nclass Configuracion:\n'
            '    entorno: str = os.getenv("APP_ENV", "development")\n'
            '    puerto: int = int(os.getenv("PORT", "8000"))\n'
            '    debug: bool = os.getenv("DEBUG", "true").lower() == "true"\n\n'
            'config = Configuracion()\n'
        ),
        "core/database.py": (
            'from contextlib import contextmanager\n\n'
            '@contextmanager\ndef obtener_conexion():\n'
            '    """Gestor de contexto para conexiones a base de datos."""\n'
            '    conexion = {"estado": "conectado"}\n'
            '    try:\n'
            '        yield conexion\n'
            '    finally:\n'
            '        conexion["estado"] = "cerrado"\n'
        ),
    }
    for c in comps:
        c_title = c.capitalize()
        files[f"modulos/{c}/__init__.py"] = f'"""Módulo de {c}."""\n'
        files[f"modulos/{c}/models.py"] = (
            'from dataclasses import dataclass, field\nfrom datetime import datetime\n\n'
            f'@dataclass\nclass {c_title}:\n'
            '    id: int\n'
            '    nombre: str\n'
            '    creado_en: datetime = field(default_factory=datetime.now)\n'
        )
        files[f"modulos/{c}/services.py"] = (
            f'from typing import List\nfrom .models import {c_title}\n\n'
            f'class {c_title}Service:\n'
            f'    """Lógica de negocio de {c}."""\n'
            '    def __init__(self) -> None:\n'
            f'        self._items: List[{c_title}] = []\n\n'
            f'    def listar(self) -> List[{c_title}]:\n'
            '        return list(self._items)\n\n'
            f'    def crear(self, id: int, nombre: str) -> {c_title}:\n'
            f'        item = {c_title}(id=id, nombre=nombre)\n'
            '        self._items.append(item)\n'
            '        return item\n'
        )
        files[f"modulos/{c}/routes.py"] = (
            f'from .services import {c_title}Service\n\n'
            f'class {c_title}Controller:\n'
            f'    def __init__(self, service: {c_title}Service) -> None:\n'
            '        self.service = service\n\n'
            '    def listar_todos(self):\n'
            '        return self.service.listar()\n'
        )
    imports_mod = "\n".join(f"from modulos.{c}.services import {c.capitalize()}Service" for c in comps)
    inits_mod = "\n".join(f"    srv_{c} = {c.capitalize()}Service()\n    print(f'[{nombre}] Modulo {c} inicializado.')" for c in comps)
    files["main.py"] = (
        f'"""Punto de entrada de {nombre}."""\n'
        'from core.config import config\n'
        f'{imports_mod}\n\n'
        'def main() -> None:\n'
        f'    print(f"[{nombre}] Iniciando en modo: {{config.entorno}} (Puerto: {{config.puerto}})")\n'
        f'{inits_mod}\n'
        f'    print(f"[{nombre}] Sistema operativo y listo.")\n\n'
        'if __name__ == "__main__":\n'
        '    main()\n'
    )
    files["tests/__init__.py"] = '"""Tests del sistema."""\n'
    files["tests/test_smoke.py"] = (
        'from core.config import config\n\n'
        'def test_config_carga_por_defecto():\n'
        '    assert config.entorno in ("development", "production", "test")\n'
        '    assert config.puerto > 0\n'
    )
    return files
def _generar_archivos_clean_architecture(nombre: str, comps: List[str]) -> Dict[str, str]:
    """Genera estructura de Clean Architecture / Hexagonal."""
    c_primero = comps[0] if comps else "entidad"
    c_title = c_primero.capitalize()
    return {
        "domain/__init__.py": '"""Capa de Dominio: Entidades y Reglas de Negocio."""\n',
        "domain/models.py": (
            'from dataclasses import dataclass\n\n'
            f'@dataclass\nclass {c_title}:\n'
            '    id: int\n'
            '    nombre: str\n'
        ),
        "domain/ports.py": (
            'from abc import ABC, abstractmethod\nfrom typing import Optional\n'
            f'from .models import {c_title}\n\n'
            f'class {c_title}RepositoryPort(ABC):\n'
            '    @abstractmethod\n'
            f'    def guardar(self, entidad: {c_title}) -> None:\n'
            '        pass\n\n'
            '    @abstractmethod\n'
            f'    def obtener_por_id(self, id: int) -> Optional[{c_title}]:\n'
            '        pass\n'
        ),
        "application/__init__.py": '"""Capa de Aplicación: Casos de Uso."""\n',
        "application/use_cases.py": (
            f'from domain.ports import {c_title}RepositoryPort\n'
            f'from domain.models import {c_title}\n\n'
            f'class Crear{c_title}UseCase:\n'
            f'    def __init__(self, repo: {c_title}RepositoryPort) -> None:\n'
            '        self.repo = repo\n\n'
            f'    def ejecutar(self, id: int, nombre: str) -> {c_title}:\n'
            f'        item = {c_title}(id=id, nombre=nombre)\n'
            '        self.repo.guardar(item)\n'
            '        return item\n'
        ),
        "infrastructure/__init__.py": '"""Capa de Infraestructura: Repositorios y Adaptadores."""\n',
        "infrastructure/repositories.py": (
            'from typing import Dict, Optional\n'
            f'from domain.ports import {c_title}RepositoryPort\n'
            f'from domain.models import {c_title}\n\n'
            f'class Memoria{c_title}Repository({c_title}RepositoryPort):\n'
            '    def __init__(self) -> None:\n'
            f'        self._db: Dict[int, {c_title}] = {{}}\n\n'
            f'    def guardar(self, entidad: {c_title}) -> None:\n'
            '        self._db[entidad.id] = entidad\n\n'
            f'    def obtener_por_id(self, id: int) -> Optional[{c_title}]:\n'
            '        return self._db.get(id)\n'
        ),
        "presentation/__init__.py": '"""Capa de Presentación: Controladores y API."""\n',
        "presentation/api.py": (
            f'from application.use_cases import Crear{c_title}UseCase\n\n'
            f'class {c_title}ApiHandler:\n'
            f'    def __init__(self, use_case: Crear{c_title}UseCase) -> None:\n'
            '        self.use_case = use_case\n\n'
            '    def handle_crear(self, id: int, nombre: str):\n'
            '        return self.use_case.ejecutar(id, nombre)\n'
        ),
        "main.py": (
            f'"""Punto de entrada de {nombre} (Clean Architecture)."""\n'
            f'from infrastructure.repositories import Memoria{c_title}Repository\n'
            f'from application.use_cases import Crear{c_title}UseCase\n'
            f'from presentation.api import {c_title}ApiHandler\n\n'
            'def main() -> None:\n'
            f'    repo = Memoria{c_title}Repository()\n'
            f'    use_case = Crear{c_title}UseCase(repo)\n'
            f'    api = {c_title}ApiHandler(use_case)\n'
            f'    item = api.handle_crear(1, "Registro Inicial")\n'
            f'    print(f"[{nombre}] Entidad creada exitosamente: {{item}}")\n\n'
            'if __name__ == "__main__":\n'
            '    main()\n'
        ),
        "tests/__init__.py": '"""Tests."""\n',
        "tests/test_smoke.py": (
            f'from infrastructure.repositories import Memoria{c_title}Repository\n'
            f'from application.use_cases import Crear{c_title}UseCase\n\n'
            'def test_caso_de_uso_crear():\n'
            f'    repo = Memoria{c_title}Repository()\n'
            f'    use_case = Crear{c_title}UseCase(repo)\n'
            f'    item = use_case.ejecutar(10, "Test Item")\n'
            '    assert item.id == 10\n'
            '    assert repo.obtener_por_id(10) is not None\n'
        ),
    }
def _generar_archivos_mvc(nombre: str, comps: List[str]) -> Dict[str, str]:
    """Genera estructura clásica Modelo-Vista-Controlador."""
    c_primero = comps[0] if comps else "item"
    c_title = c_primero.capitalize()
    return {
        "models/__init__.py": '"""Modelos."""\n',
        "models/entities.py": (
            'from dataclasses import dataclass\n\n'
            f'@dataclass\nclass {c_title}Model:\n'
            '    id: int\n'
            '    titulo: str\n'
            '    activo: bool = True\n'
        ),
        "views/__init__.py": '"""Vistas."""\n',
        "views/console_view.py": (
            f'class {c_title}View:\n'
            '    def render_lista(self, items):\n'
            '        for it in items:\n'
            '            print(f" - [ID: {it.id}] {it.titulo}")\n'
        ),
        "controllers/__init__.py": '"""Controladores."""\n',
        "controllers/app_controller.py": (
            f'from models.entities import {c_title}Model\n'
            f'from views.console_view import {c_title}View\n\n'
            f'class {c_title}Controller:\n'
            '    def __init__(self) -> None:\n'
            '        self.items = []\n'
            f'        self.view = {c_title}View()\n\n'
            '    def agregar(self, id: int, titulo: str) -> None:\n'
            f'        self.items.append({c_title}Model(id=id, titulo=titulo))\n\n'
            '    def mostrar(self) -> None:\n'
            '        self.view.render_lista(self.items)\n'
        ),
        "config/__init__.py": '"""Configuración."""\n',
        "config/settings.py": f'APP_NAME = "{nombre}"\nVERSION = "1.0.0"\n',
        "main.py": (
            f'"""Punto de entrada MVC de {nombre}."""\n'
            f'from controllers.app_controller import {c_title}Controller\n\n'
            'def main() -> None:\n'
            f'    ctrl = {c_title}Controller()\n'
            f'    ctrl.agregar(1, "Primer registro MVC")\n'
            f'    print(f"[{nombre}] Vista renderizada:")\n'
            f'    ctrl.mostrar()\n\n'
            'if __name__ == "__main__":\n'
            '    main()\n'
        ),
        "tests/__init__.py": '"""Tests."""\n',
        "tests/test_smoke.py": (
            f'from controllers.app_controller import {c_title}Controller\n\n'
            'def test_controller_agrega():\n'
            f'    ctrl = {c_title}Controller()\n'
            f'    ctrl.agregar(1, "Prueba")\n'
            '    assert len(ctrl.items) == 1\n'
        ),
    }
def _generar_archivos_event_driven(nombre: str, comps: List[str]) -> Dict[str, str]:
    """Genera estructura Orientada a Eventos con bus desacoplado."""
    return {
        "core/__init__.py": '"""Núcleo del sistema de eventos."""\n',
        "core/event_bus.py": (
            'from typing import Callable, Dict, List, Any\n\n'
            'class EventBus:\n'
            '    def __init__(self) -> None:\n'
            '        self._subscribers: Dict[str, List[Callable[[Any], None]]] = {}\n\n'
            '    def subscribe(self, event_type: str, handler: Callable[[Any], None]) -> None:\n'
            '        self._subscribers.setdefault(event_type, []).append(handler)\n\n'
            '    def publish(self, event_type: str, data: Any) -> None:\n'
            '        for handler in self._subscribers.get(event_type, []):\n'
            '            handler(data)\n\n'
            'bus = EventBus()\n'
        ),
        "events/__init__.py": '"""Definiciones de Eventos."""\n',
        "events/definitions.py": (
            'from dataclasses import dataclass, field\nfrom datetime import datetime\n\n'
            '@dataclass\nclass SystemEvent:\n'
            '    name: str\n'
            '    payload: dict\n'
            '    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())\n'
        ),
        "producers/__init__.py": '"""Emisores de Eventos."""\n',
        "producers/sample_producer.py": (
            'from core.event_bus import bus\n'
            'from events.definitions import SystemEvent\n\n'
            'def emitir_evento(nombre: str, datos: dict) -> None:\n'
            '    ev = SystemEvent(name=nombre, payload=datos)\n'
            '    bus.publish(nombre, ev)\n'
        ),
        "consumers/__init__.py": '"""Consumidores de Eventos."""\n',
        "consumers/sample_consumer.py": (
            'def registrar_consumidores(bus) -> None:\n'
            '    def _on_evento(ev):\n'
            '        print(f" [CONSUMIDOR] Evento recibido: {ev.name} -> {ev.payload}")\n'
            '    bus.subscribe("inicio", _on_evento)\n'
        ),
        "main.py": (
            f'"""Punto de entrada Event-Driven de {nombre}."""\n'
            'from core.event_bus import bus\n'
            'from consumers.sample_consumer import registrar_consumidores\n'
            'from producers.sample_producer import emitir_evento\n\n'
            'def main() -> None:\n'
            '    registrar_consumidores(bus)\n'
            f'    print(f"[{nombre}] Event Bus activo. Emitiendo evento...")\n'
            f'    emitir_evento("inicio", {{"mensaje": "Hola desde Event-Driven"}})\n\n'
            'if __name__ == "__main__":\n'
            '    main()\n'
        ),
        "tests/__init__.py": '"""Tests."""\n',
        "tests/test_smoke.py": (
            'from core.event_bus import EventBus\n\n'
            'def test_event_bus():\n'
            '    bus = EventBus()\n'
            '    recibidos = []\n'
            '    bus.subscribe("test", lambda d: recibidos.append(d))\n'
            '    bus.publish("test", "ok")\n'
            '    assert recibidos == ["ok"]\n'
        ),
    }
def _generar_test_fitness_arquitectura(patron_normalizado: str) -> str:
    """Genera Fitness Functions ejecutables con pytest + AST para validar aciclicidad y fronteras de capas."""
    reglas_por_patron = {
        "clean_architecture": '{"domain": ["application", "infrastructure", "presentation"], "application": ["infrastructure", "presentation"]}',
        "mvc": '{"models": ["controllers", "views"], "views": ["controllers"]}',
        "event_driven": '{"events": ["producers", "consumers"], "producers": ["consumers"], "consumers": ["producers"]}',
        "monolito_modular": '{"core": ["modulos"]}',
    }
    mapa_literal = reglas_por_patron.get(patron_normalizado, reglas_por_patron["monolito_modular"])
    aislar_hermanos_modulos = "True" if patron_normalizado == "monolito_modular" else "False"
    return (
        f'"""Fitness Functions arquitectónicas ejecutables ({patron_normalizado})."""\n'
        'import ast\n'
        'from pathlib import Path\n\n'
        'RAIZ = Path(__file__).resolve().parent.parent\n'
        f'REGLAS_PROHIBIDAS = {mapa_literal}\n'
        f'AISLAR_MODULOS_HERMANOS = {aislar_hermanos_modulos}\n\n'
        'def _extraer_imports_internos(ruta_py: Path, paquetes_raiz: set) -> set:\n'
        '    arbol = ast.parse(ruta_py.read_text(encoding="utf-8"), filename=str(ruta_py))\n'
        '    partes_rel = ruta_py.relative_to(RAIZ).with_suffix("").parts\n'
        '    paquete_actual = list(partes_rel[:-1])\n'
        '    destinos = set()\n'
        '    for nodo in ast.walk(arbol):\n'
        '        if isinstance(nodo, ast.Import):\n'
        '            for alias in nodo.names:\n'
        '                raiz_imp = alias.name.split(".")[0]\n'
        '                if raiz_imp in paquetes_raiz:\n'
        '                    destinos.add(alias.name)\n'
        '        elif isinstance(nodo, ast.ImportFrom):\n'
        '            if nodo.level and paquete_actual:\n'
        '                subir = max(0, nodo.level - 1)\n'
        '                base = paquete_actual[:max(0, len(paquete_actual) - subir)]\n'
        '                mod_rel = ".".join(base + ([nodo.module] if nodo.module else []))\n'
        '                if mod_rel:\n'
        '                    destinos.add(mod_rel)\n'
        '            elif nodo.module:\n'
        '                raiz_imp = nodo.module.split(".")[0]\n'
        '                if raiz_imp in paquetes_raiz:\n'
        '                    destinos.add(nodo.module)\n'
        '    return destinos\n\n'
        'def _recolectar_archivos_produccion():\n'
        '    archivos = []\n'
        '    for py in RAIZ.rglob("*.py"):\n'
        '        partes = py.relative_to(RAIZ).parts\n'
        '        if partes[0] in ("tests", ".venv", "venv", ".git") or "__pycache__" in partes:\n'
        '            continue\n'
        '        archivos.append(py)\n'
        '    return archivos\n\n'
        'def test_cero_ciclos_importacion():\n'
        '    archivos = _recolectar_archivos_produccion()\n'
        '    paquetes = {p.relative_to(RAIZ).parts[0].replace(".py", "") for p in archivos}\n'
        '    grafo = {}\n'
        '    for py in archivos:\n'
        '        partes = py.relative_to(RAIZ).with_suffix("").parts\n'
        '        mod_id = ".".join(partes[:-1]) if partes[-1] == "__init__" and len(partes) > 1 else ".".join(partes)\n'
        '        grafo[mod_id] = {d for d in _extraer_imports_internos(py, paquetes) if d != mod_id}\n'
        '    visitados, en_pila, ciclos = set(), set(), []\n'
        '    def _dfs(n):\n'
        '        visitados.add(n)\n'
        '        en_pila.add(n)\n'
        '        for vec in grafo.get(n, ()):\n'
        '            cand = vec if vec in grafo else next((k for k in grafo if vec.startswith(k + ".")), None)\n'
        '            if not cand or cand == n:\n'
        '                continue\n'
        '            if cand not in visitados:\n'
        '                _dfs(cand)\n'
        '            elif cand in en_pila:\n'
        '                ciclos.append(f"{n} -> {cand}")\n'
        '        en_pila.remove(n)\n'
        '    for nodo in list(grafo):\n'
        '        if nodo not in visitados:\n'
        '            _dfs(nodo)\n'
        '    assert ciclos == [], f"Ciclos de importación detectados: {ciclos}"\n\n'
        'def test_fronteras_arquitectonicas_por_capas():\n'
        '    archivos = _recolectar_archivos_produccion()\n'
        '    paquetes = {p.relative_to(RAIZ).parts[0].replace(".py", "") for p in archivos}\n'
        '    infracciones = []\n'
        '    for py in archivos:\n'
        '        partes = py.relative_to(RAIZ).parts\n'
        '        capa_origen = partes[0]\n'
        '        prohibidas = set(REGLAS_PROHIBIDAS.get(capa_origen, []))\n'
        '        imports = _extraer_imports_internos(py, paquetes)\n'
        '        for imp in imports:\n'
        '            partes_imp = imp.split(".")\n'
        '            if partes_imp[0] in prohibidas:\n'
        '                infracciones.append(f"{py.relative_to(RAIZ)} importa capa prohibida \'{imp}\'")\n'
        '            if AISLAR_MODULOS_HERMANOS and capa_origen == "modulos" and len(partes) >= 3:\n'
        '                submod_origen = partes[1]\n'
        '                if partes_imp[0] == "modulos" and len(partes_imp) >= 2 and partes_imp[1] != submod_origen:\n'
        '                    infracciones.append(f"{py.relative_to(RAIZ)} acopla directamente el módulo hermano \'{imp}\'")\n'
        '    assert infracciones == [], f"Violaciones de frontera arquitectónica: {infracciones}"\n'
    )


def _es_solo_artefacto_diseno_gaby(ruta_item: Path) -> bool:
    """Permite materializar scaffolding en una carpeta que solo contiene artefactos de diseño previos de Gaby."""
    if not ruta_item.is_file():
        return False
    nom = ruta_item.name.lower()
    exactos = {"modelo_proyecto.json", "estado_diseno.json", "registro_generaciones.jsonl"}
    prefijos = ("blueprint_", "modelo_datos_", "contrato_api_", "informe_verificacion_", "schema_", "openapi_")
    return nom in exactos or nom.startswith(prefijos)


def materializar_proyecto_scaffolding(
    nombre_proyecto: str,
    patron: str = "monolito_modular",
    stack: str = "python",
    ruta_destino: str = "Desktop",
    componentes: str = "",
    inicializar_git: bool = True
) -> str:
    """Nivel de riesgo: Nivel 1 (Reversible / Cotidiano). Materializa el scaffolding completo de un proyecto."""
    if not nombre_proyecto or not nombre_proyecto.strip():
        return "[ERROR] Debes especificar un nombre de proyecto."
    nombre_limpio = re.sub(r"[^\w\-_]", "_", nombre_proyecto.strip().lower()).strip("_")
    patron_normalizado = (patron or "monolito_modular").strip().lower()
    if not ruta_destino or ruta_destino.strip().lower() in ("desktop", "escritorio"):
        dir_base = Path.home() / "Desktop"
    else:
        dir_base = _resolver_directorio_proyecto(ruta_destino)
    dir_proyecto = dir_base / nombre_limpio
    if dir_proyecto.exists():
        items_exist = list(dir_proyecto.iterdir())
        if items_exist and not all(_es_solo_artefacto_diseno_gaby(it) for it in items_exist):
            return (
                f"[ALERTA] La carpeta de destino '{dir_proyecto}' ya existe y contiene archivos.\n"
                "Para evitar pérdida accidental de datos, especifica otra ruta o limpia la carpeta primero."
            )

    modelo_sc: Dict[str, Any] = {}
    for cand_dir in (dir_proyecto, dir_base):
        if cand_dir.is_dir() and ((cand_dir / "modelo_proyecto.json").is_file() or (cand_dir / "estado_diseno.json").is_file()):
            try:
                from core.modelo_proyecto import obtener_modelo_para_generador
                modelo_sc = obtener_modelo_para_generador(cand_dir, nombre_proyecto=nombre_proyecto.strip(), persistir=False)
                break
            except Exception:
                pass

    comps = [c.strip().lower().replace(" ", "_") for c in componentes.split(",") if c.strip()]
    if not comps and modelo_sc:
        comps_mod_raw = (
            [str(c.get("nombre")) for c in (modelo_sc.get("componentes") or []) if isinstance(c, dict) and c.get("nombre")]
            or [str(t.get("nombre")) for t in (modelo_sc.get("tablas") or [])[:6] if isinstance(t, dict) and t.get("nombre")]
            or [str(e.get("nombre")) for e in (modelo_sc.get("entidades") or [])[:6] if isinstance(e, dict) and e.get("nombre")]
        )
        comps = [re.sub(r"[^\w]", "_", x.strip().lower()).strip("_") for x in comps_mod_raw if x and x.strip()]
        comps = [c for c in comps if c]
    if not comps:
        comps = ["usuarios", "catalogo"]

    if patron_normalizado == "auto":
        from core.juicio_arquitectonico import evaluar_matriz_decision_arquitectura
        eval_sc = evaluar_matriz_decision_arquitectura(
            patron="auto",
            carpeta=dir_proyecto if dir_proyecto.is_dir() else dir_base,
            nombre_proyecto=nombre_proyecto.strip(),
            componentes=", ".join(comps),
            stack=stack,
            modelo=modelo_sc,
        )
        elegido_sc = str(eval_sc["patron_elegido"])
        patron_normalizado = elegido_sc if elegido_sc in ("clean_architecture", "mvc", "event_driven", "monolito_modular") else "monolito_modular"

    archivos = _generar_archivos_base(nombre_limpio, f"Arquitectura {patron_normalizado}", patron_normalizado)
    if patron_normalizado == "clean_architecture":
        archivos.update(_generar_archivos_clean_architecture(nombre_limpio, comps))
    elif patron_normalizado == "mvc":
        archivos.update(_generar_archivos_mvc(nombre_limpio, comps))
    elif patron_normalizado == "event_driven":
        archivos.update(_generar_archivos_event_driven(nombre_limpio, comps))
    else:
        patron_normalizado = "monolito_modular"
        archivos.update(_generar_archivos_monolito_modular(nombre_limpio, comps))
    archivos["tests/test_fitness_arquitectura.py"] = _generar_test_fitness_arquitectura(patron_normalizado)
    dir_proyecto.mkdir(parents=True, exist_ok=True)
    for ruta_rel, contenido in archivos.items():
        destino_archivo = dir_proyecto / ruta_rel
        destino_archivo.parent.mkdir(parents=True, exist_ok=True)
        destino_archivo.write_text(contenido, encoding="utf-8")
    git_msg = ""
    if inicializar_git:
        try:
            res_git = subprocess.run(
                ["git", "init"], cwd=str(dir_proyecto),
                capture_output=True, text=True, timeout=5
            )
            if res_git.returncode == 0:
                git_msg = "\n- Git: Repositorio inicializado (.git creado)"
        except Exception:
            git_msg = "\n- Git: Omitido (no disponible o timeout)"
    carpetas_creadas = sorted({Path(p).parts[0] for p in archivos.keys() if len(Path(p).parts) > 1})
    return (
        f"[OK] Proyecto '{nombre_limpio}' materializado exitosamente.\n"
        f"- Ubicación: {dir_proyecto}\n"
        f"- Patrón: {patron_normalizado}\n"
        f"- Módulos/Componentes: {', '.join(comps)}\n"
        f"- Archivos generados: {len(archivos)} archivos estructurados\n"
        f"- Estructura base: {', '.join(carpetas_creadas)}{git_msg}\n\n"
        f"Para empezar a programar:\n"
        f"  1. cd \"{dir_proyecto}\"\n"
        f"  2. python main.py"
    )
