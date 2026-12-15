"""Resumen anual del panel de administración.

Reglas usadas:
- Eventos del año: eventos no cancelados cuya fecha cae en el año.
- Cobrado a clientes: pagos de clientes (PagoEvento) registrados en el año.
- Pagado a trabajadores: pagos a trabajadores marcados como pagados en el año.
- Mantenciones: costo de las mantenciones que ingresaron en el año.
- Margen: cobrado − trabajadores − mantenciones.
- Si el año consultado es el actual, la comparación con el año anterior se
  hace hasta la misma fecha (ej.: 01-01 al 14-12 de ambos años), para no
  comparar un año a medias con uno completo.
- Implementos más utilizados: en cuántos eventos del año salió cada
  implemento y cuántas unidades se usaron en total.
"""
from dataclasses import dataclass
from datetime import date

from django.db.models import Count, Q, Sum
from django.db.models.functions import ExtractMonth

from .models import (
    Evento,
    HistorialMantenimientoImplemento,
    Implemento,
    PagoEvento,
    ParticipacionTrabajador,
    UsoImplemento,
)

MESES_CORTOS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
MESES_LARGOS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]
ORDEN_EVENTOS = "eventos"
ORDEN_UNIDADES = "unidades"
ALTO_MAXIMO_BARRA = 170  # px


def anios_disponibles(hoy):
    """Años con eventos registrados, del más reciente al más antiguo.

    Siempre incluye el año actual, aunque todavía no tenga eventos.
    """
    anios = {d.year for d in Evento.objects.dates("fecha", "year")}
    anios.add(hoy.year)
    return sorted(anios, reverse=True)


def anio_consultado(request, hoy, disponibles):
    """Lee ?anio=AAAA; si no viene o no tiene datos, usa el año actual."""
    try:
        anio = int(request.GET.get("anio", ""))
    except ValueError:
        return hoy.year
    return anio if anio in disponibles else hoy.year


def _eventos_del_anio(anio):
    return Evento.objects.filter(fecha__year=anio).exclude(estado=Evento.Estado.CANCELADO)


def _rango(anio, hasta=None):
    """Del 1 de enero del año hasta `hasta` (o el 31 de diciembre)."""
    fin = date(anio, 12, 31)
    if hasta is not None:
        try:
            fin = hasta.replace(year=anio)
        except ValueError:  # 29 de febrero en un año no bisiesto
            fin = date(anio, 2, 28)
    return date(anio, 1, 1), fin


@dataclass
class Totales:
    eventos: int
    realizados: int
    cobrado: int
    trabajadores: int
    mantenciones: int

    @property
    def margen(self):
        return self.cobrado - self.trabajadores - self.mantenciones


def totales(anio, hasta=None):
    inicio, fin = _rango(anio, hasta)
    eventos = Evento.objects.filter(fecha__range=(inicio, fin)).exclude(
        estado=Evento.Estado.CANCELADO,
    ).aggregate(
        total=Count("pk"),
        realizados=Count("pk", filter=Q(estado=Evento.Estado.REALIZADO)),
    )
    cobrado = PagoEvento.objects.filter(fecha__range=(inicio, fin)).aggregate(
        total=Sum("monto"),
    )["total"] or 0
    trabajadores = ParticipacionTrabajador.objects.filter(
        pagado=True, fecha_pago__range=(inicio, fin),
    ).aggregate(total=Sum("monto_pago"))["total"] or 0
    mantenciones = HistorialMantenimientoImplemento.objects.filter(
        fecha_ingreso__range=(inicio, fin),
    ).aggregate(total=Sum("costo_clp"))["total"] or 0
    return Totales(
        eventos=eventos["total"],
        realizados=eventos["realizados"],
        cobrado=int(cobrado),
        trabajadores=int(trabajadores),
        mantenciones=int(mantenciones),
    )


@dataclass
class Indicador:
    titulo: str
    valor: int
    anterior: int | None
    es_dinero: bool = False
    sube_es_bueno: bool = True
    detalle: str = ""

    @property
    def variacion(self):
        """Porcentaje de cambio frente al año anterior (None si no hay base)."""
        if not self.anterior:
            return None
        return round((self.valor - self.anterior) * 100 / abs(self.anterior))

    @property
    def variacion_abs(self):
        return abs(self.variacion) if self.variacion is not None else None

    @property
    def tendencia(self):
        """'buena', 'mala' o 'neutra', para el color de la variación."""
        if self.variacion is None or self.variacion == 0:
            return "neutra"
        sube = self.variacion > 0
        return "buena" if sube == self.sube_es_bueno else "mala"


def indicadores(actual, anterior):
    """Las cuatro tarjetas de arriba. `anterior` puede ser None."""
    a = anterior
    return [
        Indicador("Eventos del año", actual.eventos, a.eventos if a else None,
                  detalle=f"{actual.realizados} realizados"),
        Indicador("Cobrado a clientes", actual.cobrado, a.cobrado if a else None, es_dinero=True),
        Indicador("Pagado a trabajadores", actual.trabajadores, a.trabajadores if a else None,
                  es_dinero=True, sube_es_bueno=False),
        Indicador("Margen", actual.margen, a.margen if a else None, es_dinero=True,
                  detalle="Cobrado − trabajadores − mantenciones"),
    ]


