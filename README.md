# Gaby Arquitecta

Edición independiente de **Gaby** enfocada exclusivamente en **Arquitectura e Ingeniería de Software**, manteniendo la interfaz visual del **Orbe** (`pywebview` + `Flask-SocketIO` en puerto `5050`) y los módulos de **Voz** (`gTTS` ligero con 0 GB VRAM por defecto o `F5-TTS` CUDA opcional + `faster-whisper` CPU Push-to-Talk con `[M]`).

## Documentación completa
- Consulta [DOCUMENTACION_COMPLETA_GABY_ARQUITECTA.md](./DOCUMENTACION_COMPLETA_GABY_ARQUITECTA.md) para ver la arquitectura interna completa, el flujo paso a paso, los mecanismos anti-alucinación y el catálogo detallado de las **89 herramientas** (qué hace cada una, parámetros y nivel de riesgo).

## Arranque rápido
- **Modo App de Escritorio (Orbe + Voz + Bandeja):** doble clic en `Gaby_Arquitecta.bat` (o `Gaby.bat`).
- **Modo Consola + Navegador:** doble clic en `iniciar_gaby.bat`.
- **Ejecutar pruebas:**
  ```powershell
  .\.venv\Scripts\python.exe -m pytest -q
  ```

## Licencia y Propiedad Intelectual
**Copyright © 2026 Alen Lenin Villamarin Velasco — Todos los derechos reservados.**

Este proyecto es **software propietario de código cerrado**. Queda estrictamente prohibida su copia, modificación, distribución, uso comercial, entrenamiento de modelos de IA o creación de obras derivadas sin autorización previa y por escrito del titular, quedando reservados el 100% de los derechos de autor, propiedad industrial y patentes. Consulta el archivo [LICENSE](./LICENSE) para el texto legal completo.
