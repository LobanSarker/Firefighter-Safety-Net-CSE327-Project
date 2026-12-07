// Dispatch board (templates/dashboards/dispatch.html).
//
// 1. Draws the map: the station and every active incident.
// 2. Keeps track of which team is at which incident, and lets the officer assign or
//    reassign teams (multi-location team assignment, slide 13). Every change updates
//    the incident cards, the team list and the activity feed straight away.
// 3. Opens the hazard-briefing preview for an incident.
//
// Uses t(), num(), showToast() and apiPost() from app.js. Team assignment is saved by Django.

// Data printed into the page by Django's json_script tag.
const incidents = JSON.parse(document.getElementById("incidents-data").textContent);
const teams = JSON.parse(document.getElementById("teams-data").textContent);
const station = JSON.parse(document.getElementById("station-data").textContent);

// Briefly cache only the incident briefing data needed during a network outage.
// The offline shell never caches an authenticated HTML response or live API response.
function saveOfflineBriefing() {
  try {
    sessionStorage.setItem(`fsn:offline:dispatch:${station.id}`, JSON.stringify({
      version: 1,
      savedAt: Date.now(),
      station: { name: station.name, code: station.code },
      incidents: incidents.map((incident) => ({
        id: incident.id,
        site: incident.site,
        address: incident.address || "",
        zone: incident.zone,
        type: incident.type,
        severity: incident.severity,
        spreading: incident.spreading,
        createdAt: incident.created_at,
        exits: incident.exits,
        hazards: incident.hazards,
        teams: incident.teams,
        updates: incident.updates,
      })),
    }));
  } catch (_) {
    // Storage can be disabled; the live dispatch board still works normally.
  }
}
saveOfflineBriefing();

// Look up an incident by id, and the incident's number on the board ("Site 1", "Site 2" ...).
const incidentById = (id) => incidents.find((inc) => inc.id === id);
const siteNumber = (id) => incidents.findIndex((inc) => inc.id === id) + 1;

// Make a piece of text safe to put inside innerHTML (site names come from data).
const escapeHtml = (text) => String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// ---------------------------------------------------------------------------
// 1. Map
// ---------------------------------------------------------------------------
const map = L.map("map").setView([station.lat, station.lng], 14);
// OpenStreetMap tiles. They need the page's origin as Referer; see SECURE_REFERRER_POLICY in settings.py.
const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19, attribution: "&copy; OpenStreetMap contributors",
}).addTo(map);
// The street map itself comes from the internet. Without it the markers still show where
// everything is, so tell the viewer why the background is blank.
tiles.once("tileerror", () => document.getElementById("map-offline")?.classList.remove("hidden"));

// Station: blue dot.
L.circleMarker([station.lat, station.lng], { radius: 9, color: "#2E5A88", fillColor: "#2E5A88", fillOpacity: 0.9 })
  .addTo(map).bindPopup(`<b>${escapeHtml(station.name)}</b>`);

// Incidents: orange (High) or amber (Medium) dots, numbered like the list on the right.
const bounds = [[station.lat, station.lng]];
incidents.forEach((inc, i) => {
  const colour = inc.severity === "High" ? "#C2410C" : "#F2B705";
  const badges = inc.badges.map((b) => escapeHtml(t(b))).join(", ");
  L.circleMarker([inc.lat, inc.lng], { radius: 13, color: "#fff", weight: 2, fillColor: colour, fillOpacity: 1 })
    .addTo(map)
    .bindTooltip(num(i + 1), { permanent: true, direction: "center", className: "map-number" })
    .bindPopup(`<b>${t("Site {n}", { n: i + 1 })} · ${escapeHtml(inc.site)}</b><br>${escapeHtml(inc.zone)}<br>${badges}<br>${t("Severity")}: ${escapeHtml(t(inc.severity))}`);
  bounds.push([inc.lat, inc.lng]);
});
map.fitBounds(bounds, { padding: [40, 40] });

