document.getElementById("year").textContent = new Date().getFullYear();

const form = document.getElementById("contact-form");
const status = document.getElementById("form-status");

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const name = form.elements.name.value.trim();
  // No backend yet — this just confirms the submission client-side.
  status.textContent = `Thanks, ${name}! Your message has been noted.`;
  form.reset();
});
