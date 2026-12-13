"""Exportación a Excel (.xlsx) de las cuentas por cobrar.

Arma un libro con dos hojas:
- "Cuentas por cobrar": encabezado, resumen de montos, tabla con filtros,
  colores por estado y fila de totales.
- "Pagos recibidos": cada pago registrado de los eventos exportados.
"""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, PatternFill, Side
from openpyxl.styles import Font as _Font
from openpyxl.utils import get_column_letter

from . import cobros

# Colores del panel de administración
VERDE_OSCURO = "202E25"
VERDE = "305741"
VERDE_CLARO = "DCE8D2"
FONDO_SUAVE = "F3F4EE"
CEBRA = "F8F9F4"
GRIS_TEXTO = "5D675A"
BORDE = "DDE1D6"
BLANCO = "FFFFFF"

ESTILO_ESTADO = {
    cobros.VENCIDO: ("FAE9DF", "8A4030"),
    cobros.POR_VENCER: ("FBF1D2", "6E5200"),
    cobros.PENDIENTE: ("E8E8E3", "4A4A45"),
}

def Font(**kwargs):
    """Todas las celdas en Calibri, para que se vea igual en Excel y LibreOffice."""
    kwargs.setdefault("name", "Calibri")
    return _Font(**kwargs)


FORMATO_PESOS = '"$"#,##0'
FORMATO_FECHA = "DD-MM-YYYY"
FORMATO_DIAS = '0;-0;"—"'
FORMATO_PORCENTAJE = "0%"

linea = Side(style="thin", color=BORDE)
BORDE_CELDA = Border(left=linea, right=linea, top=linea, bottom=linea)

COLUMNAS_CUENTAS = [
    # (título, ancho)
    ("N°", 6),
    ("Cliente", 28),
    ("Tipo de cliente", 15),
    ("Evento", 32),
    ("Fecha evento", 14),
    ("Vence el", 14),
    ("Total", 15),
    ("Pagado", 15),
    ("Saldo", 15),
    ("% pagado", 11),
    ("Días de atraso", 14),
    ("Estado", 14),
]

COLUMNAS_PAGOS = [
    ("Fecha pago", 14),
    ("Evento", 32),
    ("Cliente", 28),
    ("Tipo", 12),
    ("Medio de pago", 16),
    ("Monto", 15),
    ("Registrado por", 22),
]


# Un texto que empieza con estos caracteres Excel lo interpreta como fórmula.
INICIO_FORMULA = ("=", "+", "-", "@")


def _texto_seguro(celda):
    """Si la celda tiene texto escrito por un usuario (nombre de cliente o
    evento) que empieza como fórmula, lo deja como texto y no como fórmula."""
    if isinstance(celda.value, str) and celda.value.startswith(INICIO_FORMULA):
        celda.data_type = "s"


def _relleno(color):
    return PatternFill("solid", start_color=color, end_color=color)


def _titulo(hoja, texto, subtitulo, ultima_columna):
    hoja.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ultima_columna)
    celda = hoja.cell(row=1, column=1, value=texto)
    celda.font = Font(size=16, bold=True, color=BLANCO)
    celda.alignment = Alignment(vertical="center", indent=1)
    for col in range(1, ultima_columna + 1):
        hoja.cell(row=1, column=col).fill = _relleno(VERDE_OSCURO)
    hoja.row_dimensions[1].height = 32

    hoja.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ultima_columna)
    celda = hoja.cell(row=2, column=1, value=subtitulo)
    celda.font = Font(size=10, italic=True, color=GRIS_TEXTO)
    celda.alignment = Alignment(vertical="center", indent=1)
    hoja.row_dimensions[2].height = 20


def _encabezado_tabla(hoja, fila, columnas):
    for col, (titulo, ancho) in enumerate(columnas, start=1):
        celda = hoja.cell(row=fila, column=col, value=titulo)
        celda.font = Font(bold=True, color=BLANCO)
        celda.fill = _relleno(VERDE)
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        celda.border = BORDE_CELDA
        hoja.column_dimensions[get_column_letter(col)].width = ancho
    hoja.row_dimensions[fila].height = 30


