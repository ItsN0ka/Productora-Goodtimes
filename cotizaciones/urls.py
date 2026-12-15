from django.urls import path
from . import views

urlpatterns = [
    #cliente
    path('', views.mis_cotizaciones, name='mis_cotizaciones'),
    path('crear/', views.crear_cotizacion, name='crear_cotizacion'),
    path('horarios-disponibles/', views.horarios_disponibles, name='horarios_disponibles'),
    path('<int:pk>/', views.detalle_cotizacion, name='detalle_cotizacion'),
    path('<int:pk>/aceptar/', views.aceptar_cotizacion, name='aceptar_cotizacion'),
    path('<int:pk>/rechazar/', views.rechazar_cotizacion, name='rechazar_cotizacion'),
    path('<int:pk>/cancelar/', views.cancelar_solicitud, name='cancelar_solicitud'),
    #admin
    path('solicitudes/', views.lista_solicitudes, name='lista_solicitudes'),
    path('solicitudes/<int:pk>/responder/', views.responder_solicitud, name='responder_solicitud'),
    path('solicitudes/<int:pk>/servicios/agregar/', views.agregar_servicio_cotizacion, name='agregar_servicio_cotizacion'),
    path('solicitudes/<int:pk>/implementos/agregar/', views.agregar_implemento_cotizacion, name='agregar_implemento_cotizacion'),
    path('solicitudes/<int:pk>/<str:tipo>/<int:detalle_pk>/editar/', views.editar_detalle_cotizacion, name='editar_detalle_cotizacion'),
    path('solicitudes/<int:pk>/<str:tipo>/<int:detalle_pk>/eliminar/', views.eliminar_detalle_cotizacion, name='eliminar_detalle_cotizacion'),
    path('solicitudes/<int:pk>/enviar/', views.enviar_cotizacion, name='enviar_cotizacion'),
]
