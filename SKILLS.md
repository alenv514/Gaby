# SKILLS.md — Recetas técnicas para tareas recurrentes de Gaby

> Pasos concretos para tareas que se repiten. Sigue la receta que aplique; si la
> tarea no encaja en ninguna, pide plan a Alen antes de improvisar.
> Si el proyecto crece, cada sección puede pasar a `.agents/skills/<nombre>/SKILL.md`.

## 1. Agregar una nueva herramienta (la tarea más común hacia "Jarvis")
1. Plan en 3-4 líneas: qué hace, qué APIs/librerías usa, **nivel de riesgo (0-3)**.
2. Buscar si ya existe algo parecido en `herramientas/` (reutilizar/extender).
3. Crear el módulo en `herramientas/<nombre>.py` (o añadir a uno existente si es del
   mismo dominio). Funciones pequeñas, con docstring y type hints.
4. Registrar en `herramientas/__init__.py`: `HERRAMIENTAS_MAP` (nombre → función) y
   `DEFINICION_HERRAMIENTAS` (esquema con descripción clara y parámetros tipados).
   **No tocar el bucle de `cerebro.py`.**
5. Si es nivel 2-3: conectar con el modal de confirmación de la UI. Sin confirmación
   no se ejecuta.
6. Credenciales/ajustes → `config_manager.py` + `.env.example` (nunca hardcodeados).
7. Añadir test (mock de la red/sistema) y hacer **una llamada real** de prueba.
8. Verificar que la tool devuelve el resultado REAL (éxito o error), no un "listo"
   asumido.
9. Actualizar `MEMORY.md`.

## 2. Agregar o cambiar configuración / secretos
1. Todo valor configurable pasa por `config_manager.py` (jerarquía: SO > `.env` >
   `config.json` > default).
2. Secretos: añadir el nombre a `_CLAVES_SECRETAS` y a `.env.example` (con valor
   vacío/placeholder). Nunca escribirlos en `config.json` ni en logs.
3. Verificar que `.env` y archivos de claves están en `.gitignore`.
4. Si un secreto debe generarse automáticamente, ver §4 (el patrón correcto).

## 3. Guardar datos JSON de forma segura (escritura atómica + backup)
Aplica a `memoria_alen.json`, `relacion.json`, `historial.json` y cualquier JSON de
estado nuevo.
1. Crear UN helper compartido (p. ej. `utils/archivos.py: guardar_json_atomico`) y
   usarlo en todos los módulos — no copiar/pegar:
   ```python
   def guardar_json_atomico(ruta, datos):
       ruta = Path(ruta)
       tmp = ruta.with_suffix(ruta.suffix + ".tmp")
       with open(tmp, "w", encoding="utf-8") as f:
           json.dump(datos, f, ensure_ascii=False, indent=2)
           f.flush()
           os.fsync(f.fileno())
       os.replace(tmp, ruta)   # reemplazo atómico
   ```
2. Al **leer**: si el JSON está corrupto/vacío, NO sobrescribir; renombrar a
   `.corrupto-<fecha>` y avisar.
3. Antes de cambiar el formato de un archivo de datos: backup con fecha + migración
   que preserve los datos + confirmación de Alen.

## 4. Bitácora cifrada y manejo de claves (PRIORIDAD: bug conocido)
Problema conocido: si no hay `BITACORA_ENCRYPTION_KEY`, se genera una clave en
memoria que NO se persiste → tras reiniciar, las notas viejas son indescifrables.
Reglas:
1. **Jamás generar una clave nueva si ya existe `bitacora.db` con datos.** En ese
   caso, abortar con mensaje claro (no corromper ni sobrescribir).
2. Si no existe clave ni base: generar `Fernet.generate_key()` y **persistirla** en un
   archivo local (p. ej. `.bitacora_key`) o en `.env`, con permisos restringidos y
   agregado a `.gitignore`.
3. Respaldar la clave fuera del proyecto (Alen decide dónde). Perder la clave = perder
   la bitácora; avisarle.
4. Test: guardar nota → reiniciar (nueva instancia) → descifrar OK.
5. Nunca loguear la clave ni el contenido descifrado.

## 5. Tocar voz (STT / TTS)
1. **Whisper se queda en CPU int8.** No moverlo a GPU sin permiso.
2. **Motor Primario F5-TTS en CUDA:**
   - **Modelo en español:** Debe cargarse `jpgallegoar/F5-Spanish` (`model_1250000.safetensors` y `vocab.txt`). El modelo base SWivid oficial solo soporta EN/ZH y pronuncia galimatías en español.
   - **Audio de referencia:** Usar `voces/gaby_limpia.wav` (9.25s). Todo audio de referencia debe terminar en silencio natural, sin cortar palabras a la mitad para evitar artefactos fonéticos al inicio.
   - **Pasos NFE:** Configurar en 32 pasos para claridad fonética impecable (~1.3s por oración en GPU RTX 4080).
   - **Pipeline en tiempo real:** Mantener la arquitectura Productor-Consumidor (`_cola_audio` y worker asíncrono) para reproducir mientras la GPU sintetiza las siguientes oraciones.
3. Antes de cambiar/agregar un motor TTS: medir VRAM; respetar la cadena F5 → XTTS →
   Voicebox y el manejo de `expandable_segments:True`.
4. Imports de `esta_hablando` y similares a nivel de módulo, **nunca dentro del `while True`**.
5. Probar que Gaby no se escucha a sí misma (eco) y que interrumpir/silenciar sigue funcionando.
6. Procesos externos (Voicebox, puerto 17493): arrancar una sola vez, detectar si ya está corriendo, y cerrarlos al salir (sin huérfanos).
7. Filtros de texto para TTS (números, modismos): reutilizar los existentes; cualquier regla nueva con test.

