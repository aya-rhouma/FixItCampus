const $ = (selector, root = document) => root.querySelector(selector);
const state = { user: null, csrf: "", tickets: [], selectedTicket: null };
const terminal = new Set(["RESOLU", "CLOTURE", "REJETE"]);
const statusNames = {
  NOUVEAU: "Nouveau", A_VALIDER: "À valider", ASSIGNE: "Assigné",
  EN_COURS: "En cours", EN_ATTENTE: "En attente", RESOLU: "Résolu",
  CLOTURE: "Clôturé", REJETE: "Rejeté",
};
const allowedTransitions = {
  NOUVEAU: ["A_VALIDER", "ASSIGNE", "REJETE"],
  A_VALIDER: ["ASSIGNE", "EN_COURS", "REJETE"],
  ASSIGNE: ["EN_COURS", "EN_ATTENTE", "REJETE"],
  EN_COURS: ["EN_ATTENTE", "RESOLU"],
  EN_ATTENTE: ["EN_COURS", "RESOLU", "REJETE"],
  RESOLU: ["CLOTURE", "EN_COURS"],
  CLOTURE: [],
  REJETE: [],
};

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined && text !== null) element.textContent = text;
  return element;
}

function toast(message) {
  const element = $("#toast");
  element.textContent = message;
  element.classList.add("show");
  window.setTimeout(() => element.classList.remove("show"), 3200);
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const originalMethod = (options.method || "GET").toUpperCase();
  const isAction = !["GET", "HEAD"].includes(originalMethod);
  const method = isAction
    ? (window.WebScopeHttpMethod || originalMethod).toUpperCase()
    : originalMethod;
  const methodHasBody = !["GET", "HEAD"].includes(method);
  const hasBody = methodHasBody && options.body !== undefined && options.body !== null;
  if (hasBody && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (state.csrf && methodHasBody) {
    headers.set("X-CSRF-Token", state.csrf);
  }
  const response = await fetch(path, {
    ...options,
    method,
    body: methodHasBody ? options.body : undefined,
    headers,
    credentials: "same-origin",
  });
  if (response.status === 204) return null;
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const message = typeof data === "object" && data ? (data.detail || "Une erreur est survenue.") : data;
    if (response.status === 401 && state.user && path !== "/api/auth/change-password") showAuth();
    throw new Error(message);
  }
  return data;
}

function showAuth() {
  state.user = null;
  state.csrf = "";
  $("#account-bar").hidden = true;
  $("#app-section").hidden = true;
  $("#auth-section").hidden = false;
}

async function enterApp(auth) {
  state.user = auth.user;
  state.csrf = auth.csrf_token;
  $("#auth-section").hidden = true;
  $("#app-section").hidden = false;
  $("#account-bar").hidden = false;
  $("#account-name").textContent = `${state.user.first_name} ${state.user.last_name}`;
  $("#welcome-heading").textContent = state.user.role === "student" ? "Mes signalements" : "File des signalements";
  $("#tickets-heading").textContent = state.user.role === "student" ? "Signalements récents" : "Signalements à traiter";
  $("#new-ticket-button").hidden = state.user.role !== "student";
  $("#staff-tools").hidden = state.user.role === "student";
  $("#assigned-filter-wrap").hidden = state.user.role === "student";
  if (state.user.role === "student") $("#assigned-filter").checked = false;
  await loadReferenceData();
  await refreshTickets();
  await refreshNotifications();
}

function setAuthMessage(text, success = false) {
  const message = $("#auth-message");
  message.textContent = text;
  message.classList.toggle("success", success);
}

$("#login-tab").addEventListener("click", () => {
  $("#login-tab").classList.add("active");
  $("#register-tab").classList.remove("active");
  $("#login-tab").setAttribute("aria-selected", "true");
  $("#register-tab").setAttribute("aria-selected", "false");
  $("#login-form").hidden = false;
  $("#register-form").hidden = true;
  setAuthMessage("");
});

$("#register-tab").addEventListener("click", () => {
  $("#register-tab").classList.add("active");
  $("#login-tab").classList.remove("active");
  $("#register-tab").setAttribute("aria-selected", "true");
  $("#login-tab").setAttribute("aria-selected", "false");
  $("#register-form").hidden = false;
  $("#login-form").hidden = true;
  setAuthMessage("");
});

$("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try {
    const auth = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
    });
    setAuthMessage("");
    await enterApp(auth);
  } catch (error) {
    setAuthMessage(error.message);
  }
});

