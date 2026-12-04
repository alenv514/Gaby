# Documentación General y Técnica de Gaby Arquitecta

## 1. Contexto General: Qué es Gaby Arquitecta

**Gaby Arquitecta** (`C:\Users\Acer Predator\gaby_arquitecta`) es la edición autónoma e independiente de Gaby especializada exclusivamente en **Arquitectura de Software, Ingeniería de Datos, Contratos de API, Revisión de Código Tech Lead y Gobernanza Técnica**.

Fue separada en su propio directorio y repositorio Git para poder evolucionar, agregar o retirar capacidades empresariales y de ingeniería sin tocar ni poner en riesgo la edición personal original (`C:\Users\Acer Predator\gaby`).

### Qué conserva y qué elimina respecto a Gaby original
- **Lo que conserva intacto:**
  - **Interfaz visual del Orbe y Chat lateral:** ventana nativa de escritorio (`pywebview` + bandeja del sistema `pystray`) conectada por WebSocket local (`Flask-SocketIO`) en su propio puerto **`5050`** (`http://127.0.0.1:5050`), de modo que puede ejecutarse incluso al mismo tiempo que Gaby original (`5000`) sin conflicto de puertos.
  - **Voz bidireccional (STT + TTS):** escucha Push-to-Talk manteniendo presionada la tecla **`[M]`** (`faster-whisper` modelo `large-v3-turbo` con fallback `small` en CPU `int8` para no ocupar VRAM) y síntesis de voz configurada por defecto en modo ligero **`gTTS`** (Google Translate TTS, `es`/`com.mx`, **0 GB VRAM y sin cargar pesos TTS en GPU**), conservando como motores locales opcionales en GPU `F5-TTS Español` (`CUDA`, `voces/gaby_corta.wav`, `NFE 16`), `XTTS-v2` y `Voicebox`, con interruptor en vivo `Voz ON / Solo texto` en el panel de chat.
  - **Todo el motor de ingeniería y verificación determinista:** bucle ReAct multi-paso, extracción real de artefactos, reductor secuencial de migraciones SQL, modelo único de verdad, verificadores bloqueantes anti-alucinación, integración con GitHub, subagentes paralelos y generación de entregables técnicos (Markdown, SQL, OpenAPI, Postman, Word, Excel, PDF).
- **Lo que elimina por completo (aislamiento profesional):**
  - Cero archivos personales heredados (`bitacora.db`, `memoria_alen.json`, `relacion.json`, `historial.json`, cachés de Spotify o tokens de Telegram).
  - Cero módulos personales o domésticos (`multimedia.py` / Spotify, `domotica.py` / luces WiZ, `telegram_bot.py`, `relacion.py`, `bitacora.py`, `modos_entorno.py` gamer/dormir, `scheduler.py`, `gui_control.py` y `control_sistema.py`).
  - Identidad y prompt de sistema reescritos como **Principal Software Architect y Copiloto de Ingeniería** (directa, pragmática, ejecutiva y optimizada para voz).

---

## 2. Cómo Funciona por Dentro (Flujo de Punta a Punta)

```mermaid
flowchart TD
    A["Entrada de Alen: Voz con tecla [M] (faster-whisper CPU) o Chat Lateral / Consola"] --> B["Cola de Eventos (cola_eventos_audio) + UI en 127.0.0.1:5050"]
    B --> C["GabyAgent.enviar_mensaje (core/agente.py)"]
    C --> D["Enrutador Contextual (core/prompts.py + herramientas/__init__.py)"]
    D --> E{"Tipo de Consulta"}
    E -- "Saludo o consulta simple" --> F["deepseek-chat (respuesta rápida) / Fallback Ollama"]
    E -- "Arquitectura, Código, SQL, Git" --> G["deepseek-reasoner + Bucle ReAct (hasta 6 pasos)"]
    G --> H["Guardia Paso 1: Si cita archivos, tecnologías o cifras sin evidencia -> Fuerza lectura real del disco"]
    H --> I["Ejecución de Herramientas (89 registradas / 52 en cápsula arquitecta_dev)"]
    I --> J["Arquitectura Determinista de 3 Capas (Hechos -> modelo_proyecto.json -> Verificador)"]
    J --> K["Verificador de Turno (core/verificador.py): 1 reintento + Poda de oraciones sin respaldo"]
    K --> L["Salida Verificada: Voz TTS (gTTS / CUDA opcional) + Chat UI + Auditoría JSONL"]
```

### 2.1 Interfaz, Voz y Concurrencia (`gaby_launcher.py`, `cerebro.py`, `ui/`, `voz_stt.py`, `voz_tts.py`)
1. **Arranque (`Gaby_Arquitecta.bat` → `gaby_launcher.py`):** levanta `cerebro.main()` en un hilo `daemon`, espera a que `ui/server.py` escuche en `127.0.0.1:5050`, crea el ícono en la bandeja del sistema y abre la ventana nativa `"Gaby Arquitecta"`.
2. **Escucha sin eco (`herramientas/voz_stt.py`):** solo graba audio mientras presionas `[M]` con la ventana `"Gaby Arquitecta"` activa (o `Alt+M` global). Si abres el cajón de chat para escribir palabras con la letra `m`, el frontend envía `chat_foco: {activo: true}` y bloquea tanto el listener JS como el polling Win32 (`GetAsyncKeyState`). Además, si Gaby está hablando (`esta_hablando()`), corta o ignora el micrófono para no escucharse a sí misma.
3. **Reparto de hardware (CPU vs VRAM):** `faster-whisper` corre en **CPU (`int8`)** y con `TTS_ENGINE=gtts` por defecto la síntesis de voz consume **0 GB de VRAM y `voz_tts.py` no carga checkpoints ni modelos PyTorch en GPU**; si se activa `F5-TTS`/`XTTS` o `Ollama` sin internet, la tarjeta gráfica queda libre para ellos.

