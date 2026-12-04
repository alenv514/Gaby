# =============================================================================
# core/verificador.py  -  Verificador Determinista de Respuestas por Evidencia
# =============================================================================
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from core.historial import _MAX_TOOL_RESULT_CHARS

_RAIZ_PROYECTO = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_TURNOS_JSONL_PATH = _RAIZ_PROYECTO / ".gaby_cache" / "auditoria_turnos.jsonl"

# Mapa determinista de números en palabras (español) a su representación numérica
_NUMEROS_PALABRAS: Dict[str, str] = {
    "cero": "0",
    "un": "1",
    "uno": "1",
    "una": "1",
    "dos": "2",
    "tres": "3",
    "cuatro": "4",
    "cinco": "5",
    "seis": "6",
    "siete": "7",
    "ocho": "8",
    "nueve": "9",
    "diez": "10",
    "once": "11",
    "doce": "12",
    "trece": "13",
    "catorce": "14",
    "quince": "15",
    "dieciseis": "16",
    "diecisiete": "17",
    "dieciocho": "18",
    "diecinueve": "19",
    "veinte": "20",
    "treinta": "30",
    "cuarenta": "40",
    "cincuenta": "50",
    "sesenta": "60",
    "setenta": "70",
    "ochenta": "80",
    "noventa": "90",
    "cien": "100",
    "ciento": "100",
    "mil": "1000",
}

# Palabras comunes del español y del discurso conversacional que no son tecnologías ni identificadores
_STOPWORDS_DISCURSO: Set[str] = {
    "alen", "gaby", "hola", "listo", "claro", "bien", "bueno", "perfecto", "gracias",
    "ahora", "aqui", "alli", "esto", "esta", "este", "estos", "estas", "eso", "esa",
    "para", "como", "cuando", "donde", "porque", "pero", "sino", "aunque", "mientras",
    "sobre", "entre", "hasta", "desde", "hacia", "según", "segun", "durante", "mediante",
    "todo", "toda", "todos", "todas", "algo", "nada", "algun", "alguna", "algunos",
    "ningun", "ninguna", "ninguno", "otro", "otra", "otros", "otras", "mismo", "misma",
    "proyecto", "proyectos", "archivo", "archivos", "carpeta", "carpetas", "sistema",
    "codigo", "funcion", "funciones", "clase", "clases", "metodo", "metodos", "linea",
    "lineas", "tabla", "tablas", "base", "datos", "error", "errores", "resultado",
    "resultados", "herramienta", "herramientas", "consulta", "consultas", "estado",
    "fase", "fases", "paso", "pasos", "nivel", "niveles", "modo", "modos", "resumen",
    "informe", "reporte", "analisis", "auditoria", "arquitectura", "estructura",
    "seguridad", "riesgo", "riesgos", "alta", "baja", "media", "critica", "critico",
    "severidad", "prioridad", "detalle", "detalles", "operacion", "accion", "acciones",
    "usuario", "cliente", "servidor", "servicio", "servicios", "modulo", "modulos",
    "componente", "componentes", "interfaz", "vista", "vistas", "pagina", "paginas",
    "ruta", "rutas", "regla", "reglas", "criterio", "criterios", "prueba",
    "pruebas", "test", "tests", "suite", "version", "rama", "cambio", "cambios",
    "memoria", "historial", "contexto", "respuesta", "pregunta", "peticion", "orden",
    "ejecucion", "permiso", "acceso", "configuracion", "entorno", "proceso", "procesos",
    "ventana", "ventanas", "pantalla", "camara", "bateria", "temperatura", "hardware",
    "equipo", "musica", "cancion", "nota", "notas", "documento", "documentos",
    "verificador", "evidencia", "turno", "aviso", "alerta", "advertencia", "ok",
    "arquitecta", "ingenieria", "diagrama", "diagramas", "contrato", "contratos",
    "modelo", "modelos", "patron", "patrones", "diseno", "disenos", "capa", "capas",
    "dominio", "dominios", "entidad", "entidades", "esquema", "esquemas",
    "migracion", "migraciones", "repositorio", "repositorios", "escritorio",
    "descargas", "documentos", "consola", "columna", "columnas", "indice", "indices",
    "llave", "llaves", "clave", "claves", "lunes", "martes", "miercoles", "jueves",
    "viernes", "sabado", "domingo", "enero", "febrero", "marzo", "abril", "mayo",
    "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
}


