from django.urls import path
from . import views

urlpatterns = [
    #Eventos
    path("", views.inicio, name="inicio"),
    path("panel/", views.panel_administrador, name="panel_administrador"),
    path("eventos/", views.lista_eventos, name="lista_eventos"),
    path("crear/",views.crear_evento, name="crear_eventos"),
    path("resumenes/", views.lista_resumenes_eventos, name="lista_resumenes_eventos"),
    path("resumenes/<int:pk>/pdf/", views.descargar_informe_evento_pdf, name="descargar_informe_evento_pdf"),
    path("<int:pk>/", views.detalle_evento, name="detalle_eventos"),
    path("<int:pk>/resumen/", views.resumen_evento, name="resumen_evento"),
    path("<int:pk>/editar/", views.editar_evento, name="editar_evento"),
    path("<int:pk>/eliminar/", views.eliminar_evento, name="eliminar_eventos"),
    #Detalle_eventos
    path("<int:pk>/agregar-servicio/",views.agregar_servicio_evento, name="agregar_servicio_evento",),
    path("<int:pk>/servicios/<int:detalle_pk>/eliminar/", views.eliminar_servicio_evento, name="eliminar_servicio_evento"),
    path("<int:pk>/servicios/<int:detalle_pk>/editar/", views.editar_servicio_evento, name="editar_servicio_evento"),
    path("<int:pk>/agregar-implemento/",views.agregar_implemento_evento, name="agregar_implemento_evento",),
    path("<int:pk>/implementos/<int:uso_pk>/editar/", views.editar_uso_implemento, name="editar_uso_implemento"),
    path("<int:pk>/implementos/<int:uso_pk>/eliminar/", views.eliminar_uso_implemento, name="eliminar_uso_implemento"),
    #implementos
    path("inventario/implementos/",views.lista_inventario_implementos,name="lista_inventario_implementos"),
    path("inventario/implementos/crear/",views.crear_implemento_inventario,name="crear_implemento_inventario"),
    path("inventario/implementos/<int:pk>/editar/",views.editar_implemento_inventario,name="editar_implemento_inventario"),
    path("inventario/implementos/<int:pk>/movimientos/", views.movimientos_inventario_implemento, name="historial_movimientos_implemento"),
    path("inventario/mantenimiento/", views.lista_mantenimientos_implementos, name="lista_inventario_mantenimiento"),
    path("inventario/mantenimiento/agregar/", views.crear_mantenimiento_implemento, name="crear_mantenimiento_implemento"),
    path("inventario/mantenimiento/<int:pk>/", views.detalle_mantenimiento_implemento, name="detalle_mantenimiento_implemento"),
    #cuentas por cobrar y pagos de clientes
    path("pagos/cuentas-por-cobrar/", views.cuentas_por_cobrar, name="cuentas_por_cobrar"),
    path("<int:pk>/pagos/", views.pagos_evento, name="pagos_evento"),
    #trabajadores y flujo de caja
    path("trabajadores/flujo-caja/", views.trabajadores_flujo_caja, name="trabajadores_flujo_caja"),
    path("trabajadores/pagos/<int:participacion_pk>/pagar/", views.marcar_pago_trabajador, name="marcar_pago_trabajador"),
    path("trabajadores/pagos/<int:participacion_pk>/registrar/", views.registrar_pago_trabajador, name="registrar_pago_trabajador"),
    #trabajador
    path("<int:pk>/agregar-trabajador/",views.agregar_trabajador_evento,name="agregar_trabajador_evento"),
    path("<int:pk>/participaciones/<int:participacion_pk>/editar/", views.editar_participacion_trabajador, name="editar_participacion_trabajador"),
    path("<int:pk>/participaciones/<int:participacion_pk>/eliminar/", views.eliminar_participacion_trabajador, name="eliminar_participacion_trabajador"),
    path("<int:evento_pk>/participaciones/<int:participacion_pk>/feedback/",views.registrar_feedback_trabajador,name="registrar_feedback_trabajador"),
    #vista del trabajador
    path("trabajador/mis-eventos/", views.mis_eventos_trabajador, name="mis_eventos_trabajador"),
    path("trabajador/eventos/<int:pk>/", views.detalle_evento_trabajador, name="detalle_evento_trabajador"),
]