@dataclass
class MesGrafico:
    numero: int
    eventos: int
    eventos_anterior: int
    alto: int = 0
    alto_anterior: int = 0

    @property
    def etiqueta(self):
        return MESES_CORTOS[self.numero - 1]

    @property
    def nombre(self):
        return MESES_LARGOS[self.numero - 1]


def _eventos_por_mes(anio):
    filas = (
        _eventos_del_anio(anio)
        .annotate(mes=ExtractMonth("fecha"))
        .values("mes")
        .annotate(total=Count("pk"))
    )
    por_mes = {f["mes"]: f["total"] for f in filas}
    return [por_mes.get(m, 0) for m in range(1, 13)]


def eventos_por_mes(anio, comparar):
    actual = _eventos_por_mes(anio)
    anterior = _eventos_por_mes(anio - 1) if comparar else [0] * 12
    meses = [MesGrafico(i + 1, actual[i], anterior[i]) for i in range(12)]
    mayor = max(actual + anterior + [1])
    for mes in meses:
        if mes.eventos:
            mes.alto = max(4, round(mes.eventos * ALTO_MAXIMO_BARRA / mayor))
        if mes.eventos_anterior:
            mes.alto_anterior = max(4, round(mes.eventos_anterior * ALTO_MAXIMO_BARRA / mayor))
    return meses


def mes_mas_fuerte(meses):
    mejor = max(meses, key=lambda m: m.eventos)
    return mejor if mejor.eventos else None


@dataclass
class TipoEvento:
    nombre: str
    total: int
    porcentaje: int = 0
    ancho: int = 0


def eventos_por_tipo(anio, total_eventos):
    filas = (
        _eventos_del_anio(anio)
        .values("tipo")
        .annotate(total=Count("pk"))
        .order_by("-total", "tipo")
    )
    tipos = [TipoEvento(f["tipo"] or "Sin tipo", f["total"]) for f in filas]
    mayor = tipos[0].total if tipos else 1
    for tipo in tipos:
        tipo.porcentaje = round(tipo.total * 100 / total_eventos) if total_eventos else 0
        tipo.ancho = max(3, round(tipo.total * 100 / mayor))
    return tipos


@dataclass
class UsoAnual:
    implemento_id: int
    nombre: str
    eventos: int
    unidades: int
    puesto: int = 0
    puesto_anterior: int | None = None
    porcentaje_eventos: int = 0
    ancho: int = 0

    @property
    def cambio_puesto(self):
        """Positivo si subió en el ranking, negativo si bajó."""
        if self.puesto_anterior is None:
            return None
        return self.puesto_anterior - self.puesto

    @property
    def cambio_puesto_abs(self):
        cambio = self.cambio_puesto
        return abs(cambio) if cambio is not None else None


def _usos_del_anio(anio):
    filas = (
        UsoImplemento.objects.filter(evento__fecha__year=anio)
        .exclude(evento__estado=Evento.Estado.CANCELADO)
        .values("implemento_id", "implemento__nombre")
        .annotate(eventos=Count("evento", distinct=True), unidades=Sum("cantidad"))
    )
    return [
        UsoAnual(f["implemento_id"], f["implemento__nombre"], f["eventos"], f["unidades"] or 0)
        for f in filas
    ]


def _ordenar(usos, orden):
    campo = "unidades" if orden == ORDEN_UNIDADES else "eventos"
    usos.sort(key=lambda u: (-getattr(u, campo), u.nombre))
    for puesto, uso in enumerate(usos, start=1):
        uso.puesto = puesto
    return usos


def implementos_mas_usados(anio, total_eventos, orden=ORDEN_EVENTOS, comparar=True, limite=10):
    """Ranking de implementos del año, con su puesto en el año anterior.

    Devuelve (ranking, nombres de implementos que no se usaron en el año).
    """
    usos = _ordenar(_usos_del_anio(anio), orden)
    usados = {u.implemento_id for u in usos}
    sin_uso = list(
        Implemento.objects.exclude(pk__in=usados).order_by("nombre").values_list("nombre", flat=True)
    )
    if comparar:
        puestos_anteriores = {
            u.implemento_id: u.puesto for u in _ordenar(_usos_del_anio(anio - 1), orden)
        }
        for uso in usos:
            uso.puesto_anterior = puestos_anteriores.get(uso.implemento_id)
    usos = usos[:limite]
    campo = "unidades" if orden == ORDEN_UNIDADES else "eventos"
    mayor = getattr(usos[0], campo) if usos else 1
    for uso in usos:
        uso.porcentaje_eventos = round(uso.eventos * 100 / total_eventos) if total_eventos else 0
        uso.ancho = max(3, round(getattr(uso, campo) * 100 / mayor)) if mayor else 0
    return usos, sin_uso