def quitar_tildes(texto: str) -> str:
    """Elimina marcas diacríticas conservando la letra base."""
    normalizado = unicodedata.normalize("NFD", str(texto or ""))
    return "".join(c for c in normalizado if unicodedata.category(c) != "Mn")


def normalizar_texto_comparacion(texto: str) -> str:
    """
    Normaliza un texto para comparación determinista:
    - Minúsculas y sin tildes.
    - Separadores de miles (14,342 o 14.342) colapsados a dígitos continuos (14342).
    - Números en palabras en español convertidos a dígitos.
    - Guiones bajos preservados en una copia y colapsados/espaciados en otra.
    """
    if not texto:
        return ""
    base = quitar_tildes(str(texto).lower())
    # Colapsar separadores de miles entre grupos de 3 dígitos (ej: 14,342 -> 14342; 1.250.000 -> 1250000)
    base = re.sub(r"\b(\d{1,3})(?:[.,\s](\d{3}))+\b", lambda m: re.sub(r"[.,\s]", "", m.group(0)), base)
    # Añadir equivalencias numéricas para números escritos en palabras
    palabras = re.findall(r"\b[a-z]+\b", base)
    numeros_extra = [_NUMEROS_PALABRAS[p] for p in palabras if p in _NUMEROS_PALABRAS]
    # Versión sin guiones bajos y con espacios para que snake_case case con ambas variantes
    sin_guion = base.replace("_", "")
    con_espacio = base.replace("_", " ")
    extra = " ".join(numeros_extra)
    return f"{base} {sin_guion} {con_espacio} {extra}".strip()


def normalizar_numero(token_num: str) -> str:
    """Convierte un token numérico (con separadores de miles o en palabras) a su forma canónica."""
    limpio = quitar_tildes(str(token_num or "").strip().lower())
    if limpio in _NUMEROS_PALABRAS:
        return _NUMEROS_PALABRAS[limpio]
    # Si tiene formato de miles (ej: 14,342 o 14.342)
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", limpio):
        return re.sub(r"[.,]", "", limpio)
    # Decimal con coma -> punto
    if re.fullmatch(r"\d+,\d+", limpio):
        return limpio.replace(",", ".")
    return limpio


def _extraer_conjunto_numeros_evidencia(corpus_evidencia: str) -> Set[str]:
    """Extrae todos los números canónicos presentes en la evidencia."""
    sin_tildes = quitar_tildes(corpus_evidencia.lower())
    numeros: Set[str] = set()
    # Primero capturar cifras con separadores de miles
    for m in re.finditer(r"\b\d{1,3}(?:[.,]\d{3})+\b", sin_tildes):
        numeros.add(re.sub(r"[.,]", "", m.group(0)))
    # Luego capturar decimales y enteros individuales
    for m in re.finditer(r"\b\d+(?:[.,]\d+)?\b", sin_tildes):
        val = m.group(0)
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", val):
            numeros.add(re.sub(r"[.,]", "", val))
        else:
            numeros.add(val.replace(",", "."))
            # También agregar la parte entera si el número venía con separador
            for parte in re.split(r"[.,]", val):
                if parte:
                    numeros.add(parte)
    # Palabras numéricas
    for palabra in re.findall(r"\b[a-z]+\b", sin_tildes):
        if palabra in _NUMEROS_PALABRAS:
            numeros.add(_NUMEROS_PALABRAS[palabra])
    return numeros


