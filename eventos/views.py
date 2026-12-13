import csv
import re
from datetime import date, time, timedelta

from django.http import FileResponse, HttpResponse
from django.urls import reverse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.db import transaction
from django.db.models import ProtectedError, Count, Q
from django.db.models import Sum
from decimal import Decimal
from .models import Evento, DetalleEvento, Implemento, HistorialMantenimientoImplemento, MovimientoInventario, UsoImplemento, ParticipacionTrabajador, FeedbackTrabajador, cantidad_disponible_para_mantenimiento
from .models import Evento, DetalleEvento, Implemento, MovimientoInventario, UsoImplemento, ParticipacionTrabajador, FeedbackTrabajador, PagoEvento
from . import cobros, flujo_caja
from .forms import (
    EventoForm,
    DetalleEventoForm,
    EditarDetalleEventoForm,
    UsoImplemtosForm,
    ImplementoInventarioForm,
    MovimientoInventarioForm,
    EditarUsoImplementoForm,
    ParticipacionTrabajadorForm,
    EditarParticipacionTrabajadorForm,
    FeedbackTrabajadorForm,
    EstadoMantenimientoForm,
    AgregarMantenimientoForm,
    PagoEventoForm,
    PagoTrabajadorForm,
)
from registro.models import Perfil
from .decorators import administrador_required
from .pdf_informes import crear_pdf_informe_evento
from .templatetags.dinero import clp as cobros_formato_clp
from cotizaciones.models import SolicitudCotizacion

def inicio(request):
    return render(request, "eventos/inicio.html")

#Evento
@administrador_required
def panel_administrador(request):
    hoy = timezone.localdate()
    inicio_mes = hoy.replace(day=1)
    eventos_mes = Evento.objects.filter(
        fecha__year=inicio_mes.year, fecha__month=inicio_mes.month,
    ).exclude(estado=Evento.Estado.CANCELADO).aggregate(
        total=Count("pk"),
        realizados=Count("pk", filter=Q(estado=Evento.Estado.REALIZADO)),
    )
    proximos = Evento.objects.filter(
        fecha__gte=hoy, estado__in=[Evento.Estado.PENDIENTE, Evento.Estado.CONFIRMADO],
    )
    recientes = Evento.objects.filter(
        Q(fecha__lt=hoy) | Q(fecha=hoy, estado=Evento.Estado.REALIZADO),
    ).order_by("-fecha", "-hora", "-pk")
    solicitudes_por_preparar = SolicitudCotizacion.objects.filter(estado="PEN").filter(
        Q(cotizacion__isnull=True) | Q(cotizacion__estado="BOR"),
    ).count()

    return render(
        request,
        "eventos/evento/panel.html",
        {
            "hoy": hoy,
            "eventos_mes": eventos_mes,
            "proximos_eventos": proximos.order_by("fecha", "hora", "pk")[:4],
            "confirmados_proximos": proximos.filter(estado=Evento.Estado.CONFIRMADO).count(),
            "eventos_recientes": recientes[:5],
            "solicitudes_por_preparar": solicitudes_por_preparar,
        },
    )

@administrador_required
def lista_eventos(request):
    eventos = Evento.objects.order_by("fecha")
    solicitudes_cotizacion = SolicitudCotizacion.objects.select_related(
        "cliente",
        "cotizacion",
    ).order_by("-created_at")
    eventos_confirmados = sum(evento.estado == Evento.Estado.CONFIRMADO for evento in eventos)
    solicitudes_pendientes = sum(solicitud.estado == "PEN" for solicitud in solicitudes_cotizacion)
    return render(
        request,
        "eventos/evento/evento_list.html",
        {
            "eventos": eventos,
            "solicitudes_cotizacion": solicitudes_cotizacion,
            "eventos_confirmados": eventos_confirmados,
            "solicitudes_pendientes": solicitudes_pendientes,
        },
    )

@administrador_required
def crear_evento(request):
    if request.method == "POST":
        form = EventoForm(request.POST)
        if form.is_valid():
            evento = form.save()
            messages.success(request, "Evento creado correctamente.")
            return redirect("detalle_eventos", pk=evento.pk)
    else:
        form = EventoForm()
    return render(request, "eventos/evento/evento_form.html", {"form": form})

@administrador_required
def eliminar_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    if request.method == "POST":
        try:
            evento.delete()
            messages.success(request, "El evento se eliminó correctamente.")
            return redirect("lista_eventos")
        except ProtectedError:
            messages.error(request, "No se puede eliminar este evento porque tiene datos relacionados.")
            return redirect("detalle_eventos", pk=evento.pk)
    return render(request, "eventos/evento/evento_delete.html", {"evento": evento})

@administrador_required
def detalle_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    return mostrar_detalle_evento(request, evento)


@administrador_required
def resumen_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    servicios = evento.servicios.select_related("servicio")
    total = servicios.aggregate(total=Sum("precio_acordado"))["total"] or 0
    solicitud_origen = SolicitudCotizacion.objects.filter(evento=evento).select_related(
        "cotizacion"
    ).first()
    if solicitud_origen and hasattr(solicitud_origen, "cotizacion"):
        total = solicitud_origen.cotizacion.precio

    contexto = {
        "evento": evento,
        "solicitud_origen": solicitud_origen,
        "servicios_evento": servicios,
        "implementos_evento": evento.implementos_usados.select_related("implemento"),
        "participaciones_trabajador": evento.participaciones.select_related(
            "trabajador", "feedback"
        ),
        "precio_total": total,
    }
    return render(request, "eventos/evento/evento_resumen.html", contexto)


