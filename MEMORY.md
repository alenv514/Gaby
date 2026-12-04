# MEMORY.md — Estado y Evolución de Gaby Arquitecta

## Propósito de este repositorio
Edición separada (`C:\Users\Acer Predator\gaby_arquitecta`) derivada del núcleo de ingeniería de `gaby` para evolucionar, agregar o retirar capacidades de **Arquitectura e Ingeniería de Software** sin afectar la edición personal original (`C:\Users\Acer Predator\gaby`).

## Configuración Base (2026-11-25)
- **Interfaz y Voz:** conserva el Orbe visual (`pywebview` + `Flask-SocketIO`) en puerto independiente **`5050`** (`http://127.0.0.1:5050`, ventana `"Gaby Arquitecta"`) y los módulos de voz (`voz_tts.py` + `voz_stt.py` con Push-to-Talk `[M]`).
- **Entorno Python:** `.venv` vinculado mediante unión de directorio (`mklink /J`) hacia `C:\Users\Acer Predator\gaby\.venv` para reutilizar PyTorch/CUDA/Whisper sin duplicar gigabytes en disco (nota: no ejecutar `pip uninstall` destructivos sin considerar que el entorno base es compartido).
- **Aislamiento de datos y módulos:**
  - Retirados `multimedia.py`, `domotica.py`, `telegram_bot.py`, `relacion.py`, `bitacora.py`, `modos_entorno.py`, `scheduler.py`, `gui_control.py` y `control_sistema.py`.
  - Cero archivos personales copiados (`bitacora.db`, `memoria_alen.json`, `relacion.json`, `historial.json`).
  - `core/agente.py` mantiene `arquitecta_dev` y `es_modo_arquitecta = True` activos permanentemente (ReAct multi-paso, guardia de cero-evidencia en paso 1 y poda estricta de oraciones no respaldadas).
  - Incluye `core/migraciones_sql.py` (reducción secuencial `CREATE`/`ALTER`/`DROP` en subcarpetas + detección de riesgos en vivo) y filtro determinista sobre `razonar_arquitectura_profunda`.

## Blindaje Mermaid, Domain Map y Trazabilidad de Componentes (2026-11-27)
- **Extractor Mermaid completo (`core/verificador_documentos.py`):**
  - Soporta `graph` (`TD`/`LR`/`TB`) y `flowchart` de arquitectura en todas las formas de nodo (`[...]`, `[("...")]`, `{{"..."}}`, `(["..."])`, `(...)`, `{...}`), excluyendo encabezados `subgraph`, etiquetas de aristas y diagramas operativos de actividades (`_es_flowchart_de_actividades`).
  - Separa en `sequenceDiagram` los `actor` (validados contra `roles`) de los `participant` (`participantes_secuencia`, validados contra `componentes ∪ tablas ∪ roles ∪ capas neutras`).
  - Bloquea inmediatamente cualquier nodo o componente que mencione librerías ausentes en `stack.dependencias_ausentes` (incluyendo `Redis`, `BullMQ`, `RabbitMQ`, `Kafka`, `Prisma ORM`, `TypeORM`, `NestJS`, `Angular`, `ILogger`, `ADO.NET`, `EF Core` desde `core/manifiestos_stack.json`).
- **Cierre de auto-aprobación circular y `Domain Map` (`herramientas/arquitectura.py`):**
  - `generar_blueprint_arquitectura` ignora cualquier `diagrama_mermaid` libre pasado desde afuera y construye siempre los 5 diagramas en Python desde el modelo.
  - Cuando `modelo_proyecto.json` ya posee un `Domain Map` (`componentes`) o existen artefactos de dominio previos en disco, `extra_permitidos` ya no auto-aprueba componentes inventados pasados en `componentes="..."`; en primera corrida válida sella el `Domain Map` en `modelo_proyecto.json`.
  - Nueva acción `aprobar_componentes` en `gestionar_fase_proyecto_arquitectura` para aprobación humana explícita del `Domain Map`.
