from django.db import models
from django.db.models import Sum
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils import timezone

class Evento(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        CONFIRMADO = "confirmado", "Confirmado"
        REALIZADO = "realizado", "Realizado"
        CANCELADO = "cancelado", "Cancelado"

    nombre = models.CharField(max_length=120)
    tipo = models.CharField(max_length=80)
    fecha = models.DateField()
    hora = models.TimeField(null=True, blank=True)
    lugar = models.CharField(max_length=180)
    descripcion = models.TextField(blank=True)
    estado = models.CharField(
        max_length=12,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
    )
    cantidad_asistencia = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(1000000)],
                                                      verbose_name="Cantidad de asistentes")

    def __str__(self):
        return f"{self.nombre} - {self.fecha}"

    def clean(self):
        super().clean()

        if self.fecha and self.fecha < timezone.localdate():
            fecha_original = None
            if self.pk:
                fecha_original = type(self).objects.filter(pk=self.pk).values_list(
                    "fecha", flat=True
                ).first()

            # Permite conservar y editar eventos, pero no crear ni
            # cambiar un evento para que tenga una fecha pasada.
            if fecha_original != self.fecha:
                raise ValidationError({
                    "fecha": "La fecha del evento debe ser hoy o una fecha futura."
                })

        if not self.pk or self.estado == self.Estado.CANCELADO:
            return

        for uso in self.implementos_usados.select_related("implemento"):
            disponible = cantidad_disponible_para_evento(
                uso.implemento,
                self,
                excluir_evento_id=self.pk,
            )
            if uso.cantidad > disponible:
                raise ValidationError({
                    "fecha": (
                        f"No se puede asignar esta fecha: quedan {disponible} "
                        f"unidad(es) de {uso.implemento.nombre}, pero este evento "
                        f"tiene asignadas {uso.cantidad}."
                    )
                })

class Servicio(models.Model):
    nombre = models.CharField(max_length=180, unique=True)
    descripcion = models.TextField(blank=True)
    activo = models.BooleanField(default=True)

    def __str__(self):
        return self.nombre

class DetalleEvento(models.Model):
    evento = models.ForeignKey(Evento, on_delete=models.CASCADE, related_name="servicios")
    servicio = models.ForeignKey(Servicio, on_delete=models.PROTECT, related_name="eventos")
    precio_acordado = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["evento", "servicio"],
                name="servicio_unico_por_evento",
            )
        ]

    def __str__(self):
        return f"{self.servicio} - {self.evento}"

class Implemento(models.Model):
    class EstadoMantenimiento(models.TextChoices):
        OPERATIVO = "operativo", "Operativo"
        REVISION = "revision", "Revisión"
        EN_REPARACION = "en_reparacion", "En reparación"
        FUERA_SERVICIO = "fuera_servicio", "Fuera de Servicio"

    class PrioridadMantenimiento(models.TextChoices):
        BAJO = "bajo", "Bajo"
        MEDIO = "medio", "Medio"
        ALTO = "alto", "Alto"
        URGENTE = "urgente", "Urgente"

    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.TextField(blank=True)
    cantidad_disponible = models.PositiveIntegerField(default=0)
    stock_minimo = models.PositiveIntegerField(default=0, verbose_name="Stock mínimo")
    cantidad_en_mantenimiento = models.PositiveIntegerField(
        default=0, verbose_name="Unidades en mantenimiento"
    )
    activo = models.BooleanField(default=True)
    estado_mantenimiento = models.CharField(
        max_length=20,
        choices=EstadoMantenimiento.choices,
        default=EstadoMantenimiento.OPERATIVO,
        verbose_name="Estado de mantenimiento",
    )
    zona_mantenimiento = models.CharField(
        max_length=120, blank=True, verbose_name="Zona"
    )
    nota_mantenimiento = models.TextField(
        blank=True, verbose_name="Nota de mantenimiento"
    )
    prioridad_mantenimiento = models.CharField(
        max_length=10,
        choices=PrioridadMantenimiento.choices,
        default=PrioridadMantenimiento.BAJO,
        verbose_name="Prioridad",
    )
    fecha_ingreso = models.DateField(
        default=timezone.localdate,
        verbose_name="Fecha de ingreso a mantenimiento",
    )
    fecha_limite_mantenimiento = models.DateField(
        null=True, blank=True, verbose_name="Fecha límite"
    )
    costo_mantenimiento = models.DecimalField(
        max_digits=12,
        decimal_places=0,
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name="Costo de mantenimiento (CLP)",
    )

    def clean(self):
        super().clean()
        if self.cantidad_en_mantenimiento > self.cantidad_disponible:
            raise ValidationError({
                "cantidad_en_mantenimiento": (
                    "Las unidades en mantenimiento no pueden superar el stock total."
                )
            })

    def __str__(self):
        return self.nombre