def _detectar_acciones_no_respaldadas(
    respuesta: str,
    evidencia: List[Dict[str, Any]],
) -> List[str]:
    """Verifica si la respuesta afirma haber ejecutado una acción cuando falló, fue denegada o no hubo herramienta."""
    hallazgos: List[str] = []
    texto_norm = quitar_tildes(respuesta.lower())

    patron_accion_afirmativa = re.compile(
        r"(?<!\bno\s)(?<!\bnunca\s)(?<!\bjamas\s)(?<!\bsin\s)(?<!\bintentar\s)(?<!\bintente\s)"
        r"\b(?:"
        r"(?:ya\s+)?(?:abri|cree|guarde|modifique|edite|borre|elimine|movi|renombre|ejecute|instale|envie|subi|clone|commitee|apague|suspendi|bloquee|complete|realice|actualice|genere)\b|"
        r"he\s+(?:abierto|creado|guardado|modificado|editado|borrado|eliminado|movido|renombrado|ejecutado|instalado|enviado|subido|clonado|completado|realizado|actualizado|generado)\b|"
        r"quedo\s+(?:hecho|listo|guardado|creado|modificado|abierto|eliminado|borrado|instalado|configurado|actualizado|generado)\b|"
        r"operacion\s+completada|ejecutado\s+exitosamente|realizado\s+con\s+exito"
        r")"
    )

    m_acc = patron_accion_afirmativa.search(texto_norm)
    if not m_acc:
        return hallazgos

    frase_accion = m_acc.group(0).strip()
    if not evidencia:
        hallazgos.append(f"acción afirmada sin herramienta ejecutada ('{frase_accion}')")
        return hallazgos

    estados = [str(r.get("estado", "")).lower() for r in evidencia]
    if all(e in ("error", "denegado") for e in estados):
        hallazgos.append(
            f"acción afirmada ('{frase_accion}') cuando las herramientas del turno terminaron en estado {estados}"
        )
    return hallazgos


def _detectar_identificadores_no_respaldados(
    respuesta: str,
    corpus_norm: str,
    identificadores_permitidos: Optional[Set[str]] = None,
) -> List[str]:
    """Detecta identificadores snake_case, rutas de archivo o tokens en backticks ausentes de la evidencia."""
    hallazgos: List[str] = []
    vistos: Set[str] = set()
    permitidos_norm = {quitar_tildes(str(x).lower()) for x in (identificadores_permitidos or set()) if x}

    # 1. Identificadores con guión bajo (snake_case)
    for m in re.finditer(r"\b[a-zA-Z_][a-zA-Z0-9_]*_[a-zA-Z0-9_]+\b", respuesta):
        ident = m.group(0).strip("_")
        if len(ident) < 3:
            continue
        clave = quitar_tildes(ident.lower())
        if clave in vistos or clave in permitidos_norm:
            continue
        vistos.add(clave)
        sin_guion = clave.replace("_", "")
        if clave not in corpus_norm and sin_guion not in corpus_norm:
            hallazgos.append(f"identificador '{m.group(0)}' ausente de la evidencia")

    # 2. Nombres de archivo con extensión explícita
    for m in re.finditer(r"\b([a-zA-Z_][a-zA-Z0-9_.-]*\.[a-z]{2,5})\b", respuesta):
        archivo = m.group(1)
        clave = quitar_tildes(archivo.lower())
        if clave in vistos or clave in permitidos_norm:
            continue
        vistos.add(clave)
        if clave not in corpus_norm and clave.replace("_", "") not in corpus_norm:
            hallazgos.append(f"archivo '{archivo}' ausente de la evidencia")

    return hallazgos