- **Trazabilidad `componente -> dominio` (`core/verificador_documentos.py`):**
  - Nueva casilla calculada `trazabilidad_componentes_modelo` en `evaluar_consistencia_artefactos` que marca `[FALLO]` ante "cajas de adorno" sin vínculo con tablas, entidades, endpoints, reglas ni archivos reales del repositorio.
- **Verificación:** suite completa de `gaby_arquitecta` en **`399 passed` (`0 failed`)**, incluyendo `tests/test_verificador_diagramas_y_domain_map.py`.

## Remediación Auditada — Fases 1, 2, 3 y 4 Completadas e Integradas en `master` (2026-11-28)
- **Rama integrada:** `fix/blindaje-auditoria` fusionada en `master`.
- **Fase 1.1 completada (`herramientas/sistema.py`, `herramientas/documentos.py`):**
  - `borrar_archivo`: cancela la operación si `enviar_papelera=True` y `send2trash` no está disponible, impidiendo borrado permanente silencioso (`AUD-001`).
  - Bloqueo transversal de archivos secretos (`.env`, `.env.*`, `.bitacora_key`, `config.json`, `*.key`) aplicado también en `abrir_archivo`, `buscar_archivos`, `buscar_texto_en_archivos` y `comprimir_o_descomprimir` (incluyendo exclusión al comprimir carpetas completas, `AUD-002`).
  - `comprimir_o_descomprimir`: validación Anti-Zip Slip (`is_relative_to`) y bloqueo de archivos protegidos antes de extraer (`AUD-003`).
  - `documentos._ruta_final`: bloqueo de Path Traversal (`..` / separadores) y de nombres protegidos, más etiquetas explícitas `[Nivel 1 — Reversible / Cotidiano]`.
- **Fase 1.2 completada (`herramientas/web.py`, `herramientas/network_monitor.py`):**
  - `_es_url_segura_externa`: resuelve DNS (`socket.getaddrinfo`) bloqueando dominios que apunten a IPs privadas/loopback/link-local/reservadas (mitigación DNS rebinding); aplicado también en `abrir_pagina_web` (`AUD-005`).
  - `leer_pagina_web`: desactiva redirecciones automáticas (`allow_redirects=False`) y valida cada salto `Location` contra `_es_url_segura_externa` antes de seguirlo; `investigar_web` filtra respuestas bloqueadas (`🛑`).
  - `ping_servidor`: bloquea prefijos de opción (`-` y `/`) y caracteres ajenos a hostname/IP, acota `intentos` (`1..10`) y declara `[Nivel 0 — Solo lectura]` en las 5 herramientas de `network_monitor.py`.
- **Fase 1.3 completada (`core/agente.py`, `ui/server.py`, `herramientas/arquitectura.py`):**
  - `generar_blueprint_arquitectura` y `generar_hoja_ruta_refactor` cambian a `subir_a_github=False` por defecto (`AUD-004`).
  - `_verificar_seguridad`: exige confirmación UI para herramientas Nivel 2/3 (`crear_repositorio_github`, `subir_cambios_github`, `commitear_unidad_trabajo`, `crear_pull_request_github`, `lanzar_proceso_background`, `ejecutar_y_esperar`, `generar_*` con `subir_a_github=True`, `borrar_archivo` permanente y `gestionar_proceso` terminar), acota el escaneo de `_CRITICOS_EXTENDIDOS` exclusivamente a herramientas de terminal (cero falsos positivos en edición/búsqueda) y reinicia `_rechazos_seguridad_consecutivos = 0` al inicio de cada turno en `enviar_mensaje` (`AUD-004`, `AUD-009`).
  - `ui/server.py`: `solicitar_confirmacion_seguridad` serializada con `_seguridad_lock` y payload estructurado `{descripcion, comando, motivo}` (`AUD-015`).
