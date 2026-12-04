# =============================================================================
# herramientas/sistema.py  —  Control Total del Sistema, Terminal y Archivos para Gaby
# =============================================================================
import subprocess
import platform
import glob
import os
import shutil
import time
import zipfile
import datetime
import unicodedata
import difflib
import re
import json
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

try:
    import winreg
except ImportError:
    winreg = None

try:
    import send2trash
except ImportError:
    send2trash = None

try:
    import psutil
except ImportError:
    psutil = None



from ._sistema_terminal_sensores import (
    ejecutar_cmd,
    ejecutar_comando_sistema,
    ejecutar_powershell,
    estado_sistema,
    gestionar_proceso,
    leer_portapapeles,
    tomar_captura_pantalla,
    ver_camara,
)
from ._sistema_archivos import (
    _CHECKPOINTS_DIR,
    _IGNORAR_DIRS,
    _MAX_CHECKPOINTS_GUARDADOS,
    _NOMBRES_SAGRADOS_PROTEGIDOS,
    _NOMBRES_SECRETOS_BLOQUEADOS,
    _crear_checkpoint_archivo,
    _es_archivo_secreto_bloqueado,
    _es_dato_sagrado_protegido,
    _formatear_tamano,
    _localizar_archivo_existente,
    _obtener_carpeta_base_usuario,
    _reemplazar_con_fuzzy_match,
    _resolver_ruta,
    _simplificar_nombre_archivo,
    _validar_sintaxis_post_edicion,
    abrir_archivo,
    borrar_archivo,
    buscar_archivos,
    buscar_texto_en_archivos,
    comprimir_o_descomprimir,
    deshacer_cambio_archivo,
    escribir_archivo,
    leer_archivo,
    listar_carpeta,
    modificar_archivo,
    mover_o_renombrar_archivo,
    obtener_arbol_directorios,
)



# =============================================================================
# 2. MOTOR INTELIGENTE DE APLICACIONES (ESTILO JARVIS)
# =============================================================================
_CACHE_APLICACIONES: Dict[str, Dict[str, str]] = {}
_CACHE_TIEMPO_INDEX: float = 0.0

def _quitar_tildes(texto: str) -> str:
    """Elimina acentos y tildes para comparaciones robustas en español."""
    return "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) != "Mn"
    ).lower().strip()


def _limpiar_query_usuario(query: str) -> str:
    """
    Limpia la petición eliminando tildes, comillas y verbos/artículos conversacionales:
    'abre el bloc de notas' -> 'bloc de notas'
    'la calculadora' -> 'calculadora'
    'mi whatsapp' -> 'whatsapp'
    """
    texto = _quitar_tildes(query)
    texto = re.sub(r'["\'`.,;:!?]', '', texto).strip()
    texto = re.sub(r'^(abre|abrir|inicia|iniciar|ejecuta|ejecutar|pon|ponme|lanzar|lanza)\s+', '', texto).strip()
    while True:
        nuevo = re.sub(r'^(el|la|los|las|un|una|unos|unas|mi|mis|tu|tus)\s+', '', texto).strip()
        if nuevo == texto:
            break
        texto = nuevo
    return texto