def _detectar_tecnologias_no_respaldadas(
    respuesta: str,
    corpus_norm: str,
    identificadores_permitidos: Optional[Set[str]] = None,
) -> List[str]:
    """
    Detecta menciones de tecnologías, librerías, frameworks o motores ausentes de la evidencia,
    usando patrones estructurales y gramaticales sin ninguna lista hardcodeada de tecnologías.
    """
    hallazgos: List[str] = []
    vistos: Set[str] = set()
    permitidos_norm = {quitar_tildes(str(x).lower()) for x in (identificadores_permitidos or set()) if x}
    candidatos: List[str] = []

    # Patrón A: Tokens con estructura técnica explícita (CamelCase interno, sufijo .js/.ts/.py/.net, @scope/pkg)
    for m in re.finditer(r"(?:@[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+|\b[A-Z][a-z0-9]+[A-Z][a-zA-Z0-9]*\b|\b[A-Za-z]{2,}\.(?:js|ts|net|io)\b)", respuesta):
        candidatos.append(m.group(0))

    # Patrón B: Sustantivos técnicos tras preposiciones/verbos de stack ("usa X", "con X", "framework X", "motor X", "base de datos X", "orm X")
    patron_contexto_tec = re.compile(
        r"\b(?:stack|framework|librer[ií]a|biblioteca|motor|base\s+de\s+datos|orm|sdk|paquete|dependencia|"
        r"usa|usando|utiliza|utilizando|mediante|integrado\s+con|basado\s+en)\s+"
        r"([A-ZÁÉÍÓÚÑa-z][A-Za-z0-9_.-]{2,24})\b"
    )
    for m in patron_contexto_tec.finditer(respuesta):
        token = m.group(1).strip(".,;:()")
        if token:
            candidatos.append(token)

    # Patrón C: Nombres propios capitalizados a mitad de oración (después de palabra en minúscula)
    for m in re.finditer(r"(?<=[a-záéíóúñ]\s)\b([A-Z][A-Za-z0-9_.-]{2,24})\b", respuesta):
        candidatos.append(m.group(1))

    for cand in candidatos:
        limpio = cand.strip(".,;:()[]{}`'\"")
        if len(limpio) < 3:
            continue
        clave = quitar_tildes(limpio.lower())
        if clave in _STOPWORDS_DISCURSO or clave in _NUMEROS_PALABRAS or clave in permitidos_norm or clave.isdigit():
            continue
        if clave in vistos:
            continue
        vistos.add(clave)
        clave_plana = re.sub(r"[._-]", "", clave)
        if clave not in corpus_norm and clave_plana not in corpus_norm:
            hallazgos.append(f"tecnología o término técnico '{limpio}' ausente de la evidencia")

    return hallazgos


def _detectar_cifras_con_unidad_no_respaldadas(
    respuesta: str,
    numeros_evidencia: Set[str],
) -> List[str]:
    """Detecta cifras acompañadas de unidades o sustantivos contables que no existen en la evidencia."""
    hallazgos: List[str] = []
    texto_sin_tildes = quitar_tildes(respuesta.lower())

    unidades = (
        r"%|°c|°f|grados|ms|segundos|seg|minutos|min|horas|bytes|kb|mb|gb|tb|"
        r"lineas|archivos|ficheros|tablas|columnas|campos|endpoints|rutas|"
        r"funciones|clases|metodos|modulos|dependencias|paquetes|errores|fallos|"
        r"vulnerabilidades|tests|pruebas|pasos|fases|conexiones|consultas|queries|"
        r"registros|filas|usuarios|roles|puntos|tokens|hilos|procesos|commits|ramas|"
        r"subagentes|subtareas|herramientas"
    )
    palabras_num = "|".join(_NUMEROS_PALABRAS.keys())

    # 1. Cifras numéricas o en palabras seguidas de unidad
    patron_cifra = re.compile(
        rf"\b(\d{{1,3}}(?:[.,]\d{{3}})+|\d+(?:[.,]\d+)?|{palabras_num})\s*({unidades})\b"
    )
    for m in patron_cifra.finditer(texto_sin_tildes):
        raw_num, unidad = m.group(1), m.group(2)
        num_canon = normalizar_numero(raw_num)
        if num_canon not in numeros_evidencia:
            hallazgos.append(f"cifra '{raw_num} {unidad}' ({num_canon}) ausente de la evidencia")

    # 2. Puntajes tipo N/100
    for m in re.finditer(r"\b(\d{1,3})\s*/\s*100\b", texto_sin_tildes):
        puntaje = m.group(1)
        if puntaje not in numeros_evidencia:
            hallazgos.append(f"puntaje '{puntaje}/100' ausente de la evidencia")

    return hallazgos


