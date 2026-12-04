# =============================================================================
# herramientas/habilidades.py  —  Memoria Procedural Auto-Evolutiva (Skills)
# =============================================================================
# Inspirado en el bucle cerrado de aprendizaje de Hermes Agent (skill_manager_tool.py).
# Mientras memoria.py guarda hechos declarativos sobre Alen ("qué sé de él"),
# este módulo guarda memoria procedural ("cómo resolver paso a paso una tarea").
# =============================================================================
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional

from herramientas.persistencia import guardar_json_atomico, cargar_json_seguro

_RAIZ_PROYECTO = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_HABILIDADES_DIR = _RAIZ_PROYECTO / "habilidades"
_USO_PATH = _HABILIDADES_DIR / ".uso_habilidades.json"


def _normalizar_slug(nombre: str) -> str:
    """Convierte el nombre de la habilidad en un identificador seguro para archivo."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", str(nombre))
        if unicodedata.category(c) != "Mn"
    ).lower().strip()
    limpio = re.sub(r"[^a-z0-9_\-]+", "_", sin_tildes).strip("_")
    return limpio or "habilidad_general"


def _cargar_registro_uso() -> Dict[str, Any]:
    _HABILIDADES_DIR.mkdir(parents=True, exist_ok=True)
    return cargar_json_seguro(str(_USO_PATH), default={}, restaurar_desde_backup=True)


def _guardar_registro_uso(datos: Dict[str, Any]) -> None:
    _HABILIDADES_DIR.mkdir(parents=True, exist_ok=True)
    guardar_json_atomico(str(_USO_PATH), datos, crear_backup=True)


def guardar_habilidad(
    nombre: str,
    descripcion: str,
    procedimiento: str,
    categoria: str = "general"
) -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Crea o actualiza un manual de habilidad procedural (.md) en la carpeta habilidades/.
    Permite a Gaby aprender y perfeccionar flujos de trabajo repetibles, estándares de Alen
    o recetas técnicas paso a paso para futuras sesiones.
    """
    slug = _normalizar_slug(nombre)
    cat_slug = _normalizar_slug(categoria or "general")
    desc_limpia = str(descripcion or "").strip().replace("\n", " ")
    if len(desc_limpia) > 100:
        desc_limpia = desc_limpia[:97].rstrip() + "..."
    if desc_limpia and not desc_limpia.endswith("."):
        desc_limpia += "."

    proc_limpio = str(procedimiento or "").strip()
    if not proc_limpio:
        return "❌ Error: El procedimiento de la habilidad no puede estar vacío."

    try:
        _HABILIDADES_DIR.mkdir(parents=True, exist_ok=True)
        ruta_md = _HABILIDADES_DIR / f"{slug}.md"
        es_actualizacion = ruta_md.exists()
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M")

        contenido_md = (
            f"---\n"
            f"nombre: {slug}\n"
            f"categoria: {cat_slug}\n"
            f"descripcion: {desc_limpia}\n"
            f"actualizado: {ahora}\n"
            f"---\n\n"
            f"# Habilidad: {nombre.strip()}\n\n"
            f"> **Categoría:** `{cat_slug}` | **Resumen:** {desc_limpia}\n\n"
            f"## Procedimiento y Reglas\n\n"
            f"{proc_limpio}\n"
        )
        ruta_md.write_text(contenido_md, encoding="utf-8")

        registro = _cargar_registro_uso()
        previo = registro.get(slug, {})
        registro[slug] = {
            "nombre": slug,
            "titulo": nombre.strip(),
            "categoria": cat_slug,
            "descripcion": desc_limpia,
            "use_count": previo.get("use_count", 0),
            "patch_count": previo.get("patch_count", 0) + (1 if es_actualizacion else 0),
            "actualizado": ahora,
            "ultimo_uso": previo.get("ultimo_uso", ahora),
        }
        _guardar_registro_uso(registro)

        accion = "actualizada" if es_actualizacion else "creada"
        return (
            f"✅ Habilidad '{slug}' {accion} exitosamente en memoria procedural:\n"
            f"📁 {ruta_md}\n"
            f"📌 Resumen: {desc_limpia}"
        )
    except Exception as e:
        return f"❌ Error al guardar la habilidad '{nombre}': {e}"


def leer_habilidad(nombre: str) -> str:
    """
    [Nivel 0 — Solo lectura]
    Lee el manual completo de una habilidad procedural aprendida por Gaby e incrementa
    su contador de uso para priorizar las habilidades más útiles.
    """
    slug = _normalizar_slug(nombre)
    _HABILIDADES_DIR.mkdir(parents=True, exist_ok=True)
    ruta_md = _HABILIDADES_DIR / f"{slug}.md"

    if not ruta_md.exists():
        # Búsqueda aproximada por subcadena
        archivos = list(_HABILIDADES_DIR.glob("*.md"))
        coincidencias = [p for p in archivos if slug in p.stem or p.stem in slug]
        if coincidencias:
            ruta_md = coincidencias[0]
            slug = ruta_md.stem
        else:
            disponibles = [p.stem for p in archivos]
            lista_str = ", ".join(disponibles) if disponibles else "ninguna registrada aún"
            return f"⚠️ No encontré la habilidad '{nombre}'. Habilidades disponibles: {lista_str}."

    try:
        contenido = ruta_md.read_text(encoding="utf-8")
        registro = _cargar_registro_uso()
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M")
        info = registro.get(slug, {"nombre": slug, "categoria": "general", "descripcion": ""})
        info["use_count"] = info.get("use_count", 0) + 1
        info["ultimo_uso"] = ahora
        registro[slug] = info
        _guardar_registro_uso(registro)

        return f"📘 [Habilidad Procedural: {slug} | Usos: {info['use_count']}]\n\n{contenido}"
    except Exception as e:
        return f"❌ Error al leer la habilidad '{nombre}': {e}"


