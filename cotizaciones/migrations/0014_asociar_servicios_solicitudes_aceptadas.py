from decimal import Decimal

from django.db import migrations


def asociar_servicios_de_solicitudes_aceptadas(apps, schema_editor):
    Solicitud = apps.get_model("cotizaciones", "SolicitudCotizacion")
    DetalleEvento = apps.get_model("eventos", "DetalleEvento")
    alias = schema_editor.connection.alias

    solicitudes = Solicitud.objects.using(alias).filter(
        estado="ACE",
        evento__isnull=False,
        servicio__isnull=False,
    ).only("evento_id", "servicio_id")

    for solicitud in solicitudes.iterator():
        DetalleEvento.objects.using(alias).get_or_create(
            evento_id=solicitud.evento_id,
            servicio_id=solicitud.servicio_id,
            defaults={"precio_acordado": Decimal("0.00")},
        )


class Migration(migrations.Migration):

    dependencies = [
        ("cotizaciones", "0013_solicitudcotizacion_rut_contacto_and_more"),
        ("eventos", "0019_merge_pagos_y_mantenciones"),
    ]

    operations = [
        migrations.RunPython(
            asociar_servicios_de_solicitudes_aceptadas,
            migrations.RunPython.noop,
        ),
    ]
