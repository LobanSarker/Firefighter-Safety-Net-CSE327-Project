// "Add a site" page (templates/dashboards/owner_add_site.html).
//
// 1. GPS pin: click the map to drop a pin.
// 2. Zones: add / remove rows, or load the starting list for the business type.
// 3. Scoring: every change re-scores each zone with the risk rule (slide 14) and
//    recomputes the plan and hardware cost (slide 18). Every zone gets an AI camera.
// 4. Submit: send validated site/zone data to Django for transactional persistence.
//
// Uses t(), num() and showToast() from app.js.

// Settings printed into the page by Django's json_script tag (values are stored in the database).
const ZONE_TEMPLATES = JSON.parse(document.getElementById("zone-templates").textContent);
const PRICES = JSON.parse(document.getElementById("prices").textContent);
const CRITICAL_TOTAL = JSON.parse(document.getElementById("critical-total").textContent);

const rowsBody = document.getElementById("zone-rows");
const rowTemplate = document.getElementById("zone-row-template");
const FACTORS = ["ignition", "fuel", "people", "value"];

// Same risk rule as sites/rules.py is_critical_zone(): total >= 9, or fuel and hazard at 3 -> high risk.
function isCritical(scores) {
  const total = FACTORS.reduce((sum, f) => sum + scores[f], 0);
  return { total, critical: total >= CRITICAL_TOTAL || scores.fuel === 3 };
}

// Format a number as taka with thousands separators: 11800 -> "Tk 11,800" (or "৳ ১১,৮০০").
const taka = (n) => `${t("Tk")} ${num(n.toLocaleString("en-IN"))}`;

// ---------------------------------------------------------------------------
// 1. GPS pin
// ---------------------------------------------------------------------------
const pinMap = L.map("pin-map").setView([23.7270, 90.3950], 13);   // centred on Old Dhaka
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19, attribution: "&copy; OpenStreetMap contributors",
}).addTo(pinMap);

let pin = null;
pinMap.on("click", (e) => {
  if (pin) pin.setLatLng(e.latlng);
  else pin = L.marker(e.latlng).addTo(pinMap);
  document.getElementById("pin-text").textContent = num(`${e.latlng.lat.toFixed(5)}, ${e.latlng.lng.toFixed(5)}`);
  document.getElementById("site-lat").value = e.latlng.lat.toFixed(7);
  document.getElementById("site-lng").value = e.latlng.lng.toFixed(7);
});

// ---------------------------------------------------------------------------
// 2. Zone rows
// ---------------------------------------------------------------------------

// Add one zone row, optionally pre-filled ({name, ignition, fuel, people, value}).
function addZone(zone = {}) {
  const row = rowTemplate.content.firstElementChild.cloneNode(true);
  row.querySelector('[data-field="name"]').value = zone.name || "";
  FACTORS.forEach((f) => { row.querySelector(`[data-field="${f}"]`).value = String(zone[f] || 1); });
  row.querySelector("[data-remove-zone]").addEventListener("click", () => { row.remove(); update(); });
  rowsBody.appendChild(row);
  update();
  return row;
}

document.getElementById("add-zone").addEventListener("click", () => {
  addZone().querySelector('[data-field="name"]').focus();
});

// Replace the zone list with the template for the chosen business type.
document.getElementById("load-template").addEventListener("click", () => {
  const typeSelect = document.getElementById("s-type");
  const zones = ZONE_TEMPLATES[typeSelect.value];
  if (!zones) {
    showToast(t("No template for this type yet. Add zones one by one."));
    return;
  }
  if (rowsBody.children.length && !confirm(t("Replace the zones you've entered with the template?"))) return;
  rowsBody.innerHTML = "";
  zones.forEach((z) => addZone(z));
  const typeName = typeSelect.selectedOptions[0].textContent;
  showToast(t("Loaded {n} zones for: {type}. Adjust the scores to match your site.", { n: zones.length, type: typeName }));
});

