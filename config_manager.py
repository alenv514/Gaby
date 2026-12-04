#!/usr/bin/env python3
# =============================================================================
# config_manager.py  -  Gestión de configuración centralizada para Gaby
# =============================================================================
# Estrategia de seguridad (doble fuente):
#   1. Variables de entorno del sistema o archivo .env  ← SECRETOS (API keys, etc.)
#   2. config.json                                      ← CONFIGURACIÓN no-sensible
#
# Las claves sensibles NUNCA deben estar en config.json.
# El archivo .env está excluido de Git por .gitignore.
# =============================================================================
import json
import os
from typing import Any, Dict

# Ruta al archivo de configuración (relativa al directorio del script)
_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
_ENV_PATH    = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

# Claves que son SECRETOS y deben venir de variables de entorno / .env
_CLAVES_SECRETAS = {
    "DEEPSEEK_API_KEY",
    "GITHUB_TOKEN",
    "GITHUB_USERNAME",
}

# Valores por defecto para configuración no-sensible
_DEFAULTS: Dict[str, Any] = {
    "MODEL_NAME": "Gaby",
    "NUM_GPU_LAYERS": 25,
    "MAX_HISTORY_TURNS": 8,
    # Secretos — valores vacíos por defecto (se cargan desde .env)
    "DEEPSEEK_API_KEY": "",
    "DEEPSEEK_MODEL": "deepseek-chat",
    "DEEPSEEK_REASONER_MODEL": "deepseek-reasoner",
    "GITHUB_TOKEN": "",
    "GITHUB_USERNAME": "alenv514",
    "TTS_ENGINE": "gtts",
    "GTTS_LANG": "es",
    "GTTS_TLD": "com.mx",
    "TTS_SPEAKER_WAV": "voces/gaby_corta.wav",
    "TTS_SPEAKER_TEXT": "",
    "TTS_NFE_STEPS": 16,
    "VOICEBOX_PORT": 17493,
}


def _cargar_dotenv(ruta: str) -> Dict[str, str]:
    """
    Carga variables desde un archivo .env sin depender de python-dotenv.
    Soporta comentarios (#), líneas vacías y valores con espacios entre comillas.
    Si python-dotenv está instalado en el entorno, lo usa en su lugar.
    """
    # Intentar usar python-dotenv si está disponible (más robusto)
    try:
        from dotenv import dotenv_values
        return {k: v for k, v in dotenv_values(ruta).items() if v is not None}
    except ImportError:
        pass  # Fallback al parser propio

    resultado: Dict[str, str] = {}
    if not os.path.exists(ruta):
        return resultado
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            for linea in f:
                linea = linea.strip()
                if not linea or linea.startswith("#"):
                    continue
                if "=" not in linea:
                    continue
                clave, _, valor = linea.partition("=")
                clave = clave.strip()
                valor = valor.strip().strip('"').strip("'")
                if clave:
                    resultado[clave] = valor
    except OSError:
        pass
    return resultado


def cargar_config() -> Dict[str, Any]:
    """
    Carga la configuración con esta prioridad (mayor → menor):
      1. Variables de entorno del sistema operativo  (más seguro)
      2. Archivo .env local                          (seguro, excluido de Git)
      3. config.json                                 (solo para valores no-sensibles)
      4. Defaults del código

    Los secretos (API keys) se cargan exclusivamente de 1 o 2.
    Si un secreto no está en ninguna fuente, queda como string vacío.
    """
    config = dict(_DEFAULTS)

    # --- Fuente 3: config.json (solo valores no-sensibles) ---
    if os.path.exists(_CONFIG_PATH):
        try:
            with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
                datos_archivo = json.load(f)
            for clave, valor in datos_archivo.items():
                if clave.startswith("_"):
                    continue  # Ignorar comentarios
                if clave not in _CLAVES_SECRETAS:
                    config[clave] = valor  # Solo acepta claves no-sensibles
        except (json.JSONDecodeError, OSError) as e:
            print(f"⚠️  [Config] Error al leer config.json: {e}. Usando valores por defecto.")
    else:
        _guardar_config(config)
        print(f"✅ [Config] Se creó config.json en: {_CONFIG_PATH}")

    # --- Fuente 2: archivo .env ---
    env_vars = _cargar_dotenv(_ENV_PATH)
    for clave, valor in env_vars.items():
        if valor:  # Solo sobreescribir si el valor no está vacío
            config[clave] = valor

    # --- Fuente 1: variables de entorno del sistema (máxima prioridad) ---
    for clave in _DEFAULTS:
        valor_env = os.environ.get(clave, "").strip()
        if valor_env:
            config[clave] = valor_env

    return config


def _guardar_config(config: Dict[str, Any]) -> None:
    """
    Guarda SOLO la configuración no-sensible en config.json.
    Los secretos nunca se escriben en este archivo.
    """
    try:
        datos_a_guardar = {
            "_comentario": (
                "Configuración de Gaby — edita estos valores sin tocar el código. "
                "Los secretos (API keys, contraseñas) van en el archivo .env, NO aquí."
            )
        }
        for clave, valor in config.items():
            if clave not in _CLAVES_SECRETAS and not clave.startswith("_"):
                datos_a_guardar[clave] = valor

        try:
            from herramientas.persistencia import guardar_json_atomico
            guardar_json_atomico(_CONFIG_PATH, datos_a_guardar, crear_backup=False)
        except Exception:
            with open(_CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(datos_a_guardar, f, indent=2, ensure_ascii=False)
    except OSError as e:
        print(f"⚠️  [Config] No se pudo guardar config.json: {e}")


# Singleton: se carga una sola vez al importar el módulo
config = cargar_config()


def get(clave: str, default: Any = None) -> Any:
    """Helper para obtener valores de configuración de forma segura."""
    return config.get(clave, default)