def _es_evidencia_acotada(evidencia: List[Dict[str, Any]]) -> bool:
    """Determina si la evidencia del turno está truncada, paginada o acotada a una muestra parcial."""
    if not evidencia:
        return False
    for r in evidencia:
        completo = str(r.get("resultado_completo") or r.get("resultado_crudo") or "")
        ruta_spill = str(r.get("ruta_spill") or r.get("ruta_resultado") or "")
        # Si el resultado superó el umbral de truncamiento o contiene marcadores de truncado/muestra
        if len(completo) > _MAX_TOOL_RESULT_CHARS or "RESULTADO TRUNCADO" in completo:
            return True
        if ruta_spill and str(r.get("origen", "")).startswith("subagente"):
            return True
        args = r.get("argumentos", {}) or {}
        if isinstance(args, dict) and any(k in args for k in ("limite", "max_results", "EndLine", "StartLine")):
            return True
    return False


def _detectar_cuantificadores_universales_en_evidencia_acotada(
    respuesta: str,
    evidencia: List[Dict[str, Any]],
    corpus_norm: str,
) -> List[str]:
    """Marca cuantificadores universales ('ninguno', 'cero', 'todos', '100%') cuando la evidencia es acotada."""
    if not _es_evidencia_acotada(evidencia):
        return []

    hallazgos: List[str] = []
    texto_norm = quitar_tildes(respuesta.lower())
    patron_universal = re.compile(
        r"\b(?:"
        r"ningun(?:o|a)?\b|"
        r"cero\s+(?:errores|vulnerabilidades|fallos|problemas|secretos|riesgos|ciclos|archivos)|"
        r"0\s+(?:errores|vulnerabilidades|fallos|problemas|secretos|riesgos|ciclos)|"
        r"todos\s+los\s+\w+|"
        r"todas\s+las\s+\w+|"
        r"el\s+100\s*%|"
        r"sin\s+ningun(?:o|a)?"
        r")"
    )
    for m in patron_universal.finditer(texto_norm):
        frase = m.group(0).strip()
        if frase not in corpus_norm:
            hallazgos.append(f"cuantificador universal '{frase}' sobre evidencia acotada/truncada")
    return hallazgos