@administrador_required
def descargar_informe_evento_pdf(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    servicios = list(evento.servicios.select_related("servicio"))
    implementos = list(evento.implementos_usados.select_related("implemento"))
    trabajadores = list(evento.participaciones.select_related("trabajador"))
    pagos = list(evento.pagos.all())
    solicitud = SolicitudCotizacion.objects.filter(evento=evento).select_related(
        "cliente", "servicio", "cotizacion"
    ).first()

    if solicitud and hasattr(solicitud, "cotizacion"):
        total = solicitud.cotizacion.precio
    else:
        total = sum((detalle.precio_acordado for detalle in servicios), Decimal("0"))

    pdf = crear_pdf_informe_evento(
        evento=evento,
        solicitud=solicitud,
        servicios=servicios,
        implementos=implementos,
        trabajadores=trabajadores,
        pagos=pagos,
        total=total,
    )
    nombre_archivo = f"informe_evento_{evento.pk:05d}.pdf"
    return FileResponse(pdf, as_attachment=True, filename=nombre_archivo, content_type="application/pdf")


@administrador_required
def lista_resumenes_eventos(request):
    eventos = Evento.objects.order_by("fecha", "nombre")
    return render(
        request,
        "eventos/evento/evento_resumen_list.html",
        {"eventos": eventos},
    )

@administrador_required
def editar_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk)

    if request.method == "POST":
        form = EventoForm(request.POST, instance=evento)

        if form.is_valid():
            form.save()
            messages.success(request, "Evento actualizado correctamente.")
            return redirect("detalle_eventos", pk=evento.pk)
    else:
        form = EventoForm(instance=evento)

    return render(request, "eventos/evento/evento_form.html", {"form": form, "evento": evento})

def mostrar_detalle_evento(request, evento, form_servicio=None, form_implemento=None, form_trabajador=None,):
    contexto = {
        "evento": evento,
        "es_administrador": (
            request.user.is_authenticated
            and Perfil.objects.filter(
                user=request.user,
                rol__nombre="Administrador",
            ).exists()
        ),
        "servicios_evento": evento.servicios.select_related("servicio"),
        "implementos_evento": evento.implementos_usados.select_related("implemento"),
        "participaciones_trabajador": evento.participaciones.select_related(
            "trabajador", "feedback"
        ),
        "form_servicio": (
            form_servicio if form_servicio is not None 
            else DetalleEventoForm()
        ),
        "form_implemento": (
            form_implemento if form_implemento is not None 
            else UsoImplemtosForm(evento=evento)
        ),
        "form_trabajador": (
            form_trabajador if form_trabajador is not None
            else ParticipacionTrabajadorForm()
        ),
    }

    return render(request,"eventos/evento/evento_detail.html", contexto)

@administrador_required
def agregar_servicio_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk)

    if request.method != "POST":
        return redirect("detalle_eventos", pk=pk)

    form = DetalleEventoForm(request.POST)

    if form.is_valid():
        servicio = form.cleaned_data["servicio"]

        if DetalleEvento.objects.filter(evento=evento, servicio=servicio).exists():
            form.add_error("servicio", "Este servicio ya está agregado al evento.")
        else:
            detalle = form.save(commit=False)
            detalle.evento = evento
            detalle.save()

            messages.success(request, "Servicio agregado al evento.")
            return redirect("detalle_eventos", pk=pk)
    return mostrar_detalle_evento(request, evento, form_servicio=form)


@administrador_required
def eliminar_servicio_evento(request, pk, detalle_pk):
    evento = get_object_or_404(Evento, pk=pk)
    detalle = get_object_or_404(DetalleEvento, pk=detalle_pk, evento=evento)

    if request.method == "POST":
        detalle.delete()
        messages.success(request, "Servicio quitado del evento.")
        return redirect("detalle_eventos", pk=evento.pk)

    return render(
        request,
        "eventos/servicios/servicio_delete.html",
        {"evento": evento, "detalle": detalle},
    )


@administrador_required
def editar_servicio_evento(request, pk, detalle_pk):
    evento = get_object_or_404(Evento, pk=pk)
    detalle = get_object_or_404(DetalleEvento, pk=detalle_pk, evento=evento)

    if request.method == "POST":
        form = EditarDetalleEventoForm(
            request.POST,
            instance=detalle,
            evento=evento,
        )
        if form.is_valid():
            form.save()
            messages.success(request, "Servicio del evento actualizado correctamente.")
            return redirect("detalle_eventos", pk=evento.pk)
    else:
        form = EditarDetalleEventoForm(instance=detalle, evento=evento)

    return render(
        request,
        "eventos/servicios/servicio_form.html",
        {"evento": evento, "detalle": detalle, "form": form},
    )

@administrador_required
def agregar_implemento_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk)

    if request.method != "POST":
        return redirect("detalle_eventos", pk=pk)
    
    form = UsoImplemtosForm(request.POST, evento=evento)

    if form.is_valid():
        implemento = form.cleaned_data["implemento"]

        if UsoImplemento.objects.filter(evento=evento,implemento=implemento,).exists():
            form.add_error("implemento", "Este implemento ya está agregado al evento.")
        else:
            uso = form.save(commit=False)
            uso.evento = evento
            uso.save()
            messages.success(request, "Implemento agregado al evento.")
            return redirect("detalle_eventos", pk=pk)
    return mostrar_detalle_evento(request,evento,form_implemento=form)


@administrador_required
def editar_uso_implemento(request, pk, uso_pk):
    evento = get_object_or_404(Evento, pk=pk)
    uso = get_object_or_404(UsoImplemento, pk=uso_pk, evento=evento)

    if request.method == "POST":
        form = EditarUsoImplementoForm(request.POST, instance=uso)
        if form.is_valid():
            form.save()
            messages.success(request, "Cantidad del implemento actualizada correctamente.")
            return redirect("detalle_eventos", pk=evento.pk)
    else:
        form = EditarUsoImplementoForm(instance=uso)

    return render(request,"eventos/implementos/uso_implemento_form.html",{"evento": evento, "uso": uso, "form": form})