### 2.2 Cerebro Agéntico, Cápsulas y Conmutación de LLM (`core/agente.py`, `core/prompts.py`, `core/motor_llm.py`)
1. **Enrutamiento dinámico de herramientas (ahorro de tokens):** aunque Gaby Arquitecta tiene **`89` herramientas** en su mapa total (`HERRAMIENTAS_MAP`, `0` huérfanas), no las envía todas en cada llamada. Según los triggers del mensaje (`detectar_capsulas`), inyecta el núcleo (`7` herramientas) más únicamente la cápsula necesaria:
   - Modo por defecto / `arquitecta_dev`: **`52` herramientas** (núcleo + arquitectura, SQL, API, código, GitHub, sistema de archivos dev y visión).
   - Cápsula `sistema`: **`46` herramientas** (archivos, procesos, shell persistente, red, watchers y hardware).
   - Cápsula `docs_web`: **`20` herramientas** (investigación web y generación de Word, Excel y PDF).
2. **Conmutación de modelos (`core/motor_llm.py`):**
   - En saludos o consultas breves sin triggers pesados usa `deepseek-chat` para responder en milisegundos por voz.
   - En tareas de arquitectura, auditoría, SQL, API o código activa `deepseek-reasoner` y habilita hasta **`6` pasos ReAct** consecutivos (`MAX_PASOS_REACT_ARQUITECTA = 6`).
   - Si la API en la nube falla o no hay internet, conmuta automáticamente a **Ollama local** manteniendo las cápsulas activas.
3. **Gestión de contexto e historial (`core/historial.py`):**
   - Cuando una herramienta devuelve salidas enormes (logs o archivos grandes), trunca para el prompt conservando **40% del inicio y 60% del final** (donde suelen estar cabeceras y tracebacks), guarda el texto íntegro en `.gaby_cache/spill/` y conserva el resultado completo sin truncar en `self._evidencia_turno` para el verificador.
   - Al superar el límite de turnos en `historial.json`, archiva los mensajes antiguos en una base local **SQLite FTS5** (`memoria_episodica.db`) consultable con `buscar_conversaciones_pasadas`.

### 2.3 Arquitectura Anti-Alucinación de 3 Capas y Guardia Estricta

El principio central de Gaby Arquitecta es que **el LLM razona, pero Python mide, extrae, cruza y bloquea invenciones**:

1. **Capa 1 — Extracción Determinista de Hechos y Migraciones (`core/hechos_proyecto.py`, `core/migraciones_sql.py`, `core/manifiestos_stack.json`):**
   - Lee manifiestos reales (`package.json`, `tsconfig.json`, `pom.xml`, `build.gradle`, `build.gradle.kts`, `*.csproj`, `pyproject.toml`, `requirements.txt`, `pubspec.yaml`, `composer.json`, `go.mod`, `Cargo.toml`).
   - Recorre recursivamente esquemas `.sql` y carpetas de migraciones (`migrations/`, `db/migration/`, `sql/`, etc.) ignorando scripts de rollback (`down`, `rollback`), ordenándolos por versión numérica (`V1`, `V2`, `V10`) y aplicando en secuencia `CREATE TABLE`, `ALTER TABLE` (`ADD/DROP/RENAME/ALTER COLUMN`, `ADD/DROP CONSTRAINT`, `PRIMARY KEY`), `DROP TABLE` y `CREATE INDEX`, además de detectar riesgos de migración en vivo (`NOT NULL` sin `DEFAULT`, `ALTER TYPE`, `DROP`).
   - Extrae contratos OpenAPI (`.json`/`.yaml`), bloques de código y diagramas Mermaid `erDiagram` en `.md`, anclando cada hecho con `origen: {"archivo", "linea"}`.
2. **Capa 2 — Modelo Único de Verdad y Corte por Faltantes (`core/modelo_proyecto.py`):**
   - Consolida todo en `modelo_proyecto.json` / `estado_diseno.json` (esquema versionado `1.0`).
   - `verificar_requisitos_generador`: si faltan tablas, entidades o datos mínimos para producir un entregable sin adivinar, detiene el generador con `[ERROR] [INFORMACIÓN FALTANTE] No definido`.