class HistorialMantenimientoImplemento(models.Model):
    implemento = models.ForeignKey(
        Implemento,
        on_delete=models.PROTECT,
        related_name="historial_mantenimiento",
    )
    cantidad = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    zona = models.CharField(max_length=120, blank=True)
    nota = models.TextField(blank=True)
    prioridad = models.CharField(
        max_length=10,
        choices=Implemento.PrioridadMantenimiento.choices,
        default=Implemento.PrioridadMantenimiento.BAJO,
    )
    estado = models.CharField(
        max_length=20,
        choices=Implemento.EstadoMantenimiento.choices,
        default=Implemento.EstadoMantenimiento.REVISION,
    )
    fecha_ingreso = models.DateField()
    fecha_limite = models.DateField(null=True, blank=True)
    fecha_cierre = models.DateField(null=True, blank=True)
    costo_clp = models.DecimalField(
        max_digits=12,
        decimal_places=0,
        default=0,
        validators=[MinValueValidator(0)],
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="historial_mantenimientos_implementos",
    )
    fecha_registro = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-fecha_ingreso", "-pk")
        verbose_name = "historial de mantenimiento"
        verbose_name_plural = "historiales de mantenimiento"

    def __str__(self):
        return f"{self.implemento.nombre} · {self.fecha_ingreso}"

class MovimientoInventario(models.Model):
    class Tipo(models.TextChoices):
        STOCK_INICIAL = "stock_inicial", "Stock inicial"
        COMPRA = "compra", "Compra"
        BAJA_DANIO = "baja_danio", "Baja por daño"
        BAJA_PERDIDA = "baja_perdida", "Baja por pérdida"
        AJUSTE_ENTRADA = "ajuste_entrada", "Ajuste de inventario (entrada)"
        AJUSTE_SALIDA = "ajuste_salida", "Ajuste de inventario (salida)"

    ENTRADAS = (
        Tipo.STOCK_INICIAL,
        Tipo.COMPRA,
        Tipo.AJUSTE_ENTRADA,
    )

    implemento = models.ForeignKey(
        Implemento, on_delete=models.PROTECT, related_name="movimientos"
    )
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    cantidad = models.PositiveIntegerField()
    motivo = models.TextField()
    evento = models.ForeignKey(
        Evento, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="movimientos_inventario",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="movimientos_inventario",
    )
    fecha = models.DateTimeField(auto_now_add=True)
    stock_resultante = models.PositiveIntegerField()

    class Meta:
        ordering = ("-fecha", "-pk")

    @classmethod
    def es_entrada(cls, tipo):
        return tipo in cls.ENTRADAS

    @property
    def cantidad_firmada(self):
        signo = "+" if self.es_entrada(self.tipo) else "-"
        return f"{signo}{self.cantidad}"

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.implemento.nombre}"


class UsoImplemento(models.Model):
    evento = models.ForeignKey(Evento, on_delete=models.CASCADE, related_name="implementos_usados")
    implemento = models.ForeignKey(Implemento, on_delete=models.PROTECT, related_name="usos")
    cantidad = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    precio_unitario_acordado = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        verbose_name='Precio unitario acordado',
    )
    observaciones = models.TextField(blank=True)

    def clean(self):
        super().clean()
        if self.evento_id and self.implemento_id and self.cantidad is not None:
            disponible = cantidad_disponible_para_evento(
                self.implemento,
                self.evento,
                excluir_uso_id=self.pk,
            )
            if self.cantidad > disponible:
                raise ValidationError({
                    "cantidad": (
                        f"Para la fecha {self.evento.fecha}, solo quedan "
                        f"{disponible} unidad(es) de este implemento."
                    )
                })

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["evento", "implemento"],
                name="implemento_unico_por_evento",
            )
        ]

    def __str__(self):
        return f"{self.implemento} usado en {self.evento}"

    @property
    def subtotal_acordado(self):
        if self.precio_unitario_acordado is None:
            return None
        return self.cantidad * self.precio_unitario_acordado



