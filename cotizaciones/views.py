from collections import Counter
from functools import wraps

from django.shortcuts import render, redirect, get_object_or_404
from django.http import Http404, JsonResponse
from django.core.exceptions import PermissionDenied
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.db import transaction
from django.core.exceptions import ValidationError
from decimal import Decimal
from datetime import datetime, timedelta, time
from eventos.decorators import administrador_required
from registro.models import Perfil
from eventos.models import Evento, DetalleEvento, UsoImplemento, Implemento
from .models import SolicitudCotizacion, Cotizacion, DetalleServicioCotizacion, DetalleImplementoCotizacion
def cliente_required(view_func):
    """Permite estas vistas solo a usuarios autenticados con rol Cliente."""
    @login_required(login_url="iniciar_sesion")
    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        es_cliente = Perfil.objects.filter(
            user=request.user,
            rol__nombre="Cliente",
        ).exists()
        if not es_cliente:
            raise PermissionDenied("Esta sección está disponible para clientes.")
        return view_func(request, *args, **kwargs)

    return wrapped_view


from .forms import (
    SolicitudCotizacionForm,
    CotizacionForm,
    DetalleServicioCotizacionForm,
    DetalleImplementoCotizacionForm,
)

#recalcula el total de la cotizacion y la deja en borrador
def _guardar_total_cotizacion(cotizacion):
    cotizacion.precio = cotizacion.calcular_total()
    cotizacion.estado = 'BOR'
    cotizacion.save(update_fields=['precio', 'estado'])

#funcion auxiliar: revisa si la fecha y hora estan libres segun la magnitud
def _fecha_disponible(fecha, hora, magnitud, excluir_pk=None):
    #solo bloquean las solicitudes ya aceptadas de ese mismo dia
    ocupadas = SolicitudCotizacion.objects.filter(fecha=fecha, estado='ACE').exclude(pk=excluir_pk)
    if not ocupadas.exists():
        return True
    #un evento grande ocupa el dia completo
    if magnitud == 'GRA' or ocupadas.filter(magnitud='GRA').exists():
        return False
    #los pequeños y medianos ocupan algunas horas, se revisa que no se crucen
    inicio = datetime.combine(fecha, hora)
    fin = inicio + timedelta(hours=SolicitudCotizacion.HORAS_BLOQUEO[magnitud])
    for otra in ocupadas:
        otra_inicio = datetime.combine(otra.fecha, otra.hora)
        otra_fin = otra_inicio + timedelta(hours=SolicitudCotizacion.HORAS_BLOQUEO[otra.magnitud])
        if inicio < otra_fin and otra_inicio < fin:
            return False
    return True


HORARIOS_COTIZACION = tuple(time(hour=hora) for hora in range(10, 22, 2))


@cliente_required
def horarios_disponibles(request):
    fecha = parse_date(request.GET.get("fecha", ""))
    magnitud = request.GET.get("magnitud", "")
    validas = {codigo for codigo, _ in SolicitudCotizacion.MAGNITUDES}
    if fecha is None or magnitud not in validas:
        return JsonResponse({"error": "Fecha o magnitud no válida.", "horarios": []}, status=400)

    horarios = []
    for hora in HORARIOS_COTIZACION:
        disponible = (
            fecha >= timezone.localdate()
            and (magnitud != "GRA" or hora == time(10, 0))
            and _fecha_disponible(fecha, hora, magnitud)
        )
        horarios.append({"valor": hora.strftime("%H:%M"), "disponible": disponible})

    mensaje = ""
    if fecha < timezone.localdate():
        mensaje = "La fecha del evento no puede ser anterior a hoy."
    return JsonResponse({"horarios": horarios, "mensaje": mensaje})