$("#register-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try {
    await api("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({
        first_name: form.get("first_name"),
        last_name: form.get("last_name"),
        email: form.get("email"),
        password: form.get("password"),
      }),
    });
    $("#register-form").reset();
    $("#login-tab").click();
    setAuthMessage("Votre compte est créé. Vous pouvez maintenant vous connecter.", true);
  } catch (error) {
    setAuthMessage(error.message);
  }
});

$("#logout-button").addEventListener("click", async () => {
  try {
    await api("/api/auth/logout", { method: "POST" });
    showAuth();
    toast("Vous êtes déconnecté.");
  } catch (error) {
    toast(error.message);
  }
});

async function loadReferenceData() {
  try {
    const [categories, buildings] = await Promise.all([
      api("/api/categories"),
      api("/api/buildings"),
    ]);
    fillSelect($('[name="category_id"]'), categories, "Choisir une catégorie", (item) => item.name);
    fillSelect($('[name="building_id"]'), buildings, "Choisir un bâtiment", (item) => item.name);
    fillSelect($("#category-filter"), categories, "Toutes les catégories", (item) => item.name);
    fillSelect($("#building-filter"), buildings, "Tous les bâtiments", (item) => item.name);
    await loadLocations();
  } catch (error) {
    toast(`Chargement des référentiels impossible : ${error.message}`);
  }
}

function fillSelect(select, items, placeholder, label) {
  select.replaceChildren();
  const first = node("option", "", placeholder);
  first.value = "";
  first.disabled = true;
  first.selected = true;
  select.append(first);
  for (const item of items) {
    const option = node("option", "", label(item));
    option.value = item.id;
    select.append(option);
  }
}

async function loadLocations() {
  const buildingId = $('[name="building_id"]').value;
  const select = $('[name="location_id"]');
  select.replaceChildren();
  if (!buildingId) {
    const option = node("option", "", "Choisir d'abord un bâtiment");
    option.value = "";
    select.append(option);
    return;
  }
  const locations = await api(`/api/locations?building_id=${encodeURIComponent(buildingId)}`);
  fillSelect(select, locations, "Choisir une zone", (item) => item.name);
}

$('[name="building_id"]').addEventListener("change", () => {
  loadLocations().catch((error) => toast(error.message));
});

function displayDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" });
}

function statusPill(status) {
  return node("span", `status-pill status-${status}`, statusNames[status] || status);
}

async function refreshTickets() {
  const params = new URLSearchParams();
  const query = $("#ticket-search").value.trim();
  const status = $("#status-filter").value;
  const categoryId = $("#category-filter").value;
  const buildingId = $("#building-filter").value;
  const priority = $("#priority-filter").value;
  if (query) params.set("q", query);
  if (status) params.set("status", status);
  if (categoryId) params.set("category_id", categoryId);
  if (buildingId) params.set("building_id", buildingId);
  if (priority) params.set("priority", priority);
  if ($("#assigned-filter").checked) params.set("assigned_to_me", "true");
  try {
    const result = await api(`/api/tickets?${params.toString()}`);
    state.tickets = result.items;
    renderTickets();
    renderDashboard();
  } catch (error) {
    toast(`Impossible de charger les signalements : ${error.message}`);
  }
}

function renderTickets() {
  const list = $("#tickets-list");
  list.replaceChildren();
  $("#empty-tickets").hidden = state.tickets.length > 0;
  for (const ticket of state.tickets) {
    const button = node("button", "ticket-row");
    button.type = "button";
    const main = node("span", "ticket-main");
    main.append(node("span", "ticket-title", ticket.title));
    const details = `${ticket.ticket_number} · ${ticket.category} · ${ticket.building} / ${ticket.location}`;
    main.append(node("span", "ticket-meta", details));
    const right = node("span", "ticket-right");
    right.append(statusPill(ticket.status));
    right.append(node("span", "ticket-date", displayDate(ticket.updated_at)));
    button.append(main, right);
    button.addEventListener("click", () => openTicket(ticket.id));
    list.append(button);
  }
}

function renderDashboard() {
  const count = (predicate) => state.tickets.filter(predicate).length;
  $("#open-count").textContent = count((ticket) => !terminal.has(ticket.status));
  $("#progress-count").textContent = count((ticket) => ["ASSIGNE", "EN_COURS", "EN_ATTENTE"].includes(ticket.status));
  $("#resolved-count").textContent = count((ticket) => ["RESOLU", "CLOTURE"].includes(ticket.status));
}