3. **Capa 3 — Verificadores Bloqueantes Post-Generación y de Turno (`core/verificador_documentos.py`, `core/narrativa_arquitectura.py`, `core/verificador.py`):**
   - **En documentos generados (`Blueprint`, `Modelo ER`, `Contrato API`, `Red Team`):** `verificar_entrega_generador` extrae todos los identificadores del documento — incluyendo todos los nodos de `graph TD`/`flowchart` de arquitectura, la distinción `actor` vs `participant` en `sequenceDiagram` y el bloqueo de dependencias ausentes en `stack.dependencias_ausentes` (ej. `(Redis / BullMQ)` o `Prisma ORM` en proyectos que no los declaran) — y **bloquea la escritura en disco** si aparece cualquier tabla, `tabla.columna`, FK, endpoint, rol o componente no respaldado por el `Domain Map` de `modelo_proyecto.json`, registrando el evento en `<proyecto>/registro_generaciones.jsonl`. `evaluar_consistencia_artefactos` valida tipos `FK == PK`, referencias `$ref` OpenAPI, compatibilidad de tipos SQL ↔ OpenAPI, fidelidad del stack contra manifiestos y **trazabilidad `componente -> dominio`** (`trazabilidad_componentes_modelo`, detectando cajas huérfanas de adorno).
   - **En razonamiento profundo (`filtrar_dictamen_arquitectura_profunda`):** poda cualquier línea que cite identificadores "existentes" falsos y exige que las adiciones sugeridas lleven la etiqueta explícita `[PROPUESTA]`.
   - **En cada turno conversacional (`_modo_arquitecta_turno = True` siempre activo):**
     - **Guardia de Paso 1:** si el LLM intenta responder de memoria citando nombres de archivos, símbolos `snake_case` o cifras con unidad sin haber llamado ninguna herramienta, lo frena y fuerza un paso de lectura real.
     - **Reintento + Poda Estricta:** antes de hablar o mostrar un mensaje, `verificar_respuesta_contra_evidencia` contrasta acciones afirmadas, archivos, tecnologías, cifras y cuantificadores universales contra la evidencia real del turno. Si detecta algo sin respaldo hace 1 reintento; si persiste, `podar_oraciones_no_respaldadas` **elimina la oración inventada del cuerpo** antes de anexar el aviso del verificador y dejar trazabilidad en `.gaby_cache/auditoria_turnos.jsonl`.

### 2.4 Cómo Decide una Arquitectura o un Plan de Refactorización
- **Elección de arquitectura (`prompts.py` + `_seleccionar_patron_arquitectura_inteligente`):** evalúa entre 6 patrones (`monorepo_microservicios_bff`, `clean_architecture`, `event_driven`, `microservicios`, `mvc`, `monolito_modular`) según estructura real del repo y naturaleza del dominio, documentando una matriz comparativa con los hechos citados del modelo; para dilemas complejos usa `razonar_arquitectura_profunda` con matriz ATAM de 3 opciones.
- **Cálculo y orden de refactorización (`_calcular_puntaje_auditoria` + `generar_hoja_ruta_refactor`):** mide monolitos (`>300`/`>800` líneas), ciclos de imports, hotspots de acoplamiento, seguridad, falta de RLS (`AUD-RLS-01`), errores silenciados (`AUD-ERR-01..03`) y falta de tests (`AUD-TST-01`) para calcular un puntaje exacto `10..100`, y estructura el plan en **6 fases bajo la Ley de Feathers** (1. Seguridad/Secretos → 2. Arnés de tests de caracterización antes de tocar lógica/BD → 3. Transacciones/FKs/Concurrencia → 4. Desacoplar capas → 5. Higiene Git y errores silenciosos → 6. Modularizar archivos grandes).

### 2.5 Seguridad, Niveles de Riesgo y Circuit Breaker
- **Nivel 0 (Solo lectura):** auditorías, lecturas de archivos, vistas de Git, esquemas SQL y consultas web sin modal.
- **Nivel 1 (Reversible / Local):** creación de documentos de diseño, edición con checkpoint automático (`modificar_archivo` + `deshacer_cambio_archivo`), borrado a Papelera de Reciclaje (`send2trash`).
- **Nivel 2 y Nivel 3 (Terminal, cambios remotos o acciones críticas):** comandos de sistema/PowerShell mutantes, `git push`/PRs o borrado permanente activan el **modal de confirmación humana en la UI** (`solicitar_confirmacion_seguridad` con timeout de auto-rechazo). Si rechazas 3 acciones críticas seguidas, se activa el **Circuit Breaker** bloqueando nuevos intentos en el turno.
- **Archivos protegidos por código (`sistema.py`):** lectura, escritura, modificación o borrado de `.env`, `*.key`, `.bitacora_key` y `config.json` están bloqueados determinísticamente.

---

## 3. Mapa de Estructura de Archivos de `gaby_arquitecta`

```text
gaby_arquitecta/
├── Gaby_Arquitecta.bat / Gaby.bat   # Arranque de escritorio (Orbe + Voz en puerto 5050)
├── iniciar_gaby.bat                 # Arranque en consola + navegador
├── gaby_launcher.py                 # Ventana nativa pywebview + icono de bandeja pystray
├── cerebro.py                       # Orquestador de hilos (voz, escucha, UI y bucle principal)
├── config_manager.py                # Carga jerárquica de configuración (SO > .env > config.json > defaults)
├── core/                            # Motor agéntico y capas deterministas
│   ├── agente.py                    # Bucle ReAct, guardia de evidencia Paso 1 y publicación verificada
│   ├── motor_llm.py                 # Clientes DeepSeek (chat/reasoner) + fallback Ollama local
│   ├── prompts.py                   # Identidad de Gaby Arquitecta y cápsulas contextuales
│   ├── historial.py                 # Poda de contexto, truncado 40/60 + spill y archivo FTS5
│   ├── hechos_proyecto.py           # Capa 1: extractor multi-formato con origen archivo:línea
│   ├── migraciones_sql.py           # Descubrimiento ordenado y reductor secuencial CREATE/ALTER/DROP
│   ├── manifiestos_stack.json       # Reglas declarativas de detección de stacks y dependencias
│   ├── modelo_proyecto.py           # Capa 2: fuente única modelo_proyecto.json + corte por faltantes
│   ├── verificador_documentos.py    # Capa 3: bloqueo post-generación y consistencia SQL <-> OpenAPI
│   ├── narrativa_arquitectura.py    # Escenarios Red Team y filtro de dictamen profundo ([PROPUESTA])
│   ├── verificador.py               # Verificador de turno en tiempo real + poda de oraciones falsas
│   ├── auditoria_reglas_codigo.py   # Motor declarativo de reglas estáticas sobre repositorios
│   ├── practicas_modelo.py          # Evaluador de buenas prácticas estructurales ([RECOMENDACIÓN])
│   └── vision_servicio.py           # Pipeline multimodal de análisis visual de pantalla
├── habilidades/                     # Reglas declarativas JSON y manuales procedurales Markdown
│   ├── reglas_auditoria_codigo.json # Reglas AUD-RLS-01, AUD-ERR-01..03, AUD-TST-01
│   ├── practicas_integridad_datos.json
│   ├── practicas_api_seguridad.json
│   ├── protocolo_arquitectura_modular.md
│   ├── patron_springboot_uta.md
│   └── patron_sync_offline_first.md
├── herramientas/                    # 17 módulos activos (89 herramientas registradas + voz/bus)
├── ui/                              # Servidor Flask-SocketIO (puerto 5050) + Orbe Canvas y Chat JS/CSS
├── voces/                           # Referencia de audio para clonación local en F5-TTS / XTTS
└── tests/                           # Suite automatizada de más de 420 pruebas en pytest
```