#COTIZACIONES DEL CLIENTE
@cliente_required
def crear_cotizacion(request):
    datos = request.POST if request.method == "POST" else None
    form = SolicitudCotizacionForm(datos)
    if request.method == "POST" and form.is_valid():
        fecha = form.cleaned_data["fecha"]
        hora = form.cleaned_data["hora"]
        magnitud = form.cleaned_data["magnitud"]
        if not _fecha_disponible(fecha, hora, magnitud):
            form.add_error("hora", "Ese horario acaba de ocuparse. Elige otro bloque disponible.")
        else:
            solicitud = form.save(commit=False)
            solicitud.cliente = request.user
            solicitud.tipo_evento = solicitud.servicio.nombre
            solicitud.save()
            messages.success(request, "Cotización enviada correctamente.")
            return redirect("mis_cotizaciones")
    return render(
        request,
        "cotizaciones/cliente/cotizacion_form.html",
        {"form": form, "accion": "Solicitar"},
    )

@cliente_required
def mis_cotizaciones(request):
    #el cliente solo ve sus propias cotizaciones
    cotizaciones = SolicitudCotizacion.objects.filter(cliente=request.user).select_related('cotizacion').order_by('-created_at')
    conteo_estados = Counter(cotizacion.estado for cotizacion in cotizaciones)
    return render(
        request,
        "cotizaciones/cliente/mis_cotizaciones.html",
        {
            "cotizaciones": cotizaciones,
            "solicitudes_pendientes": conteo_estados["PEN"],
            "solicitudes_aceptadas": conteo_estados["ACE"],
        },
    )

@cliente_required
def detalle_cotizacion(request, pk):
    solicitud = get_object_or_404(SolicitudCotizacion, pk=pk, cliente=request.user)
    respuesta = Cotizacion.objects.filter(solicitud=solicitud, estado__in=['ENV', 'ACE', 'REC']).select_related(
        "administrador"
    ).prefetch_related("detalles_servicios__servicio", "detalles_implementos__implemento").first()
    return render(
        request,
        'cotizaciones/cliente/cotizacion_detail.html',
        {'obj': solicitud, 'respuesta': respuesta},
    )


@cliente_required
@transaction.atomic
def aceptar_cotizacion(request, pk):
    if request.method != 'POST':
        return redirect('detalle_cotizacion', pk=pk)

    solicitud_sin_bloquear = get_object_or_404(
        SolicitudCotizacion, pk=pk, cliente=request.user
    )
    # Serializa aceptaciones del mismo día en bases de datos que soportan
    # select_for_update; todas las solicitudes del día se bloquean en orden.
    list(
        SolicitudCotizacion.objects.select_for_update()
        .filter(fecha=solicitud_sin_bloquear.fecha)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    solicitud = get_object_or_404(
        SolicitudCotizacion.objects.select_for_update(), pk=pk, cliente=request.user
    )
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update().prefetch_related(
            'detalles_servicios__servicio', 'detalles_implementos__implemento'
        ),
        solicitud=solicitud,
    )

    if solicitud.evento_id:
        messages.info(request, 'Esta cotización ya fue convertida en evento.')
        return redirect('detalle_cotizacion', pk=pk)
    if cotizacion.estado != 'ENV':
        messages.info(request, 'Esta cotización ya no está disponible para aceptar.')
        return redirect('detalle_cotizacion', pk=pk)
    if not cotizacion.detalles_implementos.exists():
        messages.error(request, 'La cotización no tiene implementos detallados. Contacta al administrador para que la actualice.')
        return redirect('detalle_cotizacion', pk=pk)
    #que la fecha y hora no hayan sido ocupadas por otro evento aceptado
    if not _fecha_disponible(solicitud.fecha, solicitud.hora, solicitud.magnitud, excluir_pk=solicitud.pk):
        messages.error(request, 'Esa fecha y hora ya fue ocupada por otro evento.')
        return redirect('detalle_cotizacion', pk=pk)

    try:
        with transaction.atomic():
            # Bloquea el stock mientras se valida y crea el evento para evitar 
            # aceptar dos propuestas simultáneamente usando las mismas unidades.
            lineas_implementos = list(cotizacion.detalles_implementos.all())
            list(Implemento.objects.select_for_update().filter(
                pk__in=[linea.implemento_id for linea in lineas_implementos]
            ).order_by('pk'))

            evento = Evento(
                nombre=solicitud.nombre_evento,
                tipo=(solicitud.servicio.nombre if solicitud.servicio_id else solicitud.tipo_evento),
                fecha=solicitud.fecha,
                hora=solicitud.hora,
                lugar=solicitud.lugar,
                descripcion=cotizacion.descripcion,
                estado=Evento.Estado.CONFIRMADO,
                cantidad_asistencia=solicitud.cantidad_asistencia,
            )
            evento.full_clean()
            evento.save()

            # El cliente eligió el servicio al solicitar la cotización.
            # No lleva precio separado: el total cotizado se calcula con implementos.
            if solicitud.servicio_id:
                DetalleEvento.objects.get_or_create(
                    evento=evento,
                    servicio_id=solicitud.servicio_id,
                    defaults={"precio_acordado": Decimal("0.00")},
                )

            for linea in lineas_implementos:
                uso = UsoImplemento(
                    evento=evento,
                    implemento=linea.implemento,
                    cantidad=linea.cantidad,
                    precio_unitario_acordado=linea.precio_unitario,
                )
                uso.full_clean()
                uso.save()

            solicitud.evento = evento
            solicitud.estado = 'ACE'
            solicitud.save(update_fields=['evento', 'estado'])
            cotizacion.estado = 'ACE'
            cotizacion.save(update_fields=['estado'])
    except ValidationError as error:
        messages.error(request, f'No se pudo aceptar la cotización: {error}')
        return redirect('detalle_cotizacion', pk=pk)

    messages.success(request, 'Cotización aceptada. El evento ya aparece en la vista del administrador.')
    return redirect('detalle_cotizacion', pk=pk)


