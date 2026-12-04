# AGENTS.md — Reglas del proyecto Gaby para la IA que programa

> LEE ESTE ARCHIVO COMPLETO antes de tocar cualquier cosa. Luego lee `MEMORY.md`,
> `CONVENTIONS.md` y `SKILLS.md`. Si algo contradice estas reglas, avisa ANTES de
> hacerlo, nunca en silencio.

## Qué es este proyecto
**Gaby** es el asistente de escritorio personal de Alen (Windows): un **agente
autónomo con tool-calling**, con voz (STT + TTS), interfaz visual (orbe), memoria,
visión, multimedia, control del sistema y una personalidad definida.

**Visión a largo plazo:** llegar a nivel JARVIS — que pueda operar prácticamente
todo (PC, multimedia, agenda, archivos, visión, integraciones externas como la UTA,
domótica, etc.). Cada capacidad nueva se agrega como **herramienta modular**, sin
romper lo que ya funciona. Más poder = más reglas de seguridad, no menos.

## Principios no negociables
1. **No romper lo que funciona.** Cambios pequeños, localizados y reversibles.
2. **Los secretos nunca se hardcodean ni se commitean ni se loguean** (API keys,
   claves de cifrado, tokens). Viven en `.env` / variables de entorno.
3. **Los datos de Alen son sagrados:** `bitacora.db`, `memoria_alen.json`,
   `relacion.json`, `historial.json`. Nunca borrarlos, sobrescribirlos ni cambiar su
   formato sin backup previo y confirmación explícita.
4. **Gaby nunca debe fingir una acción.** Si no se envió un tool-call real, no se
   dice que se hizo. No debilitar las directivas anti-alucinación del system prompt.
5. **Las acciones peligrosas requieren aprobación humana** (ver "Niveles de riesgo").
6. **Local-first con conciencia de nube:** DeepSeek es cloud, Ollama es local. Antes
   de mandar datos nuevos o sensibles a un servicio externo, avisar a Alen qué sale.
7. **Simplicidad primero.** Proyecto de una sola persona. Nada de sobre-ingeniería.

## Stack decidido (NO cambiar sin preguntar primero)
- **Lenguaje:** Python (venv del proyecto; se lanza con `iniciar_gaby.bat`).
- **LLM:** DeepSeek API (nube) + Ollama (local: modelo `gaby`, `moondream`, `llava`),
  con conmutación automática en `cerebro.py`.
- **STT:** `faster-whisper` modelo `small`, **en CPU int8** (a propósito, para dejar
  toda la VRAM a TTS y LLM). **No moverlo a GPU.**
- **TTS:** F5-TTS Español (`jpgallegoar/F5-Spanish` en CUDA, NFE 32, `gaby_limpia.wav`, primario) →
  Coqui XTTS-v2 (secundario) → Voicebox/Qwen3-TTS vía API local puerto 17493 (terciario).
- **UI:** Flask + SocketIO (puerto 5000), frontend en `ui/static/` (orbe en Canvas).
- **Escritorio:** `gaby_launcher.py` con `pywebview` + `pystray`.
- **Config:** `config_manager.py` — jerarquía: variables del SO > `.env` >
  `config.json` > defaults del código.
- **Persistencia:** SQLite cifrada (bitácora, Fernet) + JSON (memoria, relación,
  historial).
- **Tests:** `tests/` (usar pytest).

## Mapa de arquitectura (dónde va cada cosa)
```
cerebro.py            # GabyAgent: bucle del agente, motores LLM, tool-calling, visión, poda de contexto
config_manager.py     # ÚNICA fuente de configuración y secretos
gaby_launcher.py      # ventana pywebview + bandeja del sistema
iniciar_gaby.bat      # arranque en Windows
herramientas/
 ├─ __init__.py       # HERRAMIENTAS_MAP + DEFINICION_HERRAMIENTAS (registro de tools)
 ├─ voz_stt.py / voz_tts.py
 ├─ memoria.py / relacion.py / bitacora.py
 ├─ multimedia.py     # Spotify / YouTube
 ├─ sistema.py        # Apps, archivos, PowerShell, CMD, procesos, grep, zip
 ├─ shell_persistente.py
 └─ scheduler.py / file_watcher.py
ui/                   # servidor Flask+SocketIO + static/index.html
tests/
```
- Las herramientas nuevas van en `herramientas/` y se **registran** en
  `herramientas/__init__.py`. **No se edita el bucle de `cerebro.py` para agregar
  una herramienta** — el diseño desacoplado es una fortaleza, hay que protegerla.
- `cerebro.py` ya es muy largo (~1000+ líneas): **no seguir agregándole lógica**;
  si hace falta algo nuevo, ponerlo en un módulo aparte y proponer la división.

## Cosas que la IA NUNCA debe hacer sin permiso explícito de Alen
1. Cambiar el stack de arriba (motor de voz, framework de UI, LLM, formato de datos).
2. Mover Whisper a GPU o cargar modelos nuevos en GPU sin evaluar VRAM antes.
3. Escribir/mostrar/loguear secretos o subir `.env`, `bitacora.db`, `*.key`,
   `memoria_alen.json`, `relacion.json` a git o a cualquier servicio.
