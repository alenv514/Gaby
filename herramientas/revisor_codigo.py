# =============================================================================
# herramientas/revisor_codigo.py — Revisora de Código Tech Lead, RDD y Triaje
# =============================================================================
# Capacidades:
#   1. revisar_cambios_git: Code review pre-commit (secretos, SQLi, ADRs). [Nivel 0]
#   2. diagnosticar_error_codigo: Localiza línea de traceback y causa raíz. [Nivel 0]
#   3. verificar_evidencia_defecto: Ejecuta tests y emite recibo RDD. [Nivel 1]
#   4. triaje_sistemico_issues: Triaje sistémico y causa raíz (root-resolution). [Nivel 0]
# =============================================================================
import ast
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from herramientas.arquitectura import (
    _analizar_codigo_angular_ionic,
    _analizar_codigo_flutter_dart,
    _analizar_codigo_java,
    _analizar_codigo_kotlin,
    _analizar_codigo_php,
    _analizar_metricas_completas_proyecto,
    _recolectar_archivos_proyecto,
    _resolver_directorio_proyecto,
    _RUTA_ADRS,
)
from herramientas.persistencia import cargar_json_seguro

# Transporte en memoria del último recibo RDD verificado por proyecto (rdd-advisory-transport)
_ULTIMOS_RECIBOS_RDD: Dict[str, Dict[str, Any]] = {}


def obtener_ultimo_recibo_rdd(ruta_proyecto: str = ".") -> Optional[Dict[str, Any]]:
    """Devuelve el último recibo RDD emitido para el proyecto indicado (si existe)."""
    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    return _ULTIMOS_RECIBOS_RDD.get(ruta_dir.name.lower())


