"""Pago a trabajadores y flujo de caja por año.

Reglas usadas:
- A cada trabajador se le paga DIAS_PAGO_TRABAJADOR días después del evento,
  aunque el cliente todavía no haya pagado.
- Cada mes del año muestra lo que ya ocurrió y lo que se espera:
  - Cobrado: pagos de clientes (PagoEvento) registrados en el mes.
  - Por cobrar: saldo de los eventos cuyo vencimiento cae en el mes
    (ver cobros.py para el cálculo del vencimiento).
  - Pagado: pagos a trabajadores hechos en el mes.
  - Por pagar: pagos a trabajadores pendientes cuya fecha programada cae
    en el mes.
- Lo vencido (saldos de clientes y pagos a trabajadores atrasados) se suma
  al mes actual: sigue siendo plata que hay que cobrar o pagar ahora,
  aunque su fecha ya haya pasado. Por eso solo aparece al mirar el año en curso.
- Ganancia de un evento: lo cobrado al cliente menos lo acordado con los
  trabajadores.
"""
from dataclasses import dataclass
from datetime import date, timedelta

from django.db.models import F, Sum
from django.db.models.functions import ExtractMonth

from . import cobros
from .models import Evento, PagoEvento, ParticipacionTrabajador

DIAS_PAGO_TRABAJADOR = 7

PAGADO = "pagado"
PENDIENTE = "pendiente"
ATRASADO = "atrasado"

ETIQUETAS_ESTADO = {
    PAGADO: "Pagado",
    PENDIENTE: "Pendiente",
    ATRASADO: "Atrasado",
}

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]
MESES_CORTOS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
ALTO_MAXIMO_BARRA = 120  # px (la barra mide 130 px de alto)


def fecha_programada(evento):
    return evento.fecha + timedelta(days=DIAS_PAGO_TRABAJADOR)


@dataclass
class PagoTrabajador:
    participacion: ParticipacionTrabajador
    hoy: date

    @property
    def evento(self):
        return self.participacion.evento

    @property
    def nombre_trabajador(self):
        trabajador = self.participacion.trabajador
        return trabajador.get_full_name() or trabajador.username

    @property
    def monto(self):
        return self.participacion.monto_pago

    @property
    def fecha_programada(self):
        return fecha_programada(self.evento)

    @property
    def fecha_mostrada(self):
        """Fecha real si ya se pagó; si no, la fecha en que corresponde pagar."""
        if self.participacion.pagado and self.participacion.fecha_pago:
            return self.participacion.fecha_pago
        return self.fecha_programada

    @property
    def estado(self):
        if self.participacion.pagado:
            return PAGADO
        if self.fecha_programada < self.hoy:
            return ATRASADO
        return PENDIENTE

    @property
    def estado_display(self):
        return ETIQUETAS_ESTADO[self.estado]


def _participaciones_activas():
    return (
        ParticipacionTrabajador.objects.exclude(evento__estado=Evento.Estado.CANCELADO)
        .select_related("evento", "trabajador")
    )


def pagos_trabajadores(hoy, pagados_recientes=10):
    """Pendientes (los más urgentes primero) y los últimos pagos hechos."""
    pendientes = [
        PagoTrabajador(p, hoy)
        for p in _participaciones_activas().filter(pagado=False)
    ]
    pendientes.sort(key=lambda p: (p.fecha_programada, p.evento.nombre, p.nombre_trabajador))

    pagados = [
        PagoTrabajador(p, hoy)
        for p in _participaciones_activas()
        .filter(pagado=True)
        .order_by(F("fecha_pago").desc(nulls_last=True), "-evento__fecha", "-pk")[:pagados_recientes]
    ]
    return pendientes, pagados


def anios_disponibles(hoy):
    """Años con eventos o pagos registrados, del más reciente al más antiguo.

    Siempre incluye el año actual.
    """
    anios = {d.year for d in Evento.objects.dates("fecha", "year")}
    anios |= {d.year for d in PagoEvento.objects.dates("fecha", "year")}
    anios.add(hoy.year)
    return sorted(anios, reverse=True)


def anio_consultado(valor, hoy, disponibles):
    """Interpreta ?anio=AAAA (o el antiguo ?mes=AAAA-MM); por defecto, el año actual."""
    try:
        anio = int((valor or "").split("-")[0])
    except ValueError:
        return hoy.year
    return anio if anio in disponibles else hoy.year


@dataclass
class MesFlujo:
    numero: int
    anio: int
    cobrado: int = 0
    por_cobrar: int = 0
    pagado: int = 0
    por_pagar: int = 0
    atrasado: int = 0  # parte de por_pagar que viene de pagos ya atrasados
    vencido: int = 0  # parte de por_cobrar que viene de saldos ya vencidos
    es_actual: bool = False
    es_futuro: bool = False
    alto_cobrado: int = 0
    alto_por_cobrar: int = 0
    alto_pagado: int = 0
    alto_por_pagar: int = 0

    @property
    def nombre(self):
        return MESES[self.numero - 1]

    @property
    def etiqueta(self):
        return MESES_CORTOS[self.numero - 1]

    @property
    def entradas(self):
        return self.cobrado + self.por_cobrar

    @property
    def salidas(self):
        return self.pagado + self.por_pagar

    @property
    def saldo(self):
        return self.entradas - self.salidas

    @property
    def faltante(self):
        """Lo que falta para cubrir los pagos del mes (solo mes actual y futuros)."""
        if not (self.es_actual or self.es_futuro):
            return 0
        return max(0, self.salidas - self.entradas)

    @property
    def tiene_movimiento(self):
        return bool(self.entradas or self.salidas)