let searchTimer;
$("#ticket-search").addEventListener("input", () => {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(refreshTickets, 250);
});
$("#status-filter").addEventListener("change", refreshTickets);
$("#category-filter").addEventListener("change", refreshTickets);
$("#building-filter").addEventListener("change", refreshTickets);
$("#priority-filter").addEventListener("change", refreshTickets);
$("#assigned-filter").addEventListener("change", refreshTickets);

$("#new-ticket-button").addEventListener("click", () => {
  $("#ticket-message").textContent = "";
  $("#ticket-dialog").showModal();
});

$("#ticket-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const ticketForm = event.currentTarget;
  const form = new FormData(ticketForm);
  const message = $("#ticket-message");
  message.classList.remove("success");
  message.textContent = "";
  try {
    const ticket = await api("/api/tickets", {
      method: "POST",
      body: JSON.stringify({
        title: form.get("title"),
        description: form.get("description"),
        category_id: Number(form.get("category_id")),
        building_id: Number(form.get("building_id")),
        location_id: Number(form.get("location_id")),
        priority: form.get("priority"),
        recurring: form.get("recurring") === "on",
      }),
    });
    const file = form.get("file");
    let uploadError = "";
    if (file instanceof File && file.size > 0) {
      const upload = new FormData();
      upload.append("file", file);
      try {
        await api(`/api/tickets/${ticket.id}/attachments`, { method: "POST", body: upload });
      } catch (error) {
        uploadError = error.message;
      }
    }
    $("#ticket-dialog").close();
    ticketForm.reset();
    await refreshTickets();
    await openTicket(ticket.id);
    toast(uploadError
      ? `Signalement créé, mais la pièce jointe a échoué : ${uploadError}`
      : `Signalement ${ticket.ticket_number} créé.`);
  } catch (error) {
    message.textContent = error.message;
  }
});

function detailSection(title) {
  const section = node("section", "detail-section");
  section.append(node("h3", "", title));
  return section;
}

async function openTicket(ticketId) {
  try {
    const ticket = await api(`/api/tickets/${ticketId}`);
    state.selectedTicket = ticket;
    renderTicketDetail(ticket);
    $("#detail-dialog").showModal();
  } catch (error) {
    toast(error.message);
  }
}