@administrador_required
def eliminar_uso_implemento(request, pk, uso_pk):
    evento = get_object_or_404(Evento, pk=pk)
    uso = get_object_or_404(UsoImplemento, pk=uso_pk, evento=evento)

    if request.method == "POST":
        uso.delete()
        messages.success(request, "Implemento quitado del evento; su stock quedó disponible.")
        return redirect("detalle_eventos", pk=evento.pk)

    return render(request,"eventos/implementos/uso_implemento_delete.html",{"evento": evento, "uso": uso})

@administrador_required
def lista_inventario_implementos(request):
    todos = list(Implemento.objects.order_by("nombre"))
    for implemento in todos:
        implemento.stock_mantenimiento = min(
            implemento.cantidad_en_mantenimiento,
            implemento.cantidad_disponible,
        )
        implemento.stock_fisico_disponible = max(
            0, implemento.cantidad_disponible - implemento.stock_mantenimiento
        )
        if not implemento.activo:
            implemento.estado_inventario = "Inactivo"
            implemento.clase_estado_inventario = "text-bg-secondary"
        elif implemento.stock_fisico_disponible == 0:
            implemento.estado_inventario = "Sin unidades"
            implemento.clase_estado_inventario = "text-bg-danger"
        elif implemento.stock_fisico_disponible <= implemento.stock_minimo:
            implemento.estado_inventario = "Stock bajo"
            implemento.clase_estado_inventario = "text-bg-warning"
        else:
            implemento.estado_inventario = "OK"
            implemento.clase_estado_inventario = "text-bg-success"

    busqueda = request.GET.get("q", "").strip()
    visibles = [
        item for item in todos
        if not busqueda or busqueda.casefold() in item.nombre.casefold()
    ]
    bajo_stock = [
        item for item in todos
        if 0 < item.stock_fisico_disponible <= item.stock_minimo
    ]
    sin_unidades = [item for item in todos if item.stock_fisico_disponible == 0]

    return render(
        request,
        "eventos/implementos/inventario_list.html",
        {
            "implementos": visibles,
            "busqueda": busqueda,
            "total_implementos": len(todos),
            "stock_total": sum(item.cantidad_disponible for item in todos),
            "implementos_stock_bajo": len(bajo_stock),
            "implementos_sin_unidades": len(sin_unidades),
            "primer_sin_unidades": sin_unidades[0] if sin_unidades else None,
        },
    )


@administrador_required
def crear_implemento_inventario(request):
    if request.method == "POST":
        form = ImplementoInventarioForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                implemento = form.save(commit=False)
                implemento.cantidad_disponible = form.cleaned_data["cantidad_inicial"]
                implemento.full_clean()
                implemento.save()
                MovimientoInventario.objects.create(
                    implemento=implemento,
                    tipo=MovimientoInventario.Tipo.STOCK_INICIAL,
                    cantidad=implemento.cantidad_disponible,
                    motivo="Stock inicial registrado al crear el implemento.",
                    usuario=request.user,
                    stock_resultante=implemento.cantidad_disponible,
                )
            messages.success(request, "Implemento registrado correctamente.")
            return redirect("lista_inventario_implementos")
    else:
        form = ImplementoInventarioForm()

    return render(
        request,
        "eventos/implementos/inventario_form.html",
        {"form": form, "titulo": "Agregar implemento"},
    )


@administrador_required
def editar_implemento_inventario(request, pk):
    implemento = get_object_or_404(Implemento, pk=pk)

    if request.method == "POST":
        form = ImplementoInventarioForm(request.POST, instance=implemento)
        if form.is_valid():
            form.save()
            messages.success(request, "Datos del implemento actualizados.")
            return redirect("lista_inventario_implementos")
    else:
        form = ImplementoInventarioForm(instance=implemento)

    return render(
        request,
        "eventos/implementos/inventario_form.html",
        {
            "form": form,
            "titulo": "Editar implemento",
            "implemento": implemento,
        },
    )

