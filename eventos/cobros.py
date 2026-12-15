"""Cálculo de cuentas por cobrar de los eventos.

Reglas usadas:
- Total del evento: el precio de la cotización aceptada; si el evento no viene
  de una cotización, la suma de los servicios acordados (igual que el resumen).
- Cliente frecuente: ya tuvo al menos un evento realizado antes de este.
- Plazo de pago: el cliente nuevo paga el saldo antes del inicio del evento;
  el frecuente tiene DIAS_CREDITO_FRECUENTE días desde la fecha del evento.
"""
from dataclasses import dataclass
from datetime import date, timedelta

from django.db.models import Sum
from django.utils import timezone

from cotizaciones.models import SolicitudCotizacion
from .models import Evento

DIAS_CREDITO_FRECUENTE = 30
DIAS_POR_VENCER = 7

VENCIDO = "vencido"
POR_VENCER = "por_vencer"
PENDIENTE = "pendiente"

ETIQUETAS_ESTADO = {
    VENCIDO: "Vencido",
    POR_VENCER: "Por vencer",
    PENDIENTE: "Pendiente",
}


@dataclass
class CuentaPorCobrar:
    evento: Evento
    cliente: object
    frecuente: bool
    total: int
    pagado: int
    vencimiento: date
    hoy: date

    @property
    def saldo(self):
        return max(0, self.total - self.pagado)

    @property
    def nombre_cliente(self):
        if self.cliente is None:
            return "Sin cliente asociado"
        return self.cliente.get_full_name() or self.cliente.username

    @property
    def dias_atraso(self):
        return max(0, (self.hoy - self.vencimiento).days)

    @property
    def dias_para_vencer(self):
        return (self.vencimiento - self.hoy).days

    @property
    def estado(self):
        if self.dias_atraso > 0:
            return VENCIDO
        if self.dias_para_vencer <= DIAS_POR_VENCER:
            return POR_VENCER
        return PENDIENTE

    @property
    def estado_display(self):
        return ETIQUETAS_ESTADO[self.estado]

    @property
    def porcentaje_pagado(self):
        if not self.total:
            return 0
        return min(100, round(self.pagado * 100 / self.total))


def total_evento(evento, solicitud=None):
    if solicitud is not None and hasattr(solicitud, "cotizacion"):
        return int(solicitud.cotizacion.precio)
    total = evento.servicios.aggregate(total=Sum("precio_acordado"))["total"] or 0
    return int(total)


def _clientes_frecuentes(solicitudes):
    """Devuelve {cliente_id: fecha del primer evento realizado}."""
    clientes = {s.cliente_id for s in solicitudes}
    primeras = {}
    realizadas = SolicitudCotizacion.objects.filter(
        cliente_id__in=clientes,
        evento__estado=Evento.Estado.REALIZADO,
    ).values_list("cliente_id", "evento__fecha")
    for cliente_id, fecha in realizadas:
        if cliente_id not in primeras or fecha < primeras[cliente_id]:
            primeras[cliente_id] = fecha
    return primeras


def _es_frecuente(solicitud, fecha_evento, primeras_realizadas):
    primera = primeras_realizadas.get(solicitud.cliente_id) if solicitud else None
    return primera is not None and primera < fecha_evento


def clasificar_clientes_historial(pagos):
    """Clasifica los eventos de la página con una sola consulta de antecedentes."""
    solicitudes = {
        pago.evento_id: getattr(pago.evento, "solicitud_origen", None)
        for pago in pagos
    }
    primeras = _clientes_frecuentes(s for s in solicitudes.values() if s is not None)
    for pago in pagos:
        solicitud = solicitudes[pago.evento_id]
        pago.frecuente = _es_frecuente(solicitud, pago.evento.fecha, primeras)


def construir_cuenta(evento, solicitud, primeras_realizadas, hoy):
    cliente = solicitud.cliente if solicitud else None
    frecuente = _es_frecuente(solicitud, evento.fecha, primeras_realizadas)
    vencimiento = evento.fecha
    if frecuente:
        vencimiento = evento.fecha + timedelta(days=DIAS_CREDITO_FRECUENTE)
    pagado = sum(pago.monto for pago in evento.pagos.all())
    return CuentaPorCobrar(
        evento=evento,
        cliente=cliente,
        frecuente=frecuente,
        total=total_evento(evento, solicitud),
        pagado=pagado,
        vencimiento=vencimiento,
        hoy=hoy,
    )


def cuentas_por_cobrar(hoy=None):
    """Eventos no cancelados que todavía tienen saldo pendiente."""
    hoy = hoy or timezone.localdate()
    eventos = list(
        Evento.objects.exclude(estado=Evento.Estado.CANCELADO)
        .prefetch_related("pagos", "servicios")
    )
    solicitudes = {
        s.evento_id: s
        for s in SolicitudCotizacion.objects.filter(evento__in=eventos)
        .select_related("cliente", "cotizacion")
    }
    primeras = _clientes_frecuentes(solicitudes.values())

    cuentas = []
    for evento in eventos:
        cuenta = construir_cuenta(evento, solicitudes.get(evento.pk), primeras, hoy)
        if cuenta.saldo > 0:
            cuentas.append(cuenta)

    cuentas.sort(key=lambda c: (-c.dias_atraso, c.vencimiento, c.evento.nombre))
    return cuentas


def cuenta_de_evento(evento, hoy=None):
    hoy = hoy or timezone.localdate()
    solicitud = (
        SolicitudCotizacion.objects.filter(evento=evento)
        .select_related("cliente", "cotizacion")
        .first()
    )
    primeras = _clientes_frecuentes([solicitud]) if solicitud else {}
    return construir_cuenta(evento, solicitud, primeras, hoy)
