# =============================================================================
# herramientas/persistencia.py — Motor de Persistencia Atómica y Resiliente
# =============================================================================
# Garantiza que ninguna escritura JSON en disco (historial.json, config.json,
# decisiones_arquitectura.json, lecciones_arquitectura.json, estado_diseno.json)
# sufra corrupción ni colisiones entre hilos o cortes de energía.
#
# Principios:
#   1. Lock por ruta canónica + NamedTemporaryFile único en el mismo directorio.
#   2. flush() + os.fsync() a hardware antes del reemplazo.
#   3. Reemplazo atómico vía os.replace().
#   4. Backups preventivos (.bak) y preservación forense (.corrupto-fecha).
# =============================================================================
import json
import os
import shutil
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Union

_GLOBAL_PERSIST_LOCK = threading.Lock()
_LOCKS_ARCHIVO: Dict[str, threading.RLock] = {}


def _obtener_lock_ruta(ruta_obj: Path) -> threading.RLock:
    clave = str(ruta_obj).lower()
    with _GLOBAL_PERSIST_LOCK:
        lock = _LOCKS_ARCHIVO.get(clave)
        if lock is None:
            lock = threading.RLock()
            _LOCKS_ARCHIVO[clave] = lock
        return lock


def guardar_json_atomico(
    ruta: Union[str, Path],
    datos: Any,
    crear_backup: bool = True
) -> None:
    """
    Guarda datos en formato JSON de forma completamente atómica y thread-safe.

    Flujo:
    1. Escribe en un archivo temporal único en el mismo directorio destino.
    2. Fuerza la escritura física a disco con os.fsync().
    3. Si el archivo destino existe y crear_backup es True, respalda a .bak.
    4. Reemplaza atómicamente el destino con os.replace().
    """
    ruta_obj = Path(ruta).resolve()
    ruta_obj.parent.mkdir(parents=True, exist_ok=True)
    lock_archivo = _obtener_lock_ruta(ruta_obj)

    with lock_archivo:
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(ruta_obj.parent),
                prefix=f".{ruta_obj.name}.",
                suffix=".tmp",
                delete=False,
            ) as f:
                tmp_path = Path(f.name)
                json.dump(datos, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())

            if crear_backup and ruta_obj.exists() and ruta_obj.stat().st_size > 0:
                bak_path = ruta_obj.with_suffix(ruta_obj.suffix + ".bak")
                try:
                    shutil.copy2(ruta_obj, bak_path)
                except Exception as e_bak:
                    print(f"⚠️  [Persistencia] No se pudo actualizar backup de {ruta_obj.name}: {e_bak}")

            os.replace(tmp_path, ruta_obj)

        except Exception as e:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass
            raise IOError(f"Error crítico al guardar de forma atómica en {ruta_obj}: {e}") from e


def cargar_json_seguro(
    ruta: Union[str, Path],
    default: Any = None,
    restaurar_desde_backup: bool = True
) -> Any:
    """
    Carga un archivo JSON de forma segura y tolerante a fallos.

    Si el archivo no existe o está corrupto, busca restaurar desde .bak.
    Si el archivo está dañado, conserva una copia .corrupto-<timestamp>.
    """
    ruta_obj = Path(ruta).resolve()
    bak_path = ruta_obj.with_suffix(ruta_obj.suffix + ".bak")
    lock_archivo = _obtener_lock_ruta(ruta_obj)

    with lock_archivo:
        if not ruta_obj.exists():
            if restaurar_desde_backup and bak_path.exists() and bak_path.stat().st_size > 0:
                try:
                    with open(bak_path, "r", encoding="utf-8") as fb:
                        datos = json.load(fb)
                    print(f"🔄 [Persistencia] Restaurando {ruta_obj.name} desde backup existente...")
                    guardar_json_atomico(ruta_obj, datos, crear_backup=False)
                    return datos
                except Exception:
                    pass
            return default

        try:
            with open(ruta_obj, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as err_corrupto:
            print(f"⚠️  [Persistencia] Archivo corrupto detectado en {ruta_obj.name}: {err_corrupto}")

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            corrupto_path = ruta_obj.with_name(f"{ruta_obj.name}.corrupto-{timestamp}")
            try:
                shutil.copy2(ruta_obj, corrupto_path)
                print(f"   => Copia del archivo corrupto preservada en: {corrupto_path.name}")
            except Exception as e_copia:
                print(f"   ⚠️ No se pudo copiar archivo corrupto: {e_copia}")

            if restaurar_desde_backup and bak_path.exists() and bak_path.stat().st_size > 0:
                try:
                    with open(bak_path, "r", encoding="utf-8") as fb:
                        datos_recuperados = json.load(fb)
                    print(f"   ✅ [Persistencia] {ruta_obj.name} autorecuperado exitosamente desde su backup.")
                    guardar_json_atomico(ruta_obj, datos_recuperados, crear_backup=False)
                    return datos_recuperados
                except Exception as err_bak:
                    print(f"   ✘ [Persistencia] Tampoco se pudo leer el backup {bak_path.name}: {err_bak}")

            return default
        except Exception as e_gen:
            print(f"⚠️  [Persistencia] Error al leer {ruta_obj.name}: {e_gen}")
            return default


def asegurar_backup_archivo(
    ruta: Union[str, Path],
    sufijo: str = ".bak"
) -> bool:
    """Crea una copia de seguridad segura para archivos binarios o bases SQLite."""
    try:
        ruta_obj = Path(ruta).resolve()
        if not ruta_obj.exists() or ruta_obj.stat().st_size == 0:
            return False
        destino = ruta_obj.with_suffix(ruta_obj.suffix + sufijo)
        shutil.copy2(ruta_obj, destino)
        return True
    except Exception as e:
        print(f"⚠️  [Persistencia] Error al respaldar archivo {ruta}: {e}")
        return False