@administrador_required
def movimientos_inventario_implemento(request, pk):
    implemento = get_object_or_404(Implemento, pk=pk)

    if request.method == "POST":
        with transaction.atomic():
            implemento = Implemento.objects.select_for_update().get(pk=pk)
            form = MovimientoInventarioForm(request.POST, implemento=implemento)
            if form.is_valid():
                tipo = form.cleaned_data["tipo"]
                cantidad = form.cleaned_data["cantidad"]
                entrada = MovimientoInventario.es_entrada(tipo)
                stock_resultante = (
                    implemento.cantidad_disponible + cantidad
                    if entrada
                    else implemento.cantidad_disponible - cantidad
                )

                if stock_resultante < 0:
                    form.add_error("cantidad", "La salida supera el stock actual.")
                elif not entrada:
                    reservas_por_fecha = (
                        UsoImplemento.objects
                        .filter(implemento=implemento)
                        .exclude(evento__estado=Evento.Estado.CANCELADO)
                        .values("evento__fecha")
                        .annotate(total=Sum("cantidad"))
                        .values_list("total", flat=True)
                    )
                    maximo_reservado = max(reservas_por_fecha, default=0)
                    minimo_necesario = (
                        maximo_reservado + implemento.cantidad_en_mantenimiento
                    )
                    if stock_resultante < minimo_necesario:
                        form.add_error(
                            "cantidad",
                            "No puedes retirar esas unidades: el stock debe cubrir "
                            "las reservas de eventos y las unidades en mantenimiento.",
                        )

                if not form.errors:
                    implemento.cantidad_disponible = stock_resultante
                    implemento.full_clean()
                    implemento.save(update_fields=["cantidad_disponible"])

                    movimiento = form.save(commit=False)
                    movimiento.implemento = implemento
                    movimiento.usuario = request.user
                    movimiento.stock_resultante = stock_resultante
                    movimiento.save()
                    messages.success(request, "Movimiento de stock registrado.")
                    return redirect(
                        "historial_movimientos_implemento",
                        pk=implemento.pk,
                    )
    else:
        form = MovimientoInventarioForm(implemento=implemento)

    movimientos = implemento.movimientos.select_related(
        "usuario", "evento"
    ).order_by("-fecha", "-pk")
    historial_mantenimientos = list(
        implemento.historial_mantenimiento.select_related(
            "usuario"
        ).order_by("-fecha_ingreso", "-pk")
    )
    for registro in historial_mantenimientos:
        registro.costo_clp_formateado = (
            f"{int(registro.costo_clp):,}".replace(",", ".")
        )
    stock_disponible = max(
        0,
        implemento.cantidad_disponible - implemento.cantidad_en_mantenimiento,
    )

    return render(
        request,
        "eventos/implementos/movimientos_stock.html",
        {
            "implemento": implemento,
            "form": form,
            "movimientos": movimientos,
            "historial_mantenimientos": historial_mantenimientos,
            "stock_disponible": stock_disponible,
            "stock_bajo": stock_disponible <= implemento.stock_minimo,
        },
    )


def _aplicar_datos_mantenimiento(implemento, datos, usuario):
    with transaction.atomic():
        implemento = Implemento.objects.select_for_update().get(pk=implemento.pk)
        unidades_libres = cantidad_disponible_para_mantenimiento(implemento)
        cantidad = datos["cantidad_en_mantenimiento"]
        if cantidad > unidades_libres:
            raise ValidationError(
                f"Quedan {unidades_libres} unidad(es) disponibles para mantenimiento."
            )

        implemento.cantidad_en_mantenimiento += cantidad
        implemento.estado_mantenimiento = Implemento.EstadoMantenimiento.REVISION
        implemento.zona_mantenimiento = datos["zona_mantenimiento"]
        implemento.nota_mantenimiento = datos["nota_mantenimiento"]
        implemento.prioridad_mantenimiento = datos["prioridad_mantenimiento"]
        implemento.fecha_ingreso = datos["fecha_ingreso"]
        implemento.fecha_limite_mantenimiento = datos["fecha_limite_mantenimiento"]
        implemento.costo_mantenimiento = datos["costo_mantenimiento"]
        implemento.full_clean()
        implemento.save()

        HistorialMantenimientoImplemento.objects.create(
            implemento=implemento,
            cantidad=cantidad,
            zona=datos["zona_mantenimiento"],
            nota=datos["nota_mantenimiento"],
            prioridad=datos["prioridad_mantenimiento"],
            estado=Implemento.EstadoMantenimiento.REVISION,
            fecha_ingreso=datos["fecha_ingreso"],
            fecha_limite=datos["fecha_limite_mantenimiento"],
            costo_clp=datos["costo_mantenimiento"],
            usuario=usuario,
        )

def _actualizar_resumen_mantenimiento(implemento):
    activos = HistorialMantenimientoImplemento.objects.filter(
        implemento=implemento,
        fecha_cierre__isnull=True,
    ).exclude(
        estado=Implemento.EstadoMantenimiento.OPERATIVO
    ).order_by("-fecha_registro", "-pk")
    ultimo_activo = activos.first()

    if ultimo_activo:
        implemento.estado_mantenimiento = ultimo_activo.estado
        implemento.cantidad_en_mantenimiento = sum(
            activos.values_list("cantidad", flat=True)
        )
        implemento.zona_mantenimiento = ultimo_activo.zona
        implemento.nota_mantenimiento = ultimo_activo.nota
        implemento.prioridad_mantenimiento = ultimo_activo.prioridad
        implemento.fecha_ingreso = ultimo_activo.fecha_ingreso
        implemento.fecha_limite_mantenimiento = ultimo_activo.fecha_limite
        implemento.costo_mantenimiento = ultimo_activo.costo_clp
    else:
        implemento.estado_mantenimiento = Implemento.EstadoMantenimiento.OPERATIVO
        implemento.cantidad_en_mantenimiento = 0

    implemento.full_clean()
    implemento.save()


