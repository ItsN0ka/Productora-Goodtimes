const menuInicio = document.getElementById("menuPrincipal");

menuInicio.addEventListener("click", (event) => {
  const enlace = event.target.closest("a[href*='#']");
  if (!enlace || !menuInicio.classList.contains("show")) return;

  const seccion = document.getElementById(enlace.hash.slice(1));
  if (!seccion) return;

  event.preventDefault();
  menuInicio.addEventListener("hidden.bs.offcanvas", () => {
    window.setTimeout(() => {
      if (window.location.hash !== enlace.hash) window.location.hash = enlace.hash;
      seccion.focus({ preventScroll: true });
      seccion.scrollIntoView({ behavior: "instant" });
    }, 0);
  }, { once: true });
  bootstrap.Offcanvas.getInstance(menuInicio).hide();
});