def cantidad_disponible_para_mantenimiento(implemento):
    reservas_por_fecha = (
        UsoImplemento.objects
        .filter(implemento=implemento)
        .exclude(evento__estado=Evento.Estado.CANCELADO)
        .values("evento__fecha")
        .annotate(total=Sum("cantidad"))
        .values_list("total", flat=True)
    )
    maximo_reservado = max(reservas_por_fecha, default=0)
    return max(
        0,
        implemento.cantidad_disponible
        - implemento.cantidad_en_mantenimiento
        - maximo_reservado,
    )

def cantidad_disponible_para_evento(
    implemento,
    evento,
    excluir_uso_id=None,
    excluir_evento_id=None,
):
    
    reservas = UsoImplemento.objects.filter(
        implemento=implemento,
        evento__fecha=evento.fecha,
    ).exclude(evento__estado=Evento.Estado.CANCELADO)

    if excluir_uso_id:
        reservas = reservas.exclude(pk=excluir_uso_id)
    if excluir_evento_id:
        reservas = reservas.exclude(evento_id=excluir_evento_id)

    cantidad_reservada = reservas.aggregate(total=Sum("cantidad"))["total"] or 0
    return max(
        0,
        implemento.cantidad_disponible
        - implemento.cantidad_en_mantenimiento
        - cantidad_reservada,
    )

MEDIOS_PAGO = (
    ("transferencia", "Transferencia"),
    ("efectivo", "Efectivo"),
    ("tarjeta", "Tarjeta"),
)


class ParticipacionTrabajador(models.Model):
    evento = models.ForeignKey(Evento, on_delete=models.CASCADE, related_name="participaciones")
    trabajador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="participaciones_eventos")
    tarea = models.CharField(max_length=150)
    observaciones = models.TextField(blank=True)
    monto_pago = models.PositiveIntegerField(default=0, verbose_name='Monto a pagar')
    pagado = models.BooleanField(default=False, verbose_name='Pagado')
    fecha_pago = models.DateField(null=True, blank=True, verbose_name='Fecha de pago')
    medio_pago = models.CharField(
        max_length=15, blank=True, choices=MEDIOS_PAGO,
        verbose_name='Medio de pago',
    )
    comprobante_pago = models.FileField(
        upload_to="comprobantes_trabajadores/", blank=True, verbose_name='Comprobante'
    )
    pago_registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="pagos_trabajadores_registrados", verbose_name='Pago registrado por',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["evento", "trabajador"],
                name="participacion_unica_por_trabajador_y_evento",
            )
        ]

    def __str__(self):
        return f"{self.trabajador} - {self.evento}"

class FeedbackTrabajador(models.Model):
    participacion = models.OneToOneField(ParticipacionTrabajador, on_delete=models.CASCADE, related_name="feedback")
    evaluado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="feedback_realizados")
    calificacion = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comentario = models.TextField(blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Feedback de {self.participacion.trabajador}"


class PagoEvento(models.Model):
    """Pago que hace el cliente por un evento (abono o saldo)."""

    class Tipo(models.TextChoices):
        ABONO = "abono", "Abono"
        SALDO = "saldo", "Saldo"

    class Medio(models.TextChoices):
        TRANSFERENCIA = "transferencia", "Transferencia"
        EFECTIVO = "efectivo", "Efectivo"
        TARJETA = "tarjeta", "Tarjeta"

    evento = models.ForeignKey(Evento, on_delete=models.PROTECT, related_name="pagos")
    tipo = models.CharField(max_length=10, choices=Tipo.choices, default=Tipo.ABONO)
    medio = models.CharField(
        max_length=15, choices=Medio.choices, default=Medio.TRANSFERENCIA,
        verbose_name="Medio de pago",
    )
    monto = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    fecha = models.DateField(default=timezone.localdate)
    comprobante = models.FileField(upload_to="comprobantes/", blank=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="pagos_registrados",
    )
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-fecha", "-pk")
        verbose_name = "Pago de evento"
        verbose_name_plural = "Pagos de eventos"

    def __str__(self):
        return f"{self.get_tipo_display()} ${self.monto} · {self.evento.nombre}"