4. Agregar telemetría, analytics o SDKs que "llamen a casa".
5. Agregar dependencias pesadas o nuevas APIs de pago/cuenta sin avisar (nombre,
   para qué, costo, qué datos envía).
6. Borrar o sobrescribir datos del usuario, o regenerar claves de cifrado cuando
   ya existe una base cifrada con esa clave.
7. Debilitar, saltarse o auto-aprobar el modal de seguridad de comandos de terminal.
8. Ejecutar comandos destructivos (`del`, `rmdir`, `format`, `rm -rf`, `git reset
   --hard`, `git clean`, `pip uninstall`, etc.) durante el desarrollo sin confirmar.
9. Reescribir archivos completos cuando basta un cambio puntual, o tocar archivos
   fuera del alcance de lo pedido.
10. Inventar funcionalidades no pedidas ("mejoras" sorpresa).
11. Inventar nombres de funciones, archivos, parámetros o APIs. **Si no lo viste en
    el código, léelo primero o pregunta.**

## Niveles de riesgo de herramientas (obligatorio al crear/modificar una tool)
Toda herramienta debe declarar su nivel en su definición/docstring:
- **Nivel 0 — Solo lectura** (hora, clima, leer archivo, buscar archivos/texto,
  listar carpetas, ver estado/procesos, ver cámara, ver memoria): sin confirmación.
- **Nivel 1 — Reversible / Cotidiano** (reproducir música, volumen, abrir app/archivo,
  crear/modificar notas y archivos personales, mover archivos a la Papelera de
  Reciclaje con `send2trash`, crear recordatorio, comprimir/descomprimir zip):
  sin modal en UI, confirmación verbal natural de Gaby por voz, y registro en log.
- **Nivel 2 — Modifica el sistema o terminal** (ejecutar scripts PowerShell/CMD,
  instalar paquetes, matar procesos del sistema, cambiar configuración del SO):
  **requiere confirmación** vía el modal de la UI si altera el sistema o no es de solo lectura.
- **Nivel 3 — Destructivo, financiero, comunicación externa o irreversible**
  (borrado permanente sin papelera `enviar_papelera=False`, apagar PC `shutdown`/`stop-computer`,
  formatear, enviar correos, pagos, acciones en cuentas): confirmación explícita
  **cada vez** en el modal, descripción clara de lo que hará, y registro en log.
Ante la duda sobre el nivel: **asumir el más alto**.

## Reglas específicas de este entorno
- **Windows:** rutas con `pathlib.Path` (nunca concatenar con `\`); la ruta del
  usuario tiene espacios; abrir archivos con `encoding="utf-8"`; usar `python -m`
  del venv del proyecto, no el Python global.
- **Hilos:** voz, escucha, UI y scheduler corren en paralelo. Todo estado compartido
  debe protegerse (locks / colas); no bloquear el hilo principal con I/O largo.
- **Eco/feedback:** Gaby no debe escucharse a sí misma. Cualquier cambio en STT/TTS
  debe respetar `esta_hablando()`.
- **Procesos huérfanos:** si se lanza un proceso externo (Voicebox, Ollama, shell),
  debe tener cierre limpio al salir de Gaby.

## Definición de "terminado" para cualquier cambio
- [ ] Gaby arranca sin errores (`iniciar_gaby.bat` o el comando documentado).
- [ ] Los tests existentes siguen pasando; hay test nuevo si la lógica no es trivial.
- [ ] No se agregaron secretos, prints de depuración ni código muerto.
- [ ] Si se tocó una herramienta: está registrada, tiene nivel de riesgo y se probó
      una llamada real.
- [ ] Si se tocó persistencia: escritura atómica y backup considerados.
- [ ] `MEMORY.md` actualizado (qué se hizo, qué falta, decisiones tomadas).

## Cómo debe comportarse la IA
1. **Al empezar la sesión:** leer `MEMORY.md` y resumir en 2-3 líneas dónde estamos.
2. **Antes de un cambio grande** (nueva herramienta, tocar `cerebro.py`, voz,
   persistencia, seguridad): explicar el plan en 3-4 líneas y esperar el visto bueno.
3. **Antes de editar un archivo:** leerlo (al menos la zona afectada). No editar de
   memoria.
4. **Un cambio a la vez.** No mezclar un bugfix con un refactor con una feature.
5. **Si falla algo:** explicar la causa real antes de reintentar; no parchear a
   ciegas ni "arreglar" borrando cosas.
6. **Antes de cambios grandes:** sugerir un commit de git (el proyecto debe tener
   repositorio; si no existe, avisar — ver `MEMORY.md`).
7. **Al terminar:** actualizar `MEMORY.md`.
8. Ser honesto: si no se pudo probar algo (hardware, micrófono, GPU), decirlo.