function renderTicketDetail(ticket) {
  const container = $("#ticket-detail");
  container.replaceChildren();
  const heading = node("div", "modal-heading");
  const titleBlock = node("div");
  titleBlock.append(node("p", "eyebrow", ticket.ticket_number));
  titleBlock.append(node("h2", "", ticket.title));
  titleBlock.append(node("span", "detail-number", `Créé le ${displayDate(ticket.created_at)} · Mis à jour le ${displayDate(ticket.updated_at)}`));
  const close = node("button", "icon-button", "×");
  close.type = "button";
  close.setAttribute("aria-label", "Fermer");
  close.addEventListener("click", () => $("#detail-dialog").close());
  heading.append(titleBlock, close);
  container.append(heading);

  const stateLine = node("div", "detail-actions");
  stateLine.append(statusPill(ticket.status));
  stateLine.append(node("span", "ticket-meta", `Priorité : ${ticket.priority}`));
  if (state.user.role !== "student") {
    const assign = node("button", "button button-quiet", ticket.assignee ? "Me réattribuer" : "Prendre en charge");
    assign.type = "button";
    assign.addEventListener("click", async () => {
      try {
        await api(`/api/tickets/${ticket.id}/assign`, {
          method: "POST", body: JSON.stringify({ assignee_id: state.user.id }),
        });
        await openTicket(ticket.id);
        await refreshTickets();
      } catch (error) { toast(error.message); }
    });
    stateLine.append(assign);
    if (allowedTransitions[ticket.status].length) {
      const next = node("select");
      next.setAttribute("aria-label", "Nouveau statut");
      for (const status of allowedTransitions[ticket.status]) {
        const option = node("option", "", statusNames[status]);
        option.value = status;
        if (status === ticket.status) option.selected = true;
        next.append(option);
      }
      const update = node("button", "button button-primary", "Mettre à jour");
      update.type = "button";
      update.addEventListener("click", async () => {
        let reason = "";
        if (next.value === "REJETE") {
          reason = window.prompt("Motif du rejet (obligatoire) :") || "";
          if (!reason.trim()) return toast("Le motif est obligatoire.");
        }
        const resolutionNote = next.value === "RESOLU"
          ? (window.prompt("Note de résolution (facultative) :") || "")
          : "";
        try {
          await api(`/api/tickets/${ticket.id}/status`, {
            method: "POST",
            body: JSON.stringify({ status: next.value, reason, resolution_note: resolutionNote }),
          });
          await openTicket(ticket.id);
          await refreshTickets();
          toast("Statut mis à jour.");
        } catch (error) { toast(error.message); }
      });
      stateLine.append(next, update);
    }
  } else if (ticket.status === "RESOLU") {
    const reopen = node("button", "button button-primary", "Le problème persiste ? Rouvrir");
    reopen.type = "button";
    reopen.addEventListener("click", async () => {
      try {
        await api(`/api/tickets/${ticket.id}/reopen`, { method: "POST" });
        await openTicket(ticket.id);
        await refreshTickets();
      } catch (error) { toast(error.message); }
    });
    stateLine.append(reopen);
  }
  container.append(stateLine);

  const grid = node("div", "detail-grid");
  const left = node("div");
  const description = detailSection("Description");
  description.append(node("p", "detail-description", ticket.description));
  left.append(description);

  const attachments = detailSection("Pièces jointes");
  if (!ticket.attachments.length) attachments.append(node("p", "detail-description", "Aucune pièce jointe."));
  for (const file of ticket.attachments) {
    const link = node("a", "file-link");
    link.href = file.url;
    link.target = "_blank";
    link.rel = "noopener";
    if (file.content_type.startsWith("image/")) {
      const preview = node("img", "attachment-preview");
      preview.src = file.url;
      preview.alt = file.original_name;
      link.append(preview, node("span", "", file.original_name));
    } else {
      link.textContent = file.original_name;
    }
    attachments.append(link);
  }
  left.append(attachments);

  const comments = detailSection("Échanges");
  if (!ticket.comments.length) comments.append(node("p", "detail-description", "Aucun commentaire."));
  for (const item of ticket.comments) {
    const comment = node("article", item.is_internal ? "comment internal-note" : "comment");
    comment.append(node("small", "", `${item.first_name} ${item.last_name} · ${displayDate(item.created_at)}${item.is_internal ? " · Note interne" : ""}`));
    comment.append(node("p", "", item.body));
    comments.append(comment);
  }
  const commentForm = node("form", "comment-form");
  const commentInput = node("textarea");
  commentInput.required = true;
  commentInput.maxLength = 3000;
  commentInput.placeholder = "Écrire un commentaire…";
  const send = node("button", "button button-primary", "Envoyer");
  send.type = "submit";
  commentForm.append(commentInput, send);
  if (state.user.role !== "student") {
    const check = node("label", "internal-check");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    check.append(checkbox, document.createTextNode(" Note interne (visible par l'équipe uniquement)"));
    comments.append(check);
    commentForm.dataset.internal = "false";
    checkbox.addEventListener("change", () => { commentForm.dataset.internal = String(checkbox.checked); });
  }
  commentForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api(`/api/tickets/${ticket.id}/comments`, {
        method: "POST",
        body: JSON.stringify({ body: commentInput.value, internal: commentForm.dataset.internal === "true" }),
      });
      await openTicket(ticket.id);
      await refreshTickets();
    } catch (error) { toast(error.message); }
  });
  comments.append(commentForm);
  left.append(comments);
  grid.append(left);

  const aside = node("aside", "detail-facts");
  const facts = [
    ["Catégorie", ticket.category],
    ["Emplacement", `${ticket.building} · ${ticket.location}`],
    ["Demandeur", `${ticket.requester.first_name} ${ticket.requester.last_name}`],
    ["Agent", ticket.assignee ? `${ticket.assignee.first_name} ${ticket.assignee.last_name}` : "Non attribué"],
    ["Problème récurrent", ticket.recurring ? "Oui" : "Non"],
  ];
  for (const [label, value] of facts) {
    const fact = node("p", "", label);
    fact.append(node("b", "", value));
    aside.append(fact);
  }
  const history = detailSection("Historique");
  for (const item of ticket.history) {
    history.append(node("div", "history-row", `${item.first_name} ${item.last_name} · ${item.old_status ? `${statusNames[item.old_status]} → ` : ""}${statusNames[item.new_status]} · ${displayDate(item.created_at)}${item.reason ? ` · ${item.reason}` : ""}`));
  }
  aside.append(history);
  grid.append(aside);
  container.append(grid);
}