@cliente_required
def rechazar_cotizacion(request, pk):
    #buscar la solicitud solo dentro de las del cliente que inicio sesion
    solicitud = get_object_or_404(SolicitudCotizacion, pk=pk, cliente=request.user)
    cotizacion = get_object_or_404(Cotizacion, solicitud=solicitud)
    if request.method == 'POST':
        #solo se puede rechazar una cotizacion enviada
        if cotizacion.estado == 'ENV':
            #se cambia el estado de la cotizacion y de la solicitud
            cotizacion.estado = 'REC'
            cotizacion.save()
            solicitud.estado = 'REC'
            solicitud.save()
            messages.success(request, 'Cotización rechazada correctamente.')
        else:
            #no se puede rechazar porque ya fue aceptada o rechazada
            messages.error(request, 'Esta cotización ya no se puede rechazar.')
    #vuelve al detalle de la cotizacion
    return redirect('detalle_cotizacion', pk=pk)

@cliente_required
def cancelar_solicitud(request, pk):
    #el cliente solo puede cancelar sus propias solicitudes
    solicitud = get_object_or_404(SolicitudCotizacion, pk=pk, cliente=request.user)
    if request.method == 'POST':
        if solicitud.estado == 'PEN' and not solicitud.evento_id:
            #no se borra nada: cambia el estado y queda registro de cuando y por que
            solicitud.estado = 'CAN'
            solicitud.fecha_cancelacion = timezone.now()
            solicitud.motivo_cancelacion = request.POST.get('motivo', '').strip()[:200]
            solicitud.save(update_fields=['estado', 'fecha_cancelacion', 'motivo_cancelacion'])
            #si ya tenia una propuesta, queda rechazada para que no se pueda aceptar
            Cotizacion.objects.filter(solicitud=solicitud).exclude(estado='ACE').update(estado='REC')
            messages.success(request, 'Solicitud cancelada.')
        else:
            messages.error(request, 'Esta solicitud ya no se puede cancelar.')
    return redirect('detalle_cotizacion', pk=pk)


#PANEL DEL ADMINISTRADOR
@administrador_required
def lista_solicitudes(request):
    #admin ve todas las solicitudes
    solicitudes = SolicitudCotizacion.objects.all().order_by('-created_at')
    return render(request, 'cotizaciones/administrador/solicitudes_list.html', {'solicitudes': solicitudes})


