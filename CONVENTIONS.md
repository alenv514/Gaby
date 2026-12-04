# CONVENTIONS.md — Calidad y reutilización de código (Python / Gaby)

> La IA debe leer este archivo antes de escribir código nuevo, junto con
> `AGENTS.md`, `MEMORY.md` y `SKILLS.md`.

## Regla de oro: no dupliques, reutiliza
Antes de escribir una función o módulo nuevo:
1. **Buscar en el proyecto** (grep / búsqueda de texto en `herramientas/`, `ui/`,
   `config_manager.py`, `cerebro.py`) si ya existe algo igual o parecido. No confiar
   en la memoria.
2. Si existe algo parecido en 2+ lugares, **extraerlo** a una función compartida.
3. Antes de leer/escribir config o secretos → usar `config_manager.py`, nunca
   `os.environ` / `open(".env")` sueltos.
4. Antes de guardar JSON → usar el helper de escritura atómica (ver `SKILLS.md` §3).
   Si aún no existe, crearlo UNA vez y reutilizarlo.
5. Antes de tocar la bitácora/memoria → usar las funciones de `bitacora.py` /
   `memoria.py` / `relacion.py`, no abrir sus archivos directamente desde otro módulo.

## Estructura y tamaño
- Una función = una responsabilidad.
- **Archivos de 300+ líneas son señal de alerta; 800+ es deuda técnica.**
  `cerebro.py` (~1000+ líneas) ya está en ese caso: no agregarle más lógica, proponer
  extraer (parseo de tool-calls, visión, poda de contexto, motores LLM) a módulos
  propios — en un cambio aparte y con tests.
- Cada herramienta de `herramientas/` = un archivo con un propósito claro.
- Nada de funciones "mágicas" gigantes: dividir y nombrar los pasos.

## Nombres y estilo
- El proyecto ya usa **español** (`cerebro`, `herramientas`, `esta_hablando`,
  `bitacora`). Mantener español para nombres de dominio; no mezclar idiomas en un
  mismo módulo.
- PEP 8. Formatear con `ruff format` o `black` (el que el proyecto adopte; elegir uno
  y registrarlo en `MEMORY.md`). Linter: `ruff`. No silenciar warnings sin explicar.
- Type hints en funciones públicas.
- **Sin números ni textos mágicos:** constantes con nombre, o valores en
  `config_manager` si el usuario podría querer cambiarlos (puertos, modelos, timeouts,
  umbrales de VAD, `MAX_HISTORY_TURNS`, etc.).
- `pathlib.Path` para rutas (Windows + espacios en la ruta del usuario).
- Archivos de texto siempre con `encoding="utf-8"`.

## Imports y rendimiento
- **Imports al inicio del módulo**, nunca dentro de bucles. (Caso real a corregir:
  `from herramientas.voz_tts import esta_hablando` dentro del `while True` de
  `voz_stt.py`.)
- Imports pesados y opcionales (torch, F5-TTS, XTTS) → carga perezosa **una sola vez**
  en una función de inicialización, no por llamada.
- No bloquear el hilo principal/UI con I/O o red sin timeout.

## Manejo de errores y logs
- Prohibido `except:` desnudo y `except Exception: pass` silencioso. Capturar lo
  específico, y registrar con `logging` (no `print`) incluyendo contexto.
- Toda llamada de red (DeepSeek, Ollama, Spotify, Voicebox, UTA…) con **timeout** y
  falla elegante: Gaby debe poder decir "no pude hacer X" sin crashear.
- **Nunca loguear secretos**, contenido de la bitácora, ni datos personales completos.
- Si algo falla al descifrar o leer datos del usuario: **no sobrescribir** el archivo;
  avisar y conservar el original.

## Concurrencia
- Estado compartido entre hilos (voz, escucha, scheduler, UI) → `threading.Lock` o
  `queue.Queue`. No variables globales mutables sin protección.
- Hilos de fondo: `daemon=True` solo si es seguro cortarlos; procesos externos
  (Voicebox, shell persistente) con cierre limpio.

## Herramientas (tools) del agente
- Una tool nueva se registra en `HERRAMIENTAS_MAP` **y** `DEFINICION_HERRAMIENTAS`
  (`herramientas/__init__.py`). Nunca con un `if` especial en `cerebro.py`.
- Descripción de la tool clara y específica (el LLM decide por ella). Parámetros
  tipados y validados dentro de la función.
- Devuelve texto corto y útil para el LLM; si la salida puede ser enorme, truncarla
  (ya existe poda de salidas masivas — reutilizarla).
- Declarar nivel de riesgo (0–3) según `AGENTS.md`.
- La tool **nunca asume** que la acción tuvo éxito: devuelve el resultado real.
- **Archivos vs Terminal:** Para operaciones de archivos (leer, escribir, editar, listar),
  **preferir siempre funciones nativas de Python** (`leer_archivo`, `escribir_archivo`,
  `modificar_archivo`) en lugar de comandos de consola (`cat`, `echo`, `type`). Son 10x
  más rápidas, no sufren por rutas con espacios ni requieren escapar comillas.
- **Borrado seguro:** Todo borrado de archivos por defecto usa `send2trash` (Papelera
  de Reciclaje de Windows). El borrado permanente es exclusivo de Nivel 3 con confirmación.
- **Terminal (PowerShell vs CMD):** Para scripts y comandos de sistema en Windows, usar
  `ejecutar_powershell` con UTF-8 forzado (`[Console]::OutputEncoding = UTF8`), o `ejecutar_cmd`
  para scripts `.bat` tradicionales. Dejar que `ejecutar_comando_sistema` auto-enrute si hay dudas.

## Comentarios y documentación
- Comentar el **por qué**, no el qué.
- Toda función pública de `herramientas/` lleva docstring corto (propósito, nivel de
  riesgo si es tool).
- Decisiones técnicas no obvias → anotarlas en `MEMORY.md`.

## Antes de decir "terminado"
- ¿Repetí lógica que ya existía? Refactorizar antes de entregar.
- ¿Pasa el linter y los tests (`pytest`)?
- ¿Hay prueba para lo no trivial (parseo de tool-calls, cifrado/descifrado, cálculo de
  config, escritura atómica, filtros de seguridad de comandos)?
- ¿Se puede explicar en una frase qué hace cada archivo nuevo?
- ¿Introduje algún secreto, ruta absoluta del usuario o `print` de depuración?

## Cuándo refactorizar vs. cuándo no
- Se repite 2 veces → se puede dejar momentáneamente.
- Se repite una 3ª vez → **obligatorio** extraer antes de seguir.
- No sobre-diseñar para futuras funciones que nadie pidió. Excepción consciente: el
  registro de herramientas y el sistema de niveles de riesgo ya existen precisamente
  para que Gaby crezca — úsalos, no los esquives.
