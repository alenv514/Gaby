# =============================================================================
# tests/test_revisor_codigo.py — Pruebas de Revisora Tech Lead y Diagnóstico
# =============================================================================
import subprocess
from pathlib import Path

import pytest

import herramientas
from herramientas.revisor_codigo import (
    diagnosticar_error_codigo,
    revisar_cambios_git,
    DEFINICION_HERRAMIENTAS,
    TOOLS_MAP,
)


def _inicializar_repo_prueba(tmp_path: Path) -> Path:
    """Inicializa un repositorio Git temporal con un commit base."""
    kw = {"cwd": str(tmp_path), "capture_output": True, "text": True, "check": True}
    subprocess.run(["git", "init"], **kw)
    subprocess.run(["git", "config", "user.email", "test@gaby.local"], **kw)
    subprocess.run(["git", "config", "user.name", "Alen Test"], **kw)
    base_file = tmp_path / "app.py"
    base_file.write_text("def saludar():\n    return 'hola'\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], **kw)
    subprocess.run(["git", "commit", "-m", "chore: initial commit"], **kw)
    return base_file


def test_revisar_cambios_limpios_aprueba_y_sugiere_commit(tmp_path: Path):
    """Verifica que un cambio limpio obtiene 100/100 y sugiere mensaje Conventional Commit."""
    archivo = _inicializar_repo_prueba(tmp_path)
    archivo.write_text(
        "def saludar(nombre: str) -> str:\n    return f'Hola {nombre}'\n",
        encoding="utf-8",
    )
    reporte = revisar_cambios_git(str(tmp_path))
    assert "[APROBADO PARA COMMIT]" in reporte
    assert "100/100" in reporte
    assert 'git commit -m "feat: actualizar app"' in reporte


def test_revisar_cambios_detecta_secretos_sqli_y_breakpoints(tmp_path: Path):
    """Verifica bloqueo cuando hay API keys expuestas, SQL injection o breakpoints."""
    _inicializar_repo_prueba(tmp_path)
    archivo_peligroso = tmp_path / "servicio_pagos.py"
    archivo_peligroso.write_text(
        "api_key = 'sk-1234567890abcdef12345678'\n"
        "def buscar(uid):\n"
        "    breakpoint()\n"
        "    q = f'SELECT * FROM usuarios WHERE id = {uid}'\n"
        "    return eval(q)\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "servicio_pagos.py"], cwd=str(tmp_path), check=True)

    reporte = revisar_cambios_git(str(tmp_path))
    assert "[CAMBIOS REQUERIDOS - NO COMMITEAR]" in reporte
    assert "[BLOQUEANTE - SECRETO]" in reporte
    assert "[SEGURIDAD]" in reporte
    assert "inyección SQL" in reporte
    assert "eval()/exec()" in reporte
    assert "[CALIDAD]" in reporte
    assert "breakpoint" in reporte


def test_revisar_carpeta_sin_git(tmp_path: Path):
    """Verifica respuesta limpia cuando el directorio no tiene .git."""
    res = revisar_cambios_git(str(tmp_path))
    assert "[ERROR]" in res
    assert "No se detectó un repositorio Git" in res


def test_diagnosticar_error_codigo_extrae_linea_y_causa_raiz(tmp_path: Path):
    """Verifica que localiza el archivo y marca con >> la línea exacta del fallo."""
    script = tmp_path / "calculos.py"
    script.write_text(
        "def procesar(datos: dict):\n"
        "     factor = 2\n"
        "    total = datos['precio_inexistente'] * factor\n"
        "    return total\n",
        encoding="utf-8",
    )
    traceback_simulado = (
        f'Traceback (most recent call last):\n'
        f'  File "{script}", line 3, in procesar\n'
        f"    total = datos['precio_inexistente'] * factor\n"
        f"KeyError: 'precio_inexistente'"
    )
    diag = diagnosticar_error_codigo(traceback_simulado, str(tmp_path))
    assert "[DIAGNÓSTICO DE ERROR TÉCNICO]" in diag
    assert "KeyError" in diag
    assert ">>    3 |     total = datos['precio_inexistente'] * factor" in diag
    assert ".get(clave)" in diag


def test_diagnosticar_error_vacio():
    """Verifica manejo de entrada vacía en diagnosticar_error_codigo."""
    assert "[ERROR]" in diagnosticar_error_codigo("   ")


def test_registro_en_herramientas_init():
    """Verifica registro en HERRAMIENTAS_MAP y DEFINICION_HERRAMIENTAS."""
    assert "revisar_cambios_git" in TOOLS_MAP
    assert "diagnosticar_error_codigo" in TOOLS_MAP
    assert "revisar_cambios_git" in herramientas.HERRAMIENTAS_MAP
    assert "diagnosticar_error_codigo" in herramientas.HERRAMIENTAS_MAP
    assert "generar_grafo_archivo" in TOOLS_MAP
    assert "generar_grafo_archivo" in herramientas.HERRAMIENTAS_MAP
    nombres = [s["function"]["name"] for s in DEFINICION_HERRAMIENTAS]
    assert "revisar_cambios_git" in nombres
    assert "diagnosticar_error_codigo" in nombres
    assert "generar_grafo_archivo" in nombres

def test_generar_grafo_archivo_python(tmp_path: Path):
    """Verifica que generar_grafo_archivo extrae nodos, llamadas y genera diagrama Mermaid con nodos verdes."""
    from herramientas.revisor_codigo import generar_grafo_archivo

    script = tmp_path / "modulo_ventas.py"
    script.write_text(
        '"""Modulo de gestion de ventas y facturacion."""\n\n'
        'def calcular_descuento(monto: float) -> float:\n'
        '    """Calcula descuento."""\n'
        '    return monto * 0.1\n\n'
        'def procesar_orden(monto: float) -> float:\n'
        '    """Procesa una orden de compra."""\n'
        '    desc = calcular_descuento(monto)\n'
        '    return registrar_factura(monto - desc)\n\n'
        'def registrar_factura(final: float) -> float:\n'
        '    """Registra factura en base de datos."""\n'
        '    return final\n',
        encoding="utf-8",
    )

    res = generar_grafo_archivo(str(script))
    assert "## ── Análisis de Nodos y Grafo de Red: `modulo_ventas.py` ──" in res
    assert "Python" in res
    assert "```mermaid" in res
    assert "graph LR" in res
    assert "classDef nodoVerde fill:#98FB98" in res
    assert "procesar_orden" in res
    assert "calcular_descuento" in res
    assert "-->|invoca|" in res
    assert "### 2. Inventario y Roles de Nodos" in res


def test_generar_grafo_archivo_inexistente():
    """Verifica que devuelve error controlado ante archivo inexistente."""
    from herramientas.revisor_codigo import generar_grafo_archivo

    res = generar_grafo_archivo("archivo_completamente_falso_12345.py")
    assert "[ERROR]" in res
    assert "No se encontró el archivo" in res


def test_generar_grafo_archivo_polyglot_csharp(tmp_path: Path):
    """Verifica extraccion de nodos en C# mediante fallback poliglota."""
    from herramientas.revisor_codigo import generar_grafo_archivo

    cs_file = tmp_path / "OrderService.cs"
    cs_file.write_text(
        'public class OrderService {\n'
        '    public void ProcessOrder() {\n'
        '        ValidateOrder();\n'
        '        SaveOrder();\n'
        '    }\n'
        '    private void ValidateOrder() {}\n'
        '    private void SaveOrder() {}\n'
        '}\n',
        encoding="utf-8",
    )

    res = generar_grafo_archivo(str(cs_file))
    assert "OrderService.cs" in res
    assert "C# / .NET" in res
    assert "```mermaid" in res
    assert "OrderService" in res
    assert "ProcessOrder" in res