- **Fase 2.1 completada (`herramientas/tiempo.py`, `memoria.py`, `__init__.py`, `subagentes.py`, `sistema.py`, `arquitectura.py`, `diseno_api.py`, `modelador_datos.py`, `github_service.py`):**
  - Retiradas las 5 herramientas de alarmas/temporizadores/recordatorios y el hilo daemon `Gaby-Monitor-Tiempo` en `tiempo.py`; se conserva únicamente `obtener_hora_fecha` (`[Nivel 0 — Solo lectura]`), quedando el catálogo global en **`89` herramientas y `0` inalcanzables** (`AUD-006`, `AUD-019`).
  - Eliminadas `guardar_hecho_sobre_alen`, `recordar_hechos_sobre_alen` y `olvidar_hecho_sobre_alen` en `memoria.py` y su referencia en `subagentes.py`; añadido `_EVIDENCIA_LOCK` (`threading.Lock`) sobre `_ULTIMA_EVIDENCIA_SUBAGENTES` (`AUD-016`, `AUD-023`).
  - `_resolver_ruta` resuelve `"."`, `".."` y rutas con prefijo `./` o `..\` contra `Path.cwd()`, y `_ruta_estado_diseno` delega en `_resolver_ruta` (`AUD-013`, `AUD-017`).
  - Schemas de `disenar_contrato_api` y `disenar_modelo_er` alineados (`recursos` y `entidades` opcionales), validación de archivo `.json`/`.yaml` inexistente en `auditar_contrato_api`, referencia a columna PK real en `_generar_sql_ddl` (`REFERENCES tabla(pk_real)`), tipado `"type": "array"` en `commitear_unidad_trabajo.archivos` y verificación de `returncode`/errores remotos en `subir_cambios_github` y `crear_pull_request_github` (`AUD-012`, `AUD-017`).
- **Fase 2.2 completada (`core/motor_llm.py`, `core/agente.py`, `core/migraciones_sql.py`, `core/hechos_proyecto.py`, `core/verificador.py`, `herramientas/file_watcher.py`, `cerebro.py`, `gaby_launcher.py`, `herramientas/voz_stt.py`, `herramientas/voz_tts.py`):**
  - `motor_llm.py`: cooldown temporal recuperable (`_DEEPSEEK_COOLDOWN_SEG = 60s` con `_motor_lock`) ante fallos transitorios sin apagar irreversiblemente `USAR_DEEPSEEK`, y lectura real de `choices[0].finish_reason == "length"` en texto y `tool_calls` (`AUD-007`, `AUD-008`, `AUD-014`).
  - `agente.py`: reconstrucción de `mensajes_cierre` tras ejecutar `tc_extra` en `_generar_respuesta_final` para sintetizar con la salida real recién generada (`AUD-008`).
  - `migraciones_sql.py` y `hechos_proyecto.py`: escáner de comentarios `--`/`/* */` y enmascarado de `;` conscientes de literales entre comillas SQL; extracción profunda de dependencias y versión JVM en `build.gradle` y `build.gradle.kts` (`AUD-010`).
  - `verificador.py`: detección de tecnologías no respaldadas activada también en `Guardia Paso 1` (`modo_estricto=True` sin evidencia) y saneamiento de `_STOPWORDS_DISCURSO` en español neutro (`AUD-011`, `AUD-018`).
  - `file_watcher.py`, `cerebro.py` y `gaby_launcher.py`: función idempotente `cerrar_subsistemas_gaby()` ejecutada antes de salir en bandeja, ventana y consola para evitar procesos hijos huérfanos (`AUD-019`).
  - `voz_stt.py` y `voz_tts.py`: imports cacheados fuera del bucle PTT, cierre de descriptor `log_file`, encolado con timeout `_encolar_audio_seguro` y token monotónico `_turno_voz_id` frente a carreras de interrupción, conservando intactos `large-v3-turbo` CPU `int8`, `voces/gaby_corta.wav`, `TTS_SPEAKER_TEXT` y `TTS_NFE_STEPS: 16` (`AUD-015`, `AUD-020`).
- **Fase 3 completada (`herramientas/persistencia.py`, `core/verificador.py`, `core/verificador_documentos.py`, `herramientas/memoria.py`, `Modelfile`, `.env.example`, `config_manager.py`, `requirements.txt`, `iniciar_gaby.bat`, `core/prompts.py`, `README.md`, `DOCUMENTACION_COMPLETA_GABY_ARQUITECTA.md`, `sistema.py`, `shell_persistente.py`, `file_watcher.py`, `habilidades.py`):**
  - `persistencia.py`: lock reentrante por ruta canónica + `NamedTemporaryFile` único en el mismo directorio destino antes de `fsync()` + `os.replace()` para eliminar colisiones `.tmp` entre hilos concurrentes (`AUD-015`).
  - Retención acotada: rotación automática `_rotar_jsonl_si_excede` en `auditoria_turnos.jsonl` (`500 -> 400` líneas) y `registro_generaciones.jsonl` (`300 -> 200` líneas), más trigger `AFTER DELETE` y tope de `5,000` filas en `memoria_episodica.db` (`AUD-021`).
  - Limpieza de residuos personales en `Modelfile`, `.env.example`, `config_manager.py`, `requirements.txt`, `iniciar_gaby.bat` (`GABY_UI_PORT=5050`), `core/prompts.py` y `voz_stt.py`, y actualización de `README.md` y `DOCUMENTACION_COMPLETA_GABY_ARQUITECTA.md` a las **`89` herramientas reales** y voz/STT activos (`AUD-016`, `AUD-022`, `AUD-024`, `AUD-025`).
  - Declaración explícita de `Nivel 0–3` completada al **100% (`89/89`)** en docstrings y descripciones JSON Schema, y nueva suite `tests/test_fase3_cobertura_e_higiene.py` cubriendo `shell_persistente`, `file_watcher`, `event_bus` y `network_monitor` (`AUD-009`, `AUD-026`).
- **Fase 4 completada (`herramientas/sistema.py`, `_sistema_terminal_sensores.py`, `_sistema_archivos.py`, `herramientas/arquitectura.py`, `_arq_analisis_estatico.py`, `_arq_diagramas_y_qa.py`, `_arq_hoja_ruta_y_scaffolding.py`, `_arq_gobernanza_y_fases.py`):**
  - Modularización interna por responsabilidades bajo patrón fachada 100% retrocompatible y DAG estricto sin ciclos (`AUD-023`):
    - `sistema.py`: reducido de `1,997` a **`869` líneas** extrayendo `_sistema_terminal_sensores.py` (`308` L) y `_sistema_archivos.py` (`924` L).
    - `arquitectura.py`: reducido de `5,569` a **`885` líneas (`-84%`)** extrayendo `_arq_analisis_estatico.py` (`1,204` L), `_arq_diagramas_y_qa.py` (`1,488` L), `_arq_hoja_ruta_y_scaffolding.py` (`1,308` L) y `_arq_gobernanza_y_fases.py` (`874` L).
  - Nueva suite `tests/test_fase4_modularizacion_fachadas.py` verificando límites de líneas, DAG sin ciclos de importación y soporte transparente de `monkeypatch`/`patch.object` sobre ambas fachadas.
- **Verificación final en `master`:** **`426 passed` (`0 failed`)** en `pytest -q`.

## Motor de Juicio Arquitectónico — Nivel Principal Architect (2026-11-28)
- **Rama integrada:** `feat/motor-juicio-arquitectonico` fusionada en `master` (catálogo exacto conservado en **`89` herramientas**).
- **Capa 2 enriquecida (`core/modelo_proyecto.py`):**
  - Nuevas secciones retrocompatibles `drivers_arquitectura` (`tamano_equipo`, `escala_concurrencia`, `invariantes_criticos`, `presupuesto_operativo`, `ejes_de_cambio`, `confirmado_humano`) y `decisiones_adr` aisladas por proyecto dentro de `modelo_proyecto.json` y `estado_diseno.json`.
  - Extractor determinista `extraer_drivers_desde_texto` y fusión no destructiva `fusionar_drivers_arquitectura`.
- **Nuevo motor puro `core/juicio_arquitectonico.py`:**
  - `diagnosticar_drivers_faltantes`: identifica restricciones ausentes en Fase 0 y formula 3–4 preguntas directas de descubrimiento.
  - `evaluar_matriz_decision_arquitectura`: reemplaza el `if/else` estático por puntuación multi-criterio sobre los 6 patrones (`mvc`, `monolito_modular`, `clean_architecture`, `event_driven`, `monorepo_microservicios_bff`, `microservicios`), penalizando sobre-ingeniería (KISS), respetando ADRs vigentes del modelo y emitiendo `[ADVERTENCIA DE TRADE-OFF ARQUITECTÓNICO]` si un patrón explícito contradice los drivers.
  - `generar_escenarios_calidad_atam`: construye escenarios ATAM cuantitativos (`Estímulo | Entorno | Respuesta | Métrica Verificable`) trazados estrictamente al modelo (100% compatibles con Capa 3).
  - `evaluar_localidad_cambio`: simula los 3 cambios evolutivos más probables y mide cuántos módulos impacta cada uno.
  - `construir_walking_skeleton_y_fitness_functions`: selecciona el primer flujo vertical crítico a construir y define las `Fitness Functions` (`FF-01..FF-04`).
- **Conexión extremo a extremo (`_arq_gobernanza_y_fases.py`, `arquitectura.py`, `_arq_hoja_ruta_y_scaffolding.py`, `core/prompts.py`):**
  - `gestionar_fase_proyecto_arquitectura`: nueva acción `registrar_drivers` (Fase 0), preguntas de Fase 0 en `iniciar`, visualización de drivers/ADRs en `consultar` y ejecución automática de `Fitness Functions` reales en `generar_informe` (Fase 10).
  - `razonar_arquitectura_profunda(..., persistir_adr=True)` y `registrar_decision_arquitectura(..., patron_recomendado, ruta_proyecto)` sellan ADRs directamente en `modelo_proyecto.json`, heredados automáticamente por `generar_blueprint_arquitectura`.
  - `materializar_proyecto_scaffolding`: soporta `patron='auto'` desde `modelo_proyecto.json` y genera `tests/test_fitness_arquitectura.py` ejecutable con `pytest` + `ast` (cero ciclos y respeto estricto de fronteras de capas).
- **Verificación:** nueva suite `tests/test_juicio_arquitectonico.py` (incluyendo regresión de 5 hallazgos de prueba en vivo: cláusulas negadas y prioridad de `modelo_proyecto.json` en Fase 0, extracción de reglas `RN-XX` bajo subcategorías `###` en `.md`, saneamiento de `PYTHONHASHSEED` en subprocesos tras cargar F5-TTS, captura multilínea de dictamen ADR + rechazo de monólogo borrador en inglés, y rutas REST semánticas `/auth/login`, `/auth/logout`, `/auth/me` sin CRUD falso `/auths/{id}`) y regresión total en **`432 passed` (`0 failed`)**.