_PATRONES_SECRETOS: List[Tuple[str, str]] = [
    (r"sk-[a-zA-Z0-9]{16,}", "Posible API Key expuesta (formato sk-...)"),
    (r"(?i)(?:api_key|secret_key|password|passwd|auth_token|bot_token)\s*=\s*['\"][^'\"\s]{8,}['\"]", "Credencial o secreto hardcodeado en asignación directa"),
    (r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", "Llave privada criptográfica expuesta"),
]

_PATRONES_CALIDAD: List[Tuple[str, str, str]] = [
    (r"(?i)f['\"].*\b(?:SELECT|INSERT|UPDATE|DELETE)\b.*\{", "[SEGURIDAD]", "Posible inyección SQL por f-string; usa consultas parametrizadas (?, %s)."),
    (r"\b(?:eval|exec)\s*\(", "[SEGURIDAD]", "Uso de eval()/exec() detectado; riesgo de ejecución arbitraria de código."),
    (r"\b(?:breakpoint|pdb\.set_trace)\s*\(", "[CALIDAD]", "Punto de interrupción de debugging (breakpoint/pdb) olvidado."),
    (r"\bconsole\.log\s*\(", "[CALIDAD]", "console.log() de depuración detectado."),
    (r"^\s*except\s*:\s*(?:pass)?\s*$", "[CALIDAD]", "Bloque 'except:' desnudo o silencioso; captura excepciones específicas."),
    (r"\b(?:TODO|FIXME|HACK)\b", "[INFO]", "Marcador TODO/FIXME pendiente en el código nuevo."),
]

_GUIA_EXCEPCIONES: Dict[str, str] = {
    "KeyError": "Se intentó acceder a una clave inexistente en un diccionario. Usa '.get(clave)' o verifica 'if clave in dict'.",
    "AttributeError": "Se accedió a un atributo o método en un objeto que no lo posee (frecuentemente porque el objeto es 'None').",
    "TypeError": "Incompatibilidad de tipos (ej. pasar argumentos de más/menos a una función o concatenar str con int/None).",
    "IndexError": "El índice supera el tamaño de la lista o secuencia. Verifica 'len(lista)' antes de indexar.",
    "ValueError": "El tipo es correcto pero el valor contenido es inválido (ej. int('abc') o desempaquetado incompleto).",
    "ImportError": "Fallo al importar un módulo o símbolo. Revisa nombres, rutas relativas o dependencias en el venv.",
    "ModuleNotFoundError": "El paquete o módulo no existe en el entorno Python activo o falta '__init__.py'.",
    "FileNotFoundError": "La ruta de archivo no existe. Usa 'Path.exists()' o verifica el directorio de trabajo actual.",
    "ZeroDivisionError": "División para cero. Valida que el denominador sea distinto de 0 antes de dividir.",
    "sqlite3.OperationalError": "Error operativo en SQLite (tabla/columna inexistente, sintaxis SQL o base bloqueada).",
    "NullReferenceException": "Referencia nula en C#/.NET (Object reference not set). Ocurre por acceder a propiedades de un objeto no instanciado o falta de inyección en Program.cs.",
    "InvalidOperationException": "Operación inválida en .NET (frecuentemente concurrencia en DbContext de EF Core por usar la misma instancia en múltiples subprocesos o falta de 'await').",
    "DbUpdateConcurrencyException": "Conflicto de concurrencia en EF Core al persistir entidades. Requiere campo RowVersion / Timestamp o recarga de entidad.",
    "SqlException": "Error en servidor SQL (clave foránea rota, timeout o tabla inexistente). Revisa migraciones pendientes.",
    "HttpRequestException": "Fallo de comunicación HTTP cliente/servidor (Blazor/WASM o API). Revisa URL base, puerto o políticas de CORS.",
    "JsonException": "Fallo de deserialización JSON (incompatibilidad de tipos, casing o ciclos de referencia).",
    "NullPointerException": "Referencia nula en Java (NPE). Verifica inicialización de objetos, inyección de dependencias (@Autowired / constructor) o usa Optional<T>.",
    "SQLException": "Error de acceso a base de datos JDBC en Java. Verifica sintaxis SQL en PreparedStatement, parámetros '?' y credenciales de conexión.",
    "ClassNotFoundException": "Clase no encontrada en el classpath de Java. Verifica dependencias en pom.xml / build.gradle (ej. driver JDBC).",
    "PDOException": "Error de base de datos PDO en PHP. Revisa la sintaxis de la consulta preparada ($pdo->prepare), marcadores ':param' y credenciales en .env.",
    "KotlinNullPointerException": "Referencia nula en Kotlin disparada por el operador de aserción no nula '!!'. Reemplázalo por operadores seguros '?.' o Elvis '?:'.",
    "UninitializedPropertyAccessException": "Se intentó acceder a una propiedad 'lateinit' antes de ser inicializada. Usa '::propiedad.isInitialized' o inicialízala en el constructor/onCreate.",
    "ClassCastException": "Casteo inválido de tipos en tiempo de ejecución. Emplea el operador de casteo seguro 'as?' en lugar de 'as'.",
    "JobCancellationException": "La corrutina de Kotlin fue cancelada normalmente. No debe tragarse en bloques catch; propágala para respetar la concurrencia estructurada.",
    # Flutter / Dart
    "FlutterError": "Fallo de renderizado o aserción interna en Flutter (ej. RenderFlex overflowed o widget desmontado). Revisa tamaños, layouts (Expanded/Flexible) y el ciclo de vida del widget.",
    "LateInitializationError": "Se intentó leer una variable declarada con 'late' antes de asignarle un valor. Verifica el orden en initState() o usa un tipo anulable 'T?' con valor inicial.",
    "StateError": "Operación inválida sobre el estado en Flutter/Dart (frecuentemente 'setState() called after dispose()' o First element not found). Verifica 'if (mounted)' antes de setState() tras llamadas asíncronas.",
    "MissingPluginException": "No se encontró la implementación nativa del plugin en Android/iOS. Ejecuta 'flutter clean', 'flutter pub get' y reinstala la aplicación en el emulador/dispositivo.",
    "RangeError": "Índice fuera de rango en lista o colección Dart. Valida 'index < list.length' antes de acceder.",
    # Angular / Ionic
    "NullInjectorError": "Dependencia no registrada en el inyector de Angular ('No provider for Service!'). Agrega '@Injectable({ providedIn: 'root' })' o decláralo en los providers del componente standalone/módulo.",
    "ExpressionChangedAfterItHasBeenCheckedError": "Una propiedad cambió de valor después de que Angular completó la detección de cambios (NG0100). Evita mutar estado en ngAfterViewInit o usa ChangeDetectorRef / Signals.",
    "HttpErrorResponse": "Fallo de llamada HTTP en Angular HttpClient. Revisa la URL base en environment.ts, políticas de CORS en el backend o el interceptor de autenticación.",
    # Node.js
    "UnhandledPromiseRejection": "Una promesa asíncrona fue rechazada y no tiene bloque .catch() ni try/catch con await. Envuelve el controlador asíncrono con un wrapper o asyncHandler.",
    "JsonWebTokenError": "Firma o token JWT inválido en Node.js. Verifica que el secreto JWT coincida y que el header 'Authorization: Bearer <token>' esté bien formado.",
    "TokenExpiredError": "El token JWT ha expirado. Implementa refresco de token con refresh_token o solicita reautenticación al usuario.",
    "ERR_HTTP_HEADERS_SENT": "Se intentaron enviar cabeceras o respuestas HTTP más de una vez (ej. llamar a res.json() dos veces o falta de 'return res.json(...)').",
    # PostgreSQL (códigos SQLSTATE)
    "23505": "Violación de restricción única en PostgreSQL (unique_violation). Se intentó insertar un registro duplicado en una columna o clave primaria con restricción UNIQUE.",
    "23503": "Violación de clave foránea en PostgreSQL (foreign_key_violation). Se intentó insertar/actualizar un registro referenciando un ID padre inexistente, o borrar un padre con registros hijos activos.",
    "42P01": "Tabla inexistente en PostgreSQL (undefined_table). Verifica el nombre de la tabla, mayúsculas/minúsculas entre comillas o el esquema ('public.tabla' vs 'domain.tabla').",
    "40P01": "Interbloqueo detectado en PostgreSQL (deadlock_detected). Dos transacciones compiten por los mismos recursos en orden inverso. Ordena las operaciones de actualización homogéneamente.",
}


def _obtener_diff_y_archivos(ruta_dir: Path, incluir_staged: bool) -> Tuple[str, List[str]]:
    """Extrae el git diff activo (o del último commit si está limpio) y la lista de archivos."""
    kw = {"cwd": str(ruta_dir), "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": 8}
    diff_w = subprocess.run(["git", "diff"], **kw).stdout
    diff_s = subprocess.run(["git", "diff", "--cached"], **kw).stdout if incluir_staged else ""
    diff_total = (diff_s + "\n" + diff_w).strip()

    if not diff_total:
        diff_total = subprocess.run(["git", "show", "--format=", "HEAD"], **kw).stdout.strip()

    archivos = re.findall(r"^\+\+\+\s+b/(.+)$", diff_total, flags=re.MULTILINE)
    return diff_total, sorted(set(archivos))


def _analizar_lineas_agregadas(diff_text: str) -> Tuple[List[str], int]:
    """Inspecciona únicamente las líneas añadidas (+) de cada archivo en el diff."""
    hallazgos: List[str] = []
    penalizacion = 0
    archivo_actual = "desconocido"

    for linea in diff_text.splitlines():
        if linea.startswith("+++ b/"):
            archivo_actual = linea[6:].strip()
            continue
        if not linea.startswith("+") or linea.startswith("+++"):
            continue
        contenido = linea[1:]
        es_test = any(p in archivo_actual for p in ("test_", "revisor_codigo.py"))

        for pat_sec, desc_sec in _PATRONES_SECRETOS:
            if re.search(pat_sec, contenido):
                hallazgos.append(f"[BLOQUEANTE - SECRETO] ({archivo_actual}): {desc_sec}")
                penalizacion += 45

        for pat_cal, nivel, desc_cal in _PATRONES_CALIDAD:
            if re.search(pat_cal, contenido):
                if es_test and "inyección SQL" in desc_cal:
                    continue
                hallazgos.append(f"{nivel} ({archivo_actual}): {desc_cal}")
                penalizacion += 15 if nivel == "[SEGURIDAD]" else (8 if nivel == "[CALIDAD]" else 2)

    return hallazgos, penalizacion


def _sugerir_mensaje_commit(archivos: List[str]) -> str:
    """Genera una sugerencia de mensaje Conventional Commit según los archivos tocados."""
    if not archivos:
        return "chore: actualizacion menor del proyecto"
    es_test = all("test" in a.lower() for a in archivos)
    es_doc = all(a.lower().endswith(".md") for a in archivos)
    prefijo = "test" if es_test else ("docs" if es_doc else "feat")
    nombres = [Path(a).stem for a in archivos[:3]]
    extra = f" y {len(archivos) - 3} mas" if len(archivos) > 3 else ""
    return f'{prefijo}: actualizar {", ".join(nombres)}{extra}'


def revisar_cambios_git(ruta_proyecto: str = ".", incluir_staged: bool = True) -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Realiza un Code Review estilo Tech Lead sobre los cambios Git."""
    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not (ruta_dir / ".git").exists():
        return f"[ERROR] No se detectó un repositorio Git en '{ruta_dir}'."

    try:
        diff_text, archivos = _obtener_diff_y_archivos(ruta_dir, incluir_staged)
    except Exception as e:
        return f"[ERROR] No se pudo obtener el diff de Git: {e}"

    if not diff_text or not archivos:
        return f"[INFO] No hay cambios pendientes ni commits recientes para revisar en '{ruta_dir.name}'."

    hallazgos, penalizacion = _analizar_lineas_agregadas(diff_text)
    puntaje = max(0, 100 - penalizacion)
    tiene_bloqueante = any("[BLOQUEANTE" in h for h in hallazgos)
    veredicto = "[CAMBIOS REQUERIDOS - NO COMMITEAR]" if tiene_bloqueante else (
        "[APROBADO CON OBSERVACIONES]" if hallazgos else "[APROBADO PARA COMMIT]"
    )

    adrs_db = cargar_json_seguro(str(_RUTA_ADRS), {})
    adrs_proy = adrs_db.get(ruta_dir.name.lower(), [])
    recordatorio_adr = ""
    if adrs_proy:
        ult = adrs_proy[-1]
        recordatorio_adr = f"\nRecordatorio ADR Vigente ({ult['id']} - {ult['titulo']}):\n  - {ult['decision']}\n"

    lista_h = "\n".join(f"  - {h}" for h in hallazgos[:12]) if hallazgos else "  - [OK] Código limpio, sin secretos expuestos ni antipatrones detectados."
    msg_sugerido = _sugerir_mensaje_commit(archivos)

    return (
        f"[CODE REVIEW PRE-COMMIT]: {ruta_dir.name}\n"
        f"- Veredicto Tech Lead: {veredicto}\n"
        f"- Puntaje de Calidad del Cambio: {puntaje}/100\n"
        f"- Archivos inspeccionados ({len(archivos)}): {', '.join(archivos[:8])}\n\n"
        f"Hallazgos de la Revisión:\n{lista_h}\n"
        f"{recordatorio_adr}\n"
        f"Mensaje Conventional Commit Sugerido:\n"
        f"  git commit -m \"{msg_sugerido}\""
    )


def diagnosticar_error_codigo(traceback_o_error: str, ruta_proyecto: str = ".") -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Analiza un traceback, extrae la línea exacta del archivo y da la causa raíz."""
    if not traceback_o_error or not traceback_o_error.strip():
        return "[ERROR] Pega el texto del error o traceback para poder diagnosticarlo."

    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    texto = traceback_o_error.strip()

    # Referencias Python, JS/TS, C#/.NET, Kotlin, Dart/Flutter, Java y PHP
    matches_py = re.findall(r'File\s+"([^"]+\.py)",\s+line\s+(\d+)', texto)
    matches_dart = re.findall(r'(?:package:[a-zA-Z0-9_]+/|\()([a-zA-Z0-9_./\\\-]+\.dart):(\d+)', texto)
    matches_js = re.findall(r'([a-zA-Z0-9_./\\\-]+\.[jt]sx?):(\d+)', texto)
    matches_cs = re.findall(r'in\s+([a-zA-Z0-9_:./\\\-]+\.(?:cs|razor)):line\s+(\d+)', texto, flags=re.IGNORECASE)
    matches_kt = re.findall(r'\(([a-zA-Z0-9_]+\.kts?):(\d+)\)', texto)
    matches_java = re.findall(r'\(([a-zA-Z0-9_]+\.java):(\d+)\)', texto)
    matches_php = re.findall(r'in\s+([^\n]+?\.php)(?:\s+on\s+line\s+|:)(\d+)', texto, flags=re.IGNORECASE)
    ubicaciones = matches_py or matches_dart or matches_js or matches_cs or matches_kt or matches_java or matches_php

    # Identificar tipo de excepción o código de error SQL/PostgreSQL
    match_pg = re.search(r'\b(?:code\s*[:=]\s*["\']?|SQLSTATE\s*\[?|error:\s*)([0-9A-Z]{5})\b', texto)
    exc_jvm = re.search(r'(?:Exception in thread "[^"]+"\s+|Caused by:\s+)([a-zA-Z0-9_.]*(?:Error|Exception))(?::\s*(.*))?', texto)
    exc_match = re.findall(r"([a-zA-Z0-9_.]*(?:Error|Exception))\s*:\s*(.+)", texto)
    if match_pg and match_pg.group(1) in _GUIA_EXCEPCIONES:
        tipo_exc = match_pg.group(1)
        msg_exc = texto.splitlines()[-1][:150]
    elif exc_jvm:
        tipo_exc = exc_jvm.group(1).split(".")[-1]
        msg_exc = exc_jvm.group(2) or "(Sin mensaje adicional)"
    elif exc_match:
        tipo_exc, msg_exc = exc_match[-1]
        tipo_exc = tipo_exc.split(".")[-1]
    else:
        palabras_exc = [w for w in re.findall(r"\b([a-zA-Z0-9_]*(?:Error|Exception))\b", texto) if w != "Exception"]
        tipo_exc = palabras_exc[-1] if palabras_exc else "ErrorNoClasificado"
        msg_exc = texto.splitlines()[-1][:150]

    consejo = _GUIA_EXCEPCIONES.get(tipo_exc) or next((v for k, v in _GUIA_EXCEPCIONES.items() if k in tipo_exc), "Inspecciona los valores de entrada y tipos en la línea señalada.")

    contexto_codigo = "  (No se encontró ruta de archivo local en el traceback para extraer contexto)."
    if ubicaciones:
        # En Java, Kotlin y Dart el frame superior (índice 0) es donde se lanzó la excepción; en Python/JS suele ser el inferior (-1)
        archivo_str, linea_str = ubicaciones[0] if (matches_kt or matches_java or matches_dart) else ubicaciones[-1]
        num_linea = int(linea_str)
        cand = Path(archivo_str)
        if not cand.exists():
            cand = ruta_dir / archivo_str
        if not cand.exists() and (archivo_str.endswith(".java") or archivo_str.endswith(".kt") or archivo_str.endswith(".kts") or archivo_str.endswith(".dart")):
            encontrados = list(ruta_dir.rglob(Path(archivo_str).name))
            if encontrados:
                cand = encontrados[0]
        if cand.exists() and cand.is_file():
            lineas_arch = cand.read_text(encoding="utf-8", errors="replace").splitlines()
            inicio = max(1, num_linea - 4)
            fin = min(len(lineas_arch), num_linea + 4)
            frag = []
            for idx in range(inicio, fin + 1):
                pref = ">>" if idx == num_linea else "  "
                frag.append(f"  {pref} {idx:4d} | {lineas_arch[idx - 1]}")
            contexto_codigo = f"Archivo: {cand} (Línea {num_linea})\n" + "\n".join(frag)
        else:
            contexto_codigo = f"Archivo referenciado: {archivo_str} (Línea {num_linea}) [No se encontró el archivo localmente en disco]."

    return (
        f"[DIAGNÓSTICO DE ERROR TÉCNICO]\n"
        f"- Excepción detectada: {tipo_exc}\n"
        f"- Mensaje: {msg_exc.strip()}\n\n"
        f"Contexto Exacto en Código:\n{contexto_codigo}\n\n"
        f"Causa Raíz y Solución Recomendada:\n"
        f"  - {consejo}"
    )


def verificar_evidencia_defecto(
    comando_test: str = "",
    ruta_proyecto: str = ".",
    timeout_segundos: int = 60,
) -> str:
    """Nivel de riesgo: Nivel 1 (Reversible / Ejecuta pruebas). Ejecuta la suite de pruebas del proyecto y genera un
    Recibo de Evidencia (RDD Receipt) comprobable con resultado, pruebas superadas y tiempo de ejecución."""
    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not ruta_dir.exists() or not ruta_dir.is_dir():
        return f"[ERROR] No existe el directorio del proyecto: '{ruta_dir}'."

    cmd = comando_test.strip()
    if not cmd:
        # Autodetección inteligente según el stack del proyecto
        if list(ruta_dir.glob("*.sln*")) or list(ruta_dir.glob("*/*.csproj")):
            cmd = "dotnet test"
        elif (ruta_dir / "go.mod").exists() and any(ruta_dir.rglob("*_test.go")):
            cmd = "go test ./..."
        elif (ruta_dir / "Cargo.toml").exists() and any(ruta_dir.rglob("*.rs")):
            cmd = "cargo test"
        elif (ruta_dir / "pubspec.yaml").exists() and (ruta_dir / "test").is_dir():
            cmd = "flutter test"
        elif (ruta_dir / "pytest.ini").exists() or (ruta_dir / "pyproject.toml").exists() or ((ruta_dir / "tests").is_dir() and any(ruta_dir.rglob("*.py"))):
            from sys import executable
            cmd = f'"{executable}" -m pytest -v'
        elif (ruta_dir / "pom.xml").exists():
            cmd = "mvn test"
        elif (ruta_dir / "build.gradle.kts").exists():
            cmd = "./gradlew test"
        elif (ruta_dir / "build.gradle").exists():
            cmd = "gradle test"
        elif (ruta_dir / "vendor" / "bin" / "phpunit").exists() or (ruta_dir / "phpunit.xml").exists():
            cmd = "vendor/bin/phpunit"
        elif (ruta_dir / "package.json").exists():
            cmd = "npm test"
        else:
            # Pilar 4: Si el proyecto aún no tiene suite de tests, validar con verificador de sintaxis y linter
            inicio_lint = datetime.now()
            rep_lint = verificar_sintaxis_y_linter(str(ruta_dir))
            dur_lint = (datetime.now() - inicio_lint).total_seconds()
            exito_lint = "[ERROR DE SINTAXIS DETECTADO]" not in rep_lint
            estado_badge = "[PASÓ / VERIFICADO (SINTAXIS Y LINTER)]" if exito_lint else "[FALLÓ / ERROR DE SINTAXIS]"
            _ULTIMOS_RECIBOS_RDD[ruta_dir.name.lower()] = {
                "proyecto": ruta_dir.name,
                "exito": exito_lint,
                "estado": estado_badge,
                "fecha": inicio_lint.strftime("%Y-%m-%d %H:%M:%S"),
                "rama": "local",
                "commit": "linter-check",
                "comando": "verificar_sintaxis_y_linter (AST + Linter Políglota)",
                "duracion": round(dur_lint, 2),
                "evidencia": rep_lint,
            }
            return (
                f"=== RECIBO DE EVIDENCIA RDD (RECEIPT-DRIVEN DEVELOPMENT) ===\n"
                f"- Estado: {estado_badge}\n"
                f"- Proyecto: {ruta_dir.name}\n"
                f"- Modo de Verificación: Validación Estática de Sintaxis y Linter (Proyecto sin runner de tests unitarios)\n\n"
                f"{rep_lint}"
            )

    from herramientas._sistema_terminal_sensores import obtener_entorno_subproceso_limpio

    kw = {
        "cwd": str(ruta_dir),
        "shell": True,
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": max(10, min(timeout_segundos, 180)),
        "env": obtener_entorno_subproceso_limpio(),
    }

    inicio = datetime.now()
    try:
        proc = subprocess.run(cmd, **kw)
        duracion = (datetime.now() - inicio).total_seconds()
        salida_std = proc.stdout.strip()
        salida_err = proc.stderr.strip()
        salida_combinada = f"{salida_std}\n{salida_err}".strip()

        u_commit = "Sin commit"
        rama_act = "N/A"
        try:
            kw_git = {"cwd": str(ruta_dir), "capture_output": True, "text": True, "encoding": "utf-8", "timeout": 5}
            u_commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], **kw_git).stdout.strip() or "N/A"
            rama_act = subprocess.run(["git", "branch", "--show-current"], **kw_git).stdout.strip() or "N/A"
        except Exception:
            pass

        exito = (proc.returncode == 0)
        estado_badge = "[PASÓ / VERIFICADO]" if exito else "[FALLÓ / REGRESIÓN]"

        resumen_lineas = [l for l in salida_combinada.splitlines() if l.strip()]
        ultimas_lineas = "\n  ".join(resumen_lineas[-8:]) if resumen_lineas else "(Sin salida de consola)"

        # Persistir recibo para transporte RDD (rdd-advisory-transport)
        _ULTIMOS_RECIBOS_RDD[ruta_dir.name.lower()] = {
            "proyecto": ruta_dir.name,
            "exito": exito,
            "estado": estado_badge,
            "fecha": inicio.strftime("%Y-%m-%d %H:%M:%S"),
            "rama": rama_act,
            "commit": u_commit,
            "comando": cmd,
            "duracion": round(duracion, 2),
            "evidencia": ultimas_lineas,
        }

        return (
            f"=== RECIBO DE EVIDENCIA RDD (RECEIPT-DRIVEN DEVELOPMENT) ===\n"
            f"- Estado: {estado_badge}\n"
            f"- Fecha y Hora: {inicio.strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"- Proyecto: {ruta_dir.name} (Rama: {rama_act} | Commit: {u_commit})\n"
            f"- Comando ejecutado: `{cmd}`\n"
            f"- Duración: {duracion:.2f} segundos (Exit code: {proc.returncode})\n\n"
            f"Evidencia de Salida de Pruebas:\n"
            f"  {ultimas_lineas}\n\n"
            f"Dictamen Técnico:\n"
            f"  {'✓ Todos los tests pasaron exitosamente. Recibo RDD almacenado y listo para adjuntar en Commit/PR.' if exito else '✗ Se detectaron fallos en los tests. Se requiere corregir la causa raíz antes de commitear.'}"
        )

    except subprocess.TimeoutExpired:
        return f"[ERROR RDD] El comando de pruebas `{cmd}` superó el límite de {timeout_segundos} segundos sin terminar."
    except Exception as e:
        return f"[ERROR RDD] Excepción al ejecutar la verificación de evidencia: {e}"