---

## 4. Catálogo Completo de las 89 Herramientas y Qué Hace Cada Una

> **Convención de parámetros:** los parámetros marcados con `*` son obligatorios; los demás son opcionales y tienen valores por defecto seguros.

### 4.1 Arquitectura, Gobernanza y Fases (`herramientas/arquitectura.py` — 13 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 1 | `auditar_arquitectura_proyecto(ruta_proyecto, umbral_lineas)` | Nivel 0 | Escanea estáticamente un proyecto (stack real por manifiestos, monolitos `>300`/`>800` líneas, complejidad AST, ciclos de imports, hotspots de acoplamiento, acoplamiento controlador→BD, reglas RLS/errores/tests) y calcula su puntaje de salud `10..100`. |
| 2 | `registrar_decision_arquitectura(proyecto*, titulo*, decision*, contexto, alternativas, consecuencias)` | Nivel 1 | Guarda una Decisión de Arquitectura (ADR) persistente en `decisiones_arquitectura.json` con contexto, opciones descartadas y consecuencias. |
| 3 | `consultar_decisiones_arquitectura(proyecto)` | Nivel 0 | Consulta el historial de ADRs registrados para un proyecto específico o lista todos los proyectos con decisiones guardadas. |
| 4 | `generar_blueprint_arquitectura(nombre_proyecto*, patron, descripcion, componentes, ruta_destino, stack, subir_a_github, equipo_github)` | Nivel 1 | Genera un documento completo `Blueprint_<Proyecto>.md` desde `modelo_proyecto.json` con matriz de selección de patrón, 5 diagramas Mermaid construidos determinísticamente en Python (sin inyección libre del LLM), trade-offs, Red Team, matriz QA, sellado de `Domain Map` (sin auto-aprobación circular) y verificación bloqueante Capa 3. |
| 5 | `generar_hoja_ruta_refactor(ruta_proyecto, nombre_archivo, subir_a_github)` | Nivel 1/2 | Audita el código real y construye `PLAN_REFACTORIZACION_PROFESIONAL.md` en 6 fases ordenadas por riesgo bajo la Ley de Feathers, adaptadas al stack detectado (Kotlin, Angular/Ionic, Node+Postgres, .NET, Python, Java, PHP, Flutter) con DoD y plan de rollback. |
| 6 | `estado_git_proyectos(ruta_proyecto)` | Nivel 0 | Inspecciona un repositorio Git o una carpeta con múltiples repositorios mostrando rama activa, archivos sin guardar y commits pendientes de push. |
| 7 | `consultar_plantillas_arquitectura()` | Nivel 0 | Muestra el catálogo de plantillas listas para scaffolding (`monolito_modular`, `clean_architecture`, `mvc`, `event_driven`) con su estructura y caso ideal. |
| 8 | `materializar_proyecto_scaffolding(nombre_proyecto*, patron, stack, ruta_destino, componentes, inicializar_git)` | Nivel 1 | Crea en disco la estructura base completa de un nuevo proyecto según el patrón elegido, con módulos iniciales, tests base, `.gitignore`, `README.md` y `git init`. |
| 9 | `razonar_arquitectura_profunda(problema_o_dilema*, ruta_proyecto)` | Nivel 0 | Ejecuta un análisis de Primeros Principios con `deepseek-reasoner` cruzando métricas reales en disco, ADRs, lecciones aprendidas y Red Team en 3 alternativas ATAM, filtrado determinísticamente contra invenciones. |
| 10 | `registrar_leccion_arquitectura(titulo*, error_evitado*, regla_aprendida*, stack)` | Nivel 1 | Guarda una heurística o lección post-mortem en `lecciones_arquitectura.json`; las lecciones recientes se inyectan automáticamente en el prompt de Gaby Arquitecta para no repetir errores. |
| 11 | `ejecutar_red_team_arquitectura(objetivo_o_ruta, descripcion_contexto, componentes, stack)` | Nivel 0 | Ejecuta una auditoría adversarial (Abogado del Diablo + Matriz ATAM + casillas calculadas de consistencia + escenarios narrativos `[PROPUESTA]` verificados) sobre los artefactos reales del proyecto. |
| 12 | `planificar_qa_y_equipo_arquitectura(nombre_proyecto*, componentes, equipo_github, stack, ruta_blueprint_md)` | Nivel 1 | Genera la matriz de pruebas de regresión obligatorias vs opcionales por componente y perfila usuarios de GitHub para sugerir reparto técnico de módulos. |
| 13 | `gestionar_fase_proyecto_arquitectura(nombre_proyecto*, accion*, fase, contenido, ruta_destino)` | Nivel 1 | Orquesta las 10 fases del protocolo modular (`iniciar`, `aprobar_fase`, `aprobar_componentes`, `avanzar`, `consultar`, `validar_lista_rechazo`, `validar_consistencia`, `generar_informe`) persistiendo `estado_diseno.json` y `modelo_proyecto.json` con compuerta humana en Fase 1 y sellado explícito del `Domain Map`. |