@administrador_required
@transaction.atomic
def responder_solicitud(request, pk):
    solicitud = get_object_or_404(SolicitudCotizacion, pk=pk)
    cotizacion = Cotizacion.objects.filter(solicitud=solicitud).first()
    if solicitud.evento_id or (cotizacion and cotizacion.estado == 'ACE'):
        messages.info(request, 'Esta solicitud ya fue aceptada y convertida en evento.')
        return redirect('lista_eventos')
    #una solicitud cancelada por el cliente ya no se prepara
    if solicitud.estado == 'CAN':
        messages.info(request, 'El cliente canceló esta solicitud.')
        return redirect('lista_solicitudes')

    if request.method == 'POST' and 'iniciar' in request.POST and cotizacion is None:
        cotizacion = Cotizacion.objects.create(
            solicitud=solicitud,
            administrador=request.user,
            descripcion='',
            precio=Decimal('0.00'),
            estado='BOR',
        )
        messages.success(request, 'Borrador de cotización creado. Ahora puedes agregar sus detalles.')
        return redirect('responder_solicitud', pk=solicitud.pk)

    if cotizacion is not None and request.method == 'POST' and 'guardar_descripcion' in request.POST:
        form = CotizacionForm(request.POST, instance=cotizacion)
        if form.is_valid():
            respuesta = form.save(commit=False)
            respuesta.estado = 'BOR'
            respuesta.save()
            messages.success(request, 'Descripción guardada en el borrador.')
            return redirect('responder_solicitud', pk=solicitud.pk)
    elif cotizacion is not None:
        form = CotizacionForm(instance=cotizacion)
    else:
        form = None

    return render(
        request,
        'cotizaciones/administrador/responder_solicitud.html',
        {
            'form': form,
            'cotizacion': cotizacion,
            'solicitud': solicitud,
            'servicios_cotizados': (
                cotizacion.detalles_servicios.select_related('servicio').all()
                if cotizacion else []
            ),
            'implementos_cotizados': (
                cotizacion.detalles_implementos.select_related('implemento').all()
                if cotizacion else []
            ),
            'form_servicio': DetalleServicioCotizacionForm(),
            'form_implemento': DetalleImplementoCotizacionForm(
                fecha_evento=solicitud.fecha,
            ),
        },
    )


@administrador_required
def agregar_servicio_cotizacion(request, pk):
    cotizacion = get_object_or_404(Cotizacion, solicitud_id=pk)
    if request.method == 'POST' and not cotizacion.solicitud.evento_id and cotizacion.estado != 'REC':
        form = DetalleServicioCotizacionForm(request.POST)
        if form.is_valid():
            servicio = form.cleaned_data['servicio']
            if cotizacion.detalles_servicios.filter(servicio=servicio).exists():
                messages.error(request, 'Este servicio ya está agregado a la cotización.')
            else:
                linea = form.save(commit=False)
                linea.cotizacion = cotizacion
                linea.save()
                _guardar_total_cotizacion(cotizacion)
                messages.success(request, 'Servicio agregado a la cotización.')
                return redirect('responder_solicitud', pk=pk)
        else:
            messages.error(request, 'Revisa los datos del servicio y su precio.')
    return redirect('responder_solicitud', pk=pk)


@administrador_required
@transaction.atomic
def agregar_implemento_cotizacion(request, pk):
    cotizacion = get_object_or_404(Cotizacion, solicitud_id=pk)
    if request.method == 'POST' and not cotizacion.solicitud.evento_id and cotizacion.estado != 'REC':
        form = DetalleImplementoCotizacionForm(
            request.POST,
            fecha_evento=cotizacion.solicitud.fecha,
        )
        if form.is_valid():
            implemento = form.cleaned_data['implemento']
            if cotizacion.detalles_implementos.filter(implemento=implemento).exists():
                messages.error(request, 'Este implemento ya está agregado a la cotización.')
            else:
                linea = form.save(commit=False)
                linea.cotizacion = cotizacion
                linea.save()
                _guardar_total_cotizacion(cotizacion)
                messages.success(request, 'Implemento agregado a la cotización.')
                return redirect('responder_solicitud', pk=pk)
        else:
            for errores in form.errors.values():
                for error in errores:
                    messages.error(request, error)
    return redirect('responder_solicitud', pk=pk)