def _indexar_aplicaciones_sistema(forzar_refresco: bool = False) -> Dict[str, Dict[str, str]]:
    """
    Escanea y memoriza en caché todas las aplicaciones instaladas en la laptop:
    1. Herramientas nativas de Windows y protocolos rápidos (calculadora, bloc de notas, etc.)
    2. Paquetes modernos de Windows Store / UWP (WhatsApp, Spotify, Cámara, TikTok, etc.)
    3. Accesos directos (.lnk/.url) del Menú Inicio (Usuario y Sistema)
    4. Registros de App Paths en HKLM y HKCU
    """
    global _CACHE_APLICACIONES, _CACHE_TIEMPO_INDEX
    ahora = time.time()
    if not forzar_refresco and _CACHE_APLICACIONES and (ahora - _CACHE_TIEMPO_INDEX) < 300:
        return _CACHE_APLICACIONES

    apps: Dict[str, Dict[str, str]] = {}

    # 1. Alias nativos y protocolos universales
    alias_nativos = [
        ("calculadora", "calc.exe", "nativo"),
        ("calc", "calc.exe", "nativo"),
        ("bloc de notas", "notepad.exe", "nativo"),
        ("notepad", "notepad.exe", "nativo"),
        ("paint", "mspaint.exe", "nativo"),
        ("mspaint", "mspaint.exe", "nativo"),
        ("simbolo del sistema", "cmd.exe", "nativo"),
        ("cmd", "cmd.exe", "nativo"),
        ("powershell", "powershell.exe", "nativo"),
        ("terminal", "powershell.exe", "nativo"),
        ("administrador de tareas", "taskmgr.exe", "nativo"),
        ("taskmgr", "taskmgr.exe", "nativo"),
        ("explorador de archivos", "explorer.exe", "nativo"),
        ("explorador", "explorer.exe", "nativo"),
        ("panel de control", "control.exe", "nativo"),
        ("control", "control.exe", "nativo"),
        ("herramienta recortes", "snippingtool.exe", "nativo"),
        ("recortes", "snippingtool.exe", "nativo"),
        ("snippingtool", "snippingtool.exe", "nativo"),
        ("configuracion", "ms-settings:", "protocolo"),
        ("ajustes", "ms-settings:", "protocolo"),
        ("camara", "microsoft.windows.camera:", "protocolo"),
        ("fotos", "ms-photos:", "protocolo"),
        ("spotify", "spotify:", "protocolo"),
    ]
    for nombre_comun, target, tipo in alias_nativos:
        apps[nombre_comun] = {"nombre": nombre_comun.title(), "destino": target, "tipo": tipo}

    if platform.system().lower() == "windows":
        # 2. Windows Store / UWP y aplicaciones del menú inicio vía PowerShell Get-StartApps
        try:
            cmd_ps = "Get-StartApps | ConvertTo-Json -Compress"
            res = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd_ps],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=5
            )
            if res.returncode == 0 and res.stdout.strip():
                items = json.loads(res.stdout.strip())
                if isinstance(items, dict):
                    items = [items]
                for item in items:
                    name = str(item.get("Name", "")).strip()
                    appid = str(item.get("AppID", "")).strip()
                    if not name or not appid:
                        continue
                    name_norm = _quitar_tildes(name)
                    # Filtro de desinstaladores, manuales, ayudas o urls externas
                    if any(bad in name_norm for bad in [
                        "uninstall", "desinstalar", "desinstalador", "help", 
                        "manual", "ayuda", "website", "documentation", 
                        "documentacion", "readme", "leeme", "release notes"
                    ]) or appid.startswith("http://") or appid.startswith("https://"):
                        continue
                    
                    target = f"shell:AppsFolder\\{appid}"
                    apps[name_norm] = {
                        "nombre": name,
                        "destino": target,
                        "tipo": "uwp" if ("!" in appid or "_" in appid) else "start_app"
                    }
        except Exception:
            pass

        # 3. Accesos directos (.lnk/.url) del Menú Inicio (Usuario y Sistema)
        rutas_menu_inicio = [
            os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs"),
        ]
        for sm in rutas_menu_inicio:
            if os.path.exists(sm):
                for root, _, files in os.walk(sm):
                    for f in files:
                        if f.lower().endswith((".lnk", ".url")):
                            base = os.path.splitext(f)[0]
                            base_norm = _quitar_tildes(base)
                            if any(bad in base_norm for bad in [
                                "uninstall", "desinstalar", "desinstalador", 
                                "help", "manual", "ayuda", "readme"
                            ]):
                                continue
                            if base_norm not in apps:
                                apps[base_norm] = {
                                    "nombre": base,
                                    "destino": os.path.join(root, f),
                                    "tipo": "lnk"
                                }

        # 4. Registros de App Paths en HKLM y HKCU
        if winreg:
            for root_key in [winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER]:
                try:
                    with winreg.OpenKey(root_key, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths") as k:
                        total_subkeys, _, _ = winreg.QueryInfoKey(k)
                        for i in range(total_subkeys):
                            sub_name = winreg.EnumKey(k, i)
                            try:
                                with winreg.OpenKey(k, sub_name) as sk:
                                    val, _ = winreg.QueryValueEx(sk, "")
                                    if val:
                                        clave = _quitar_tildes(sub_name.lower().replace(".exe", "").strip())
                                        if clave and clave not in apps:
                                            apps[clave] = {
                                                "nombre": sub_name,
                                                "destino": val.strip('\"'),
                                                "tipo": "reg"
                                            }
                            except Exception:
                                pass
                except Exception:
                    pass

    _CACHE_APLICACIONES = apps
    _CACHE_TIEMPO_INDEX = ahora
    return apps


def abrir_aplicacion(nombre_app: str) -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Localiza y abre de forma instantánea cualquier aplicación instalada en la laptop de Alen:
    - Aplicaciones de escritorio clásicas (.exe, .lnk)
    - Aplicaciones de Windows Store / UWP (WhatsApp, Spotify, TikTok, Calculadora, Cámara)
    - Utilidades del sistema y navegadores (Brave, Chrome, Edge)
    - Soporta variaciones en lenguaje natural ('el bloc de notas', 'la calculadora', 'mi whatsapp').
    """
    if not nombre_app or not nombre_app.strip():
        return "⚠️ Por favor especifica el nombre de la aplicación que deseas abrir."

    query_limpio = _limpiar_query_usuario(nombre_app)
    apps = _indexar_aplicaciones_sistema()

    # Mapeo de sinónimos comunes y categorías
    mapeo_sinonimos = {
        # Mensajería / Redes
        "wasap": "whatsapp",
        "watsap": "whatsapp",
        "whasap": "whatsapp",
        "wsp": "whatsapp",
        "wp": "whatsapp",
        "telegram": "telegram",
        "discord": "discord",
        
        # Programación / Editores
        "visual": "visual studio code",
        "vscode": "visual studio code",
        "vs code": "visual studio code",
        "code": "visual studio code",
        "sublime": "sublime text",
        
        # Navegadores
        "chrome": "google chrome",
        "google": "google chrome",
        "edge": "microsoft edge",
        "msedge": "microsoft edge",
        
        # Productividad
        "word": "word",
        "excel": "excel",
        "powerpoint": "powerpoint",
        "ppt": "powerpoint",
        "bloc de notas": "bloc de notas",
        "bloc": "bloc de notas",
        "notas": "bloc de notas",
        "calculadora": "calculadora",
        "calc": "calculadora",
        
        # Multimedia / Sistema
        "musica": "spotify",
        "canciones": "spotify",
        "camara": "camara",
        "fotos": "fotos",
        "terminal": "powershell",
        "consola": "cmd",
        "administrador de tareas": "administrador de tareas",
        "admin de tareas": "administrador de tareas",
        "taskmgr": "administrador de tareas",
        "configuracion": "configuracion",
        "ajustes": "configuracion",
        "archivos": "explorador de archivos",
        "explorador": "explorador de archivos",
    }

    # Tratamiento especial para categoría navegador/browser
    if query_limpio in ["navegador", "browser", "internet"]:
        for candidato in ["brave", "google chrome", "chrome", "microsoft edge", "edge", "firefox"]:
            if candidato in apps:
                query_limpio = candidato
                break

    objetivo = mapeo_sinonimos.get(query_limpio, query_limpio)

    # Motor de puntuación y coincidencia
    mejor_app = None
    mejor_score = 0
    candidatos_cercanos: List[Tuple[int, Dict[str, str]]] = []

    for k, info in apps.items():
        score = 0
        if k == objetivo or k == query_limpio:
            score = 100
        elif re.search(r'\b' + re.escape(objetivo) + r'\b', k) or re.search(r'\b' + re.escape(query_limpio) + r'\b', k):
            score = 90
        elif k.startswith(objetivo) or objetivo.startswith(k) or k.startswith(query_limpio):
            score = 85
        elif (len(objetivo) >= 3 and objetivo in k) or (len(query_limpio) >= 3 and query_limpio in k):
            score = 75
        else:
            sim1 = difflib.SequenceMatcher(None, objetivo, k).ratio()
            sim2 = difflib.SequenceMatcher(None, query_limpio, k).ratio()
            sim_max = max(sim1, sim2)
            if sim_max >= 0.75:
                score = int(sim_max * 80)
            elif sim_max >= 0.55:
                score = int(sim_max * 50)

        if score > 0:
            candidatos_cercanos.append((score, info))
        if score > mejor_score:
            mejor_score = score
            mejor_app = info

    # Umbral mínimo de confianza para auto-abrir (evita falsos positivos como spotlight -> spotify)
    UMBRAL_CONFIANZA = 60

    # Si no encontramos en apps indexadas con alta confianza, revisar si está en PATH
    if mejor_score < UMBRAL_CONFIANZA:
        binario_path = shutil.which(query_limpio) or shutil.which(f"{query_limpio}.exe")
        if binario_path:
            mejor_app = {
                "nombre": os.path.basename(binario_path),
                "destino": binario_path,
                "tipo": "path"
            }
            mejor_score = 95

    # Si el score sigue por debajo del umbral, ofrecer sugerencias inteligentes
    if not mejor_app or mejor_score < UMBRAL_CONFIANZA:
        candidatos_cercanos.sort(key=lambda x: x[0], reverse=True)
        # Filtrar duplicados en sugerencias manteniendo orden
        sugs_vistas = set()
        sugerencias = []
        for _, c_info in candidatos_cercanos:
            nom = c_info["nombre"]
            if nom not in sugs_vistas:
                sugs_vistas.add(nom)
                sugerencias.append(nom)
            if len(sugerencias) >= 4:
                break
        if sugerencias:
            return f"⚠️ No pude identificar con certeza la aplicación '{nombre_app}'. ¿Quizás quisiste decir alguna de estas?: {', '.join(sugerencias)}"
        return f"⚠️ No se encontró la aplicación '{nombre_app}' instalada en el sistema."

    # Ejecutar la aplicación identificada
    destino = mejor_app["destino"]
    nombre_real = mejor_app["nombre"]

    try:
        if destino.startswith("shell:AppsFolder\\") or destino.startswith("ms-") or destino.startswith("spotify:") or destino.startswith("microsoft.windows."):
            os.startfile(destino)
        elif os.path.exists(destino):
            os.startfile(destino)
        else:
            # Fallback seguro con start de Windows
            subprocess.Popen(f'start "" "{destino}"', shell=True)

        return f"✅ Se ha abierto '{nombre_real}' exitosamente."
    except Exception as e:
        # Reintento por comando start en caso de error de sistema
        try:
            if platform.system().lower() == "windows":
                subprocess.Popen(f'start "" "{destino}"', shell=True)
                return f"✅ Se envió la orden para abrir '{nombre_real}'."
        except Exception:
            pass
        return f"❌ Error al abrir '{nombre_real}': {str(e)}"



# =============================================================================
# MAPA DE HERRAMIENTAS Y ESQUEMAS FUNCTION CALLING
# =============================================================================
TOOLS_MAP: Dict[str, Any] = {
    # Ejecución de comandos
    "ejecutar_comando_sistema": ejecutar_comando_sistema,
    "ejecutar_powershell": ejecutar_powershell,
    "ejecutar_cmd": ejecutar_cmd,
    # Apps y archivos
    "abrir_aplicacion": abrir_aplicacion,
    "buscar_archivos": buscar_archivos,
    "buscar_texto_en_archivos": buscar_texto_en_archivos,
    "obtener_arbol_directorios": obtener_arbol_directorios,
    "abrir_archivo": abrir_archivo,
    "leer_archivo": leer_archivo,
    "escribir_archivo": escribir_archivo,
    "modificar_archivo": modificar_archivo,
    "deshacer_cambio_archivo": deshacer_cambio_archivo,
    "borrar_archivo": borrar_archivo,
    "listar_carpeta": listar_carpeta,
    "mover_o_renombrar_archivo": mover_o_renombrar_archivo,
    "comprimir_o_descomprimir": comprimir_o_descomprimir,
    # Procesos y sistema
    "gestionar_proceso": gestionar_proceso,
    "estado_sistema": estado_sistema,
    "leer_portapapeles": leer_portapapeles,
    "tomar_captura_pantalla": tomar_captura_pantalla,
    "ver_camara": ver_camara,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "ejecutar_powershell",
            "description": "[Nivel 2 — Modifica sistema / Terminal] Ejecuta scripts y comandos avanzados en Windows PowerShell con soporte completo para UTF-8, objetos de Windows, servicios, red y registros.",
            "parameters": {
                "type": "object",
                "properties": {
                    "script": {
                        "type": "string",
                        "description": "El script o comando de PowerShell a ejecutar."
                    },
                    "timeout_segundos": {
                        "type": "integer",
                        "description": "Tiempo límite en segundos (por defecto 25)."
                    }
                },
                "required": ["script"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "ejecutar_cmd",
            "description": "[Nivel 2 — Modifica sistema / Terminal] Ejecuta comandos clásicos en la terminal de CMD (Símbolo del sistema). Útil para comandos batch simples y ejecutables tradicionales.",
            "parameters": {
                "type": "object",
                "properties": {
                    "comando": {
                        "type": "string",
                        "description": "El comando exacto a ejecutar en CMD."
                    },
                    "timeout_segundos": {
                        "type": "integer",
                        "description": "Tiempo límite en segundos (por defecto 20)."
                    }
                },
                "required": ["comando"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "ejecutar_comando_sistema",
            "description": "[Nivel 2 — Modifica sistema / Terminal] Enrutador automático de comandos: detecta si el comando es PowerShell o CMD y lo ejecuta en el entorno óptimo.",
            "parameters": {
                "type": "object",
                "properties": {
                    "comando": {
                        "type": "string",
                        "description": "El comando a ejecutar."
                    },
                    "shell": {
                        "type": "string",
                        "enum": ["auto", "powershell", "cmd"],
                        "description": "Entorno deseado ('auto', 'powershell' o 'cmd'). Por defecto 'auto'."
                    }
                },
                "required": ["comando"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_texto_en_archivos",
            "description": "[Nivel 0 — Solo lectura] Busca texto, código o palabras clave DENTRO de los archivos (estilo Grep / Select-String). Muestra línea y coincidencia.",
            "parameters": {
                "type": "object",
                "properties": {
                    "texto_a_buscar": {
                        "type": "string",
                        "description": "Texto, función, palabra clave o frase a buscar dentro de los archivos."
                    },
                    "ruta_base": {
                        "type": "string",
                        "description": "Carpeta donde buscar. Si se omite, busca en el Escritorio o carpeta del usuario."
                    },
                    "extensiones": {
                        "type": "string",
                        "description": "Filtro de extensiones opcional separadas por coma. Ej: '.py,.json,.txt'."
                    },
                    "limite": {
                        "type": "integer",
                        "description": "Límite máximo de coincidencias (por defecto 15)."
                    }
                },
                "required": ["texto_a_buscar"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "obtener_arbol_directorios",
            "description": "[Nivel 0 — Solo lectura] Genera una vista visual en árbol (ASCII) de una carpeta y sus subdirectorios, ignorando carpetas de sistema.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta": {
                        "type": "string",
                        "description": "Ruta de la carpeta. Si se omite, muestra el Escritorio."
                    },
                    "max_profundidad": {
                        "type": "integer",
                        "description": "Nivel de profundidad del árbol (por defecto 2)."
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "gestionar_proceso",
            "description": "[Nivel 0 / Nivel 2 — Lectura o cierre de proceso] Inspecciona, busca o cierra procesos en ejecución en la laptop (útil para liberar memoria o cerrar apps congeladas).",
            "parameters": {
                "type": "object",
                "properties": {
                    "accion": {
                        "type": "string",
                        "enum": ["listar", "buscar", "terminar"],
                        "description": "Acción a realizar: 'listar' (top consumo), 'buscar' (por nombre/PID), 'terminar' (cerrar proceso)."
                    },
                    "objetivo": {
                        "type": "string",
                        "description": "Nombre del proceso (ej: 'chrome', 'notepad.exe') o PID numérico a buscar o cerrar."
                    },
                    "limite": {
                        "type": "integer",
                        "description": "Límite de resultados al listar o buscar (por defecto 10)."
                    }
                },
                "required": ["accion"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "comprimir_o_descomprimir",
            "description": "[Nivel 1 — Reversible / Cotidiano] Comprime archivos/carpetas en formato .ZIP o extrae archivos .ZIP existentes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "accion": {
                        "type": "string",
                        "enum": ["comprimir", "descomprimir"],
                        "description": "'comprimir' para crear un ZIP o 'descomprimir' para extraer."
                    },
                    "ruta_origen": {
                        "type": "string",
                        "description": "Ruta del archivo/carpeta a comprimir, o del archivo ZIP a extraer."
                    },
                    "ruta_destino": {
                        "type": "string",
                        "description": "Ruta destino opcional del archivo ZIP resultante o de la carpeta de extracción."
                    }
                },
                "required": ["accion", "ruta_origen"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "abrir_aplicacion",
            "description": "[Nivel 1 — Reversible / Cotidiano] Abre de inmediato cualquier aplicación instalada en la laptop de Alen: programas de escritorio, aplicaciones de Windows Store / UWP, navegadores, utilidades o herramientas nativas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_app": {
                        "type": "string",
                        "description": "Nombre de la aplicación o programa. Ej: 'calculadora', 'el bloc de notas', 'vscode', 'navegador'."
                    }
                },
                "required": ["nombre_app"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_archivos",
            "description": "[Nivel 0 — Solo lectura] Busca archivos o carpetas en la laptop de Alen en milisegundos usando un nombre o patrón. Muestra ruta, tamaño y fecha.",
            "parameters": {
                "type": "object",
                "properties": {
                    "patron": {
                        "type": "string",
                        "description": "Texto o nombre del archivo a buscar. Ej: 'tesis', 'reporte.docx', 'foto', '*.py'."
                    },
                    "ruta_base": {
                        "type": "string",
                        "description": "Ruta específica opcional para acotar la búsqueda. Si se omite, busca en las carpetas principales del usuario."
                    },
                    "limite": {
                        "type": "integer",
                        "description": "Número máximo de resultados a mostrar (por defecto 15)."
                    }
                },
                "required": ["patron"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "abrir_archivo",
            "description": "[Nivel 1 — Reversible / Cotidiano] Abre cualquier archivo permitido (documento, foto, PDF, diagrama, etc.) con su aplicación predeterminada de Windows.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta_o_nombre": {
                        "type": "string",
                        "description": "Ruta completa o nombre del archivo a abrir."
                    }
                },
                "required": ["ruta_o_nombre"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "leer_archivo",
            "description": "[Nivel 0 — Solo lectura] Lee el contenido de texto o código de cualquier archivo permitido en la laptop.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta": {
                        "type": "string",
                        "description": "Ruta completa del archivo a leer."
                    },
                    "lineas_max": {
                        "type": "integer",
                        "description": "Límite de líneas a leer para no saturar (por defecto 100)."
                    }
                },
                "required": ["ruta"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "escribir_archivo",
            "description": "[Nivel 1 — Reversible / Cotidiano] Crea o sobrescribe un archivo con el contenido especificado creando respaldo previo si ya existía.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta": {
                        "type": "string",
                        "description": "Ruta destino del archivo a crear."
                    },
                    "contenido": {
                        "type": "string",
                        "description": "Texto o código completo a escribir en el archivo."
                    },
                    "sobrescribir": {
                        "type": "boolean",
                        "description": "Si es True, sobrescribe si ya existe. Por defecto True."
                    }
                },
                "required": ["ruta", "contenido"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "modificar_archivo",
            "description": "[Nivel 1 — Reversible / Cotidiano] Modifica y reemplaza un fragmento de texto o código dentro de un archivo existente con tolerancia a espacios/CRLF, guardando un checkpoint automático y validando la sintaxis.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta": {
                        "type": "string",
                        "description": "Ruta del archivo a editar."
                    },
                    "texto_a_reemplazar": {
                        "type": "string",
                        "description": "Texto o bloque de código que se desea cambiar."
                    },
                    "nuevo_texto": {
                        "type": "string",
                        "description": "Nuevo texto o código de reemplazo."
                    }
                },
                "required": ["ruta", "texto_a_reemplazar", "nuevo_texto"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "deshacer_cambio_archivo",
            "description": "[Nivel 1 — Reversible / Cotidiano] Restaura un archivo a su versión inmediatamente anterior antes de la última edición o escritura hecha por Gaby (Rollback desde checkpoint automático).",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta": {
                        "type": "string",
                        "description": "Ruta o nombre del archivo cuyo último cambio se desea deshacer."
                    }
                },
                "required": ["ruta"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "borrar_archivo",
            "description": "[Nivel 1 / Nivel 3 — Papelera o borrado permanente] Elimina un archivo o carpeta. Por defecto lo envía a la Papelera de Reciclaje para poder restaurarlo con seguridad.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta": {
                        "type": "string",
                        "description": "Ruta del archivo o carpeta a eliminar."
                    },
                    "enviar_papelera": {
                        "type": "boolean",
                        "description": "True para enviar a la Papelera de Reciclaje (recomendado y seguro). False para eliminación permanente (requiere confirmación Nivel 3)."
                    }
                },
                "required": ["ruta"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "listar_carpeta",
            "description": "[Nivel 0 — Solo lectura] Muestra las carpetas y archivos dentro de una ruta (con tamaños y fechas). Si la ruta está vacía, lista el Escritorio.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta": {
                        "type": "string",
                        "description": "Ruta de la carpeta a inspeccionar. Si se deja vacía, lista el Escritorio."
                    },
                    "mostrar_ocultos": {
                        "type": "boolean",
                        "description": "True para mostrar archivos ocultos. False por defecto."
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "mover_o_renombrar_archivo",
            "description": "[Nivel 1 — Reversible / Cotidiano] Mueve o renombra un archivo o carpeta a una nueva ubicación o nombre.",
            "parameters": {
                "type": "object",
                "properties": {
                    "origen": {
                        "type": "string",
                        "description": "Ruta actual del archivo o carpeta."
                    },
                    "destino": {
                        "type": "string",
                        "description": "Nueva ruta o nombre de destino."
                    }
                },
                "required": ["origen", "destino"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "estado_sistema",
            "description": "[Nivel 0 — Solo lectura] Consulta el uso actual de CPU, Memoria RAM y espacio libre en el disco duro.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "leer_portapapeles",
            "description": "[Nivel 0 — Solo lectura] Lee el texto que Alen ha copiado al portapapeles con Ctrl+C.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "tomar_captura_pantalla",
            "description": "[Nivel 1 — Reversible / Cotidiano] Toma una captura de pantalla completa y la guarda en el Escritorio.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "ver_camara",
            "description": "[Nivel 0 — Solo lectura] Activa la cámara web para ver y analizar visualmente lo que Alen tiene enfrente.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pregunta": {
                        "type": "string",
                        "description": "Pregunta o tarea visual. Ej: 'Describe lo que ves', 'Lee el texto'."
                    }
                },
                "required": []
            }
        }
    }
]