## Motor de Voz Ligero `gTTS` por Defecto (2026-12-02)
- **Rama integrada:** `feat/voz-gtts` fusionada en `master`.
- **`herramientas/voz_tts.py` + `config_manager.py`:**
  - Incorporado el motor **`gtts`** (`TTS_ENGINE="gtts"`, `GTTS_LANG="es"`, `GTTS_TLD="com.mx"`) conectado a la tubería compartida `_ejecutar_pipeline_sintesis` + `_worker_reproduccion_pipeline` (decodificación MP3 en memoria con `soundfile`, manteniendo animación de amplitud del Orbe, `interrumpir_voz()` y `esta_hablando()`).
  - Desactivado el seseo artificial cuando el motor activo es `gtts` para no deformar palabras con `c`/`z`.
  - Movida la importación de `torch` y su parche (`_asegurar_parche_pytorch`) bajo demanda dentro de `_inicializar_f5_tts()` y `_inicializar_xtts()` para que `voz_tts.py` no cargue PyTorch ni asigne VRAM CUDA con checkpoints de voz cuando se usa `gTTS`.
  - Conservados intactos `TTS_ENGINE="f5-tts"` opcional, `TTS_SPEAKER_WAV = "voces/gaby_corta.wav"` y `TTS_NFE_STEPS = 16`.
  - Instalado `gTTS==2.5.4` manteniendo `click==8.5.0` en `.venv` para compatibilidad con `typer`/`huggingface-hub`/`f5-tts`.