async function refreshNotifications() {
  try {
    const result = await api("/api/notifications");
    $("#unread-count").textContent = result.unread || "";
    $("#notice-count").textContent = result.unread || "0";
  } catch (error) {
    toast(`Notifications indisponibles : ${error.message}`);
  }
}

$("#notifications-button").addEventListener("click", async () => {
  try {
    const result = await api("/api/notifications");
    const list = $("#notifications-list");
    list.replaceChildren();
    if (!result.items.length) list.append(node("p", "empty-state", "Vous n'avez aucune notification."));
    for (const item of result.items) {
      const entry = node("div", `notification-item${item.is_read ? "" : " unread"}`);
      entry.append(node("span", "", item.message));
      entry.append(node("small", "", displayDate(item.created_at)));
      if (!item.is_read) {
        const mark = node("button", "text-button", "Marquer comme lu");
        mark.type = "button";
        mark.addEventListener("click", async () => {
          try {
            await api(`/api/notifications/${item.id}/read`, { method: "PATCH" });
            await refreshNotifications();
            entry.classList.remove("unread");
            mark.remove();
          } catch (error) { toast(error.message); }
        });
        entry.append(mark);
      }
      if (item.ticket_id) {
        entry.addEventListener("dblclick", () => {
          $("#notifications-dialog").close();
          openTicket(item.ticket_id);
        });
      }
      list.append(entry);
    }
    $("#notifications-dialog").showModal();
  } catch (error) { toast(error.message); }
});

$("#read-all-button").addEventListener("click", async () => {
  try {
    await api("/api/notifications/read-all", { method: "POST" });
    await refreshNotifications();
    $("#notifications-list").replaceChildren(node("p", "empty-state", "Toutes les notifications sont marquées comme lues."));
  } catch (error) { toast(error.message); }
});

$("#stats-button").addEventListener("click", async () => {
  try {
    const stats = await api("/api/admin/statistics");
    const container = $("#staff-stats");
    container.replaceChildren(
      node("p", "", `${stats.total} ticket(s) au total`),
      node("p", "", `${stats.urgent_open} ticket(s) urgent(s) ouvert(s)`),
      node("p", "", `Moyenne avant prise en charge : ${stats.avg_assignment_hours == null ? "—" : `${stats.avg_assignment_hours.toFixed(1)} h`}`),
      node("p", "", `Moyenne de résolution : ${stats.avg_resolution_hours == null ? "—" : `${stats.avg_resolution_hours.toFixed(1)} h`}`),
    );
  } catch (error) { toast(error.message); }
});

$("#profile-button").addEventListener("click", () => {
  $("#profile-message").textContent = "";
  const form = $("#profile-form");
  form.elements.first_name.value = state.user.first_name;
  form.elements.last_name.value = state.user.last_name;
  form.elements.current_password.value = "";
  form.elements.new_password.value = "";
  $("#profile-email").value = state.user.email;
  $("#profile-dialog").showModal();
});

$("#profile-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try {
    const result = await api("/api/users/me", {
      method: "PATCH",
      body: JSON.stringify({ first_name: form.get("first_name"), last_name: form.get("last_name") }),
    });
    state.user = result.user;
    $("#account-name").textContent = `${state.user.first_name} ${state.user.last_name}`;
    $("#profile-message").classList.add("success");
    $("#profile-message").textContent = "Profil mis à jour.";
  } catch (error) {
    $("#profile-message").classList.remove("success");
    $("#profile-message").textContent = error.message;
  }
});

$("#password-button").addEventListener("click", async () => {
  const form = $("#profile-form");
  const message = $("#profile-message");
  const currentPassword = form.elements.current_password.value;
  const newPassword = form.elements.new_password.value;
  if (!currentPassword || !newPassword) {
    message.classList.remove("success");
    message.textContent = "Saisissez le mot de passe actuel et le nouveau mot de passe.";
    return;
  }
  try {
    await api("/api/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
    $("#profile-dialog").close();
    showAuth();
    $("#login-tab").click();
    setAuthMessage("Mot de passe modifié. Connectez-vous avec votre nouveau mot de passe.", true);
  } catch (error) {
    message.classList.remove("success");
    message.textContent = error.message;
  }
});

document.querySelectorAll("[data-close]").forEach((button) => {
  button.addEventListener("click", () => document.getElementById(button.dataset.close).close());
});

for (const dialog of document.querySelectorAll("dialog")) {
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}

async function bootstrap() {
  try {
    const auth = await api("/api/auth/me");
    await enterApp(auth);
  } catch {
    showAuth();
  }
}

bootstrap();
