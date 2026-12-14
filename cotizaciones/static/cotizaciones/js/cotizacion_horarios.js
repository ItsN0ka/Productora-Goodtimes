(() => {
  const contenedor = document.querySelector(".time-slots[data-url]");
  const fecha = document.getElementById("id_fecha");
  const magnitud = document.getElementById("id_magnitud");
  const mensaje = document.getElementById("horarios-mensaje");
  if (!contenedor || !fecha || !magnitud || !mensaje) return;

  const radios = Array.from(
    contenedor.querySelectorAll('input[type="radio"][name="hora"]')
  );

  function consultar() {
    const dia = fecha.value;
    const tamano = magnitud.value;
    radios.forEach((radio) => {
      radio.disabled = true;
      radio.checked = false;
    });

    if (!dia || !tamano) {
      mensaje.textContent = "Selecciona fecha y magnitud para consultar horarios.";
      return;
    }

    mensaje.textContent = "Consultando horarios disponibles…";
    const params = new URLSearchParams({ fecha: dia, magnitud: tamano });

    fetch(`${contenedor.dataset.url}?${params.toString()}`, {
      headers: { Accept: "application/json" },
    })
      .then((response) => {
        if (!response.ok) throw new Error("No se pudo consultar la disponibilidad.");
        return response.json();
      })
      .then((datos) => {
        const libres = new Map(datos.horarios.map((item) => [item.valor, item.disponible]));
        radios.forEach((radio) => {
          radio.disabled = libres.get(radio.value) !== true;
        });
        mensaje.textContent = datos.mensaje || (radios.some((radio) => !radio.disabled)
          ? "Los horarios ocupados aparecen deshabilitados."
          : "No hay horarios disponibles para esa fecha y magnitud.");
      })
      .catch(() => {
        radios.forEach((radio) => { radio.disabled = true; });
        mensaje.textContent = "No pudimos consultar los horarios. Intenta nuevamente.";
      });
  }

  fecha.addEventListener("change", consultar);
  magnitud.addEventListener("change", consultar);
  consultar();
})();
