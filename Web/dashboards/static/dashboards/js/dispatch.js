// Dispatch board (templates/dashboards/dispatch.html).
//
// 1. Draws the map: the station and every active incident.
// 2. Keeps track of which team is at which incident, and lets the officer assign or
//    reassign teams (multi-location team assignment, slide 13). Every change updates
//    the incident cards, the team list and the activity feed straight away.
// 3. Opens the hazard-briefing preview for an incident.
//
// Uses t(), num() and showToast() from app.js. Nothing is saved yet: the backend will
// receive each change as a POST and push the briefing to the teams' phones.

// Data printed into the page by Django's json_script tag.
const incidents = JSON.parse(document.getElementById("incidents-data").textContent);
const teams = JSON.parse(document.getElementById("teams-data").textContent);
const station = JSON.parse(document.getElementById("station-data").textContent);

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
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19, attribution: "&copy; OpenStreetMap contributors",
}).addTo(map);

// Station: blue dot.
L.circleMarker([station.lat, station.lng], { radius: 9, color: "#2563EB", fillColor: "#2563EB", fillOpacity: 0.9 })
  .addTo(map).bindPopup(`<b>${escapeHtml(station.name)}</b>`);

// Incidents: orange (High) or amber (Medium) dots, numbered like the list on the right.
const bounds = [[station.lat, station.lng]];
incidents.forEach((inc, i) => {
  const colour = inc.severity === "High" ? "#C2410C" : "#F2B705";
  const badges = inc.badges.map((b) => t(b)).join(", ");
  L.circleMarker([inc.lat, inc.lng], { radius: 13, color: "#fff", weight: 2, fillColor: colour, fillOpacity: 1 })
    .addTo(map)
    .bindTooltip(num(i + 1), { permanent: true, direction: "center", className: "map-number" })
    .bindPopup(`<b>${t("Site {n}", { n: i + 1 })} · ${escapeHtml(inc.site)}</b><br>${escapeHtml(inc.zone)}<br>${badges}<br>${t("Severity")}: ${t(inc.severity)}`);
  bounds.push([inc.lat, inc.lng]);
});
map.fitBounds(bounds, { padding: [40, 40] });

// ---------------------------------------------------------------------------
// 2. Team assignment
// ---------------------------------------------------------------------------

// Redraw the "Assigned: ..." line on every incident card and the status of every team.
function render() {
  incidents.forEach((inc) => {
    const names = teams.filter((team) => team.incident === inc.id).map((team) => t(team.name));
    const line = document.querySelector(`[data-assigned-for="${inc.id}"]`);
    line.innerHTML = names.length
      ? `<span class="text-muted">${t("Assigned:")}</span> <b class="font-semibold">${names.join(", ")}</b>`
      : `<span class="text-fire font-semibold">${t("No team assigned")}</span>`;
  });

  teams.forEach((team) => {
    const chip = document.querySelector(`[data-team-status="${team.name}"]`);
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

// Add a line to the top of the activity feed, with the current time.
function logActivity(text) {
  const now = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  const item = document.createElement("li");
  item.className = "px-5 py-3 flex gap-3";
  const time = document.createElement("span");
  time.className = "text-muted tabular-nums";
  time.textContent = num(now);
  const message = document.createElement("span");
  message.textContent = text;
  item.append(time, message);
  document.getElementById("activity").prepend(item);
}

// The assign dialog. `openIncidentId` remembers which incident it was opened for.
const dialog = document.getElementById("assign-dialog");
let openIncidentId = null;

// Open the dialog for one incident: one checkbox per team, ticked if it is already there.
// Teams busy at another site can still be ticked; that moves them (a reassignment).
document.querySelectorAll("[data-open-assign]").forEach((btn) => {
  btn.addEventListener("click", () => {
    openIncidentId = Number(btn.dataset.openAssign);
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
        <input type="checkbox" name="team" value="${team.name}" class="h-4 w-4 accent-[#C2410C]" ${team.incident === openIncidentId ? "checked" : ""}>
        <span class="text-sm"><b class="font-semibold">${t(team.name)}</b> · ${t("{n} members", { n: team.members })}<br>
          <span class="text-xs text-muted">${escapeHtml(where)}</span></span>`;
      options.appendChild(label);
    });
    dialog.showModal();
  });
});

// When the dialog closes with Save, apply the changes.
dialog.addEventListener("close", () => {
  if (dialog.returnValue !== "ok") return;
  const ticked = [...dialog.querySelectorAll('input[name="team"]:checked')].map((box) => box.value);
  const site = incidentById(openIncidentId).site;

  teams.forEach((team) => {
    const wasHere = team.incident === openIncidentId;
    const nowHere = ticked.includes(team.name);
    if (nowHere && !wasHere) {
      // Newly assigned, or moved here from another site.
      logActivity(team.incident
        ? t("{team} moved to {site} from {from}. Hazard briefing sent to their phones.",
            { team: t(team.name), site, from: incidentById(team.incident).site })
        : t("{team} sent to {site}. Hazard briefing sent to their phones.", { team: t(team.name), site }));
      team.incident = openIncidentId;
    } else if (!nowHere && wasHere) {
      // Unticked: the team goes back to the station.
      team.incident = null;
      logActivity(t("{team} released from {site}.", { team: t(team.name), site }));
    }
  });
  render();
  showToast(t("Teams updated for {site} (demo).", { site }));
});

render();

// ---------------------------------------------------------------------------
// 3. Hazard briefing preview (one <dialog id="briefing-<id>"> per incident)
// ---------------------------------------------------------------------------
document.querySelectorAll("[data-open-briefing]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.getElementById(`briefing-${btn.dataset.openBriefing}`).showModal();
  });
});