// ---------------------------------------------------------------------------
// 2. Team assignment
// ---------------------------------------------------------------------------

// Redraw the "Assigned: ..." line on every incident card and the status of every team.
function render() {
  incidents.forEach((inc) => {
    const names = teams.filter((team) => team.incident === inc.id).map((team) => escapeHtml(t(team.name)));
    const line = document.querySelector(`[data-assigned-for="${inc.id}"]`);
    line.innerHTML = names.length
      ? `<span class="text-muted">${t("Assigned:")}</span> <b class="font-semibold">${names.join(", ")}</b>`
      : `<span class="text-fire font-semibold">${t("No team assigned")}</span>`;
  });

  teams.forEach((team) => {
    // Select by the numeric primary key rather than interpolating editable team names
    // into a CSS selector.
    const chip = document.querySelector(`[data-team-id="${team.id}"]`);
    if (team.incident) {
      chip.textContent = t("Site {n}", { n: siteNumber(team.incident) });
      chip.className = "chip chip-gray";
      chip.title = incidentById(team.incident).site;
    } else {
      chip.textContent = t("Available");
      chip.className = "chip chip-teal chip-dot";
      chip.title = "";
    }
  });
}

// The assign dialog. `openIncidentId` remembers which incident it was opened for.
const dialog = document.getElementById("assign-dialog");
let openIncidentId = null;
let openApiUrl = null;

// Open the dialog for one incident: one checkbox per team, ticked if it is already there.
// Teams busy at another site can still be ticked; that moves them (a reassignment).
document.querySelectorAll("[data-open-assign]").forEach((btn) => {
  btn.addEventListener("click", () => {
    openIncidentId = Number(btn.dataset.openAssign);
    openApiUrl = btn.dataset.apiUrl;
    document.getElementById("assign-site").textContent = incidentById(openIncidentId).site;

    const options = document.getElementById("assign-options");
    options.innerHTML = "";
    teams.forEach((team) => {
      const where = team.incident === null ? t("Available")
        : team.incident === openIncidentId ? t("Already here")
        : t("At Site {n}", { n: siteNumber(team.incident) }) + " · " + incidentById(team.incident).site;
      const label = document.createElement("label");
      label.className = "flex items-center gap-3 rounded-xl border border-line px-3 py-2.5 cursor-pointer hover:bg-soft has-[:checked]:border-fire has-[:checked]:bg-fire/5";
      label.innerHTML = `
        <input type="checkbox" name="team" value="${team.id}" class="h-4 w-4 accent-[#C2410C]" ${team.incident === openIncidentId ? "checked" : ""}>
        <span class="text-sm"><b class="font-semibold">${escapeHtml(t(team.name))}</b> · ${t("{n} members", { n: team.members })}<br>
          <span class="text-xs text-muted">${escapeHtml(where)}</span></span>`;
      options.appendChild(label);
    });
    dialog.showModal();
  });
});

// When the dialog closes with Save, apply the changes.
dialog.addEventListener("close", async () => {
  if (dialog.returnValue !== "ok") return;
  const teamIds = [...dialog.querySelectorAll('input[name="team"]:checked')].map((box) => Number(box.value));
  try {
    await apiPost(openApiUrl, { team_ids: teamIds });
    showToast(t("Team assignments saved."));
    window.setTimeout(() => window.location.reload(), 350);
  } catch (error) {
    showToast(error.message);
  }
});

render();

