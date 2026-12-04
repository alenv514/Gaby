# =============================================================================
# herramientas/memoria.py  —  Memoria Episódica Técnica (SQLite FTS5)
# =============================================================================
# Gestiona el archivo histórico buscable de conversaciones técnicas pasadas
# mediante SQLite FTS5 (memoria_episodica.db).
# Herramienta expuesta:
#   - buscar_conversaciones_pasadas(consulta, limite=5)
# =============================================================================
import os
import re
import sqlite3
from datetime import datetime
from typing import Dict, Any, List

_RAIZ_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_EPISODICA_DB_PATH = os.path.join(_RAIZ_DIR, "memoria_episodica.db")
_MAX_FILAS_EPISODICA = 5000


def _inicializar_db_episodica(conn: sqlite3.Connection) -> None:
    """Crea la tabla de mensajes históricos y el índice virtual FTS5 si no existen."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS mensajes_archivo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL,
            rol TEXT NOT NULL,
            contenido TEXT NOT NULL,
            hash_msg TEXT UNIQUE
        )
        """
    )
    try:
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS mensajes_fts USING fts5(
                contenido,
                rol,
                fecha,
                content='mensajes_archivo',
                content_rowid='id'
            )
            """
        )
        conn.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_mensajes_archivo_ai AFTER INSERT ON mensajes_archivo BEGIN
                INSERT INTO mensajes_fts(rowid, contenido, rol, fecha)
                VALUES (new.id, new.contenido, new.rol, new.fecha);
            END;
            """
        )
        conn.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_mensajes_archivo_ad AFTER DELETE ON mensajes_archivo BEGIN
                INSERT INTO mensajes_fts(mensajes_fts, rowid, contenido, rol, fecha)
                VALUES ('delete', old.id, old.contenido, old.rol, old.fecha);
            END;
            """
        )
    except Exception:
        pass
    conn.commit()


def archivar_mensajes_en_fts(mensajes: List[Dict[str, Any]]) -> int:
    """
    Archiva mensajes que salen de historial.json durante la poda en SQLite FTS5
    para que Gaby conserve memoria episódica buscable de conversaciones pasadas.
    """
    if not mensajes:
        return 0
    import hashlib
    guardados = 0
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        with sqlite3.connect(_EPISODICA_DB_PATH, timeout=10) as conn:
            _inicializar_db_episodica(conn)
            for m in mensajes:
                rol = str(m.get("role", "")).strip()
                if rol not in ("user", "assistant"):
                    continue
                contenido = str(m.get("content", "") or "").strip()
                if not contenido or len(contenido) < 4:
                    continue
                if contenido.startswith("[SISTEMA -"):
                    continue
                digest = hashlib.sha256(f"{rol}:{contenido}".encode("utf-8", errors="replace")).hexdigest()[:24]
                cur = conn.execute(
                    "INSERT OR IGNORE INTO mensajes_archivo (fecha, rol, contenido, hash_msg) VALUES (?, ?, ?, ?)",
                    (ahora, rol, contenido[:4000], digest),
                )
                if cur.rowcount and cur.rowcount > 0:
                    guardados += 1
            if _MAX_FILAS_EPISODICA > 0:
                total_filas = conn.execute("SELECT COUNT(*) FROM mensajes_archivo").fetchone()[0]
                if total_filas > _MAX_FILAS_EPISODICA:
                    excedente = total_filas - _MAX_FILAS_EPISODICA
                    conn.execute(
                        "DELETE FROM mensajes_archivo WHERE id IN (SELECT id FROM mensajes_archivo ORDER BY id ASC LIMIT ?)",
                        (excedente,),
                    )
            conn.commit()
    except Exception:
        pass
    return guardados


def buscar_conversaciones_pasadas(consulta: str, limite: int = 5) -> str:
    """
    [Nivel 0 — Solo lectura]
    Busca en la memoria episódica (SQLite FTS5) conversaciones,
    decisiones, código o temas técnicos tratados en sesiones pasadas.
    """
    query_limpia = str(consulta or "").strip()
    if not query_limpia:
        return "❌ Especifica una palabra o frase para buscar en las conversaciones pasadas."

    limite_seguro = max(1, min(int(limite or 5), 20))
    resultados: List[Dict[str, str]] = []

    if os.path.exists(_EPISODICA_DB_PATH):
        try:
            with sqlite3.connect(_EPISODICA_DB_PATH, timeout=10) as conn:
                _inicializar_db_episodica(conn)
                tokens = [re.sub(r'[^a-zA-Z0-9áéíóúñüÁÉÍÓÚÑÜ_]', '', t) for t in query_limpia.split()]
                tokens = [t for t in tokens if len(t) >= 2]
                filas = []
                if tokens:
                    fts_query = " OR ".join(f'"{t}"*' for t in tokens)
                    try:
                        filas = conn.execute(
                            """
                            SELECT m.fecha, m.rol, m.contenido
                            FROM mensajes_fts f
                            JOIN mensajes_archivo m ON f.rowid = m.id
                            WHERE mensajes_fts MATCH ?
                            ORDER BY rank, m.id DESC
                            LIMIT ?
                            """,
                            (fts_query, limite_seguro),
                        ).fetchall()
                    except Exception:
                        filas = []

                if not filas:
                    patron_like = f"%{query_limpia}%"
                    filas = conn.execute(
                        """
                        SELECT fecha, rol, contenido
                        FROM mensajes_archivo
                        WHERE contenido LIKE ?
                        ORDER BY id DESC
                        LIMIT ?
                        """,
                        (patron_like, limite_seguro),
                    ).fetchall()

                for fecha, rol, contenido in filas:
                    autor = "Alen" if rol == "user" else "Gaby"
                    extracto = contenido.replace("\n", " ").strip()
                    if len(extracto) > 320:
                        extracto = extracto[:320] + "..."
                    resultados.append({"fecha": fecha, "autor": autor, "texto": extracto})
        except Exception as e:
            return f"❌ Error al buscar en memoria episódica: {e}"

    if not resultados:
        return f"🔍 No encontré conversaciones archivadas que coincidan con '{query_limpia}'."

    lineas = [f"🧠 Recuerdos de conversaciones pasadas sobre '{query_limpia}' ({len(resultados)} hallazgos):"]
    for i, r in enumerate(resultados, 1):
        lineas.append(f"{i}. [{r['fecha']}] {r['autor']}: \"{r['texto']}\"")
    return "\n".join(lineas)


TOOLS_MAP: Dict[str, Any] = {
    "buscar_conversaciones_pasadas": buscar_conversaciones_pasadas,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "buscar_conversaciones_pasadas",
            "description": (
                "[Nivel 0 — Solo lectura] Busca en el archivo histórico de conversaciones pasadas (SQLite FTS5) temas, "
                "proyectos, fragmentos de código o acuerdos técnicos que Alen y Gaby hablaron en sesiones anteriores."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {
                        "type": "string",
                        "description": "Palabras clave o frase a buscar en las conversaciones pasadas.",
                    },
                    "limite": {
                        "type": "integer",
                        "description": "Cantidad máxima de recuerdos a devolver (por defecto 5).",
                    },
                },
                "required": ["consulta"],
            },
        },
    }
]
