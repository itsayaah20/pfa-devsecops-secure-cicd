// Ajout d'une tâche : validation côté client, retour visuel, aucune insertion de HTML (textContent uniquement).
const form = document.getElementById("new-task");
const input = document.getElementById("title");
const button = document.getElementById("add-btn");
const msg = document.getElementById("form-msg");

function show(text, kind) {
  msg.textContent = text;
  msg.className = "form-msg" + (kind ? " is-" + kind : "");
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const title = input.value.trim();
  if (!title) {
    input.setAttribute("aria-invalid", "true");
    show("Le titre est obligatoire.", "error");
    input.focus();
    return;
  }
  input.removeAttribute("aria-invalid");
  button.disabled = true;
  show("Ajout en cours…");
  try {
    const res = await fetch("/api/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    });
    if (!res.ok) throw new Error(res.status);
    show("Tâche ajoutée.", "ok");
    location.reload();
  } catch {
    show("Impossible d'ajouter la tâche. Réessayez.", "error");
    button.disabled = false;
  }
});