@administrador_required
def lista_mantenimientos_implementos(request):
    if request.method == "POST":
        form = AgregarMantenimientoForm(request.POST)
        if form.is_valid():
            try:
                _aplicar_datos_mantenimiento(
                    form.cleaned_data["implemento"],
                    form.cleaned_data,
                    request.user,
                )
            except ValidationError as error:
                form.add_error("cantidad_en_mantenimiento", error)
            else:
                messages.success(request, "El ingreso a mantenimiento fue registrado.")
                return redirect("lista_inventario_mantenimiento")
    else:
        form = AgregarMantenimientoForm(
            initial={"implemento": request.GET.get("implemento")}
        )

    todos_mantenimientos = list(
        HistorialMantenimientoImplemento.objects.filter(
            fecha_cierre__isnull=True
        ).exclude(
            estado=Implemento.EstadoMantenimiento.OPERATIVO
        ).select_related("implemento", "usuario").order_by("fecha_ingreso", "pk")
    )
    estado_filtro = request.GET.get("estado", "")
    prioridad_filtro = request.GET.get("prioridad", "")
    estados_validos = {value for value, _ in Implemento.EstadoMantenimiento.choices}
    prioridades_validas = {value for value, _ in Implemento.PrioridadMantenimiento.choices}
    if estado_filtro not in estados_validos:
        estado_filtro = ""
    if prioridad_filtro not in prioridades_validas:
        prioridad_filtro = ""

    mantenimientos = [
        registro for registro in todos_mantenimientos
        if (not estado_filtro or registro.estado == estado_filtro)
        and (not prioridad_filtro or registro.prioridad == prioridad_filtro)
    ]
    for registro in todos_mantenimientos:
        registro.costo_formateado = f"{int(registro.costo_clp):,}".replace(",", ".")

    ano_costos = timezone.localdate().year
    registros_costos = (
        HistorialMantenimientoImplemento.objects
        .filter(fecha_ingreso__year=ano_costos)
        .select_related("implemento")
    )
    costos_por_implemento = {}
    for registro in registros_costos:
        clave = registro.implemento_id
        costos_por_implemento.setdefault(
            clave,
            {"nombre": registro.implemento.nombre, "costo": Decimal("0")},
        )
        costos_por_implemento[clave]["costo"] += registro.costo_clp

    resumen_costos = sorted(
        costos_por_implemento.values(),
        key=lambda item: item["costo"],
        reverse=True,
    )
    costo_total = sum(
        (item["costo"] for item in resumen_costos),
        Decimal("0"),
    )
    costo_mayor = max(
        (item["costo"] for item in resumen_costos),
        default=Decimal("0"),
    )
    for item in resumen_costos:
        item["porcentaje"] = int(item["costo"] * 100 / costo_mayor) if costo_mayor else 0
        item["costo_formateado"] = f"{int(item['costo']):,}".replace(",", ".")
    costo_total_formateado = f"{int(costo_total):,}".replace(",", ".")

    return render(
        request,
        "eventos/implementos/mantenimiento_list.html",
        {
            "implementos": mantenimientos,
            "todos_mantenimientos": todos_mantenimientos,
            "resumen_costos": resumen_costos,
            "form": form,
            "costo_total_formateado": costo_total_formateado,
            "ano_costos": ano_costos,
            "estado_filtro": estado_filtro,
            "prioridad_filtro": prioridad_filtro,
            "estados_mantenimiento": Implemento.EstadoMantenimiento.choices,
            "prioridades_mantenimiento": Implemento.PrioridadMantenimiento.choices,
        },
    )

@administrador_required
def crear_mantenimiento_implemento(request):
    if request.method == "POST":
        form = AgregarMantenimientoForm(request.POST)
        if form.is_valid():
            try:
                _aplicar_datos_mantenimiento(
                    form.cleaned_data["implemento"],
                    form.cleaned_data,
                    request.user,
                )
            except ValidationError as error:
                form.add_error("cantidad_en_mantenimiento", error)
            else:
                messages.success(request, "El ingreso a mantenimiento fue registrado.")
                return redirect("lista_inventario_mantenimiento")
    else:
        form = AgregarMantenimientoForm(
            initial={"implemento": request.GET.get("implemento")}
        )

    return render(
        request,
        "eventos/implementos/mantenimiento_form.html",
        {"form": form},
    )


@administrador_required
def detalle_mantenimiento_implemento(request, pk):
    registro = get_object_or_404(
        HistorialMantenimientoImplemento.objects.select_related("implemento"),
        pk=pk,
        fecha_cierre__isnull=True,
    )
    implemento = registro.implemento

    if request.method == "POST":
        form = EstadoMantenimientoForm(request.POST)
        if form.is_valid():
            nuevo_estado = form.cleaned_data["estado_mantenimiento"]
            with transaction.atomic():
                registro.estado = nuevo_estado
                if nuevo_estado == Implemento.EstadoMantenimiento.OPERATIVO:
                    registro.fecha_cierre = timezone.localdate()
                registro.save(update_fields=["estado", "fecha_cierre"])
                _actualizar_resumen_mantenimiento(implemento)
            messages.success(request, "El estado de esta mantención fue actualizado.")
            return redirect("lista_inventario_mantenimiento")
    else:
        form = EstadoMantenimientoForm(
            initial={"estado_mantenimiento": registro.estado}
        )

    return render(
        request,
        "eventos/implementos/mantenimiento_detail.html",
        {"implemento": implemento, "registro": registro, "form": form},
    )

@administrador_required
def agregar_trabajador_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    if request.method != "POST":
        return redirect("detalle_eventos", pk=pk)
    form = ParticipacionTrabajadorForm(request.POST)
    if form.is_valid():
        trabajador = form.cleaned_data["trabajador"]
        ya_asignado = ParticipacionTrabajador.objects.filter(evento=evento,trabajador=trabajador).exists()
        if ya_asignado:
            form.add_error("trabajador","Este trabajador ya está asignado a este evento.")
        else:
            participacion = form.save(commit=False)
            participacion.evento = evento
            participacion.save()
            messages.success(request, "Trabajador agregado al evento.")
            return redirect("detalle_eventos", pk=pk)
    return mostrar_detalle_evento(request,evento,form_trabajador=form)


@administrador_required
def editar_participacion_trabajador(request, pk, participacion_pk):
    evento = get_object_or_404(Evento, pk=pk)
    participacion = get_object_or_404(
        ParticipacionTrabajador,
        pk=participacion_pk,
        evento=evento,
    )

    if request.method == "POST":
        form = EditarParticipacionTrabajadorForm(
            request.POST,
            instance=participacion,
            evento=evento,
        )
        if form.is_valid():
            form.save()
            messages.success(request, "Participación del trabajador actualizada correctamente.")
            return redirect("detalle_eventos", pk=evento.pk)
    else:
        form = EditarParticipacionTrabajadorForm(
            instance=participacion,
            evento=evento,
        )

    return render(
        request,
        "eventos/trabajadores/participacion_trabajador_form.html",
        {"evento": evento, "participacion": participacion, "form": form},
    )