- **Verificación:** nueva suite `TestMotorGTTS` en `tests/test_voz_tts.py` y regresión completa en **`436 passed` (`0 failed`)**.

## Limpieza de Alertas Pasivas de RAM, Reintento Invisible y Reconexión STT (2026-12-03)
- **`herramientas/hardware_monitor.py`:** retirado por completo del bucle pasivo `_bucle_guardian` el chequeo de sobrecarga de RAM/CPU (`[EVENTO DEL SISTEMA - RENDIMIENTO]`) y eliminado el tono personal heredado, conservando únicamente avisos críticos de batería (`<=20%`, `<=10%`, reconexión de cargador) y alerta térmica de GPU (`>=86°C`), además de las consultas bajo demanda (`consultar_hardware`, `consultar_temperatura`, `consultar_bateria`).
- **`core/agente.py`:**
  - Las directivas internas de reintento (`_publicar_respuesta` y `Guardia Paso 1`) aclaran explícitamente que son directivas invisibles del sistema (`NO ES MENSAJE DE ALEN`) y prohíben disculparse o responder *"Tienes razón"* como si el usuario hubiera corregido a Gaby.
  - Los turnos originados por `[EVENTO DEL SISTEMA ...]` se emiten por voz/UI y se registran en auditoría JSONL, pero se purgan de `self.messages` al cerrar el turno para no contaminar saludos o conversaciones posteriores.