def triaje_sistemico_issues(descripcion_issue: str, ruta_proyecto: str = ".") -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Realiza triaje sistémico de problemas (systemic-issue-triage) y resolución
    de causa raíz (issue-root-resolution), determinando si un fallo es aislado o sistémico y si altera contratos."""
    if not descripcion_issue or not descripcion_issue.strip():
        return "[ERROR] Describe el problema, bug o síntoma para realizar el triaje sistémico."

    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not ruta_dir.exists() or not ruta_dir.is_dir():
        return f"[ERROR] No existe el directorio del proyecto: '{ruta_dir}'."

    datos = _analizar_metricas_completas_proyecto(ruta_dir)
    desc_l = descripcion_issue.lower()

    patrones_sistemicos: List[str] = []
    archivos_relacionados: List[str] = []

    if not datos.get("vacio"):
        m = datos["m"]
        if any(k in desc_l for k in ("sql", "inyeccion", "injection", "consulta", "base de datos", "credencial", "password", "secreto")):
            patrones_sistemicos.extend(m.get("seguridad", []))
        if any(k in desc_l for k in ("modelo", "controlador", "acoplamiento", "capa", "repositorio", "transaccion", "script")):
            patrones_sistemicos.extend(m.get("acoplamiento_bd", []))
        if any(k in desc_l for k in ("error", "silencioso", "catch", "excepcion", "null", "falla")):
            if m.get("excepts", 0) > 0:
                patrones_sistemicos.append(f"{m['excepts']} bloques catch/except vacíos o silenciosos en el proyecto.")
        if not patrones_sistemicos:
            patrones_sistemicos = (m.get("seguridad", []) + m.get("acoplamiento_bd", []))[:6]

        palabras_clave = [w for w in re.findall(r"[a-zA-Z0-9_]{4,}", desc_l) if w not in ("error", "falla", "problema", "cuando", "proyecto", "sistema", "tiene")]
        for _, rel_path, _, _ in datos.get("archivos_codigo", []):
            if any(pk in rel_path.lower() for pk in palabras_clave):
                archivos_relacionados.append(rel_path)

    es_sistemico = len(patrones_sistemicos) >= 2
    clasificacion = (
        "SISTÉMICO / ARQUITECTÓNICO (El patrón se repite en múltiples módulos)"
        if es_sistemico else
        "AISLADO / LOCALIZADO (Acotado a un módulo o flujo específico)"
    )

    requiere_autorizacion = any(
        k in desc_l for k in (
            "esquema", "migracion", "tabla", "columna", "contrato", "api", "firma",
            "tipo", "breaking", "eliminar", "renombrar", "rol", "permiso", "autenticacion"
        )
    ) or es_sistemico

    gate_humano = (
        "[REQUIERE AUTORIZACIÓN HUMANA] — La resolución modifica contratos, esquemas de datos o múltiples módulos arquitectónicos. Confirmar diseño con Alen antes de editar."
        if requiere_autorizacion else
        "[AUTORIZACIÓN ESTÁNDAR] — Corrección localizada sin ruptura de contratos públicos."
    )

    lista_patrones = "\n".join(f"  - {p}" for p in patrones_sistemicos[:8]) if patrones_sistemicos else "  - No se detectaron repeticiones masivas del antipatrón en el resto del árbol."
    lista_archivos = ", ".join(archivos_relacionados[:6]) if archivos_relacionados else "Inspeccionar módulo reportado"

    return (
        f"[TRIAJE SISTÉMICO Y RESOLUCIÓN DE CAUSA RAÍZ]: {ruta_dir.name}\n"
        f"- Problema analizado: {descripcion_issue.strip()}\n"
        f"- Clasificación de Alcance: {clasificacion}\n"
        f"- Compuerta de Gobernanza (issue-root-resolution): {gate_humano}\n"
        f"- Archivos candidatos vinculados: {lista_archivos}\n\n"
        f"Evidencia Sistémica en el Repositorio:\n{lista_patrones}\n\n"
        f"Protocolo de Resolución de Causa Raíz Recomendado:\n"
        f"  1. Aislar en rama: `preparar_rama_trabajo('fix/causa-raiz')`.\n"
        f"  2. Reproducir con test automatizado antes de parchear.\n"
        f"  3. Corregir el patrón de fondo en los módulos afectados (no solo el síntoma superficial).\n"
        f"  4. Emitir recibo de evidencia: `verificar_evidencia_defecto()`.\n"
        f"  5. Registrar unidad atómica: `commitear_unidad_trabajo(...)`."
    )




def _verificar_balance_estructural(texto: str, rel_path: str) -> Optional[str]:
    """Verifica el balance de llaves {}, paréntesis () y corchetes [] ignorando comentarios y cadenas."""
    # Eliminar comentarios de bloque y de línea y literales de cadena simples/dobles
    limpio = re.sub(r"/\*[\s\S]*?\*/|//[^\n]*|#[^\n]*", "", texto)
    limpio = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', limpio)

    pares = {"}": "{", ")": "(", "]": "["}
    apertura = set(pares.values())
    pila: List[Tuple[str, int]] = []

    for num_linea, linea in enumerate(limpio.splitlines(), 1):
        for ch in linea:
            if ch in apertura:
                pila.append((ch, num_linea))
            elif ch in pares:
                if not pila or pila[-1][0] != pares[ch]:
                    return f"{rel_path}:{num_linea} (Error de sintaxis: cierre inesperado '{ch}' sin apertura correspondiente)"
                pila.pop()

    if pila:
        simbolo, lin = pila[-1]
        return f"{rel_path}:{lin} (Error de sintaxis: '{simbolo}' abierto en línea {lin} nunca se cerró)"
    return None


def verificar_sintaxis_y_linter(ruta_proyecto: str = ".", archivo_especifico: str = "") -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura / Validación en bucle). Verifica en <1s la sintaxis y reglas de linter
    estático en proyectos Python, PHP, Java, C#/.NET y TypeScript/JS (Pilar 4: Validación en Bucle)."""
    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not ruta_dir.exists():
        return f"[ERROR] No existe la ruta indicada: '{ruta_dir}'."

    archivos_a_validar: List[Tuple[Path, str, str]] = []
    if archivo_especifico and archivo_especifico.strip():
        cand = Path(archivo_especifico.strip())
        if not cand.exists():
            cand = ruta_dir / archivo_especifico.strip()
        if not cand.exists() or not cand.is_file():
            return f"[ERROR] No se encontró el archivo a validar: '{archivo_especifico}'."
        rel = cand.name if not cand.is_relative_to(ruta_dir) else str(cand.relative_to(ruta_dir)).replace("\\", "/")
        archivos_a_validar.append((cand, rel, cand.suffix.lower()))
    else:
        recolectados, _, _ = _recolectar_archivos_proyecto(ruta_dir)
        for full_p, rel_p, _, ext in recolectados:
            archivos_a_validar.append((full_p, rel_p, ext))

    if not archivos_a_validar:
        return f"[INFO] No se encontraron archivos de código fuente para validar en '{ruta_dir.name}'."

    errores_sintaxis: List[str] = []
    alertas_linter: List[str] = []

    for full_p, rel_p, ext in archivos_a_validar:
        try:
            contenido = full_p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        # 1. Validación de Sintaxis
        if ext == ".py":
            try:
                ast.parse(contenido, filename=rel_p)
            except SyntaxError as e:
                errores_sintaxis.append(f"{rel_p}:{e.lineno} (SyntaxError Python: {e.msg})")
        elif ext in (".php", ".phtml", ".java", ".cs", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".kt", ".kts", ".swift", ".dart", ".cpp", ".c", ".scala"):
            err_bal = _verificar_balance_estructural(contenido, rel_p)
            if err_bal:
                errores_sintaxis.append(err_bal)

        # 2. Reglas de Linter Estático Políglota
        if ext in (".php", ".phtml"):
            info_p = _analizar_codigo_php(full_p, rel_p)
            alertas_linter.extend(info_p["seguridad"])
        elif ext == ".java":
            info_j = _analizar_codigo_java(full_p, rel_p)
            alertas_linter.extend(info_j["seguridad"])
        elif ext in (".kt", ".kts"):
            info_k = _analizar_codigo_kotlin(full_p, rel_p)
            alertas_linter.extend(info_k["seguridad"])
            alertas_linter.extend(info_k["alertas_antipatron"])
        elif ext == ".dart":
            info_dart = _analizar_codigo_flutter_dart(full_p, rel_p)
            alertas_linter.extend(info_dart["seguridad"])
            alertas_linter.extend(info_dart["alertas_antipatron"])
        elif ext in (".ts", ".tsx", ".js") and ("@Component" in contenido or (ruta_dir / "angular.json").exists() or (ruta_dir / "ionic.config.json").exists()):
            info_ng = _analizar_codigo_angular_ionic(full_p, rel_p)
            alertas_linter.extend(info_ng["seguridad"])
            alertas_linter.extend(info_ng["alertas_antipatron"])
        elif ext == ".go":
            if re.search(r"^\s*_\s*=\s*[\w.]+\(", contenido, re.MULTILINE):
                alertas_linter.append(f"{rel_p} (Error de Go ignorado silenciosamente con `_ = fn()`; manejar error explícitamente)")
            if re.search(r'fmt\.Sprintf\s*\(\s*["`]\s*(?:SELECT|INSERT|UPDATE|DELETE)\b', contenido, re.IGNORECASE):
                alertas_linter.append(f"{rel_p} (Riesgo SQL Injection en Go por `fmt.Sprintf` en consulta SQL; usar placeholders `$1`/`?`)")

        for pat_sec, desc_sec in _PATRONES_SECRETOS:
            if re.search(pat_sec, contenido):
                alertas_linter.append(f"{rel_p} ({desc_sec})")

    exito = len(errores_sintaxis) == 0
    badge = "[SINTAXIS Y LINTER OK]" if (exito and not alertas_linter) else (
        "[SINTAXIS OK CON OBSERVACIONES DE LINTER]" if exito else "[ERROR DE SINTAXIS DETECTADO]"
    )

    bloque_err = "\n".join(f"  - ✗ {e}" for e in errores_sintaxis[:10]) if errores_sintaxis else "  - ✓ Cero errores de sintaxis en los archivos inspeccionados."
    bloque_lint = "\n".join(f"  - ⚠️ {a}" for a in alertas_linter[:8]) if alertas_linter else "  - ✓ Cero vulnerabilidades críticas de linter."

    return (
        f"[VALIDACIÓN EN BUCLE — SINTAXIS Y LINTER ESTÁTICO]: {ruta_dir.name}\n"
        f"- Estado: {badge}\n"
        f"- Archivos verificados: {len(archivos_a_validar)}\n\n"
        f"Comprobación de Sintaxis (AST / Balance Estructural):\n{bloque_err}\n\n"
        f"Hallazgos de Linter y Seguridad:\n{bloque_lint}"
    )