### 4.2 Modelado y Auditoría de Bases de Datos (`herramientas/modelador_datos.py` — 2 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 14 | `disenar_modelo_er(nombre_sistema*, entidades*, motor_sql, ruta_destino)` | Nivel 1 | Diseña o valida un modelo de datos: genera `Modelo_Datos_<Sistema>.md` (diagrama `erDiagram` Mermaid + dataclasses) y script DDL `.sql` ejecutable con `ON DELETE RESTRICT` por defecto, herencia de tipos `PK == FK` e índices; si el proyecto ya tiene SQL, lo audita en modo solo lectura sin sobrescribirlo. |
| 15 | `auditar_esquema_sql(ruta_o_sql*)` | Nivel 0 | Audita un archivo `.sql`, una base `.db` SQLite, una **carpeta completa de migraciones** (`V1`, `V2`, `ALTER TABLE`) o SQL directo: detecta tablas sin PK, `SERIAL` legado, FKs sin restricción o sin índice, riesgos de migración en vivo (`NOT NULL` sin `DEFAULT`, `ALTER TYPE`, `DROP`) y reconstruye el `erDiagram` final. |

### 4.3 Diseño y Auditoría de Contratos API (`herramientas/diseno_api.py` — 2 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 16 | `disenar_contrato_api(nombre_api*, recursos*, version, ruta_destino, incluir_postman)` | Nivel 1 | Genera especificación formal OpenAPI `3.1.0` JSON, colección Postman `v2.1` y documento Markdown con diagrama de secuencia y sobre `ErrorEnvelope`, alineado 1:1 con los tipos y entidades de `modelo_proyecto.json`. |
| 17 | `auditar_contrato_api(ruta_o_especificacion*)` | Nivel 0 | Inspecciona un contrato OpenAPI o conjunto de rutas REST detectando verbos en URLs, nombres inconsistentes, ausencia de códigos de estado (`201`, `400`, `401`, `422`), esquemas `$ref` rotos o falta de seguridad. |

