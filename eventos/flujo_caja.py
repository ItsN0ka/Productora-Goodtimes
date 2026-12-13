"""Pago a trabajadores y flujo de caja.

Reglas usadas:
- A cada trabajador se le paga DIAS_PAGO_TRABAJADOR días después del evento,
  aunque el cliente todavía no haya pagado.
- Por cobrar de una semana: saldo de los eventos cuyo vencimiento cae en esa
  semana (ver cobros.py para el cálculo del vencimiento).
- Por pagar de una semana: pagos a trabajadores pendientes cuya fecha
  programada cae en esa semana. En el mes actual, los atrasados se suman a
  la semana de hoy.
- Ganancia de un evento: lo cobrado al cliente menos lo acordado con los
  trabajadores.
"""
import calendar
from dataclasses import dataclass
from datetime import date, timedelta

from django.db.models import F, Sum

from . import cobros
from .models import Evento, ParticipacionTrabajador

DIAS_PAGO_TRABAJADOR = 7

PAGADO = "pagado"
PENDIENTE = "pendiente"
ATRASADO = "atrasado"

ETIQUETAS_ESTADO = {
    PAGADO: "Pagado",
    PENDIENTE: "Pendiente",
    ATRASADO: "Atrasado",
}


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


def pagado_en_mes(anio, mes):
    datos = ParticipacionTrabajador.objects.filter(
        pagado=True, fecha_pago__year=anio, fecha_pago__month=mes,
    )
    return datos.aggregate(total=Sum("monto_pago"))["total"] or 0, datos.count()


@dataclass
class SemanaFlujo:
    inicio: date
    fin: date
    por_cobrar: int = 0
    por_pagar: int = 0
    atrasado: int = 0  # parte de por_pagar que viene de pagos ya atrasados
    alto_cobrar: int = 0
    alto_pagar: int = 0

    @property
    def etiqueta(self):
        return f"{self.inicio.day}–{self.fin.day}"

    @property
    def diferencia(self):
        return self.por_cobrar - self.por_pagar

    @property
    def faltante(self):
        return max(0, self.por_pagar - self.por_cobrar)


def semanas_del_mes(anio, mes):
    """Tramos 1–7, 8–14, 15–21, 22–28 y, si existe, 29–fin de mes."""
    ultimo_dia = calendar.monthrange(anio, mes)[1]
    semanas = []
    dia = 1
    while dia <= ultimo_dia:
        fin = min(dia + 6, ultimo_dia)
        if ultimo_dia - fin < 3 and fin != ultimo_dia:
            fin = ultimo_dia  # evita una "semana" de 1 a 2 días al final
        semanas.append(SemanaFlujo(date(anio, mes, dia), date(anio, mes, fin)))
        dia = fin + 1
    return semanas


def flujo_del_mes(anio, mes, cuentas, pendientes, hoy=None, alto_maximo=180):
    """Por cobrar y por pagar de cada semana del mes.

    Si el mes es el actual, los pagos a trabajadores ya atrasados se suman a
    la semana de hoy: siguen siendo plata que hay que pagar ahora, aunque su
    fecha haya pasado (incluso si era de un mes anterior).
    """
    semanas = semanas_del_mes(anio, mes)
    es_mes_actual = hoy is not None and (hoy.year, hoy.month) == (anio, mes)

    def semana_de(fecha):
        for semana in semanas:
            if semana.inicio <= fecha <= semana.fin:
                return semana
        return None

    for cuenta in cuentas:
        semana = semana_de(cuenta.vencimiento)
        if semana:
            semana.por_cobrar += cuenta.saldo
    for pago in pendientes:
        atrasado = es_mes_actual and pago.fecha_programada < hoy
        semana = semana_de(hoy if atrasado else pago.fecha_programada)
        if semana:
            semana.por_pagar += pago.monto
            if atrasado:
                semana.atrasado += pago.monto

    mayor = max([s.por_cobrar for s in semanas] + [s.por_pagar for s in semanas] + [1])
    for semana in semanas:
        # Alto en px de cada barra; mínimo 4 px para que se vea si hay monto
        semana.alto_cobrar = round(semana.por_cobrar * alto_maximo / mayor) if semana.por_cobrar else 0
        semana.alto_pagar = round(semana.por_pagar * alto_maximo / mayor) if semana.por_pagar else 0
        if semana.por_cobrar:
            semana.alto_cobrar = max(4, semana.alto_cobrar)
        if semana.por_pagar:
            semana.alto_pagar = max(4, semana.alto_pagar)
    return semanas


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


def ganancia_por_evento(hoy, limite=8):
    """Eventos ya realizados (o con fecha pasada), del más reciente al más antiguo."""
    eventos = (
        Evento.objects.exclude(estado=Evento.Estado.CANCELADO)
        .filter(fecha__lte=hoy)
        .prefetch_related("pagos", "servicios")
        .order_by("-fecha", "-pk")[:limite]
    )
    eventos = list(eventos)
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
