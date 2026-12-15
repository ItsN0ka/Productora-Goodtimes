from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import CustomUserCreationForm
from .models import Perfil


def _destino_solicitado(request):
    destino = request.POST.get("next", request.GET.get("next", ""))
    if destino.startswith("/") and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return destino
    return ""


def _redirigir_acceso(rol, destino):
    if destino:
        return redirect(destino)
    if rol == "Administrador":
        return redirect("panel_administrador")
    if rol == "Cliente":
        return redirect("mis_cotizaciones")
    #el trabajador va directo a sus eventos
    if rol == "Trabajador":
        return redirect("mis_eventos_trabajador")
    return redirect("acceso_restringido")


def iniciar_sesion(request):
    destino = _destino_solicitado(request)
    if request.user.is_authenticated:
        rol = Perfil.objects.filter(user=request.user).values_list("rol__nombre", flat=True).first()
        return _redirigir_acceso(rol, destino)

    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            perfil, _ = Perfil.objects.get_or_create(user=user)
            login(request, user)
            return _redirigir_acceso(perfil.rol.nombre, destino)
    else:
        form = AuthenticationForm(request)
    return render(request, "registro/iniciar_sesion.html", {"form": form, "destino": destino})


@login_required(login_url="iniciar_sesion")
def acceso_restringido(request):
    return render(request, "registro/acceso_restringido.html", status=403)


def registrar_usuario(request):
    destino = _destino_solicitado(request)
    if request.method == "POST":
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect(reverse("iniciar_sesion", query={"next": destino} if destino else None))
    else:
        form = CustomUserCreationForm()
    return render(request, "registro/registrar_usuario.html", {"form": form, "destino": destino})

@require_POST
def cerrar_sesion(request):
    logout(request)
    return redirect("iniciar_sesion")