// Any change to a score re-scores everything (the "input" event bubbles up from the selects).
rowsBody.addEventListener("input", update);

// ---------------------------------------------------------------------------
// 3. Scoring, placement plan and cost
// ---------------------------------------------------------------------------
function update() {
  let highRisk = 0;
  const rows = [...rowsBody.children];

  // Score each row and update its Total and Risk cells.
  rows.forEach((row) => {
    const scores = {};
    FACTORS.forEach((f) => { scores[f] = Number(row.querySelector(`[data-field="${f}"]`).value); });
    const { total, critical } = isCritical(scores);
    if (critical) highRisk += 1;

    row.querySelector("[data-total]").textContent = num(total);
    const risk = row.querySelector("[data-placement]");
    risk.textContent = critical ? t("High risk") : t("Normal");
    risk.className = "chip " + (critical ? "chip-fire" : "chip-teal");
  });

  // Every zone gets one AI camera.
  const zones = rows.length;
  document.getElementById("no-zones").classList.toggle("hidden", zones > 0);
  document.getElementById("sum-zones").textContent = num(zones);
  document.getElementById("sum-cameras").textContent = num(zones);
  document.getElementById("sum-high-risk").textContent = num(highRisk);

  // Same line items as sites/rules.py hardware_estimate() / slide 18. Owners with their
  // own IP cameras do not buy ours.
  const ownCameras = document.getElementById("s-cameras").value === "own";
  const lines = zones === 0 ? [] : [
    ...(ownCameras ? [] : [{ label: t("AI camera × {n}", { n: zones }), cost: zones * PRICES.camera }]),
    { label: t("Guard-post box"), cost: PRICES.guard_box, estimate: true },
    { label: t("Cables, power, mounting"), cost: PRICES.cables, estimate: true },
  ];

  const costRows = document.getElementById("cost-rows");
  costRows.innerHTML = "";
  lines.forEach((line) => {
    const tr = document.createElement("tr");
    const label = document.createElement("td");
    label.className = "py-2 text-muted";
    label.textContent = line.label;
    const cost = document.createElement("td");
    cost.className = "py-2 text-right tabular-nums whitespace-nowrap";
    cost.textContent = (line.estimate ? "~" : "") + taka(line.cost);
    tr.append(label, cost);
    costRows.appendChild(tr);
  });
  const total = lines.reduce((sum, line) => sum + line.cost, 0);
  document.getElementById("cost-total").textContent = (zones ? "~" : "") + taka(total);
}

document.getElementById("s-cameras").addEventListener("change", update);

// ---------------------------------------------------------------------------
// 4. Submit
// ---------------------------------------------------------------------------
document.getElementById("add-site-form").addEventListener("submit", (e) => {
  e.preventDefault();   // submit asynchronously so validation errors can be shown in-page
  if (!pin) {
    showToast(t("Please click the map to set the site's GPS pin."));
    return;
  }
  if (rowsBody.children.length === 0) {
    showToast(t("Please add at least one zone."));
    return;
  }
  const form = e.currentTarget;
  const zones = [...rowsBody.children].map((row) => {
    const value = (field) => row.querySelector(`[data-field="${field}"]`).value;
    return {
      name: value("name"), ignition: Number(value("ignition")), fuel: Number(value("fuel")),
      people: Number(value("people")), value: Number(value("value")),
    };
  });
  document.getElementById("zones-data").value = JSON.stringify(zones);
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  fetch(form.action, {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRFToken": form.querySelector('[name="csrfmiddlewaretoken"]').value },
    body: new FormData(form),
  }).then(async (response) => {
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      const message = result.errors
        ? Object.values(result.errors).flat().map((error) => error.message).join(" ")
        : result.error || "Could not save this site.";
      throw new Error(message);
    }
    showToast(t("{name} submitted for verification.", { name: document.getElementById("s-name").value }));
    window.setTimeout(() => window.location.assign(form.dataset.successUrl), 700);
  }).catch((error) => {
    submit.disabled = false;
    showToast(error.message);
  });
});

update();