def _resumen(hoja, fila, cuentas):
    """Bloque de tarjetas: etiqueta arriba, monto abajo, dos columnas cada una."""
    vencidas = [c for c in cuentas if c.estado == cobros.VENCIDO]
    por_vencer = [c for c in cuentas if c.estado == cobros.POR_VENCER]
    pendientes = [c for c in cuentas if c.estado == cobros.PENDIENTE]
    tarjetas = [
        ("Total por cobrar", sum(c.saldo for c in cuentas), f"{len(cuentas)} eventos", "253A2E"),
        ("Vencido", sum(c.saldo for c in vencidas), f"{len(vencidas)} eventos", "994D3C"),
        ("Por vencer", sum(c.saldo for c in por_vencer), f"{len(por_vencer)} eventos", "6E5200"),
        ("Pendiente", sum(c.saldo for c in pendientes), f"{len(pendientes)} eventos", "4A4A45"),
    ]
    col = 2
    for etiqueta, monto, detalle, color in tarjetas:
        for f, valor, fuente, formato in (
            (fila, etiqueta, Font(size=10, bold=True, color=GRIS_TEXTO), None),
            (fila + 1, monto, Font(size=15, bold=True, color=color), FORMATO_PESOS),
            (fila + 2, detalle, Font(size=9, color=GRIS_TEXTO), None),
        ):
            hoja.merge_cells(start_row=f, start_column=col, end_row=f, end_column=col + 1)
            celda = hoja.cell(row=f, column=col, value=valor)
            celda.font = fuente
            celda.alignment = Alignment(horizontal="left", vertical="center", indent=1)
            if formato:
                celda.number_format = formato
            for c in (col, col + 1):
                hoja.cell(row=f, column=c).fill = _relleno(FONDO_SUAVE)
        col += 3  # dos columnas de tarjeta + una de separación
    hoja.row_dimensions[fila + 1].height = 24