def verificar_respuesta_contra_evidencia(
    respuesta: str,
    evidencia: List[Dict[str, Any]],
    mensaje_usuario: str = "",
    *,
    modo_estricto: bool = False,
    identificadores_permitidos: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """
    Contrasta determinísticamente una respuesta contra el almacén de evidencia del turno actual.
    En `modo_estricto=True`, exige también respaldo para identificadores y cifras aun cuando
    `evidencia` esté vacía (evitando citar archivos o conteos de memoria sin ejecutar herramientas).
    Devuelve:
      {
        "valido": bool,
        "hallazgos": List[str],
      }
    """
    texto = str(respuesta or "").strip()
    if not texto:
        return {"valido": True, "hallazgos": []}

    # Quitar eventual aviso previo del verificador para no auto-evaluarse
    texto = texto.split("⚠️ [AVISO DEL VERIFICADOR")[0].strip()

    partes_evidencia: List[str] = [str(mensaje_usuario or "")]
    for r in evidencia or []:
        partes_evidencia.append(str(r.get("herramienta", "")))
        partes_evidencia.append(str(r.get("argumentos", "")))
        partes_evidencia.append(str(r.get("estado", "")))
        partes_evidencia.append(str(r.get("resultado_completo") or r.get("resultado_crudo") or ""))

    corpus_bruto = "\n".join(partes_evidencia)
    corpus_norm = normalizar_texto_comparacion(corpus_bruto)
    numeros_evidencia = _extraer_conjunto_numeros_evidencia(corpus_bruto)

    hallazgos: List[str] = []

    # 1. Verificar acciones afirmadas
    hallazgos.extend(_detectar_acciones_no_respaldadas(texto, evidencia))

    # 2. Si hubo herramientas en el turno, verificar identificadores, tecnologías, cifras y cuantificadores
    if evidencia:
        # Si el texto es literalmente el resultado crudo de la herramienta, es válido por definición
        crudos_exactos = {
            str(r.get("resultado_completo") or r.get("resultado_crudo") or "").strip()
            for r in evidencia
        }
        if texto in crudos_exactos:
            return {"valido": True, "hallazgos": []}

        hallazgos.extend(
            _detectar_identificadores_no_respaldados(
                texto,
                corpus_norm,
                identificadores_permitidos=identificadores_permitidos,
            )
        )
        hallazgos.extend(
            _detectar_tecnologias_no_respaldadas(
                texto,
                corpus_norm,
                identificadores_permitidos=identificadores_permitidos,
            )
        )
        hallazgos.extend(_detectar_cifras_con_unidad_no_respaldadas(texto, numeros_evidencia))
        hallazgos.extend(_detectar_cuantificadores_universales_en_evidencia_acotada(texto, evidencia, corpus_norm))
    elif modo_estricto:
        hallazgos.extend(
            _detectar_identificadores_no_respaldados(
                texto,
                corpus_norm,
                identificadores_permitidos=identificadores_permitidos,
            )
        )
        hallazgos.extend(
            _detectar_tecnologias_no_respaldadas(
                texto,
                corpus_norm,
                identificadores_permitidos=identificadores_permitidos,
            )
        )
        hallazgos.extend(_detectar_cifras_con_unidad_no_respaldadas(texto, numeros_evidencia))

    return {
        "valido": len(hallazgos) == 0,
        "hallazgos": hallazgos,
    }


def podar_oraciones_no_respaldadas(
    respuesta: str,
    hallazgos: List[str],
    evidencia: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """
    Elimina del cuerpo de la respuesta las oraciones o líneas que contienen afirmaciones
    marcadas por el verificador. Si tras la poda no queda texto sustantivo, construye
    un respaldo estricto basado únicamente en los resultados reales de `evidencia`.
    """
    texto_base = str(respuesta or "").split("⚠️ [AVISO DEL VERIFICADOR")[0].strip()
    if not texto_base or not hallazgos:
        return texto_base

    patrones_bloqueados: List[str] = []
    numeros_bloqueados: Set[str] = set()
    for h in hallazgos:
        for citado in re.findall(r"'([^']+)'", str(h)):
            limpio_c = quitar_tildes(citado.strip().lower())
            if limpio_c:
                patrones_bloqueados.append(limpio_c)
                colapsado = re.sub(r"[.,\s_]", "", limpio_c)
                if colapsado and colapsado != limpio_c:
                    patrones_bloqueados.append(colapsado)
        m_num_par = re.search(r"\((\d+(?:\.\d+)?)\)", str(h))
        if m_num_par:
            numeros_bloqueados.add(m_num_par.group(1))

    lineas_limpias: List[str] = []
    for linea in texto_base.splitlines():
        if not linea.strip():
            lineas_limpias.append("")
            continue
        oraciones = re.split(r"(?<=[.!?])\s+", linea.strip())
        oraciones_ok: List[str] = []
        for orac in oraciones:
            orac_norm = quitar_tildes(orac.lower())
            orac_compacta = re.sub(r"[.,\s_]", "", orac_norm)
            nums_orac = _extraer_conjunto_numeros_evidencia(orac)
            contiene_fallo = any(
                pat in orac_norm or pat in orac_compacta
                for pat in patrones_bloqueados
            ) or bool(numeros_bloqueados & nums_orac)
            if not contiene_fallo:
                oraciones_ok.append(orac)
        if oraciones_ok:
            lineas_limpias.append(" ".join(oraciones_ok))

    resultado = re.sub(r"\n{3,}", "\n\n", "\n".join(lineas_limpias)).strip()
    if resultado and len(re.sub(r"\W+", "", resultado)) >= 5:
        return resultado

    # Respaldo determinista desde la evidencia ejecutada en el turno
    fragmentos_ev: List[str] = []
    for reg in evidencia or []:
        crudo = str(reg.get("resultado_completo") or reg.get("resultado_crudo") or "").strip()
        if not crudo:
            continue
        crudo_sin_nota = crudo.split("[RECORDATORIO DE VOZ")[0].strip()
        primera = " ".join(l.strip() for l in crudo_sin_nota.splitlines()[:3] if l.strip())
        if primera:
            fragmentos_ev.append(primera[:260])
    if fragmentos_ev:
        return "Evidencia verificada del turno: " + " | ".join(fragmentos_ev[:2])

    return "No cuento con evidencia verificada en este turno para respaldar los datos puntuales solicitados."


_MAX_LINEAS_AUDITORIA_JSONL = 500
_CONSERVAR_LINEAS_AUDITORIA_JSONL = 400


def _rotar_jsonl_si_excede(
    destino: Path,
    max_lineas: Optional[int] = None,
    conservar_lineas: Optional[int] = None,
) -> None:
    """Acota el crecimiento de archivos JSONL conservando las últimas líneas válidas."""
    try:
        limite = _MAX_LINEAS_AUDITORIA_JSONL if max_lineas is None else int(max_lineas)
        conservar = _CONSERVAR_LINEAS_AUDITORIA_JSONL if conservar_lineas is None else int(conservar_lineas)
        if not destino.exists() or limite <= 0:
            return
        lineas = destino.read_text(encoding="utf-8", errors="replace").splitlines()
        if len(lineas) <= limite:
            return
        recorte = lineas[-max(1, min(conservar, limite)):]
        destino.write_text("\n".join(recorte) + "\n", encoding="utf-8", errors="replace")
    except Exception:
        pass


def registrar_turno_jsonl(
    mensaje_usuario: str,
    respuesta_final: str,
    evidencia: List[Dict[str, Any]],
    afirmaciones_marcadas: List[str],
    modelos_usados: Optional[List[str]] = None,
    ruta_jsonl: Optional[Path] = None,
) -> str:
    """
    Registra una línea JSONL por turno con la evidencia recolectada, los modelos utilizados
    y las afirmaciones marcadas por el verificador determinista.
    """
    destino = Path(ruta_jsonl) if ruta_jsonl is not None else _TURNOS_JSONL_PATH
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        evidencia_resumida = [
            {
                "herramienta": str(e.get("herramienta", "")),
                "argumentos": e.get("argumentos", {}) if isinstance(e.get("argumentos"), dict) else {},
                "estado": str(e.get("estado", "")),
                "origen": str(e.get("origen", "principal")),
                "ruta_spill": str(e.get("ruta_spill") or e.get("ruta_resultado") or ""),
                "longitud_resultado": len(str(e.get("resultado_completo") or e.get("resultado_crudo") or "")),
            }
            for e in (evidencia or [])
        ]
        registro = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "mensaje_usuario": str(mensaje_usuario or ""),
            "modelos_usados": list(modelos_usados or []),
            "evidencia": evidencia_resumida,
            "afirmaciones_marcadas": list(afirmaciones_marcadas or []),
            "verificado": len(afirmaciones_marcadas or []) == 0,
            "respuesta_final": str(respuesta_final or ""),
        }
        with open(destino, "a", encoding="utf-8", errors="replace") as f:
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")
        _rotar_jsonl_si_excede(destino)
        return str(destino)
    except Exception:
        return ""
