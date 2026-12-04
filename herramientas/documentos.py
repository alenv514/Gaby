# =============================================================================
# herramientas/documentos.py  —  Creación de documentos Word, Excel y PDF
# =============================================================================
import os
import json
from pathlib import Path
from typing import Dict, Any, List


def _escritorio() -> str:
    """Devuelve la ruta al Escritorio del usuario (Desktop o Escritorio)."""
    try:
        from herramientas.sistema import _obtener_carpeta_base_usuario
        return str(_obtener_carpeta_base_usuario("desktop"))
    except Exception:
        base = str(Path.home())
        for nombre in ("Desktop", "Escritorio", "OneDrive\\Escritorio", "OneDrive\\Desktop"):
            ruta = os.path.join(base, nombre)
            if os.path.isdir(ruta):
                return ruta
        return base


def _ruta_final(nombre_archivo: str, ruta_destino: str, extension: str) -> str:
    """Construye la ruta final del archivo asegurando la extensión correcta y bloqueando Path Traversal."""
    from herramientas.sistema import _es_dato_sagrado_protegido, _resolver_ruta

    raw_nombre = str(nombre_archivo or "").strip().strip('"\'')
    if not raw_nombre:
        raise ValueError("El nombre del archivo no puede estar vacío.")

    norm_nombre = raw_nombre.replace("\\", "/")
    if ".." in norm_nombre.split("/") or "/" in norm_nombre.strip("/"):
        raise ValueError(f"Nombre de archivo inválido por seguridad (Path Traversal detectado): '{nombre_archivo}'")

    nombre_seguro = Path(norm_nombre).name
    if not nombre_seguro or nombre_seguro in (".", ".."):
        raise ValueError(f"Nombre de archivo inválido: '{nombre_archivo}'")

    if _es_dato_sagrado_protegido(nombre_seguro):
        raise ValueError(f"Operación bloqueada por seguridad sobre archivo protegido: '{nombre_seguro}'")

    if not nombre_seguro.lower().endswith(extension):
        nombre_seguro += extension

    if _es_dato_sagrado_protegido(nombre_seguro):
        raise ValueError(f"Operación bloqueada por seguridad sobre archivo protegido: '{nombre_seguro}'")

    if ruta_destino and ruta_destino.strip():
        try:
            base = _resolver_ruta(ruta_destino.strip())
        except Exception:
            base = ruta_destino.strip()
    else:
        base = _escritorio()

    base_resuelta = Path(base).resolve()
    destino_resuelto = (base_resuelta / nombre_seguro).resolve()
    if not destino_resuelto.is_relative_to(base_resuelta):
        raise ValueError(f"Ruta de destino fuera de la carpeta permitida: '{nombre_archivo}'")

    os.makedirs(base_resuelta, exist_ok=True)
    return str(destino_resuelto)