@administrador_required
def eliminar_participacion_trabajador(request, pk, participacion_pk):
    evento = get_object_or_404(Evento, pk=pk)
    participacion = get_object_or_404(
        ParticipacionTrabajador,
        pk=participacion_pk,
        evento=evento,
    )

    if request.method == "POST":
        participacion.delete()
        messages.success(request, "Trabajador quitado del evento.")
        return redirect("detalle_eventos", pk=evento.pk)

    return render(
        request,
        "eventos/trabajadores/participacion_trabajador_delete.html",
        {"evento": evento, "participacion": participacion},
    )

@administrador_required
def registrar_feedback_trabajador(request, evento_pk, participacion_pk):
    evento = get_object_or_404(Evento, pk=evento_pk)
    participacion = get_object_or_404(ParticipacionTrabajador,pk=participacion_pk,evento=evento)
    if FeedbackTrabajador.objects.filter(participacion=participacion).exists():
        messages.info(request, "Esta participación ya tiene un feedback.")
        return redirect("detalle_eventos", pk=evento.pk)
    if request.method == "POST":
        form = FeedbackTrabajadorForm(request.POST)
        if form.is_valid():
            feedback = form.save(commit=False)
            feedback.participacion = participacion
            feedback.evaluado_por = request.user
            feedback.save()
            messages.success(request, "Feedback registrado correctamente.")
            return redirect("detalle_eventos", pk=evento.pk)
    else:
        form = FeedbackTrabajadorForm()

    return render(request,"eventos/trabajadores/evento_feedback.html",{"evento": evento,"participacion": participacion,"form": form})

#VISTA DEL TRABAJADOR
def _es_trabajador(request):
    """Devuelve True si el usuario que inicio sesion tiene el rol Trabajador"""
    return Perfil.objects.filter(user=request.user, rol__nombre="Trabajador").exists()

@login_required(login_url="iniciar_sesion")
def mis_eventos_trabajador(request):
    #si no es trabajador no puede entrar
    if not _es_trabajador(request):
        return render(request, "registro/acceso_restringido.html", status=403)
    hoy = timezone.localdate()
    #busca solo las participaciones del trabajador que inicio sesion
    participaciones = ParticipacionTrabajador.objects.filter(trabajador=request.user).select_related("evento")
    #separa los eventos que vienen de los que ya pasaron
    proximos = participaciones.filter(evento__fecha__gte=hoy).order_by("evento__fecha", "evento__hora")
    historial = participaciones.filter(evento__fecha__lt=hoy).order_by("-evento__fecha", "-evento__hora")
    #recorre las participaciones para contar los pagos pendientes y sumar lo pagado
    pagos_pendientes = 0
    total_pagado = 0
    for participacion in participaciones:
        if participacion.pagado:
            total_pagado += participacion.monto_pago
        #un evento cancelado no queda con pago pendiente
        elif participacion.evento.estado != Evento.Estado.CANCELADO:
            pagos_pendientes += 1
    return render(request, "eventos/trabajadores/mis_eventos.html",
                  {"proximos": proximos,
                   "historial": historial,
                   "total_eventos": participaciones.count(),
                   "pagos_pendientes": pagos_pendientes,
                   "total_pagado": total_pagado,
                   })

@login_required(login_url="iniciar_sesion")
def detalle_evento_trabajador(request, pk):
    #si no es trabajador no puede entrar
    if not _es_trabajador(request):
        return render(request, "registro/acceso_restringido.html", status=403)
    #busca el evento solo dentro de las participaciones del trabajador, si no es suyo da 404
    participacion = get_object_or_404(
        ParticipacionTrabajador.objects.select_related("evento"),
        evento_id=pk,
        trabajador=request.user,
    )
    #los otros trabajadores del mismo evento, sin contarse a si mismo
    companeros = participacion.evento.participaciones.select_related("trabajador").exclude(pk=participacion.pk)
    #se muestran solo los implementos asignados al evento, sin precios ni servicios
    implementos_evento = participacion.evento.implementos_usados.select_related(
        "implemento"
    ).order_by("implemento__nombre")
    return render(request, "eventos/trabajadores/detalle_evento_trabajador.html",
                  {"participacion": participacion,
                   "evento": participacion.evento,
                   "companeros": companeros,
                   "implementos_evento": implementos_evento,
                   })


#Cuentas por cobrar
FILTROS_COBROS = {
    "todos": "Todos",
    "por_vencer": "Por vencer",
    "vencidos": "Vencidos",
    "frecuentes": "Clientes frecuentes",
}


def _filtrar_cuentas(cuentas, filtro):
    if filtro == "por_vencer":
        return [c for c in cuentas if c.estado == cobros.POR_VENCER]
    if filtro == "vencidos":
        return [c for c in cuentas if c.estado == cobros.VENCIDO]
    if filtro == "frecuentes":
        return [c for c in cuentas if c.frecuente]
    return cuentas


