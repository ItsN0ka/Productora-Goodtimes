from decimal import Decimal, ROUND_HALF_UP
from html import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


PINO = colors.HexColor("#244432")
VERDE = colors.HexColor("#305741")
TINTA = colors.HexColor("#253a2e")
MUTED = colors.HexColor("#5d675a")
BORDE = colors.HexColor("#dddccd")
SAGE = colors.HexColor("#eef3e8")
ARENA = colors.HexColor("#f7f5ed")
BLANCO = colors.white


def _texto(valor):
    """Escapa datos del usuario para que ReportLab no los interprete como etiquetas."""
    return escape(str(valor if valor not in (None, "") else "—")).replace("\n", "<br/>")


def _clp(valor):
    if valor is None:
        return "—"
    redondeado = Decimal(valor).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return "$" + f"{redondeado:,.0f}".replace(",", ".")


def crear_pdf_informe_evento(evento, solicitud, servicios, implementos, trabajadores, pagos, total):
    """Construye un PDF informativo con el resumen administrativo de un evento."""
    estilos_base = getSampleStyleSheet()
    estilos = {
        "marca": ParagraphStyle(
            "MarcaGoodTimes", parent=estilos_base["Title"], fontName="Helvetica-Bold",
            fontSize=23, leading=27, textColor=VERDE, alignment=TA_LEFT, spaceAfter=2,
        ),
        "submarca": ParagraphStyle(
            "SubmarcaGoodTimes", parent=estilos_base["Normal"], fontSize=9,
            leading=12, textColor=MUTED,
        ),
        "titulo": ParagraphStyle(
            "TituloInforme", parent=estilos_base["Heading1"], fontName="Helvetica-Bold",
            fontSize=18, leading=22, textColor=PINO, spaceBefore=8, spaceAfter=5,
        ),
        "subtitulo": ParagraphStyle(
            "SubtituloInforme", parent=estilos_base["Normal"], fontSize=10,
            leading=14, textColor=MUTED, spaceAfter=10,
        ),
        "seccion": ParagraphStyle(
            "SeccionInforme", parent=estilos_base["Heading2"], fontName="Helvetica-Bold",
            fontSize=11, leading=14, textColor=PINO, spaceBefore=12, spaceAfter=6,
        ),
        "celda": ParagraphStyle(
            "CeldaInforme", parent=estilos_base["Normal"], fontSize=8.5,
            leading=11, textColor=TINTA,
        ),
        "celda_pequena": ParagraphStyle(
            "CeldaPequenaInforme", parent=estilos_base["Normal"], fontSize=7.5,
            leading=9, textColor=MUTED,
        ),
        "celda_derecha": ParagraphStyle(
            "CeldaDerechaInforme", parent=estilos_base["Normal"], fontSize=8.5,
            leading=11, textColor=TINTA, alignment=TA_RIGHT,
        ),
        "total": ParagraphStyle(
            "TotalInforme", parent=estilos_base["Normal"], fontName="Helvetica-Bold",
            fontSize=11, leading=14, textColor=PINO, alignment=TA_RIGHT,
        ),
        "nota": ParagraphStyle(
            "NotaInforme", parent=estilos_base["Normal"], fontSize=7.5,
            leading=10, textColor=MUTED,
        ),
    }
    buffer = __import__("io").BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=19 * mm,
        title=f"Informe de evento - {evento.nombre}",
        author="GoodTimes Productora",
    )
    ancho = A4[0] - 36 * mm
    historia = []

    marca = [
        Paragraph("GoodTimes", estilos["marca"]),
        Paragraph("PRODUCTORA DE EVENTOS · ARICA", estilos["submarca"]),
    ]
    folio = [
        Paragraph("INFORME DEL EVENTO", ParagraphStyle(
            "FolioLabel", parent=estilos["celda_derecha"], fontName="Helvetica-Bold",
            textColor=VERDE, fontSize=9,
        )),
        Paragraph(f"N° EVT-{evento.pk:05d}", ParagraphStyle(
            "FolioNumero", parent=estilos["celda_derecha"], fontName="Helvetica-Bold",
            textColor=PINO, fontSize=13, leading=17,
        )),
        Paragraph(f"Generado el {timezone.localdate():%d/%m/%Y}", estilos["celda_pequena"]),
    ]
    cabecera = Table([[marca, folio]], colWidths=[ancho * .62, ancho * .38])
    cabecera.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, -1), .8, BORDE),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    historia.extend([cabecera, Spacer(1, 7 * mm)])
    historia.append(Paragraph(_texto(evento.nombre), estilos["titulo"]))
    historia.append(Paragraph(
        f"Estado: <b>{_texto(evento.get_estado_display())}</b> · "
        f"Fecha del evento: <b>{evento.fecha:%d/%m/%Y}</b>"
        + (f" · {evento.hora:%H:%M}" if evento.hora else ""),
        estilos["subtitulo"],
    ))

    cliente = "Registro manual"
    if solicitud and solicitud.cliente_id:
        cliente = solicitud.cliente.get_full_name() or solicitud.cliente.username
    tipo = solicitud.servicio.nombre if solicitud and solicitud.servicio_id else evento.tipo
    datos = [
        [
            Paragraph(f"<b>Cliente</b><br/>{_texto(cliente)}", estilos["celda"]),
            Paragraph(f"<b>Tipo / servicio</b><br/>{_texto(tipo)}", estilos["celda"]),
        ],
        [
            Paragraph(f"<b>Lugar</b><br/>{_texto(evento.lugar)}", estilos["celda"]),
            Paragraph(f"<b>Asistentes</b><br/>{_texto(evento.cantidad_asistencia or 'Sin datos')}", estilos["celda"]),
        ],
        [
            Paragraph(f"<b>RUT del cliente</b><br/>{_texto(solicitud.rut_contacto if solicitud else '')}", estilos["celda"]),
            Paragraph(f"<b>Teléfono</b><br/>{_texto(solicitud.telefono_contacto if solicitud else '')}", estilos["celda"]),
        ],
    ]
    tabla_datos = Table(datos, colWidths=[ancho / 2, ancho / 2], hAlign="LEFT")
    tabla_datos.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), ARENA),
        ("BOX", (0, 0), (-1, -1), .5, BORDE),
        ("INNERGRID", (0, 0), (-1, -1), .35, BORDE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    historia.append(Paragraph("Datos del evento", estilos["seccion"]))
    historia.append(tabla_datos)
    if evento.descripcion:
        historia.append(Spacer(1, 3 * mm))
        historia.append(Paragraph(
            f"<b>Descripción</b><br/>{_texto(evento.descripcion)}",
            estilos["celda"],
        ))

    historia.append(Paragraph("Servicios", estilos["seccion"]))
    if solicitud:
        filas_servicios = [["Servicio", "Incluido en cotización"]]
        for detalle in servicios:
            filas_servicios.append([
                Paragraph(_texto(detalle.servicio.nombre), estilos["celda"]),
                Paragraph("Sí", estilos["celda_derecha"]),
            ])
    else:
        filas_servicios = [["Servicio", "Precio acordado"]]
        for detalle in servicios:
            filas_servicios.append([
                Paragraph(_texto(detalle.servicio.nombre), estilos["celda"]),
                Paragraph(_clp(detalle.precio_acordado), estilos["celda_derecha"]),
            ])
    if not servicios:
        filas_servicios.append([Paragraph("No hay servicios adicionales registrados.", estilos["celda_pequena"]), ""])
    tabla_servicios = Table(filas_servicios, colWidths=[ancho * .7, ancho * .3], repeatRows=1)
    tabla_servicios.setStyle(_estilo_tabla())
    historia.append(tabla_servicios)

    historia.append(Paragraph("Implementos asignados", estilos["seccion"]))
    filas_implementos = [["Implemento", "Cantidad", "Precio unitario", "Subtotal"]]
    for uso in implementos:
        filas_implementos.append([
            Paragraph(_texto(uso.implemento.nombre), estilos["celda"]),
            Paragraph(str(uso.cantidad), estilos["celda_derecha"]),
            Paragraph(_clp(uso.precio_unitario_acordado), estilos["celda_derecha"]),
            Paragraph(_clp(uso.subtotal_acordado), estilos["celda_derecha"]),
        ])
    if not implementos:
        filas_implementos.append([Paragraph("No hay implementos registrados.", estilos["celda_pequena"]), "", "", ""])
    tabla_implementos = Table(
        filas_implementos,
        colWidths=[ancho * .42, ancho * .14, ancho * .22, ancho * .22],
        repeatRows=1,
    )
    tabla_implementos.setStyle(_estilo_tabla())
    historia.append(tabla_implementos)

    historia.append(Paragraph("Trabajadores asignados", estilos["seccion"]))
    filas_trabajadores = [["Trabajador", "Tarea", "Pago acordado", "Estado"]]
    for participacion in trabajadores:
        nombre = participacion.trabajador.get_full_name() or participacion.trabajador.username
        estado_pago = "Pagado" if participacion.pagado else "Pendiente"
        filas_trabajadores.append([
            Paragraph(_texto(nombre), estilos["celda"]),
            Paragraph(_texto(participacion.tarea), estilos["celda"]),
            Paragraph(_clp(participacion.monto_pago), estilos["celda_derecha"]),
            Paragraph(estado_pago, estilos["celda"]),
        ])
    if not trabajadores:
        filas_trabajadores.append([Paragraph("No hay trabajadores asignados.", estilos["celda_pequena"]), "", "", ""])
    tabla_trabajadores = Table(
        filas_trabajadores,
        colWidths=[ancho * .28, ancho * .37, ancho * .19, ancho * .16],
        repeatRows=1,
    )
    tabla_trabajadores.setStyle(_estilo_tabla())
    historia.append(tabla_trabajadores)

    historia.append(Paragraph("Pagos del evento", estilos["seccion"]))
    filas_pagos = [["Fecha", "Tipo", "Medio de pago", "Monto"]]
    total_pagado = Decimal("0")
    for pago in pagos:
        total_pagado += Decimal(pago.monto)
        filas_pagos.append([
            Paragraph(f"{pago.fecha:%d/%m/%Y}", estilos["celda"]),
            Paragraph(_texto(pago.get_tipo_display()), estilos["celda"]),
            Paragraph(_texto(pago.get_medio_display()), estilos["celda"]),
            Paragraph(_clp(pago.monto), estilos["celda_derecha"]),
        ])
    if not pagos:
        filas_pagos.append([Paragraph("No hay pagos registrados.", estilos["celda_pequena"]), "", "", ""])
    tabla_pagos = Table(
        filas_pagos,
        colWidths=[ancho * .2, ancho * .23, ancho * .32, ancho * .25],
        repeatRows=1,
    )
    tabla_pagos.setStyle(_estilo_tabla())
    historia.append(tabla_pagos)

    totales = Table([
        [Paragraph("Total del evento", estilos["celda"]), Paragraph(_clp(total), estilos["total"])],
        [Paragraph("Pagos recibidos", estilos["celda"]), Paragraph(_clp(total_pagado), estilos["celda_derecha"])],
        [Paragraph("Saldo pendiente", estilos["celda"]), Paragraph(_clp(Decimal(total) - total_pagado), estilos["total"])],
    ], colWidths=[ancho * .65, ancho * .35])
    totales.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SAGE),
        ("LINEABOVE", (0, 0), (-1, 0), .8, VERDE),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    historia.extend([Spacer(1, 4 * mm), totales, Spacer(1, 5 * mm)])
    historia.append(Paragraph(
        "Informe administrativo de uso interno. No es un documento tributario ni reemplaza una boleta o factura.",
        estilos["nota"],
    ))

    def pie(canvas, documento):
        canvas.saveState()
        canvas.setStrokeColor(BORDE)
        canvas.setLineWidth(.5)
        canvas.line(18 * mm, 14 * mm, A4[0] - 18 * mm, 14 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 9 * mm, "GoodTimes Productora · Informe informativo")
        canvas.drawRightString(A4[0] - 18 * mm, 9 * mm, f"Página {documento.page}")
        canvas.restoreState()

    doc.build(historia, onFirstPage=pie, onLaterPages=pie)
    buffer.seek(0)
    return buffer


def _estilo_tabla():
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), SAGE),
        ("TEXTCOLOR", (0, 0), (-1, 0), PINO),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 7.5),
        ("LINEBELOW", (0, 0), (-1, 0), .7, BORDE),
        ("LINEBELOW", (0, 1), (-1, -1), .35, BORDE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ])