def _analizar_grafo_codigo(ruta: Path, max_nodos: int = 25) -> Dict[str, Any]:
    """Analiza la estructura interna de un archivo de código y extrae sus nodos (clases, funciones, llamadas)."""
    try:
        contenido = ruta.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"error": f"No se pudo leer el archivo '{ruta}': {e}"}

    ext = ruta.suffix.lower()
    lineas = contenido.splitlines()
    total_lineas = len(lineas)

    nodos: Dict[str, Dict[str, Any]] = {}
    clase_miembros: Dict[str, List[str]] = {}
    doc_modulo = ""
    lenguajes_map = {
        ".py": "Python",
        ".ts": "TypeScript",
        ".tsx": "TypeScript (React)",
        ".js": "JavaScript",
        ".jsx": "JavaScript (React)",
        ".cs": "C# / .NET",
        ".java": "Java",
        ".kt": "Kotlin",
        ".kts": "Kotlin Script",
        ".php": "PHP",
        ".dart": "Dart / Flutter",
        ".go": "Go",
        ".cpp": "C++",
        ".c": "C",
    }
    lenguaje = lenguajes_map.get(ext, "Código Fuente")

    if ext == ".py":
        try:
            arbol = ast.parse(contenido)
            doc_modulo = ast.get_docstring(arbol) or ""
            for item in arbol.body:
                if isinstance(item, ast.ClassDef):
                    c_name = item.name
                    doc_c = ast.get_docstring(item) or ""
                    nodos[c_name] = {
                        "tipo": "clase",
                        "nombre": c_name,
                        "linea": item.lineno,
                        "doc": doc_c.split("\n")[0] if doc_c else f"Clase {c_name}",
                        "llamadas": set(),
                        "invocado_por": set(),
                    }
                    clase_miembros[c_name] = []
                    for sub in item.body:
                        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            m_id = f"{c_name}.{sub.name}"
                            doc_m = ast.get_docstring(sub) or ""
                            nodos[m_id] = {
                                "tipo": "metodo",
                                "nombre": sub.name,
                                "calificado": m_id,
                                "clase": c_name,
                                "linea": sub.lineno,
                                "doc": doc_m.split("\n")[0] if doc_m else f"Método {sub.name}",
                                "llamadas": set(),
                                "invocado_por": set(),
                                "_ast": sub,
                            }
                            clase_miembros[c_name].append(m_id)
                elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    f_name = item.name
                    doc_f = ast.get_docstring(item) or ""
                    nodos[f_name] = {
                        "tipo": "funcion",
                        "nombre": f_name,
                        "calificado": f_name,
                        "linea": item.lineno,
                        "doc": doc_f.split("\n")[0] if doc_f else f"Función {f_name}",
                        "llamadas": set(),
                        "invocado_por": set(),
                        "_ast": item,
                    }

            nombres_conocidos = set(nodos.keys())
            nombres_cortos: Dict[str, List[str]] = {}
            for n in nombres_conocidos:
                corto = n.split(".")[-1]
                nombres_cortos.setdefault(corto, []).append(n)

            for nid, ndata in list(nodos.items()):
                ast_fn = ndata.get("_ast")
                if not ast_fn:
                    continue
                for sub in ast.walk(ast_fn):
                    if isinstance(sub, ast.Call):
                        if isinstance(sub.func, ast.Name):
                            callee = sub.func.id
                            if callee in nombres_conocidos and callee != nid:
                                ndata["llamadas"].add(callee)
                                nodos[callee]["invocado_por"].add(nid)
                            elif callee in nombres_cortos:
                                for cand in nombres_cortos[callee]:
                                    if cand != nid:
                                        ndata["llamadas"].add(cand)
                                        nodos[cand]["invocado_por"].add(nid)
                        elif isinstance(sub.func, ast.Attribute):
                            attr = sub.func.attr
                            clase_p = ndata.get("clase")
                            if clase_p and f"{clase_p}.{attr}" in nombres_conocidos:
                                target = f"{clase_p}.{attr}"
                                if target != nid:
                                    ndata["llamadas"].add(target)
                                    nodos[target]["invocado_por"].add(nid)
                            elif attr in nombres_cortos:
                                for cand in nombres_cortos[attr]:
                                    if cand != nid:
                                        ndata["llamadas"].add(cand)
                                        nodos[cand]["invocado_por"].add(nid)

            for d in nodos.values():
                d.pop("_ast", None)
        except Exception:
            pass  # Fallback a regex si hay error de sintaxis

    # Fallback políglota para TS, JS, C#, Java, Kotlin, PHP o Python sin AST
    if not nodos:
        rx_class = re.compile(r"^\s*(?:export\s+)?(?:public\s+|private\s+|protected\s+|abstract\s+)*class\s+([A-Za-z0-9_]+)", re.MULTILINE)
        rx_fn = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:public\s+|private\s+|protected\s+|static\s+|override\s+)*(?:def|function|fun|void|string|int|bool|Task(?:<.*?>)?)\s+([A-Za-z0-9_]+)\s*\(", re.MULTILINE)
        
        for m in rx_class.finditer(contenido):
            c_name = m.group(1)
            nodos[c_name] = {
                "tipo": "clase",
                "nombre": c_name,
                "calificado": c_name,
                "linea": contenido[:m.start()].count("\n") + 1,
                "doc": f"Clase {c_name}",
                "llamadas": set(),
                "invocado_por": set(),
            }
        for m in rx_fn.finditer(contenido):
            f_name = m.group(1)
            if f_name in ("if", "for", "while", "switch", "catch", "using", "return"):
                continue
            nodos[f_name] = {
                "tipo": "funcion",
                "nombre": f_name,
                "calificado": f_name,
                "linea": contenido[:m.start()].count("\n") + 1,
                "doc": f"Función / Método {f_name}",
                "llamadas": set(),
                "invocado_por": set(),
            }
        # Conexiones aproximadas entre funciones por aparición en el cuerpo
        for nid, ndata in nodos.items():
            for other_id in nodos:
                if nid != other_id and re.search(r"\b" + re.escape(other_id) + r"\s*\(", contenido):
                    ndata["llamadas"].add(other_id)
                    nodos[other_id]["invocado_por"].add(nid)

    return {
        "ruta": str(ruta),
        "nombre_archivo": ruta.name,
        "lenguaje": lenguaje,
        "total_lineas": total_lineas,
        "doc_modulo": doc_modulo,
        "nodos": nodos,
        "clase_miembros": clase_miembros,
    }


def _construir_reporte_grafo(info: Dict[str, Any], max_nodos: int = 25) -> str:
    """Genera el reporte ejecutivo con diagrama Mermaid de red y tabla de nodos."""
    if "error" in info:
        return f"[ERROR] {info['error']}"

    nodos = info["nodos"]
    if not nodos:
        return f"[INFO] No se identificaron nodos estructurados (funciones o clases) en '{info['nombre_archivo']}'."

    # Calcular grado de conectividad para cada nodo (in + out)
    for nid, d in nodos.items():
        d["grado"] = len(d.get("llamadas", [])) + len(d.get("invocado_por", []))

    # Ordenar priorizando mayor conectividad y limitar a max_nodos
    nodos_ordenados = sorted(nodos.items(), key=lambda x: (x[1]["grado"], x[1]["tipo"] != "clase"), reverse=True)
    nodos_visibles = dict(nodos_ordenados[:max_nodos])
    ids_visibles = set(nodos_visibles.keys())

    # Hotspots: nodos con grado >= 2 (los más conectados)
    hotspots = [nid for nid, d in sorted(nodos_visibles.items(), key=lambda x: x[1]["grado"], reverse=True) if d["grado"] >= 2][:4]

    sanear_id = lambda s: re.sub(r"[^A-Za-z0-9_]", "_", s).strip("_")

    lineas_mermaid: List[str] = [
        "```mermaid",
        "graph LR",
        "    %% Estilos de Nodos (Cápsulas verdes estilo red de conexiones)",
        "    classDef nodoVerde fill:#98FB98,stroke:#2E8B57,stroke-width:2px,color:#000;",
        "    classDef nodoHotspot fill:#90EE90,stroke:#006400,stroke-width:3.5px,color:#000;",
        "    classDef nodoClase fill:#E6E6FA,stroke:#4B0082,stroke-width:2px,color:#000;",
    ]

    clases_renderizadas = set()
    for c_name, miembros in info["clase_miembros"].items():
        miembros_en_visibles = [m for m in miembros if m in ids_visibles]
        if miembros_en_visibles or c_name in ids_visibles:
            c_safe = sanear_id(c_name)
            lineas_mermaid.append(f'    subgraph SG_{c_safe} ["Clase {c_name}"]')
            for m in miembros_en_visibles:
                m_safe = sanear_id(m)
                m_label = nodos[m]["nombre"].replace('"', "'")
                cls_tag = ":::nodoHotspot" if m in hotspots else ":::nodoVerde"
                lineas_mermaid.append(f'        {m_safe}(["{m_label}()"]){cls_tag}')
            lineas_mermaid.append("    end")
            clases_renderizadas.add(c_name)

    for nid, d in nodos_visibles.items():
        if d.get("clase") and d["clase"] in clases_renderizadas:
            continue
        if d["tipo"] == "clase" and nid in clases_renderizadas:
            continue
        n_safe = sanear_id(nid)
        label = d["nombre"].replace('"', "'") + ("()" if d["tipo"] != "clase" else "")
        if d["tipo"] == "clase":
            lineas_mermaid.append(f'    {n_safe}["{label}"]:::nodoClase')
        elif nid in hotspots:
            lineas_mermaid.append(f'    {n_safe}(["{label}"]):::nodoHotspot')
        else:
            lineas_mermaid.append(f'    {n_safe}(["{label}"]):::nodoVerde')

    enlaces_agregados = set()
    for nid, d in nodos_visibles.items():
        u = sanear_id(nid)
        for dest in d.get("llamadas", []):
            if dest in ids_visibles:
                v = sanear_id(dest)
                par = (u, v)
                if par not in enlaces_agregados:
                    enlaces_agregados.add(par)
                    if nid in hotspots and dest in hotspots:
                        lineas_mermaid.append(f"    {u} ==>|invoca| {v}")
                    else:
                        lineas_mermaid.append(f"    {u} -->|invoca| {v}")

    lineas_mermaid.append("```")

    filas_tabla: List[str] = [
        "| Nodo | Tipo | Línea | Conexiones (Grado) | Rol / Responsabilidad |",
        "| :--- | :--- | :---: | :---: | :--- |",
    ]
    for nid, d in nodos_visibles.items():
        nombre_display = f"`{d['nombre']}()`" if d["tipo"] != "clase" else f"**`{d['nombre']}`**"
        es_hot = " 🔥 *(Hotspot)*" if nid in hotspots else ""
        doc_corta = d["doc"][:65].replace("|", "/")
        filas_tabla.append(
            f"| {nombre_display}{es_hot} | {d['tipo'].capitalize()} | L{d['linea']} | {d['grado']} ({len(d['llamadas'])} out, {len(d['invocado_por'])} in) | {doc_corta} |"
        )

    resumen_proposito = info["doc_modulo"].strip().split("\n")[0] if info["doc_modulo"] else f"Módulo de {info['lenguaje']} que implementa {len(nodos)} componentes estructurales."

    partes = [
        f"## ── Análisis de Nodos y Grafo de Red: `{info['nombre_archivo']}` ──",
        f"- **Lenguaje:** {info['lenguaje']} | **Líneas:** {info['total_lineas']} | **Nodos Analizados:** {len(nodos_visibles)}",
        f"- **Propósito:** {resumen_proposito}",
        "",
        "### 1. Grafo Visual de Nodos y Conexiones (Mermaid)",
        "\n".join(lineas_mermaid),
        "",
        "### 2. Inventario y Roles de Nodos",
        "\n".join(filas_tabla),
    ]

    if hotspots:
        nombres_hot = ", ".join(f"`{nodos[h]['nombre']}`" for h in hotspots)
        partes.extend([
            "",
            "### 3. Puntos Neurálgicos (*Hotspots*)",
            f"> 💡 **Nodos de mayor convergencia:** {nombres_hot}. "
            "Estos nodos concentran la mayor cantidad de llamadas e invocaciones en el archivo; "
            "cualquier cambio sobre ellos tiene mayor impacto en el resto del flujo."
        ])

    return "\n".join(partes)


def generar_grafo_archivo(ruta_archivo: str, max_nodos: int = 25) -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura).
    Analiza un archivo de código fuente (Python, TypeScript, JavaScript, C#, Java, Kotlin, PHP),
    explica qué hace, desglosa sus nodos clave (clases, funciones, métodos y dependencias)
    y genera un diagrama de grafo visual tipo red en Mermaid con nodos tipo cápsula y conexiones de llamadas."""
    if not ruta_archivo or not ruta_archivo.strip():
        return "[ERROR] Debes indicar la ruta o nombre del archivo a analizar."

    nombre_limpio = ruta_archivo.strip().strip('"').strip("'")
    ruta_p = Path(nombre_limpio)

    if not ruta_p.exists() or not ruta_p.is_file():
        candidatos = [
            Path(".") / ruta_p,
            Path.home() / "Desktop" / ruta_p,
            Path.home() / "Desktop" / ruta_p.name,
        ]
        # Búsqueda rápida por nombre en workspace actual
        for match in Path(".").rglob(ruta_p.name):
            if match.is_file():
                candidatos.append(match)
                break
        
        encontrado = None
        for c in candidatos:
            if c.exists() and c.is_file():
                encontrado = c
                break
        if encontrado:
            ruta_p = encontrado
        else:
            return f"[ERROR] No se encontró el archivo '{ruta_archivo}'. Verifica la ruta."

    info = _analizar_grafo_codigo(ruta_p, max_nodos=max_nodos)
    return _construir_reporte_grafo(info, max_nodos=max_nodos)


TOOLS_MAP: Dict[str, Any] = {
    "revisar_cambios_git": revisar_cambios_git,
    "diagnosticar_error_codigo": diagnosticar_error_codigo,
    "verificar_evidencia_defecto": verificar_evidencia_defecto,
    "triaje_sistemico_issues": triaje_sistemico_issues,
    "verificar_sintaxis_y_linter": verificar_sintaxis_y_linter,
    "generar_grafo_archivo": generar_grafo_archivo,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "revisar_cambios_git",
            "description": "Nivel 0 (Solo lectura). Realiza un Code Review estilo Tech Lead sobre los cambios actuales en Git (detecta secretos expuestos, inyección SQL, breakpoints olvidados, coherencia con ADRs y sugiere el mensaje de commit).",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta_proyecto": {"type": "string", "description": "Ruta o nombre del proyecto (por defecto '.')."},
                    "incluir_staged": {"type": "boolean", "description": "Si incluye archivos en staging (por defecto true)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "diagnosticar_error_codigo",
            "description": "Nivel 0 (Solo lectura). Diagnostica un error o traceback de consola (Python, TypeScript, C#/.NET, Java o PHP), localiza el archivo y la línea exacta del fallo en el disco y explica la causa raíz y su solución.",
            "parameters": {
                "type": "object",
                "properties": {
                    "traceback_o_error": {"type": "string", "description": "Texto completo del traceback o mensaje de error."},
                    "ruta_proyecto": {"type": "string", "description": "Ruta del proyecto donde ocurrió el error (por defecto '.')."},
                },
                "required": ["traceback_o_error"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verificar_evidencia_defecto",
            "description": "Nivel 1 (Reversible / Ejecuta pruebas). Ejecuta la suite de pruebas del proyecto (dotnet test, pytest, mvn test, phpunit, npm test) y emite un Recibo de Evidencia RDD (Receipt-Driven Development) comprobable que queda almacenado para adjuntarse en PRs.",
            "parameters": {
                "type": "object",
                "properties": {
                    "comando_test": {"type": "string", "description": "Comando exacto de pruebas a ejecutar (opcional; si se omite, se autodetecta por el stack)."},
                    "ruta_proyecto": {"type": "string", "description": "Ruta del proyecto (por defecto '.')."},
                    "timeout_segundos": {"type": "integer", "description": "Tiempo límite de espera en segundos (por defecto 60)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "triaje_sistemico_issues",
            "description": "Nivel 0 (Solo lectura). Realiza triaje sistémico de problemas (systemic-issue-triage) y análisis de causa raíz (issue-root-resolution), determinando si un bug es aislado o un patrón sistémico repetido en el repositorio y si requiere autorización humana por cambio de contratos.",
            "parameters": {
                "type": "object",
                "properties": {
                    "descripcion_issue": {"type": "string", "description": "Descripción del bug, defecto o problema arquitectónico a evaluar."},
                    "ruta_proyecto": {"type": "string", "description": "Ruta del proyecto a inspeccionar (por defecto '.')."},
                },
                "required": ["descripcion_issue"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verificar_sintaxis_y_linter",
            "description": "Nivel 0 (Solo lectura / Validación en bucle). Verifica en menos de 1 segundo que los archivos del proyecto (Python, PHP, Java, C#, TypeScript/JS) no tengan errores de sintaxis ni antipatrones de seguridad antes de dar por cerrado un cambio.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta_proyecto": {"type": "string", "description": "Ruta del proyecto a validar (por defecto '.')."},
                    "archivo_especifico": {"type": "string", "description": "Ruta relativa o nombre de un archivo específico si solo se desea validar ese archivo (opcional)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generar_grafo_archivo",
            "description": "Nivel 0 (Solo lectura). Analiza un archivo de código fuente (Python, TypeScript, JavaScript, C#, Java, Kotlin, PHP), explica qué hace, desglosa sus nodos clave (clases, funciones, métodos) y genera un diagrama de grafo visual tipo red en Mermaid con nodos tipo cápsula y conexiones de llamadas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta_archivo": {"type": "string", "description": "Ruta o nombre del archivo de código a inspeccionar."},
                    "max_nodos": {"type": "integer", "description": "Límite máximo de nodos a incluir en el grafo visual (por defecto 25)."},
                },
                "required": ["ruta_archivo"],
            },
        },
    },
]