def _exportar_cuentas_csv(cuentas, hoy):
    respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = (
        f'attachment; filename="cuentas_por_cobrar_{hoy:%Y-%m-%d}.csv"'
    )
    respuesta.write("﻿")  # BOM para que Excel lea bien los tildes
    escritor = csv.writer(respuesta, delimiter=";")
    escritor.writerow([
        "Cliente", "Tipo", "Evento", "Fecha evento", "Vencimiento",
        "Total", "Pagado", "Saldo", "Días de atraso", "Estado",
    ])
    for cuenta in cuentas:
        escritor.writerow([
            cuenta.nombre_cliente,
            "Frecuente" if cuenta.frecuente else "Nuevo",
            cuenta.evento.nombre,
            cuenta.evento.fecha.strftime("%d-%m-%Y"),
            cuenta.vencimiento.strftime("%d-%m-%Y"),
            cuenta.total,
            cuenta.pagado,
            cuenta.saldo,
            cuenta.dias_atraso,
            cuenta.estado_display,
        ])
    return respuesta


def _exportar_cuentas_excel(cuentas, hoy, filtro):
    # Se importa aquí para que, si falta openpyxl, solo falle la exportación
    # y no todo el sitio.
    from .exportar_excel import libro_cuentas_por_cobrar

    pagos = (
        PagoEvento.objects.filter(evento__in=[c.evento for c in cuentas])
        .select_related("evento", "registrado_por")
        .order_by("fecha", "pk")
    )
    contenido = libro_cuentas_por_cobrar(cuentas, list(pagos), hoy, FILTROS_COBROS[filtro])
    respuesta = HttpResponse(
        contenido,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    respuesta["Content-Disposition"] = (
        f'attachment; filename="cuentas_por_cobrar_{filtro}_{hoy:%Y-%m-%d}.xlsx"'
    )
    return respuesta


@administrador_required
def cuentas_por_cobrar(request):
    hoy = timezone.localdate()
    todas = cobros.cuentas_por_cobrar(hoy)

    filtro = request.GET.get("filtro", "todos")
    if filtro not in FILTROS_COBROS:
        filtro = "todos"
    visibles = _filtrar_cuentas(todas, filtro)

    if request.GET.get("exportar") == "excel":
        return _exportar_cuentas_excel(visibles, hoy, filtro)
    if request.GET.get("exportar") == "csv":
        return _exportar_cuentas_csv(visibles, hoy)

    vencidas = [c for c in todas if c.estado == cobros.VENCIDO]
    por_vencer = [c for c in todas if c.estado == cobros.POR_VENCER]
    fin_semana = hoy + timedelta(days=6)
    eventos_semana = sorted(
        (c for c in todas if hoy <= c.evento.fecha <= fin_semana),
        key=lambda c: (c.evento.fecha, c.evento.hora or time.min),
    )
    avisos = {}
    for cuenta in vencidas:
        aviso = avisos.setdefault(
            cuenta.nombre_cliente,
            {"cliente": cuenta.nombre_cliente, "saldo": 0, "eventos": 0, "dias": 0},
        )
        aviso["saldo"] += cuenta.saldo
        aviso["eventos"] += 1
        aviso["dias"] = max(aviso["dias"], cuenta.dias_atraso)
    pagos_mes = PagoEvento.objects.filter(
        fecha__year=hoy.year, fecha__month=hoy.month,
    ).aggregate(total=Sum("monto"), cantidad=Count("pk"))

    return render(
        request,
        "eventos/pagos/cuentas_por_cobrar.html",
        {
            "hoy": hoy,
            "cuentas": visibles,
            "filtro": filtro,
            "filtros": FILTROS_COBROS,
            "total_por_cobrar": sum(c.saldo for c in todas),
            "eventos_con_saldo": len(todas),
            "total_vencido": sum(c.saldo for c in vencidas),
            "clientes_vencidos": len({c.nombre_cliente for c in vencidas}),
            "total_por_vencer": sum(c.saldo for c in por_vencer),
            "eventos_por_vencer": len(por_vencer),
            "cobrado_mes": pagos_mes["total"] or 0,
            "pagos_mes": pagos_mes["cantidad"],
            "eventos_semana": eventos_semana,
            "total_semana": sum(c.saldo for c in eventos_semana),
            "avisos_vencidos": list(avisos.values()),
            "dias_por_vencer": cobros.DIAS_POR_VENCER,
            "dias_credito": cobros.DIAS_CREDITO_FRECUENTE,
        },
    )


@administrador_required
def pagos_evento(request, pk):
    evento = get_object_or_404(Evento, pk=pk)
    cuenta = cobros.cuenta_de_evento(evento, timezone.localdate())

    if request.method == "POST":
        form = PagoEventoForm(request.POST, request.FILES, saldo=cuenta.saldo)
        if cuenta.saldo <= 0:
            messages.error(request, "Este evento no tiene saldo pendiente.")
            return redirect("pagos_evento", pk=evento.pk)
        if form.is_valid():
            pago = form.save(commit=False)
            pago.evento = evento
            pago.registrado_por = request.user
            pago.save()
            messages.success(request, "Pago registrado correctamente.")
            return redirect("pagos_evento", pk=evento.pk)
    else:
        form = PagoEventoForm(saldo=cuenta.saldo)

    return render(
        request,
        "eventos/pagos/pagos_evento.html",
        {
            "evento": evento,
            "cuenta": cuenta,
            "pagos": evento.pagos.select_related("registrado_por"),
            "form": form,
            "dias_credito": cobros.DIAS_CREDITO_FRECUENTE,
        },
    )


#Trabajadores y flujo de caja
MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def _mes_consultado(request, hoy):
    """Lee ?mes=AAAA-MM; si no viene o es inválido usa el mes actual."""
    try:
        anio, mes = (int(parte) for parte in request.GET.get("mes", "").split("-"))
        if not 2000 <= anio <= 2100:
            raise ValueError("año fuera de rango")
        return date(anio, mes, 1)
    except (TypeError, ValueError):
        return hoy.replace(day=1)


@administrador_required
def trabajadores_flujo_caja(request):
    hoy = timezone.localdate()
    mes = _mes_consultado(request, hoy)
    mes_anterior = (mes - timedelta(days=1)).replace(day=1)
    mes_siguiente = (mes + timedelta(days=31)).replace(day=1)

    pendientes, pagados = flujo_caja.pagos_trabajadores(hoy)
    cuentas = cobros.cuentas_por_cobrar(hoy)
    pagado_mes, cantidad_pagado_mes = flujo_caja.pagado_en_mes(hoy.year, hoy.month)

    cuentas_mes = [
        c for c in cuentas
        if c.vencimiento.year == mes.year and c.vencimiento.month == mes.month
    ]
    semanas = flujo_caja.flujo_del_mes(mes.year, mes.month, cuentas, pendientes, hoy)
    semanas_con_faltante = [s for s in semanas if s.faltante > 0]
    clientes_vencidos = sorted({
        c.nombre_cliente for c in cuentas
        if c.estado == cobros.VENCIDO and c.cliente is not None
    })

    return render(
        request,
        "eventos/trabajadores/flujo_caja.html",
        {
            "hoy": hoy,
            "mes": mes,
            "nombre_mes": MESES[mes.month - 1],
            "nombre_mes_actual": MESES[hoy.month - 1],
            "nombre_mes_anterior": MESES[mes_anterior.month - 1],
            "nombre_mes_siguiente": MESES[mes_siguiente.month - 1],
            "mes_anterior": mes_anterior,
            "mes_siguiente": mes_siguiente,
            "pagos": pendientes + pagados,
            "total_por_pagar": sum(p.monto for p in pendientes),
            "cantidad_por_pagar": len(pendientes),
            "atrasados": sum(1 for p in pendientes if p.estado == flujo_caja.ATRASADO),
            "pagado_mes": pagado_mes,
            "cantidad_pagado_mes": cantidad_pagado_mes,
            "por_cobrar_mes": sum(c.saldo for c in cuentas_mes),
            "eventos_por_cobrar_mes": len(cuentas_mes),
            "semanas": semanas,
            "semanas_con_faltante": semanas_con_faltante,
            "clientes_vencidos": clientes_vencidos,
            "ganancias": flujo_caja.ganancia_por_evento(hoy),
            "dias_pago": flujo_caja.DIAS_PAGO_TRABAJADOR,
        },
    )


@administrador_required
def marcar_pago_trabajador(request, participacion_pk):
    if request.method != "POST":
        return redirect("trabajadores_flujo_caja")
    participacion = get_object_or_404(
        ParticipacionTrabajador.objects.select_related("evento", "trabajador"),
        pk=participacion_pk,
    )
    if participacion.pagado:
        messages.info(request, "Ese pago ya estaba registrado.")
    elif not participacion.monto_pago:
        messages.error(
            request,
            "Antes de marcarlo como pagado, indica el monto en la participación del trabajador.",
        )
    else:
        participacion.pagado = True
        participacion.fecha_pago = timezone.localdate()
        participacion.pago_registrado_por = request.user
        participacion.save(update_fields=["pagado", "fecha_pago", "pago_registrado_por"])
        nombre = participacion.trabajador.get_full_name() or participacion.trabajador.username
        messages.success(request, f"Pago a {nombre} por {participacion.evento.nombre} registrado.")
    destino = request.POST.get("mes", "")
    if re.fullmatch(r"\d{4}-\d{2}", destino):
        return redirect(f"{reverse('trabajadores_flujo_caja')}?mes={destino}")
    return redirect("trabajadores_flujo_caja")


def _volver_a_flujo(mes):
    if re.fullmatch(r"\d{4}-\d{2}", mes or ""):
        return redirect(f"{reverse('trabajadores_flujo_caja')}?mes={mes}")
    return redirect("trabajadores_flujo_caja")


@administrador_required
def registrar_pago_trabajador(request, participacion_pk):
    participacion = get_object_or_404(
        ParticipacionTrabajador.objects.select_related("evento", "trabajador"),
        pk=participacion_pk,
    )
    mes = request.POST.get("mes") or request.GET.get("mes", "")
    if participacion.pagado:
        messages.info(request, "Ese pago ya estaba registrado.")
        return _volver_a_flujo(mes)

    if request.method == "POST":
        form = PagoTrabajadorForm(request.POST, request.FILES, instance=participacion)
        if form.is_valid():
            pago = form.save(commit=False)
            pago.pagado = True
            pago.pago_registrado_por = request.user
            pago.save()
            nombre = participacion.trabajador.get_full_name() or participacion.trabajador.username
            messages.success(
                request,
                f"Pago de {cobros_formato_clp(pago.monto_pago)} a {nombre} registrado correctamente.",
            )
            return _volver_a_flujo(mes)
    else:
        form = PagoTrabajadorForm(instance=participacion)

    pago = flujo_caja.PagoTrabajador(participacion, timezone.localdate())
    otros_pendientes = [
        flujo_caja.PagoTrabajador(p, timezone.localdate())
        for p in ParticipacionTrabajador.objects.filter(
            trabajador=participacion.trabajador, pagado=False,
        )
        .exclude(pk=participacion.pk)
        .exclude(evento__estado=Evento.Estado.CANCELADO)
        .select_related("evento", "trabajador")
        .order_by("evento__fecha")
    ]
    return render(
        request,
        "eventos/trabajadores/pago_trabajador_form.html",
        {
            "pago": pago,
            "participacion": participacion,
            "form": form,
            "mes": mes if re.fullmatch(r"\d{4}-\d{2}", mes or "") else "",
            "otros_pendientes": otros_pendientes,
            "dias_pago": flujo_caja.DIAS_PAGO_TRABAJADOR,
        },
    )
