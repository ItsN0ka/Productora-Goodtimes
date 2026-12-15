document.addEventListener("submit", (evento) => {
  const formulario = evento.target.closest("form[data-confirm]");
  if (!formulario) return;

  if (!window.confirm(formulario.dataset.confirm)) {
    evento.preventDefault();
  }
});