def _hoja_cuentas(hoja, cuentas, hoy, nombre_filtro):
    ultima = len(COLUMNAS_CUENTAS)
    _titulo(
        hoja,
        "GoodTimes · Cuentas por cobrar",
        f"Generado el {hoy:%d-%m-%Y} · Filtro: {nombre_filtro} · {len(cuentas)} eventos con saldo",
        ultima,
    )
    _resumen(hoja, 4, cuentas)

    fila_encabezado = 8
    _encabezado_tabla(hoja, fila_encabezado, COLUMNAS_CUENTAS)
    primera = fila_encabezado + 1

    if not cuentas:
        hoja.merge_cells(start_row=primera, start_column=1, end_row=primera, end_column=ultima)
        celda = hoja.cell(row=primera, column=1, value="No hay cuentas por cobrar para este filtro.")
        celda.font = Font(italic=True, color=GRIS_TEXTO)
        celda.alignment = Alignment(horizontal="center", vertical="center")
        hoja.row_dimensions[primera].height = 26
        return

    for i, cuenta in enumerate(cuentas):
        fila = primera + i
        valores = [
            i + 1,
            cuenta.nombre_cliente,
            "Frecuente" if cuenta.frecuente else "Nuevo",
            cuenta.evento.nombre,
            cuenta.evento.fecha,
            cuenta.vencimiento,
            cuenta.total,
            cuenta.pagado,
            f"=MAX(0,G{fila}-H{fila})",
            f"=IF(G{fila}=0,0,MIN(1,H{fila}/G{fila}))",
            cuenta.dias_atraso,
            cuenta.estado_display,
        ]
        fondo = _relleno(CEBRA) if i % 2 else _relleno(BLANCO)
        for col, valor in enumerate(valores, start=1):
            celda = hoja.cell(row=fila, column=col, value=valor)
            celda.border = BORDE_CELDA
            celda.fill = fondo
            celda.alignment = Alignment(vertical="center")
        hoja.row_dimensions[fila].height = 20
        for col in (2, 4):  # cliente y evento
            _texto_seguro(hoja.cell(row=fila, column=col))

        hoja.cell(row=fila, column=1).alignment = Alignment(horizontal="center", vertical="center")
        hoja.cell(row=fila, column=2).font = Font(bold=True)
        hoja.cell(row=fila, column=3).alignment = Alignment(horizontal="center", vertical="center")
        for col in (5, 6):
            hoja.cell(row=fila, column=col).number_format = FORMATO_FECHA
            hoja.cell(row=fila, column=col).alignment = Alignment(horizontal="center", vertical="center")
        for col in (7, 8, 9):
            hoja.cell(row=fila, column=col).number_format = FORMATO_PESOS
        hoja.cell(row=fila, column=9).font = Font(bold=True)
        hoja.cell(row=fila, column=10).number_format = FORMATO_PORCENTAJE
        hoja.cell(row=fila, column=10).alignment = Alignment(horizontal="center", vertical="center")

        dias = hoja.cell(row=fila, column=11)
        dias.number_format = FORMATO_DIAS
        dias.alignment = Alignment(horizontal="center", vertical="center")
        if cuenta.dias_atraso > 0:
            dias.font = Font(bold=True, color="994D3C")

        fondo_estado, texto_estado = ESTILO_ESTADO[cuenta.estado]
        estado = hoja.cell(row=fila, column=12)
        estado.fill = _relleno(fondo_estado)
        estado.font = Font(bold=True, color=texto_estado)
        estado.alignment = Alignment(horizontal="center", vertical="center")

    ultima_fila = primera + len(cuentas) - 1

    # Fila de totales
    fila_total = ultima_fila + 1
    hoja.merge_cells(start_row=fila_total, start_column=1, end_row=fila_total, end_column=6)
    hoja.cell(row=fila_total, column=1, value="TOTAL")
    for col in range(1, ultima + 1):
        celda = hoja.cell(row=fila_total, column=col)
        celda.fill = _relleno(VERDE_CLARO)
        celda.font = Font(bold=True, color="244432")
        celda.border = BORDE_CELDA
        celda.alignment = Alignment(vertical="center")
    hoja.cell(row=fila_total, column=1).alignment = Alignment(horizontal="right", vertical="center", indent=1)
    for col in (7, 8, 9):
        letra = get_column_letter(col)
        celda = hoja.cell(row=fila_total, column=col, value=f"=SUBTOTAL(9,{letra}{primera}:{letra}{ultima_fila})")
        celda.number_format = FORMATO_PESOS
    celda = hoja.cell(row=fila_total, column=10, value=f"=IF(G{fila_total}=0,0,H{fila_total}/G{fila_total})")
    celda.number_format = FORMATO_PORCENTAJE
    celda.alignment = Alignment(horizontal="center", vertical="center")
    hoja.row_dimensions[fila_total].height = 22

    # Filtros de Excel solo sobre los datos (sin la fila de totales)
    hoja.auto_filter.ref = f"A{fila_encabezado}:{get_column_letter(ultima)}{ultima_fila}"

    # Notas al pie
    notas = [
        "Cómo leer esta planilla:",
        "• Cliente nuevo: debe pagar el saldo antes del inicio del evento.",
        f"• Cliente frecuente: tiene {cobros.DIAS_CREDITO_FRECUENTE} días de plazo desde la fecha del evento.",
        f"• Por vencer: vence en {cobros.DIAS_POR_VENCER} días o menos. Vencido: pasó la fecha de vencimiento.",
        "• La fila TOTAL se recalcula sola al usar los filtros de la tabla.",
    ]
    for j, texto in enumerate(notas):
        celda = hoja.cell(row=fila_total + 2 + j, column=1, value=texto)
        celda.font = Font(size=9, bold=(j == 0), color=GRIS_TEXTO)


