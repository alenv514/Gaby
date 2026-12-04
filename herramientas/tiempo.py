# =============================================================================
# herramientas/tiempo.py  -  Consulta de Fecha y Hora del Sistema
# =============================================================================
import datetime
from typing import Dict, Any, List


def obtener_hora_fecha() -> str:
    """[Nivel 0 — Solo lectura] Devuelve la fecha y hora actual del sistema."""
    ahora = datetime.datetime.now()
    dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    meses = [
        "enero", "febrero", "marzo", "abril", "mayo", "junio",
        "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
    ]
    dia_semana = dias[ahora.weekday()]
    hora_12 = ahora.strftime("%I:%M").lstrip("0") or "12"
    am_pm = "de la mañana" if ahora.hour < 12 else ("del mediodía" if ahora.hour == 12 else "de la tarde")
    if ahora.hour >= 20:
        am_pm = "de la noche"

    return (
        f"Son las {hora_12} {am_pm}. "
        f"Hoy es {dia_semana} {ahora.day} de {meses[ahora.month-1]} de {ahora.year}."
    )


TOOLS_MAP: Dict[str, Any] = {
    "obtener_hora_fecha": obtener_hora_fecha,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "obtener_hora_fecha",
            "description": (
                "[Nivel 0 — Solo lectura] Devuelve la hora y fecha actuales del sistema. "
                "Úsala cuando Alen pregunte qué hora es, qué día es o la fecha actual."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]