@administrador_required
def editar_detalle_cotizacion(request, pk, tipo, detalle_pk):
    if tipo not in ('servicio', 'implemento'):
        raise Http404
    cotizacion = get_object_or_404(Cotizacion, solicitud_id=pk)
    if tipo == 'servicio':
        modelo, clase_form = DetalleServicioCotizacion, DetalleServicioCotizacionForm
    else:
        modelo, clase_form = DetalleImplementoCotizacion, DetalleImplementoCotizacionForm
    detalle = get_object_or_404(modelo, pk=detalle_pk, cotizacion=cotizacion)

    kwargs_form = {}
    if tipo == 'implemento':
        kwargs_form['fecha_evento'] = cotizacion.solicitud.fecha

    if request.method == 'POST' and not cotizacion.solicitud.evento_id and cotizacion.estado != 'REC':
        form = clase_form(request.POST, instance=detalle, **kwargs_form)
        if form.is_valid():
            campo = 'servicio' if tipo == 'servicio' else 'implemento'
            seleccionado = form.cleaned_data[campo]
            repetido = modelo.objects.filter(
                cotizacion=cotizacion, **{campo: seleccionado}
            ).exclude(pk=detalle.pk).exists()
            if repetido:
                form.add_error(campo, f'Este {campo} ya está agregado a la cotización.')
            else:
                form.save()
                _guardar_total_cotizacion(cotizacion)
                messages.success(request, 'Detalle de la cotización actualizado.')
                return redirect('responder_solicitud', pk=pk)
    else:
        form = clase_form(instance=detalle, **kwargs_form)

    return render(request, 'cotizaciones/administrador/detalle_form.html', {
        'form': form,
        'solicitud': cotizacion.solicitud,
        'tipo': tipo,
    })


@administrador_required
def eliminar_detalle_cotizacion(request, pk, tipo, detalle_pk):
    cotizacion = get_object_or_404(Cotizacion, solicitud_id=pk)
    if tipo not in ('servicio', 'implemento'):
        raise Http404
    modelo = DetalleServicioCotizacion if tipo == 'servicio' else DetalleImplementoCotizacion
    detalle = get_object_or_404(modelo, pk=detalle_pk, cotizacion=cotizacion)
    if cotizacion.solicitud.evento_id or cotizacion.estado == 'REC':
        messages.error(request, 'No se pueden modificar los detalles de esta cotización.')
        return redirect('responder_solicitud', pk=pk)

    nombre_detalle = (
        detalle.servicio.nombre if tipo == 'servicio' else detalle.implemento.nombre
    )
    if request.method == 'POST':
        detalle.delete()
        _guardar_total_cotizacion(cotizacion)
        messages.success(request, 'Detalle eliminado de la cotización.')
        return redirect('responder_solicitud', pk=pk)

    return render(request, 'cotizaciones/administrador/detalle_delete.html', {
        'cotizacion': cotizacion,
        'solicitud': cotizacion.solicitud,
        'tipo': tipo,
        'nombre_detalle': nombre_detalle,
    })


@administrador_required
def enviar_cotizacion(request, pk):
    cotizacion = get_object_or_404(Cotizacion, solicitud_id=pk)
    if request.method != 'POST' or cotizacion.solicitud.evento_id:
        return redirect('responder_solicitud', pk=pk)
    cotizacion.precio = cotizacion.calcular_total()
    if not cotizacion.detalles_implementos.exists() or cotizacion.precio <= 0:
        messages.error(request, 'Agrega al menos un implemento y un total mayor a cero antes de enviar la cotización.')
        return redirect('responder_solicitud', pk=pk)
    cotizacion.estado = 'ENV'
    cotizacion.save(update_fields=['precio', 'estado'])
    messages.success(request, 'Cotización enviada al cliente.')
    return redirect('lista_solicitudes')