def _hoja_pagos(hoja, cuentas, pagos, hoy):
    ultima = len(COLUMNAS_PAGOS)
    _titulo(
        hoja,
        "GoodTimes · Pagos recibidos",
        f"Generado el {hoy:%d-%m-%Y} · Pagos de los eventos incluidos en la hoja \"Cuentas por cobrar\"",
        ultima,
    )
    fila_encabezado = 4
    _encabezado_tabla(hoja, fila_encabezado, COLUMNAS_PAGOS)
    primera = fila_encabezado + 1

    if not pagos:
        hoja.merge_cells(start_row=primera, start_column=1, end_row=primera, end_column=ultima)
        celda = hoja.cell(row=primera, column=1, value="Todavía no hay pagos registrados para estos eventos.")
        celda.font = Font(italic=True, color=GRIS_TEXTO)
        celda.alignment = Alignment(horizontal="center", vertical="center")
        return

    clientes = {c.evento.pk: c.nombre_cliente for c in cuentas}
    for i, pago in enumerate(pagos):
        fila = primera + i
        registrado = ""
        if pago.registrado_por:
            registrado = pago.registrado_por.get_full_name() or pago.registrado_por.username
        valores = [
            pago.fecha,
            pago.evento.nombre,
            clientes.get(pago.evento_id, ""),
            pago.get_tipo_display(),
            pago.get_medio_display(),
            pago.monto,
            registrado,
        ]
        fondo = _relleno(CEBRA) if i % 2 else _relleno(BLANCO)
        for col, valor in enumerate(valores, start=1):
            celda = hoja.cell(row=fila, column=col, value=valor)
            celda.border = BORDE_CELDA
            celda.fill = fondo
            celda.alignment = Alignment(vertical="center")
        for col in (2, 3, 7):  # evento, cliente y quien registró
            _texto_seguro(hoja.cell(row=fila, column=col))
        hoja.cell(row=fila, column=1).number_format = FORMATO_FECHA
        hoja.cell(row=fila, column=1).alignment = Alignment(horizontal="center", vertical="center")
        for col in (4, 5):
            hoja.cell(row=fila, column=col).alignment = Alignment(horizontal="center", vertical="center")
        hoja.cell(row=fila, column=6).number_format = FORMATO_PESOS
        hoja.row_dimensions[fila].height = 20

    ultima_fila = primera + len(pagos) - 1
    fila_total = ultima_fila + 1
    hoja.merge_cells(start_row=fila_total, start_column=1, end_row=fila_total, end_column=5)
    hoja.cell(row=fila_total, column=1, value="TOTAL RECIBIDO")
    for col in range(1, ultima + 1):
        celda = hoja.cell(row=fila_total, column=col)
        celda.fill = _relleno(VERDE_CLARO)
        celda.font = Font(bold=True, color="244432")
        celda.border = BORDE_CELDA
    hoja.cell(row=fila_total, column=1).alignment = Alignment(horizontal="right", vertical="center", indent=1)
    celda = hoja.cell(row=fila_total, column=6, value=f"=SUBTOTAL(9,F{primera}:F{ultima_fila})")
    celda.number_format = FORMATO_PESOS
    hoja.auto_filter.ref = f"A{fila_encabezado}:{get_column_letter(ultima)}{ultima_fila}"


def _preparar_impresion(hoja, fila_encabezado):
    hoja.sheet_view.showGridLines = False
    hoja.freeze_panes = hoja.cell(row=fila_encabezado + 1, column=1)
    hoja.print_title_rows = f"{fila_encabezado}:{fila_encabezado}"
    hoja.page_setup.orientation = "landscape"
    hoja.page_setup.paperSize = hoja.PAPERSIZE_LETTER
    hoja.page_setup.fitToWidth = 1
    hoja.page_setup.fitToHeight = 0
    hoja.sheet_properties.pageSetUpPr.fitToPage = True
    hoja.page_margins.left = hoja.page_margins.right = 0.4
    hoja.oddFooter.center.text = "Página &P de &N"


def libro_cuentas_por_cobrar(cuentas, pagos, hoy, nombre_filtro="Todos"):
    """Devuelve los bytes del .xlsx listo para descargar."""
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Cuentas por cobrar"
    _hoja_cuentas(hoja, cuentas, hoy, nombre_filtro)
    _preparar_impresion(hoja, 8)

    hoja_pagos = libro.create_sheet("Pagos recibidos")
    _hoja_pagos(hoja_pagos, cuentas, pagos, hoy)
    _preparar_impresion(hoja_pagos, 4)

    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