# =============================================================================
# WORD (.docx)
# =============================================================================
def crear_documento_word(
    nombre_archivo: str,
    titulo: str,
    contenido: str,
    ruta_destino: str = "",
) -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Crea un archivo Word (.docx) con título y contenido.
    El contenido puede usar líneas que empiecen con '## ' para subtítulos
    y '- ' para listas. El resto se trata como párrafos normales.
    Guarda en el Escritorio por defecto.
    """
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor, Inches
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        doc = Document()

        # Estilo del documento
        style = doc.styles["Normal"]
        style.font.name = "Calibri"
        style.font.size = Pt(11)

        # Título principal
        h = doc.add_heading(titulo, level=0)
        h.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in h.runs:
            run.font.color.rgb = RGBColor(0x1F, 0x49, 0x7D)

        doc.add_paragraph()  # espacio

        # Parsear el contenido línea a línea
        for linea in contenido.splitlines():
            linea_s = linea.strip()
            if not linea_s:
                doc.add_paragraph()
                continue
            if linea_s.startswith("## "):
                doc.add_heading(linea_s[3:], level=2)
            elif linea_s.startswith("# "):
                doc.add_heading(linea_s[2:], level=1)
            elif linea_s.startswith("- ") or linea_s.startswith("* "):
                doc.add_paragraph(linea_s[2:], style="List Bullet")
            elif linea_s.startswith(tuple("0123456789")) and ". " in linea_s[:4]:
                doc.add_paragraph(linea_s, style="List Number")
            else:
                doc.add_paragraph(linea_s)

        ruta = _ruta_final(nombre_archivo, ruta_destino, ".docx")
        doc.save(ruta)
        return f"✅ Documento Word creado exitosamente:\n{ruta}"

    except ImportError:
        return "Error: Falta python-docx. Ejecuta: pip install python-docx"
    except Exception as e:
        return f"Error al crear el documento Word: {e}"


# =============================================================================
# EXCEL (.xlsx)
# =============================================================================
def crear_hoja_excel(
    nombre_archivo: str,
    nombre_hoja: str,
    encabezados: list,
    filas: list,
    ruta_destino: str = "",
) -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Crea un archivo Excel (.xlsx) con una hoja de datos.
    encabezados: lista de strings con los nombres de columna.
    filas: lista de listas (cada sublista = una fila de datos).
    Guarda en el Escritorio por defecto.
    """
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter

        # Si filas viene como string JSON, parsear
        if isinstance(filas, str):
            filas = json.loads(filas)
        if isinstance(encabezados, str):
            encabezados = json.loads(encabezados)

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = nombre_hoja or "Datos"

        # Estilo encabezados
        header_fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF", size=11, name="Calibri")
        header_alin = Alignment(horizontal="center", vertical="center", wrap_text=True)
        borde = Border(
            left=Side(style="thin"), right=Side(style="thin"),
            top=Side(style="thin"),  bottom=Side(style="thin")
        )

        for col_idx, enc in enumerate(encabezados, start=1):
            celda = ws.cell(row=1, column=col_idx, value=str(enc))
            celda.fill   = header_fill
            celda.font   = header_font
            celda.alignment = header_alin
            celda.border = borde

        # Filas de datos con colores alternos
        fill_par   = PatternFill(start_color="DCE6F1", end_color="DCE6F1", fill_type="solid")
        fill_impar = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
        data_font  = Font(name="Calibri", size=10)
        data_alin  = Alignment(vertical="center", wrap_text=True)

        for fila_idx, fila in enumerate(filas, start=2):
            fill = fill_par if fila_idx % 2 == 0 else fill_impar
            for col_idx, valor in enumerate(fila, start=1):
                celda = ws.cell(row=fila_idx, column=col_idx, value=valor)
                celda.fill      = fill
                celda.font      = data_font
                celda.alignment = data_alin
                celda.border    = borde

        # Ajustar ancho de columnas automáticamente
        for col_idx in range(1, len(encabezados) + 1):
            letra = get_column_letter(col_idx)
            max_ancho = max(
                (len(str(ws.cell(row=r, column=col_idx).value or ""))
                 for r in range(1, ws.max_row + 1)),
                default=10
            )
            ws.column_dimensions[letra].width = min(max_ancho + 4, 50)

        ws.row_dimensions[1].height = 25
        ws.freeze_panes = "A2"  # Congelar fila de encabezados

        ruta = _ruta_final(nombre_archivo, ruta_destino, ".xlsx")
        wb.save(ruta)
        return f"✅ Archivo Excel creado exitosamente:\n{ruta}"

    except ImportError:
        return "Error: Falta openpyxl. Ejecuta: pip install openpyxl"
    except Exception as e:
        return f"Error al crear el archivo Excel: {e}"