### 4.4 Revisión de Código Tech Lead, Debugging y RDD (`herramientas/revisor_codigo.py` — 6 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 18 | `revisar_cambios_git(ruta_proyecto, incluir_staged)` | Nivel 0 | Revisa el `git diff` actual buscando secretos hardcodeados, riesgos de SQLi/`eval`, `print`/`console.log`/breakpoints olvidados y contradicciones con ADRs, emitiendo puntaje `0..100`, veredicto pre-commit y mensaje Conventional Commit sugerido. |
| 19 | `diagnosticar_error_codigo(traceback_o_error*, ruta_proyecto)` | Nivel 0 | Parsea tracebacks de Python, TypeScript/Angular, Kotlin, Java, C#/.NET, PHP y Flutter/Dart, abre el archivo y línea exacta en disco y entrega causa raíz y corrección sugerida. |
| 20 | `verificar_evidencia_defecto(comando_test, ruta_proyecto, timeout_segundos)` | Nivel 1 | Ejecuta el runner de pruebas real del proyecto (`pytest`, `npm test`, `./gradlew test`, `dotnet test`, `mvn test`, `phpunit`) y guarda un Recibo RDD comprobable (código de salida, duración y salida real) para adjuntar en Pull Requests. |
| 21 | `triaje_sistemico_issues(descripcion_issue*, ruta_proyecto)` | Nivel 0 | Analiza si un fallo reportado es puntual o un patrón repetido en varios archivos del repo y determina si corregirlo exige aprobación humana por alterar contratos públicos. |
| 22 | `verificar_sintaxis_y_linter(ruta_proyecto, archivo_especifico)` | Nivel 0 | Valida en menos de 1 segundo sintaxis AST/estructural, balance de llaves/paréntesis y antipatrones críticos sobre un archivo editado o todo el repositorio. |
| 23 | `generar_grafo_archivo(ruta_archivo*, max_nodos)` | Nivel 0 | Analiza clases, funciones y llamadas internas de un archivo fuente (Python, TS/JS, Kotlin, Java, C#, PHP) y genera un diagrama de red Mermaid con sus responsabilidades y hotspots. |

### 4.5 Integración con GitHub y Flujo de Ramas/PRs (`herramientas/github_service.py` — 10 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 24 | `consultar_usuario_github(usuario)` | Nivel 0 | Consulta métricas y datos públicos/autenticados de un perfil de GitHub (`alenv514` por defecto o cualquier miembro de un equipo). |
| 25 | `consultar_repositorios_github(usuario, limite, filtro)` | Nivel 0 | Lista repositorios remotos en GitHub indicando cuáles ya están clonados localmente y filtrando por nombre/tema. |
| 26 | `buscar_repositorio_github(consulta*, usuario)` | Nivel 0 | Búsqueda difusa (tolerante a errores fonéticos o de escritura) de repositorios tanto en GitHub remoto como en carpetas locales de la PC. |
| 27 | `crear_repositorio_github(nombre_repo*, descripcion, privado, inicializar_con_readme)` | Nivel 2 | Crea un repositorio nuevo (privado o público) en la cuenta de GitHub configurada en `GITHUB_TOKEN`. |
| 28 | `clonar_repositorio_github(url_o_nombre*, ruta_destino)` | Nivel 1 | Clona un repositorio por URL o nombre en la carpeta indicada (sugiriendo coincidencias cercanas si el nombre no es exacto). |
| 29 | `subir_cambios_github(ruta_proyecto, mensaje_commit, rama, crear_remoto_si_falta)` | Nivel 2 | Ejecuta commit y `git push` seguro hacia GitHub (pudiendo crear el remoto si el proyecto era solo local). |
| 30 | `preparar_rama_trabajo(nombre_rama*, rama_base, ruta_proyecto)` | Nivel 1 | Crea o cambia a una rama aislada (`feat/...`, `fix/...`, `refactor/...`) para no trabajar directo sobre `main`/`master`. |
| 31 | `commitear_unidad_trabajo(archivos*, tipo_commit, mensaje*, descripcion, ruta_proyecto)` | Nivel 2 | Crea un commit atómico agregando únicamente los archivos indicados bajo estándar Conventional Commits. |
| 32 | `crear_pull_request_github(titulo*, rama_origen, rama_destino, resumen_causa_raiz, ruta_proyecto)` | Nivel 2 | Abre un Pull Request en GitHub con plantilla de compuertas técnicas (Causa Raíz, Seguridad, Rollback) e incrusta automáticamente el último Recibo RDD de pruebas. |
| 33 | `planificar_prs_encadenados(objetivo_general*, ruta_proyecto)` | Nivel 0 | Propone cómo dividir un cambio grande en una secuencia ordenada de Pull Requests pequeños (`<300` líneas) y verificables. |

### 4.6 Memoria Procedural de Habilidades y Subagentes (`herramientas/habilidades.py`, `subagentes.py`, `memoria.py` — 5 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 34 | `guardar_habilidad(nombre*, descripcion*, procedimiento*, categoria)` | Nivel 1 | Guarda o actualiza en `habilidades/<nombre>.md` un estándar técnico o procedimiento paso a paso para que Gaby lo reutilice en futuros proyectos. |
| 35 | `leer_habilidad(nombre*)` | Nivel 0 | Lee el manual completo de una habilidad registrada e incrementa su contador de uso. |
| 36 | `listar_habilidades(categoria)` | Nivel 0 | Lista todas las habilidades procedurales disponibles filtradas opcionalmente por categoría. |
| 37 | `delegar_subtareas(tareas*, contexto_compartido)` | Nivel 0 | Lanza de 1 a 4 subagentes concurrentes con contexto propio y catálogo estricto de **solo lectura** (bloquea herramientas destructivas o recursivas) para inspeccionar varios módulos/archivos en paralelo sin saturar el contexto principal. |
| 38 | `buscar_conversaciones_pasadas(consulta*, limite)` | Nivel 0 | Busca mediante índice de texto completo **SQLite FTS5** acuerdos técnicos, análisis o fragmentos discutidos en sesiones anteriores archivadas. |

### 4.7 Sistema de Archivos, Edición Segura y Terminal (`herramientas/sistema.py` — 21 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 39 | `leer_archivo(ruta*, lineas_max)` | Nivel 0 | Lee código o texto de cualquier archivo permitido (bloquea `.env`, `*.key`, `config.json`). |
| 40 | `escribir_archivo(ruta*, contenido*, sobrescribir)` | Nivel 1 | Crea o sobrescribe un archivo guardando respaldo previo si ya existía (bloquea archivos críticos protegidos). |
| 41 | `modificar_archivo(ruta*, texto_a_reemplazar*, nuevo_texto*)` | Nivel 1 | Edición quirúrgica con coincidencia tolerante a indentación/CRLF, checkpoint automático previo y validación inmediata de sintaxis AST en Python. |
| 42 | `deshacer_cambio_archivo(ruta*)` | Nivel 1 | Restaura instantáneamente un archivo desde el último checkpoint creado antes de `modificar_archivo` o `escribir_archivo`. |
| 43 | `borrar_archivo(ruta*, enviar_papelera)` | Nivel 1/3 | Envía archivos/carpetas a la Papelera de Reciclaje por defecto (`enviar_papelera=True`, Nivel 1); si se pide borrado permanente (`False`), exige confirmación crítica Nivel 3. |
| 44 | `mover_o_renombrar_archivo(origen*, destino*)` | Nivel 1 | Mueve o renombra archivos y carpetas validando rutas protegidas. |
| 45 | `listar_carpeta(ruta, mostrar_ocultos)` | Nivel 0 | Lista archivos y subcarpetas con tamaño y fecha de modificación. |
| 46 | `obtener_arbol_directorios(ruta, max_profundidad)` | Nivel 0 | Genera el árbol visual ASCII de un proyecto omitiendo carpetas pesadas (`node_modules`, `.git`, `.venv`, `dist`, `build`). |
| 47 | `buscar_archivos(patron*, ruta_base, limite)` | Nivel 0 | Localiza rápidamente archivos o carpetas por nombre o comodín en una ruta base. |
| 48 | `buscar_texto_en_archivos(texto_a_buscar*, ruta_base, extensiones, limite)` | Nivel 0 | Búsqueda tipo `grep` dentro del código fuente devolviendo ruta, número de línea y fragmento exacto. |
| 49 | `comprimir_o_descomprimir(accion*, ruta_origen*, ruta_destino)` | Nivel 1 | Crea paquetes `.zip` de entregables/proyectos o descomprime archivos `.zip`. |
| 50 | `abrir_archivo(ruta_o_nombre*)` | Nivel 1 | Abre un documento, diagrama, PDF o carpeta con su visor predeterminado en Windows. |
| 51 | `abrir_aplicacion(nombre_app*)` | Nivel 1 | Lanza aplicaciones instaladas en Windows (VS Code, navegadores, terminales, visores, etc.). |
| 52 | `ejecutar_powershell(script*, timeout_segundos)` | Nivel 2 | Ejecuta comandos o scripts en PowerShell con salida UTF-8 y control de seguridad previo si el comando no es de solo lectura. |
| 53 | `ejecutar_cmd(comando*, timeout_segundos)` | Nivel 2 | Ejecuta comandos clásicos en `cmd.exe` bajo la misma compuerta de seguridad. |
| 54 | `ejecutar_comando_sistema(comando*, shell)` | Nivel 2 | Detecta automáticamente si conviene ejecutar en PowerShell o CMD y delega la ejecución segura. |
| 55 | `gestionar_proceso(accion*, objetivo, limite)` | Nivel 0/2 | Lista los procesos que más CPU/RAM consumen, busca un proceso por nombre o termina un proceso bloqueado (con confirmación si cierra procesos). |
| 56 | `estado_sistema()` | Nivel 0 | Resumen rápido de porcentaje de CPU, memoria RAM usada/total y espacio libre en disco. |
| 57 | `leer_portapapeles()` | Nivel 0 | Lee el texto copiado actualmente en el portapapeles de Windows (útil para analizar errores o snippets recién copiados). |
| 58 | `tomar_captura_pantalla()` | Nivel 1 | Guarda una captura PNG rápida de la pantalla completa en el Escritorio. |
| 59 | `ver_camara(pregunta)` | Nivel 0 | Captura un fotograma puntual de la cámara web si Alen pide inspeccionar algo físico (pizarra, diagrama en papel, hardware). |

### 4.8 Procesos de Desarrollo en Segundo Plano (`herramientas/shell_persistente.py` — 5 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 60 | `lanzar_proceso_background(nombre*, comando*)` | Nivel 2 | Inicia un proceso largo en segundo plano identificado por nombre (servidores `npm run dev`, compilaciones, watchers de tests) capturando su salida en buffer. |
| 61 | `leer_output_proceso(nombre*, ultimas_lineas)` | Nivel 0 | Lee las últimas líneas de `stdout`/`stderr` de un proceso lanzado en background para revisar logs o errores. |
| 62 | `detener_proceso(nombre*)` | Nivel 1 | Detiene limpiamente (`SIGTERM` y fallback forzado) un proceso en background gestionado por Gaby. |
| 63 | `listar_procesos_gaby()` | Nivel 0 | Lista todos los procesos en background iniciados en la sesión con su nombre, PID y estado vivo/terminado. |
| 64 | `ejecutar_y_esperar(comando*, timeout_segundos)` | Nivel 2 | Ejecuta un comando sincrónicamente con timeout explícito separando `stdout` y `stderr` en UTF-8. |

### 4.9 Vigilancia de Carpetas (`herramientas/file_watcher.py` — 4 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 65 | `observar_carpeta(ruta*, nombre*, mensaje_personalizado, solo_extensiones, recursivo)` | Nivel 1 | Monitorea en segundo plano una carpeta de proyecto y notifica cuando se crean, editan o borran archivos (filtrable por extensión). |
| 66 | `detener_watcher(nombre*)` | Nivel 1 | Detiene un observador de carpeta activo por su identificador. |
| 67 | `listar_watchers()` | Nivel 0 | Muestra las carpetas actualmente vigiladas y su configuración. |
| 68 | `vigilar_descargas(mensaje)` | Nivel 1 | Atajo para vigilar la carpeta `Downloads` y avisar cuando llegue un archivo nuevo (ej. un dump SQL o especificación descargada). |

### 4.10 Generación de Entregables Ofimáticos (`herramientas/documentos.py` — 3 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 69 | `crear_documento_word(nombre_archivo*, titulo*, contenido*, ruta_destino)` | Nivel 1 | Genera un documento `.docx` estructurado con títulos, secciones y listas para informes técnicos o propuestas formales. |
| 70 | `crear_hoja_excel(nombre_archivo*, nombre_hoja*, encabezados*, filas*, ruta_destino)` | Nivel 1 | Genera un libro `.xlsx` con encabezados y filas tabulares (matrices de estimación, inventarios de endpoints, tablas QA, costos). |
| 71 | `crear_documento_pdf(nombre_archivo*, titulo*, contenido*, ruta_destino)` | Nivel 1 | Genera un archivo `.pdf` maquetado y paginado listo para entregar o presentar. |

### 4.11 Investigación Técnica en Web (`herramientas/web.py` — 7 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 72 | `buscar_en_internet(consulta*, max_resultados)` | Nivel 0 | Realiza búsquedas web en segundo plano para consultar documentación reciente, CVEs, changelogs o precios de APIs. |
| 73 | `leer_pagina_web(url*, max_caracteres)` | Nivel 0 | Descarga y extrae el texto limpio de una URL técnica descartando scripts, menús y ruido HTML. |
| 74 | `investigar_web(pregunta*)` | Nivel 0 | Combina búsqueda web + lectura de los artículos más relevantes + Wikipedia para sintetizar respuestas técnicas documentadas. |
| 75 | `consultar_wikipedia(tema*)` | Nivel 0 | Obtiene resúmenes enciclopédicos rápidos de protocolos, algoritmos o conceptos estándar. |
| 76 | `consultar_noticias(tema*, max_noticias)` | Nivel 0 | Consulta titulares recientes sobre tecnología, ciberseguridad o lanzamientos de la industria. |
| 77 | `abrir_pagina_web(url*)` | Nivel 1 | Abre una URL directamente en el navegador predeterminado cuando Alen pide verla en pantalla. |
| 78 | `buscar_en_youtube(consulta*)` | Nivel 1 | Abre en el navegador resultados de búsqueda en YouTube (ej. charlas técnicas o conferencias). |

### 4.12 Visión de Pantalla (`herramientas/vision.py` — 2 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 79 | `ver_pantalla(pregunta)` | Nivel 0 | Captura la pantalla actual y el título de la ventana activa para analizar visualmente errores de UI, diagramas abiertos o consolas mediante el pipeline multimodal (`vision_servicio.py`). |
| 80 | `guardar_captura_pantalla(nombre_archivo, carpeta)` | Nivel 1 | Toma captura en resolución nativa PNG y la guarda con nombre personalizado en la carpeta indicada. |

### 4.13 Telemetría de Hardware y Red (`herramientas/hardware_monitor.py`, `network_monitor.py` — 8 herramientas)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 81 | `consultar_bateria()` | Nivel 0 | Porcentaje de batería, estado del cargador y autonomía estimada. |
| 82 | `consultar_temperatura()` | Nivel 0 | Temperatura en °C, consumo de VRAM y carga de la GPU NVIDIA RTX 4080. |
| 83 | `consultar_hardware()` | Nivel 0 | Diagnóstico consolidado de CPU, RAM, GPU/VRAM, batería y almacenamiento (útil antes de cargar modelos locales pesados). |
| 84 | `ver_velocidad_red()` | Nivel 0 | Mide ancho de banda actual de subida/bajada y tráfico acumulado de la sesión. |
| 85 | `top_procesos_red(top_n)` | Nivel 0 | Lista los procesos locales con mayor número de conexiones activas de red. |
| 86 | `interfaces_red()` | Nivel 0 | Muestra interfaces WiFi/Ethernet/Loopback con sus direcciones IP, MAC y estado. |
| 87 | `ping_servidor(host, intentos)` | Nivel 0 | Comprueba conectividad y latencia en milisegundos contra cualquier host o servidor. |
| 88 | `resumen_red()` | Nivel 0 | Reporte unificado de velocidad, interfaces activas y procesos con conexiones abiertas. |

### 4.14 Consulta de Fecha y Hora (`herramientas/tiempo.py` — 1 herramienta)

| # | Herramienta y Parámetros | Nivel | Qué hace exactamente |
|---|---|---|---|
| 89 | `obtener_hora_fecha()` | Nivel 0 | Devuelve la fecha y hora local exacta del sistema operativo. |

---

## 5. Cómo Operar y Extender `gaby_arquitecta`

### Arranque y controles diarios
- **Iniciar con ventana nativa (Orbe + Chat + Voz):** doble clic en `Gaby_Arquitecta.bat` (abre en `http://127.0.0.1:5050`).
- **Hablar por voz:** mantén presionada **`[M]`** con la ventana activa (o **`[Alt + M]`** desde cualquier otra aplicación como tu IDE) y suéltala para enviar.
- **Modo silencioso (solo texto):** pulsa el botón de altavoz en la cabecera del chat lateral; detiene de inmediato el TTS y deja las respuestas solo en texto.
- **Comandos rápidos de consola/chat:** `/limpiar` reinicia el historial activo; `/salir` cierra ordenadamente el sistema guardando sesión.

### Cómo agregar o quitar herramientas sin romper nada
1. **Para quitar una herramienta:** basta con retirarla de `HERRAMIENTAS_MAP` y `MAPA_SCHEMAS_POR_CAPSULA` en `herramientas/__init__.py` (no hace falta tocar `cerebro.py` ni `core/agente.py`).
2. **Para agregar una herramienta nueva:**
   - Crea o edita su módulo en `herramientas/<modulo>.py` declarando en su docstring/descripción el **Nivel de riesgo (0 a 3)**.
   - Regístrala en `herramientas/__init__.py` dentro de `HERRAMIENTAS_MAP` y en la cápsula correspondiente (`arquitecta_dev`, `sistema` o `docs_web`).
   - Recuerda no escribir nombres literales de marcas/tecnologías dentro de los archivos del motor base (`core/agente.py`, `core/verificador.py`, `core/prompts.py`, `core/motor_llm.py`, `core/historial.py`, `cerebro.py`, `herramientas/subagentes.py`), validado por `tests/test_evaluacion_verificador.py`.
3. **Verificar que todo sigue sano:**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -q
   ```
   *(Estado verificado tras auditoría integral y blindaje Fases 1–3: **`420+ passed`**, `0 failed`).*
