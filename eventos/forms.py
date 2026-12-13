from django import forms
from django.db.models import Sum
from django.contrib.auth import get_user_model
from django.utils import timezone
from .models import (
    Evento,
    DetalleEvento,
    Implemento,
    MovimientoInventario,
    UsoImplemento,
    ParticipacionTrabajador,
    FeedbackTrabajador,
    PagoEvento,
    cantidad_disponible_para_evento,
    cantidad_disponible_para_mantenimiento,
)

class EventoForm(forms.ModelForm):
    class Meta:
        model = Evento
        fields = (
            "nombre",
            "tipo",
            "fecha",
            "hora",
            "lugar",
            "descripcion",
            "estado",
        )

        widgets = {
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "hora": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        hoy = timezone.localdate()
        if not self.instance.pk or self.instance.fecha >= hoy:
            self.fields["fecha"].widget.attrs["min"] = hoy.isoformat()

        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                clase = "form-select"
            else:
                clase = "form-control"

            field.widget.attrs["class"] = clase

class DetalleEventoForm(forms.ModelForm):
    class Meta:
        model = DetalleEvento
        fields = ("servicio", "precio_acordado")
        widgets = {
            "servicio": forms.Select(attrs={"class": "form-select"}),
            "precio_acordado": forms.NumberInput(attrs={"class": "form-control", "min": 0, "step": "0.01"}),
        }


class EditarDetalleEventoForm(forms.ModelForm):
    class Meta:
        model = DetalleEvento
        fields = ("servicio", "precio_acordado")
        widgets = {
            "servicio": forms.Select(attrs={"class": "form-select"}),
            "precio_acordado": forms.NumberInput(
                attrs={"class": "form-control", "min": 0, "step": "0.01"}
            ),
        }

    def __init__(self, *args, evento=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.evento = evento

    def clean(self):
        cleaned_data = super().clean()
        servicio = cleaned_data.get("servicio")

        if self.evento and servicio:
            repetido = DetalleEvento.objects.filter(
                evento=self.evento,
                servicio=servicio,
            ).exclude(pk=self.instance.pk)
            if repetido.exists():
                self.add_error("servicio", "Este servicio ya está agregado al evento.")

        return cleaned_data

class UsoImplemtosForm(forms.ModelForm):
    class Meta:
        model = UsoImplemento
        fields = ("implemento", "cantidad", "observaciones")
        widgets = {
            "implemento": forms.Select(attrs={"class": "form-select"}),
            "cantidad": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, evento=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.evento = evento
        implementos = Implemento.objects.filter(
            activo=True,
            cantidad_disponible__gt=0,
        ).order_by("nombre")

        if self.evento:
            disponibles = [
                implemento.pk
                for implemento in implementos
                if cantidad_disponible_para_evento(implemento, self.evento) > 0
            ]
            implementos = implementos.filter(pk__in=disponibles)

        self.fields["implemento"].queryset = implementos
        if not implementos.exists():
            self.fields["implemento"].empty_label = "No hay implementos disponibles"

    def clean(self):
        cleaned_data = super().clean()
        implemento = cleaned_data.get("implemento")
        cantidad = cleaned_data.get("cantidad")

        if self.evento and implemento and cantidad:
            disponible = cantidad_disponible_para_evento(implemento, self.evento)
            if cantidad > disponible:
                self.add_error(
                    "cantidad",
                    f"Para la fecha {self.evento.fecha}, solo quedan "
                    f"{disponible} unidad(es) de este implemento.",
                )

        return cleaned_data

class ImplementoInventarioForm(forms.ModelForm):
    cantidad_inicial = forms.IntegerField(
        min_value=0,
        initial=0,
        label="Stock inicial",
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 0}),
    )

    class Meta:
        model = Implemento
        fields = ("nombre", "descripcion", "stock_minimo", "activo")
        widgets = {
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "descripcion": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "stock_minimo": forms.NumberInput(attrs={"class": "form-control", "min": 0}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields.pop("cantidad_inicial")


class MovimientoInventarioForm(forms.ModelForm):
    cantidad = forms.IntegerField(
        min_value=1,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 1}),
    )

    class Meta:
        model = MovimientoInventario
        fields = ("tipo", "cantidad", "motivo", "evento")
        widgets = {
            "tipo": forms.Select(attrs={"class": "form-select"}),
            "motivo": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "evento": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, implemento=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.implemento = implemento
        self.fields["tipo"].choices = [
            (value, label)
            for value, label in MovimientoInventario.Tipo.choices
            if value != MovimientoInventario.Tipo.STOCK_INICIAL
        ]
        self.fields["evento"].required = False
        self.fields["evento"].queryset = Evento.objects.order_by("-fecha", "nombre")


class EditarUsoImplementoForm(forms.ModelForm):
    class Meta:
        model = UsoImplemento
        fields = ("cantidad", "observaciones")
        widgets = {
            "cantidad": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

class ParticipacionTrabajadorForm(forms.ModelForm):
    class Meta:
        model = ParticipacionTrabajador
        fields = ("trabajador", "tarea", "observaciones")
        widgets = {
            "trabajador": forms.Select(attrs={"class": "form-select"}),
            "tarea": forms.TextInput(attrs={"class": "form-control"}),
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        Usuario = get_user_model()
        self.fields["trabajador"].queryset = Usuario.objects.filter(perfil__rol__nombre="Trabajador").order_by("username")


class EditarParticipacionTrabajadorForm(forms.ModelForm):
    class Meta:
        model = ParticipacionTrabajador
        fields = ("trabajador", "tarea", "observaciones", "monto_pago", "pagado", "fecha_pago")
        widgets = {
            "trabajador": forms.Select(attrs={"class": "form-select"}),
            "tarea": forms.TextInput(attrs={"class": "form-control"}),
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "monto_pago": forms.NumberInput(attrs={"class": "form-control", "min": 0}),
            "pagado": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "fecha_pago": forms.DateInput(attrs={"class": "form-control", "type": "date"}, format = "%Y-%m-%d"),
        }

    def __init__(self, *args, evento=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.evento = evento
        Usuario = get_user_model()
        self.fields["trabajador"].queryset = Usuario.objects.filter(
            perfil__rol__nombre="Trabajador"
        ).order_by("username")

    def clean(self):
        cleaned_data = super().clean()
        trabajador = cleaned_data.get("trabajador")

        if self.evento and trabajador:
            repetido = ParticipacionTrabajador.objects.filter(
                evento=self.evento,
                trabajador=trabajador,
            ).exclude(pk=self.instance.pk)
            if repetido.exists():
                self.add_error(
                    "trabajador",
                    "Este trabajador ya está asignado a este evento.",
                )

            if (
                self.instance.pk
                and trabajador.pk != self.instance.trabajador_id
                and FeedbackTrabajador.objects.filter(
                    participacion=self.instance
                ).exists()
            ):
                self.add_error(
                    "trabajador",
                    "No puedes cambiar al trabajador porque esta participación ya tiene feedback.",
                )

        #validaciones del pago del trabajador
        monto_pago = cleaned_data.get("monto_pago")
        pagado = cleaned_data.get("pagado")
        fecha_pago = cleaned_data.get("fecha_pago")
        if monto_pago is not None and monto_pago > 10000000:
            self.add_error("monto_pago", "El monto no puede ser mayor a $10000000.")
        if pagado and not monto_pago:
            self.add_error("monto_pago", "Para marcarlo como pagado el monto debe ser mayor a 0.")
        if pagado and not fecha_pago:
            self.add_error("fecha_pago", "Indica la fecha en que se pagó.")
        if fecha_pago and not pagado:
            self.add_error("pagado", "Si tiene fecha de pago, márcalo como pagado.")
        if fecha_pago and fecha_pago > timezone.localdate():
            self.add_error("fecha_pago", "La fecha de pago no puede ser futura.")

        return cleaned_data


class FeedbackTrabajadorForm(forms.ModelForm):
    class Meta:
        model = FeedbackTrabajador
        fields = ("calificacion", "comentario")
        widgets = {
            "calificacion": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 5}),
            "comentario": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

class AgregarMantenimientoForm(forms.Form):
    implemento = forms.ModelChoiceField(
        queryset=Implemento.objects.none(),
        label="Implemento",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    zona_mantenimiento = forms.CharField(
        max_length=120,
        label="Zona",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    nota_mantenimiento = forms.CharField(
        required=False,
        label="Nota de mantenimiento",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )
    cantidad_en_mantenimiento = forms.IntegerField(
        min_value=1,
        label="Unidades que ingresan a mantenimiento",
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 1}),
    )
    prioridad_mantenimiento = forms.ChoiceField(
        choices=Implemento.PrioridadMantenimiento.choices,
        initial=Implemento.PrioridadMantenimiento.BAJO,
        label="Prioridad",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    fecha_ingreso = forms.DateField(
        label="Fecha de ingreso a mantenimiento",
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}),
    )
    fecha_limite_mantenimiento = forms.DateField(
        label="Fecha límite",
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}),
    )
    costo_mantenimiento = forms.DecimalField(
        min_value=0,
        max_digits=12,
        decimal_places=0,
        initial=0,
        label="Costo de mantenimiento (CLP)",
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 0, "step": 1}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        ids_disponibles = [
            item.pk
            for item in Implemento.objects.filter(activo=True).only(
                "pk", "cantidad_disponible", "cantidad_en_mantenimiento"
            )
            if item.cantidad_disponible > item.cantidad_en_mantenimiento
        ]
        self.fields["implemento"].queryset = Implemento.objects.filter(
            pk__in=ids_disponibles
        ).order_by("nombre")
        fecha_minima = timezone.localdate().isoformat()
        self.fields["fecha_ingreso"].widget.attrs["min"] = fecha_minima
        self.fields["fecha_limite_mantenimiento"].widget.attrs["min"] = fecha_minima

    def clean_fecha_ingreso(self):
        fecha = self.cleaned_data["fecha_ingreso"]
        if fecha < timezone.localdate():
            raise forms.ValidationError(
                "La fecha de ingreso no puede ser una fecha pasada."
            )
        return fecha

    def clean_fecha_limite_mantenimiento(self):
        fecha = self.cleaned_data["fecha_limite_mantenimiento"]
        if fecha < timezone.localdate():
            raise forms.ValidationError(
                "La fecha límite no puede ser una fecha pasada."
            )
        return fecha

    def clean(self):
        cleaned_data = super().clean()
        ingreso = cleaned_data.get("fecha_ingreso")
        limite = cleaned_data.get("fecha_limite_mantenimiento")
        implemento = cleaned_data.get("implemento")
        cantidad = cleaned_data.get("cantidad_en_mantenimiento")
        if implemento and cantidad:
            unidades_libres = cantidad_disponible_para_mantenimiento(implemento)
            if cantidad > unidades_libres:
                self.add_error(
                    "cantidad_en_mantenimiento",
                    f"Quedan {unidades_libres} unidad(es) disponibles para enviar "
                    f"a mantenimiento de {implemento.nombre}.",
                )
        if ingreso and limite and limite < ingreso:
            self.add_error(
                "fecha_limite_mantenimiento",
                "La fecha límite debe ser igual o posterior a la fecha de ingreso.",
            )
        return cleaned_data


class EstadoMantenimientoForm(forms.Form):
    estado_mantenimiento = forms.ChoiceField(
        choices=Implemento.EstadoMantenimiento.choices,
        label="Estado",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
class EstadoMantenimientoForm(forms.ModelForm):
    class Meta:
        model = Implemento
        fields = ("estado_mantenimiento",)
        widgets = {
            "estado_mantenimiento": forms.Select(
                attrs={"class": "form-select"}
            ),
        }


class PagoEventoForm(forms.ModelForm):
    class Meta:
        model = PagoEvento
        fields = ("monto", "fecha", "tipo", "medio", "comprobante")
        widgets = {
            "monto": forms.NumberInput(attrs={"class": "form-control", "min": 1, "step": 1}),
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"class": "form-control", "type": "date"}),
            "tipo": forms.Select(attrs={"class": "form-select"}),
            "medio": forms.Select(attrs={"class": "form-select"}),
            "comprobante": forms.ClearableFileInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, saldo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.saldo = saldo
        if saldo:
            self.fields["monto"].widget.attrs["max"] = saldo
            self.initial.setdefault("monto", saldo)

    def clean_monto(self):
        monto = self.cleaned_data["monto"]
        if self.saldo is not None and monto > self.saldo:
            raise forms.ValidationError(
                f"El monto no puede superar el saldo pendiente (${self.saldo:,}).".replace(",", ".")
            )
        return monto

    def clean_fecha(self):
        fecha = self.cleaned_data["fecha"]
        if fecha > timezone.localdate():
            raise forms.ValidationError("La fecha del pago no puede ser futura.")
        return fecha


class PagoTrabajadorForm(forms.ModelForm):
    """Registra el pago a un trabajador por su participación en un evento."""

    MONTO_MAXIMO = 10000000

    class Meta:
        model = ParticipacionTrabajador
        fields = ("monto_pago", "fecha_pago", "medio_pago", "comprobante_pago")
        labels = {
            "monto_pago": "Monto pagado",
            "fecha_pago": "Fecha de pago",
            "medio_pago": "Medio de pago",
            "comprobante_pago": "Comprobante (opcional)",
        }
        widgets = {
            "monto_pago": forms.NumberInput(attrs={"class": "form-control", "min": 1, "step": 1}),
            "fecha_pago": forms.DateInput(format="%Y-%m-%d", attrs={"class": "form-control", "type": "date"}),
            "medio_pago": forms.Select(attrs={"class": "form-select"}),
            "comprobante_pago": forms.ClearableFileInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        hoy = timezone.localdate()
        self.fields["monto_pago"].required = True
        self.fields["fecha_pago"].required = True
        self.fields["medio_pago"].required = True
        self.fields["medio_pago"].choices = [("", "Selecciona un medio")] + list(
            self.fields["medio_pago"].choices
        )[1:]
        self.fields["fecha_pago"].widget.attrs["max"] = hoy.isoformat()
        self.fields["monto_pago"].widget.attrs["max"] = self.MONTO_MAXIMO
        if not self.is_bound:
            # Los valores vacíos del trabajador se reemplazan por sugerencias
            if not self.initial.get("fecha_pago"):
                self.initial["fecha_pago"] = hoy
            if not self.initial.get("medio_pago"):
                self.initial["medio_pago"] = "transferencia"
            if not self.instance.monto_pago:
                self.initial["monto_pago"] = None

    def clean_monto_pago(self):
        monto = self.cleaned_data["monto_pago"]
        if not monto or monto <= 0:
            raise forms.ValidationError("El monto debe ser mayor a 0.")
        if monto > self.MONTO_MAXIMO:
            raise forms.ValidationError("El monto no puede ser mayor a $10.000.000.")
        return monto

    def clean_fecha_pago(self):
        fecha = self.cleaned_data["fecha_pago"]
        if fecha > timezone.localdate():
            raise forms.ValidationError("La fecha de pago no puede ser futura.")
        return fecha