## 6. Modificar el cerebro (`cerebro.py`) o los motores LLM
1. Plan primero. `cerebro.py` es crítico: cambios mínimos, un tema por vez.
2. Preferir **extraer a un módulo nuevo** antes que crecer el archivo.
3. Respetar: conmutación DeepSeek ↔ Ollama, parseo robusto de tool-calls en texto,
   poda de contexto (`MAX_HISTORY_TURNS`), truncado de salidas grandes.
4. No debilitar las reglas anti-alucinación del system prompt (no fingir acciones).
5. Probar los dos motores (nube y local) y el caso "sin internet".
6. Cambios al system prompt: anotar en `MEMORY.md` qué se cambió y por qué.

## 7. Comandos de shell y acciones del sistema (zona de mayor riesgo)
1. Todo comando destructivo o que altere el sistema pasa por el filtro de seguridad y el **modal de aprobación** de la UI.
   Nunca auto-aprobar, nunca añadir un "modo sin confirmación" sin permiso explícito.
2. **PowerShell vs CMD:** Usar `ejecutar_powershell` para scripts y cmdlets de Windows con UTF-8 forzado (`[Console]::OutputEncoding = UTF8`). Usar `ejecutar_cmd` para scripts batch simples. Usar `ejecutar_comando_sistema(shell="auto")` para autodetección.
3. Mantener una lista de patrones peligrosos (borrado masivo, `stop-computer`, `remove-item -recurse`, formateo, cambios de registro, descargas+ejecución, apagado) que siempre exija confirmación.
4. Mostrar a Alen el comando EXACTO que se va a ejecutar, no un resumen.
5. Registrar en log: qué, cuándo, aprobado/rechazado (sin secretos).
6. Timeouts en todo comando; el shell persistente debe poder reiniciarse sin colgar Gaby.
7. Para gestionar procesos colgados, usar `gestionar_proceso(accion, objetivo)` con `psutil`.

## 8. Cambios en la interfaz (Flask + SocketIO + orbe)
1. Eventos SocketIO: documentar nombre y payload; no renombrar eventos existentes sin
   actualizar emisor y receptor a la vez.
2. El orbe depende del RMS del audio del TTS: no romper ese flujo.
3. La UI no debe contener secretos ni lógica de negocio; solo presentación y eventos.
4. Probar en la ventana `pywebview` y en navegador (puerto 5000).

## 9. Integraciones externas (UTA, Spotify, YouTube, domótica, APIs nuevas)
1. Checklist antes de integrar: ¿qué datos salen del PC? ¿requiere cuenta/clave?
   ¿costo? ¿qué pasa si no hay internet? Avisar a Alen antes de empezar.
2. Credenciales vía `config_manager` / `.env`.
3. Timeout + reintentos acotados + mensaje de error amigable.
4. Asignar nivel de riesgo (enviar mensajes, comprar, modificar cuentas = nivel 3).
5. Si la API es inestable, encapsularla en un solo módulo para poder reemplazarla.

## 10. Proactividad (scheduler / file_watcher)
1. Todo recordatorio/tarea programada debe persistir y sobrevivir a reinicios.
2. Un evento proactivo no debe interrumpir mientras Alen habla con Gaby ni ejecutar
   acciones de nivel 2-3 sin confirmación.
3. El `file_watcher` debe ignorar rutas ruidosas (venv, `.git`, `__pycache__`, logs) y
   evitar bucles (Gaby reaccionando a sus propios archivos).

## 11. Verificación antes de dar algo por terminado
1. Correr linter + `pytest`.
2. Arrancar Gaby y probar el flujo tocado (voz, texto, UI según corresponda).
3. Probar sin internet (debe degradar a Ollama o avisar claramente).
4. Revisar `git diff`: sin secretos, sin prints, sin archivos ajenos al cambio.
5. Actualizar `MEMORY.md`.

## 12. Git y respaldo
1. El proyecto **debe** estar bajo git. Verificar que `.git` existe; si no, proponer
   `git init` + commit inicial (comprobando antes que `.gitignore` excluya `.env`,
   `*.db`, claves, `memoria_alen.json`, `relacion.json`, `historial.json`, venv, caches).
2. Commit antes de cualquier cambio grande; mensajes claros y de un solo tema.
3. Nunca usar `git reset --hard`, `git clean -fd` ni `push --force` sin permiso.
4. Los datos del usuario (JSON/DB) se respaldan aparte; git no es su backup.

## 13. Control de archivos y aplicaciones estilo JARVIS
1. **Lanzar Apps:** Usar `abrir_aplicacion`. Consulta el caché del Menú Inicio (.lnk),
   Registro de Windows (`App Paths`) y Store Apps para abrir cualquier programa sin rutas hardcodeadas.
2. **Abrir Archivos:** Usar `abrir_archivo(ruta)` para que Windows lo ejecute con su visor nativo (`os.startfile`).
3. **Búsqueda Veloz:** `buscar_archivos` busca primero en carpetas prioritarias del usuario y
   excluye obligatoriamente directorios ruidosos (`.venv`, `node_modules`, `AppData`, `.git`, etc.)
   para responder en milisegundos.
4. **Búsqueda por Contenido (Grep):** Usar `buscar_texto_en_archivos` para inspeccionar código o notas por dentro.
5. **Manipulación Segura de Archivos:**
   - Leer: `leer_archivo(ruta, lineas_max=100)`.
   - Escribir: `escribir_archivo(ruta, contenido)` creando carpetas intermedias.
   - Editar: `modificar_archivo(ruta, buscar, reemplazar)`.
   - Borrar: `borrar_archivo(ruta)` siempre con `send2trash` (Papelera) por defecto.
   - Comprimir/Extraer: `comprimir_o_descomprimir(accion, origen, destino)` en formato ZIP.