def _sumas_por_mes(queryset, campo_fecha, campo_monto):
    filas = (
        queryset.annotate(mes=ExtractMonth(campo_fecha))
        .values("mes")
        .annotate(total=Sum(campo_monto))
    )
    return {f["mes"]: int(f["total"] or 0) for f in filas}


def _altos(valores, mayor):
    """Alto en px de cada tramo; mínimo 3 px para que se vea si hay monto."""
    return [max(3, round(v * ALTO_MAXIMO_BARRA / mayor)) if v else 0 for v in valores]


def flujo_del_anio(anio, cuentas, pendientes, hoy):
    """Cobrado, por cobrar, pagado y por pagar de cada mes del año."""
    meses = [MesFlujo(m, anio) for m in range(1, 13)]
    for mes in meses:
        mes.es_actual = (anio, mes.numero) == (hoy.year, hoy.month)
        mes.es_futuro = (anio, mes.numero) > (hoy.year, hoy.month)
    es_anio_actual = anio == hoy.year
    mes_hoy = meses[hoy.month - 1] if es_anio_actual else None

    cobrado = _sumas_por_mes(PagoEvento.objects.filter(fecha__year=anio), "fecha", "monto")
    pagado = _sumas_por_mes(
        ParticipacionTrabajador.objects.filter(pagado=True, fecha_pago__year=anio),
        "fecha_pago", "monto_pago",
    )
    for mes in meses:
        mes.cobrado = cobrado.get(mes.numero, 0)
        mes.pagado = pagado.get(mes.numero, 0)

    for cuenta in cuentas:
        if cuenta.vencimiento < hoy:
            # Saldo vencido: se espera cobrarlo ahora, en el mes actual
            if mes_hoy:
                mes_hoy.por_cobrar += cuenta.saldo
                mes_hoy.vencido += cuenta.saldo
        elif cuenta.vencimiento.year == anio:
            meses[cuenta.vencimiento.month - 1].por_cobrar += cuenta.saldo

    for pago in pendientes:
        if pago.fecha_programada < hoy:
            if mes_hoy:
                mes_hoy.por_pagar += pago.monto
                mes_hoy.atrasado += pago.monto
        elif pago.fecha_programada.year == anio:
            meses[pago.fecha_programada.month - 1].por_pagar += pago.monto

    mayor = max([m.entradas for m in meses] + [m.salidas for m in meses] + [1])
    for mes in meses:
        mes.alto_cobrado, mes.alto_por_cobrar = _altos([mes.cobrado, mes.por_cobrar], mayor)
        mes.alto_pagado, mes.alto_por_pagar = _altos([mes.pagado, mes.por_pagar], mayor)
    return meses


@dataclass
class TotalesAnio:
    cobrado: int
    pagado: int
    cantidad_pagos: int
    por_cobrar: int

    @property
    def saldo(self):
        return self.cobrado - self.pagado


def totales_del_anio(meses, anio):
    return TotalesAnio(
        cobrado=sum(m.cobrado for m in meses),
        pagado=sum(m.pagado for m in meses),
        cantidad_pagos=ParticipacionTrabajador.objects.filter(
            pagado=True, fecha_pago__year=anio,
        ).count(),
        por_cobrar=sum(m.por_cobrar for m in meses),
    )


@dataclass
class GananciaEvento:
    evento: Evento
    cobrado: int
    trabajadores: int
    total: int

    @property
    def ganancia(self):
        return self.cobrado - self.trabajadores

    @property
    def saldo_cliente(self):
        return max(0, self.total - self.cobrado)


def ganancia_por_evento(hoy, anio):
    """Eventos del año ya realizados (o con fecha pasada), del más reciente al más antiguo."""
    eventos = list(
        Evento.objects.exclude(estado=Evento.Estado.CANCELADO)
        .filter(fecha__year=anio, fecha__lte=hoy)
        .prefetch_related("pagos", "servicios")
        .order_by("-fecha", "-pk")
    )
    trabajadores = dict(
        ParticipacionTrabajador.objects.filter(evento__in=eventos)
        .values("evento_id")
        .annotate(total=Sum("monto_pago"))
        .values_list("evento_id", "total")
    )
    filas = []
    for evento in eventos:
        cuenta = cobros.cuenta_de_evento(evento, hoy)
        filas.append(GananciaEvento(
            evento=evento,
            cobrado=cuenta.pagado,
            trabajadores=trabajadores.get(evento.pk, 0) or 0,
            total=cuenta.total,
        ))
    return filas