// Refresh incident messages and read receipts without reloading the dispatch board.
const incidentUpdateFeed = document.querySelector("[data-incident-updates-url]");
function renderIncidentUpdates(incidentId, updates) {
  const list = document.querySelector(`[data-incident-updates-for="${incidentId}"]`);
  if (!list) return;
  list.replaceChildren();
  if (!updates.length) {
    const empty = document.createElement("p");
    empty.className = "text-sm text-muted";
    empty.textContent = t("No incident updates have been posted.");
    list.append(empty);
  }
  for (const update of updates) {
    const article = document.createElement("article");
    article.className = "rounded-lg bg-soft p-3 text-sm";
    article.dataset.updateItem = String(update.id);

    const heading = document.createElement("div");
    heading.className = "flex items-start justify-between gap-2";
    const author = document.createElement("b");
    author.textContent = update.author;
    const time = document.createElement("time");
    time.className = "text-xs text-muted whitespace-nowrap";
    time.dateTime = update.created_at;
    time.textContent = new Date(update.created_at).toLocaleString();
    heading.append(author, time);

    const message = document.createElement("p");
    message.className = "mt-1 whitespace-pre-line";
    message.textContent = update.message;
    const footer = document.createElement("div");
    footer.className = "mt-2 flex items-center justify-between gap-2 text-xs text-muted";
    const count = document.createElement("span");
    count.textContent = `${num(update.ack_count)} ${t("acknowledged")}`;
    footer.append(count);

    if (!update.acknowledged && update.ack_form_url && update.ack_api_url) {
      const form = document.createElement("form");
      form.method = "post";
      form.action = update.ack_form_url;
      form.dataset.incidentUpdateAck = "true";
      const csrf = document.createElement("input");
      csrf.type = "hidden";
      csrf.name = "csrfmiddlewaretoken";
      csrf.value = document.cookie.split(";").map((part) => part.trim())
        .find((part) => part.startsWith("csrftoken="))?.slice("csrftoken=".length) || "";
      const apiUrl = document.createElement("input");
      apiUrl.type = "hidden";
      apiUrl.dataset.ackApiUrl = update.ack_api_url;
      const button = document.createElement("button");
      button.type = "submit";
      button.className = "btn btn-outline btn-sm";
      button.textContent = t("Acknowledge");
      form.append(csrf, apiUrl, button);
      footer.append(form);
    }

    article.append(heading, message, footer);
    list.append(article);
  }
  const counter = document.querySelector(`[data-incident-update-count="${incidentId}"]`);
  if (counter) counter.textContent = num(updates.length);
}

async function refreshIncidentUpdates() {
  if (!incidentUpdateFeed || document.hidden) return;
  try {
    const response = await fetch(incidentUpdateFeed.dataset.incidentUpdatesUrl, {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) return;
    const data = await response.json();
    const currentIds = incidents.map((incident) => Number(incident.id)).sort((a, b) => a - b);
    const activeIds = (data.active_incident_ids || []).map(Number).sort((a, b) => a - b);
    if (JSON.stringify(currentIds) !== JSON.stringify(activeIds)) {
      // A new incident opened or one closed; reload the authoritative dispatch board.
      window.location.reload();
      return;
    }
    for (const item of data.incidents || []) {
      const incident = incidentById(item.incident_id);
      if (!incident) continue;
      incident.updates = item.updates;
      renderIncidentUpdates(item.incident_id, item.updates);
    }
    saveOfflineBriefing();
  } catch (_) {
    // Keep the last successful messages visible while offline.
  }
}

document.addEventListener("submit", async (event) => {
  const form = event.target.closest("[data-incident-update-ack]");
  const apiUrl = form?.querySelector("[data-ack-api-url]")?.dataset.ackApiUrl;
  if (!form || !apiUrl || !window.apiPost) return;
  event.preventDefault();
  try {
    await window.apiPost(apiUrl, {});
    showToast(t("Update acknowledged."));
    await refreshIncidentUpdates();
  } catch (error) {
    showToast(error.message);
  }
});

refreshIncidentUpdates();
window.setInterval(refreshIncidentUpdates, 7000);

// ---------------------------------------------------------------------------
// 3. Hazard briefing preview (one <dialog id="briefing-<id>"> per incident)
// ---------------------------------------------------------------------------
document.querySelectorAll("[data-open-briefing]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.getElementById(`briefing-${btn.dataset.openBriefing}`).showModal();
  });
});
