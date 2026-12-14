from django import forms
from django.db import models
from django.utils import timezone
from datetime import time
import re
from eventos.models import (
    Evento,
    Servicio,
    Implemento,
    cantidad_disponible_para_evento,
)
from .models import (
    SolicitudCotizacion,
    Cotizacion,
    DetalleServicioCotizacion,
    DetalleImplementoCotizacion,
)

class SolicitudCotizacionForm(forms.ModelForm):
    HORARIOS_DISPONIBLES = tuple(
        (f"{hora:02d}:00", f"{hora:02d}:00")
        for hora in range(10, 22, 2)
    )
    hora = forms.TypedChoiceField(
        choices=HORARIOS_DISPONIBLES, coerce=time.fromisoformat, widget=forms.RadioSelect,
        required=True, label="Hora de inicio",
        help_text="Elige un horario disponible para la fecha y magnitud seleccionadas.",
    )
    class Meta:
        model = SolicitudCotizacion
        #lo que el cliente llena
        fields = ['nombre_evento',
                  'telefono_contacto',
                  'rut_contacto',
                  'servicio',
                  'fecha',
                  'hora',
                  'magnitud',
                  'lugar',
                  'cantidad_asistencia',
                  'comentario']
        #calendario y reloj para fecha y hora
        widgets = {
            'servicio': forms.Select(attrs={'class': 'form-select'}),
            'telefono_contacto': forms.TextInput(attrs={
                'type': 'tel', 'autocomplete': 'tel',
                'placeholder': 'Ej: +56 9 1234 5678', 'maxlength': '20',
            }),
            'rut_contacto': forms.TextInput(attrs={
                'autocomplete': 'off', 'placeholder': 'Ej: 12.345.678-5',
                'maxlength': '12',
            }),
            'fecha': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }
        help_texts = {
            'magnitud': 'Pequeño: ocupa 4 horas. Mediano: 8 horas. Grande: el día completo.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['servicio'].queryset = Servicio.objects.filter(
            activo=True
        ).order_by('nombre')
        self.fields['servicio'].required = True
        self.fields['telefono_contacto'].required = True
        self.fields['rut_contacto'].required = True
        # El navegador deshabilita los días anteriores a hoy en el calendario.
        self.fields['fecha'].widget.attrs['min'] = timezone.localdate().isoformat()

    def clean_telefono_contacto(self):
        telefono = self.cleaned_data.get('telefono_contacto', '').strip()
        if not re.fullmatch(r'[0-9+().\s-]+', telefono):
            raise forms.ValidationError('Escribe un teléfono usando números y separadores comunes.')
        digitos = re.sub(r'\D', '', telefono)
        if not 8 <= len(digitos) <= 15:
            raise forms.ValidationError('El teléfono debe tener entre 8 y 15 dígitos.')
        return telefono

    def clean_rut_contacto(self):
        rut = self.cleaned_data.get('rut_contacto', '').strip().upper()
        compacto = re.sub(r'[.\-\s]', '', rut)
        if not re.fullmatch(r'\d{7,8}[0-9K]', compacto):
            raise forms.ValidationError('Ingresa un RUT válido, por ejemplo 12.345.678-5.')

        cuerpo, digito = compacto[:-1], compacto[-1]
        suma = sum(
            int(numero) * multiplicador
            for numero, multiplicador in zip(reversed(cuerpo), (2, 3, 4, 5, 6, 7) * 2)
        )
        resto = 11 - (suma % 11)
        esperado = '0' if resto == 11 else 'K' if resto == 10 else str(resto)
        if digito != esperado:
            raise forms.ValidationError('El dígito verificador del RUT no es correcto.')

        cuerpo_formateado = f'{int(cuerpo):,}'.replace(',', '.')
        return f'{cuerpo_formateado}-{digito}'

    def clean_fecha(self):
        fecha = self.cleaned_data.get('fecha')
        if fecha and fecha < timezone.localdate():
            raise forms.ValidationError('La fecha del evento no puede ser anterior a hoy.')
        return fecha

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('magnitud') == 'GRA' and cleaned_data.get('hora') and cleaned_data['hora'] != time(10, 0):
            self.add_error('hora', 'Los eventos grandes comienzan a las 10:00 porque ocupan el día completo.')
        return cleaned_data

class CotizacionForm(forms.ModelForm):
    class Meta:
        model = Cotizacion
        #lo que llena el administrador, la solicitud y el estado los asigna el sistema
        # El precio se calcula sumando las líneas de servicio e implementos.
        fields = ['descripcion']
        widgets = {
            'descripcion': forms.Textarea(attrs={'rows': 4}),
        }


class DetalleServicioCotizacionForm(forms.ModelForm):
    class Meta:
        model = DetalleServicioCotizacion
        fields = ('servicio', 'precio_acordado')
        widgets = {
            'servicio': forms.Select(attrs={'class': 'form-select'}),
            'precio_acordado': forms.NumberInput(attrs={
                'class': 'form-control', 'min': 0, 'step': '0.01'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        disponibles = Servicio.objects.filter(activo=True)
        if self.instance.pk and self.instance.servicio_id:
            disponibles = Servicio.objects.filter(
                models.Q(activo=True) | models.Q(pk=self.instance.servicio_id)
            )
        self.fields['servicio'].queryset = disponibles.order_by('nombre')


class DetalleImplementoCotizacionForm(forms.ModelForm):
    class Meta:
        model = DetalleImplementoCotizacion
        fields = ('implemento', 'cantidad', 'precio_unitario')
        widgets = {
            'implemento': forms.Select(attrs={'class': 'form-select'}),
            'cantidad': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'precio_unitario': forms.NumberInput(attrs={
                'class': 'form-control', 'min': 0, 'step': '0.01'
            }),
        }

    def __init__(self, *args, fecha_evento=None, **kwargs):
        super().__init__(*args, **kwargs)
        if fecha_evento is None and self.instance.pk:
            fecha_evento = self.instance.cotizacion.solicitud.fecha
        self.fecha_evento = fecha_evento

        disponibles = Implemento.objects.filter(activo=True)
        if self.instance.pk and self.instance.implemento_id:
            disponibles = Implemento.objects.filter(
                models.Q(activo=True) | models.Q(pk=self.instance.implemento_id)
            )
        self.fields['implemento'].queryset = disponibles.order_by('nombre')
        self.fields['cantidad'].help_text = (
            f'Stock calculado para el {self.fecha_evento:%d/%m/%Y}.'
            if self.fecha_evento else 'La cantidad se comprobará con el stock disponible.'
        )

    def clean(self):
        cleaned_data = super().clean()
        implemento = cleaned_data.get('implemento')
        cantidad = cleaned_data.get('cantidad')

        if implemento and cantidad and self.fecha_evento:
            evento_consulta = Evento(fecha=self.fecha_evento)
            disponible = cantidad_disponible_para_evento(implemento, evento_consulta)
            if cantidad > disponible:
                self.add_error(
                    'cantidad',
                    f'Para el {self.fecha_evento:%d/%m/%Y} solo hay '
                    f'{disponible} unidad(es) disponibles de {implemento.nombre}.',
                )
        return cleaned_data