def listar_habilidades(categoria: str = "") -> str:
    """
    [Nivel 0 — Solo lectura]
    Lista todas las habilidades procedurales aprendidas por Gaby con su categoría,
    descripción corta y frecuencia de uso.
    """
    _HABILIDADES_DIR.mkdir(parents=True, exist_ok=True)
    archivos = sorted(_HABILIDADES_DIR.glob("*.md"))
    if not archivos:
        return "📭 Aún no tengo habilidades procedurales guardadas en `habilidades/`. Usa `guardar_habilidad` cuando aprendas un procedimiento nuevo con Alen."

    registro = _cargar_registro_uso()
    cat_filtro = _normalizar_slug(categoria) if categoria.strip() else ""
    lineas = ["📚 Catálogo de Habilidades Procedurales de Gaby:"]
    total = 0

    for ruta_md in archivos:
        slug = ruta_md.stem
        meta = registro.get(slug, {})
        cat = meta.get("categoria", "general")
        desc = meta.get("descripcion", "Sin descripción.")
        usos = meta.get("use_count", 0)
        if cat_filtro and cat != cat_filtro:
            continue
        total += 1
        lineas.append(f"  • [{cat}] {slug}: {desc} (Usos: {usos})")

    if total == 0:
        return f"📭 No hay habilidades registradas bajo la categoría '{categoria}'."
    return "\n".join(lineas)


def obtener_indice_habilidades_prompt() -> str:
    """
    Devuelve un bloque compacto con el índice de habilidades para inyectar al final del prompt
    sin romper el prefijo estático de caché.
    """
    try:
        if not _HABILIDADES_DIR.exists():
            return ""
        archivos = sorted(_HABILIDADES_DIR.glob("*.md"))
        if not archivos:
            return ""
        registro = _cargar_registro_uso()
        items = []
        for r in archivos[:20]:
            slug = r.stem
            desc = registro.get(slug, {}).get("descripcion", "Manual procedural guardado.")
            items.append(f"- `{slug}`: {desc}")
        return (
            "\n[HABILIDADES PROCEDURALES APRENDIDAS (Usa «leer_habilidad» para ver los pasos completos)]:\n"
            + "\n".join(items)
            + "\n"
        )
    except Exception:
        return ""


TOOLS_MAP: Dict[str, Any] = {
    "guardar_habilidad": guardar_habilidad,
    "leer_habilidad": leer_habilidad,
    "listar_habilidades": listar_habilidades,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "guardar_habilidad",
            "description": (
                "[Nivel 1 — Reversible / Cotidiano] Crea o actualiza una habilidad procedural (manual paso a paso en Markdown) en la memoria de Gaby. "
                "Úsala cuando Alen te enseñe un procedimiento específico, estándar de programación, flujo de despliegue "
                "o cuando resuelvas una tarea técnica compleja que convenga recordar paso a paso para el futuro."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre": {
                        "type": "string",
                        "description": "Identificador corto de la habilidad. Ej: 'patron_springboot_uta', 'despliegue_docker', 'config_postgres'."
                    },
                    "descripcion": {
                        "type": "string",
                        "description": "Resumen de una sola oración (máx 80 caracteres) indicando qué hace y cuándo usarla."
                    },
                    "procedimiento": {
                        "type": "string",
                        "description": "Instrucciones detalladas paso a paso, comandos, reglas y errores a evitar."
                    },
                    "categoria": {
                        "type": "string",
                        "description": "Categoría opcional. Ej: 'arquitectura', 'universidad', 'sistema', 'devops', 'general'."
                    }
                },
                "required": ["nombre", "descripcion", "procedimiento"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "leer_habilidad",
            "description": (
                "[Nivel 0 — Solo lectura] Lee el contenido completo de una habilidad procedural aprendida previamente por Gaby. "
                "Úsala antes de ejecutar una tarea que tenga una habilidad registrada en tu catálogo."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre": {
                        "type": "string",
                        "description": "Nombre o identificador de la habilidad a consultar."
                    }
                },
                "required": ["nombre"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "listar_habilidades",
            "description": "[Nivel 0 — Solo lectura] Lista todas las habilidades procedurales y manuales aprendidos por Gaby, con su descripción y frecuencia de uso.",
            "parameters": {
                "type": "object",
                "properties": {
                    "categoria": {
                        "type": "string",
                        "description": "Filtro opcional por categoría."
                    }
                },
                "required": []
            }
        }
    }
]