- **`herramientas/voz_stt.py`:** reconexión silenciosa de PortAudio (`_reiniciar_portaudio_seguro`, respetando `_esta_hablando_gaby()`) ante cortes transitorios de Windows por suspensión o cambio de salida (`PaErrorCode -9999` / `MME error 6`).
- **Verificación:** regresión completa en **`439 passed` (`0 failed`)**.

## Licencia Propietaria y Reserva de Derechos (2026-12-03)
- Añadido el archivo raíz `LICENSE` (**Licencia Propietaria — Todos los derechos reservados**, bilingüe ES/EN) y la sección legal en `README.md` declarando la titularidad exclusiva de **Alen Lenin Villamarin Velasco** sobre el código, arquitectura, motores, prompts, interfaz y documentación original, reservando eventuales derechos de propiedad industrial/patentes y deslindando explícitamente servicios/motores de voz e IA de terceros (Google `gTTS`, `Whisper`, `DeepSeek`, dependencias externas).
- **Higiene profesional para portafolio/trabajo (`core/vision_servicio.py`, `core/motor_llm.py`, `config_manager.py`, `herramientas/voz_tts.py`, `tests/test_voz_tts.py`, `tests/test_prompts_modulares.py`):** eliminados los últimos rastros de tono personal heredado en el servicio de visión, adaptador Ollama, valores por defecto de `TTS_SPEAKER_TEXT`, icono de consola (`🏛️ Gaby >`) y textos de prueba, retirado el manual obsoleto `docs/MANUAL_HERRAMIENTAS_GABY.md` y añadido guardia automático `test_cero_rastros_romanticos_en_codigo_fuente` (**`440 passed`**).