# =============================================================================
# PDF
# =============================================================================
def crear_documento_pdf(
    nombre_archivo: str,
    titulo: str,
    contenido: str,
    ruta_destino: str = "",
) -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Crea un archivo PDF con título y contenido.
    Soporta líneas con '## ' como subtítulos y '- ' como listas.
    Guarda en el Escritorio por defecto.
    """
    try:
        from fpdf import FPDF

        class GabyPDF(FPDF):
            def header(self):
                pass
            def footer(self):
                self.set_y(-12)
                self.set_font("Helvetica", "I", 8)
                self.set_text_color(150, 150, 150)
                self.cell(0, 10, f"Página {self.page_no()}", align="C")

        pdf = GabyPDF()
        pdf.set_auto_page_break(auto=True, margin=18)
        pdf.set_margins(20, 20, 20)
        pdf.add_page()

        # Título
        pdf.set_font("Helvetica", "B", 20)
        pdf.set_text_color(31, 73, 125)
        pdf.multi_cell(0, 10, titulo.encode("latin-1", "replace").decode("latin-1"), align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

        # Línea decorativa
        pdf.set_draw_color(31, 73, 125)
        pdf.set_line_width(0.8)
        pdf.line(20, pdf.get_y(), 190, pdf.get_y())
        pdf.ln(6)

        # Contenido
        for linea in contenido.splitlines():
            linea_s = linea.strip()
            if not linea_s:
                pdf.ln(4)
                continue

            pdf.set_x(pdf.l_margin)
            if linea_s.startswith("## "):
                pdf.set_font("Helvetica", "B", 13)
                pdf.set_text_color(31, 73, 125)
                pdf.ln(2)
                txt_sub = linea_s[3:].encode("latin-1", "replace").decode("latin-1")
                pdf.multi_cell(0, 7, txt_sub, new_x="LMARGIN", new_y="NEXT")
                pdf.ln(1)

            elif linea_s.startswith("# "):
                pdf.set_font("Helvetica", "B", 15)
                pdf.set_text_color(31, 73, 125)
                pdf.ln(3)
                txt_h = linea_s[2:].encode("latin-1", "replace").decode("latin-1")
                pdf.multi_cell(0, 8, txt_h, new_x="LMARGIN", new_y="NEXT")
                pdf.ln(2)

            elif linea_s.startswith("- ") or linea_s.startswith("* "):
                pdf.set_font("Helvetica", "", 10)
                pdf.set_text_color(40, 40, 40)
                txt_item = linea_s[2:].encode("latin-1", "replace").decode("latin-1")
                pdf.multi_cell(0, 6, f"  -  {txt_item}", new_x="LMARGIN", new_y="NEXT")

            else:
                pdf.set_font("Helvetica", "", 10)
                pdf.set_text_color(40, 40, 40)
                txt_linea = linea_s.encode("latin-1", "replace").decode("latin-1")
                pdf.multi_cell(0, 6, txt_linea, new_x="LMARGIN", new_y="NEXT")

        ruta = _ruta_final(nombre_archivo, ruta_destino, ".pdf")
        pdf.output(ruta)
        return f"✅ PDF creado exitosamente:\n{ruta}"

    except ImportError:
        return "Error: Falta fpdf2. Ejecuta: pip install fpdf2"
    except Exception as e:
        return f"Error al crear el PDF: {e}"


# =============================================================================
# Mapa y esquemas de herramientas
# =============================================================================
TOOLS_MAP: Dict[str, Any] = {
    "crear_documento_word": crear_documento_word,
    "crear_hoja_excel":     crear_hoja_excel,
    "crear_documento_pdf":  crear_documento_pdf,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "crear_documento_word",
            "description": (
                "[Nivel 1 — Reversible / Cotidiano] Crea un archivo Word (.docx) con el contenido que especifiques. "
                "Úsalo cuando Alen pida generar un documento Word, carta, contrato, informe, CV, etc. "
                "En 'contenido' puedes usar '## Subtítulo' para secciones, '- ítem' para listas."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_archivo": {
                        "type": "string",
                        "description": "Nombre del archivo sin extensión. Ej: 'Contrato_Arriendo', 'CV_Alen'."
                    },
                    "titulo": {
                        "type": "string",
                        "description": "Título principal del documento."
                    },
                    "contenido": {
                        "type": "string",
                        "description": (
                            "Cuerpo completo del documento. Usa '## ' al inicio de línea para subtítulos, "
                            "'- ' para listas con viñetas. El resto son párrafos normales."
                        )
                    },
                    "ruta_destino": {
                        "type": "string",
                        "description": "Ruta donde guardar. Deja vacío para guardar en el Escritorio."
                    },
                },
                "required": ["nombre_archivo", "titulo", "contenido"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "crear_hoja_excel",
            "description": (
                "[Nivel 1 — Reversible / Cotidiano] Crea un archivo Excel (.xlsx) con una tabla de datos. "
                "Úsalo cuando Alen pida una tabla, hoja de cálculo, presupuesto, lista, registro, etc."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_archivo": {
                        "type": "string",
                        "description": "Nombre del archivo sin extensión. Ej: 'Presupuesto_Julio', 'Rutina_Gym'."
                    },
                    "nombre_hoja": {
                        "type": "string",
                        "description": "Nombre de la hoja dentro del Excel. Ej: 'Datos', 'Semana 1'."
                    },
                    "encabezados": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Lista de nombres de columna. Ej: ['Ejercicio', 'Series', 'Reps', 'Peso']."
                    },
                    "filas": {
                        "type": "array",
                        "items": {"type": "array"},
                        "description": "Lista de filas. Cada fila es una lista de valores. Ej: [['Press banca', 4, 8, 80], ['Sentadilla', 4, 6, 100]]."
                    },
                    "ruta_destino": {
                        "type": "string",
                        "description": "Ruta donde guardar. Deja vacío para guardar en el Escritorio."
                    },
                },
                "required": ["nombre_archivo", "nombre_hoja", "encabezados", "filas"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "crear_documento_pdf",
            "description": (
                "[Nivel 1 — Reversible / Cotidiano] Crea un archivo PDF con el contenido que especifiques. "
                "Úsalo cuando Alen pida un PDF, documento para imprimir, reporte, guía, etc."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_archivo": {
                        "type": "string",
                        "description": "Nombre del archivo sin extensión. Ej: 'Rutina_Cientifica', 'Plan_Alimenticio'."
                    },
                    "titulo": {
                        "type": "string",
                        "description": "Título principal del PDF."
                    },
                    "contenido": {
                        "type": "string",
                        "description": (
                            "Cuerpo completo del PDF. Usa '## ' al inicio de línea para subtítulos, "
                            "'- ' para listas. El resto son párrafos normales."
                        )
                    },
                    "ruta_destino": {
                        "type": "string",
                        "description": "Ruta donde guardar. Deja vacío para guardar en el Escritorio."
                    },
                },
                "required": ["nombre_archivo", "titulo", "contenido"],
            },
        },
    },
]
