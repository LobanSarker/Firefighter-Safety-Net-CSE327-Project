// Shared front-end behaviour for every page.
//
// Buttons that would change data only show what *would* happen ("demo"). When the
// backend is ready, each handler below becomes a POST to the REST API.
//
// Sections:
//   1. Language helpers: t() and num()
//   2. Helpers: showToast, startCountdown
//   3. Countdown timers
//   4. Safety Control Room: verdict buttons, live-feed switch
//   5. Owner: Emergency escalate, add material, mark hazard profile reviewed,
//      and refresh database-backed sensor readings
//   6. Platform admin: approve/reject, role filter, role change
//   7. Dialogs opened by a button
//   8. Phone menu drawer
//   9. Light/dark switch
//
// Page-specific scripts (loaded after this file, so they can use t(), num() and
// showToast()): js/dispatch.js (dispatch board) and js/add_site.js (add a site).

// ---------------------------------------------------------------------------
// 1. Language helpers
// ---------------------------------------------------------------------------

// The page language ("en" or "bn"), from <html lang="...">.
const LANG = document.documentElement.lang || "en";

// Translated strings for this page, printed by partials/i18n_script.html.
// The keys are the English texts; in English mode the object is empty.
const I18N = JSON.parse(document.getElementById("i18n-strings")?.textContent || "{}");

// Show a number with Bangla digits in Bangla mode: num(25) -> "২৫".
function num(value) {
  const text = String(value);
  return LANG === "bn" ? text.replace(/[0-9]/g, (d) => "০১২৩৪৫৬৭৮৯"[d]) : text;
}

// Translate an English text and fill in {placeholders}:
//   t("Teams updated for {site} (demo).", { site: "Rahim Textiles" })
// Texts must also be listed in JS_STRINGS in translations.py; unknown texts stay English.
function t(text, values = {}) {
  let result = I18N[text] || text;
  for (const [key, value] of Object.entries(values)) {
    result = result.replaceAll(`{${key}}`, num(value));
  }
  return result;
}

// ---------------------------------------------------------------------------
// 2. Helpers
// ---------------------------------------------------------------------------

// Show a short message at the bottom of the screen for a few seconds.
// The #toast element lives in base.html.
let toastTimer = null;
function showToast(message) {
  const toast = document.getElementById("toast");
  if (!toast) return;
  toast.textContent = message;
  toast.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.add("hidden"), 4000);
}

function csrfToken() {
  const cookie = document.cookie.split(";").map((part) => part.trim()).find((part) => part.startsWith("csrftoken="));
  return cookie ? decodeURIComponent(cookie.slice("csrftoken=".length)) : "";
}

async function apiPost(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrfToken(),
      "X-Requested-With": "XMLHttpRequest",
    },
    body: JSON.stringify(payload),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || data.message || "Request failed.");
  return data;
}
window.apiPost = apiPost;

// Keep an offline shell available for dispatch. Authenticated HTML stays network-only.
if ("serviceWorker" in navigator && document.querySelector("[data-signout]")) {
  navigator.serviceWorker.register("/service-worker.js", { scope: "/" }).catch(() => {});
}

// Offline briefings live only for this tab/session and are discarded on sign-out.
document.querySelectorAll("[data-signout]").forEach((form) => {
  form.addEventListener("submit", () => {
    try {
      for (let index = sessionStorage.length - 1; index >= 0; index -= 1) {
        const key = sessionStorage.key(index);
        if (key?.startsWith("fsn:offline:dispatch:")) sessionStorage.removeItem(key);
      }
    } catch (_) {
      // Storage may be unavailable in restricted browser contexts.
    }
  });
});

const dispatchNetworkStatus = document.querySelector("[data-dispatch-network-status]");
if (dispatchNetworkStatus) {
  const updateDispatchNetworkStatus = () => {
    dispatchNetworkStatus.textContent = t(navigator.onLine
      ? "Offline briefing cache is ready for this browser tab."
      : "You are offline. Use the saved briefing link for the latest cached incident details.");
  };
  updateDispatchNetworkStatus();
  window.addEventListener("online", updateDispatchNetworkStatus);
  window.addEventListener("offline", updateDispatchNetworkStatus);
}

// Keep the latest database-backed heat readings fresh on owner and guard pages.
// This refreshes stored telemetry; a connected sensor service must write new readings
// to the database for the displayed temperature to change.
const sensorMonitors = document.querySelectorAll("[data-sensor-poll-url]");
for (const sensorMonitor of sensorMonitors) {
  let sensorPollInFlight = false;
  const refreshSensorReadings = async () => {
    if (document.hidden || sensorPollInFlight) return;
    sensorPollInFlight = true;
    try {
      const response = await fetch(sensorMonitor.dataset.sensorPollUrl, {
        credentials: "same-origin",
        headers: { Accept: "application/json" },
        cache: "no-store",
      });
      if (!response.ok) return;
      const data = await response.json();
      for (const device of data.devices || []) {
        const row = [...sensorMonitor.querySelectorAll("[data-device-row]")]
          .find((item) => item.dataset.deviceRow === String(device.id));
        if (!row) continue;
        const status = row.querySelector("[data-device-status]");
        if (status) {
          status.dataset.health = device.health;
          status.textContent = t(device.health === "online" ? "Device online" : device.health === "stale" ? "Device stale" : "Device offline");
          status.classList.toggle("chip-teal", device.health === "online");
          status.classList.toggle("chip-dot", device.health === "online");
          status.classList.toggle("chip-amber", device.health !== "online");
        }
        const lastSeen = row.querySelector("[data-device-last-seen]");
        if (lastSeen) lastSeen.textContent = device.last_seen ? new Date(device.last_seen).toLocaleString() : "—";
      }
      for (const sensor of data.sensors || []) {
        const row = [...sensorMonitor.querySelectorAll("[data-sensor-row]")]
          .find((item) => item.dataset.sensorRow === String(sensor.id));
        if (!row) continue;

        const reading = row.querySelector("[data-sensor-reading]");
        if (reading) {
          const temperature = sensor.temperature == null ? null : Number(sensor.temperature);
          reading.textContent = temperature == null ? "—" : `${num(temperature.toFixed(1))} °C`;
          reading.classList.toggle("text-fire", temperature != null && temperature >= 40);
        }
        const status = row.querySelector("[data-sensor-status]");
        if (status) {
          const health = sensor.health || (sensor.online ? "online" : "offline");
          status.dataset.health = health;
          status.textContent = t(health === "online" ? "Device online" : health === "stale" ? "Device stale" : "Device offline");
          status.classList.toggle("text-teal", health === "online");
          status.classList.toggle("text-amber", health !== "online");
        }
        const simulated = row.querySelector("[data-sensor-simulated]");
        if (simulated) simulated.hidden = !sensor.simulated;
        const lastSeen = row.querySelector("[data-sensor-last-seen]");
        if (lastSeen) {
          lastSeen.textContent = sensor.last_seen ? new Date(sensor.last_seen).toLocaleString() : "—";
        }
      }
    } catch (_) {
      // Keep the last successful reading visible during a temporary network issue.
    } finally {
      sensorPollInFlight = false;
    }
  };
  refreshSensorReadings();
  window.setInterval(refreshSensorReadings, 5000);
}

// Cameras that upload their own pictures (ESP32-CAM, see devices/frames.py): load the
// newest picture about once a second. A picture is shown only after it has fully
// loaded, so the image never flickers; while the camera sends nothing, a
// "waiting for the camera" note covers the last picture.
for (const cameraImage of document.querySelectorAll("img[data-camera-upload]")) {
  const waiting = cameraImage.parentElement.querySelector("[data-camera-waiting]");
  let loading = false;
  let loadingSince = 0;
  const showWaiting = (isWaiting) => { if (waiting) waiting.hidden = !isWaiting; };
  cameraImage.addEventListener("error", () => showWaiting(true));  // first load failed

  const loadNewestPicture = () => {
    if (document.hidden) return;
    // Skip while a picture is still on its way, unless that request has hung (10 s).
    if (loading && Date.now() - loadingSince < 10000) return;
    loading = true;
    loadingSince = Date.now();
    const next = new Image();
    next.onload = () => {
      cameraImage.src = next.src;
      showWaiting(false);
      loading = false;
    };
    next.onerror = () => {
      showWaiting(true);
      loading = false;
    };
    // The time makes every address new, so the browser never reuses an old picture.
    next.src = `${cameraImage.dataset.cameraUpload}?t=${Date.now()}`;
  };
  window.setInterval(loadNewestPicture, 1000);

  // The AI's latest fire/smoke check (devices/fire_ai.py), every 2 seconds: the badge
  // in the corner, and a red box around what it saw, drawn over the picture.
  const badge = cameraImage.parentElement.querySelector("[data-camera-ai]");
  const box = cameraImage.parentElement.querySelector("[data-camera-ai-box]");
  if (!badge || !badge.dataset.cameraAi) continue;
  const badgeColours = { clear: "bg-teal", fire: "bg-fire", smoke: "bg-amber" };
  const showAiCheck = (ai) => {
    badge.hidden = ai.state === "off";
    badge.classList.remove("bg-black/60", ...Object.values(badgeColours));
    badge.classList.add(badgeColours[ai.state] || "bg-black/60");
    let text = badge.dataset[`label${ai.state.charAt(0).toUpperCase()}${ai.state.slice(1)}`] || "";
    if (ai.state === "fire" || ai.state === "smoke") {
      text += ` ${num(Math.round(ai[ai.state] * 100))}% · ${num(ai.hits)}/${num(ai.window)}`;
    }
    badge.textContent = text;

    // The picture is shown "object-contain": work out where it sits inside its frame.
    const frameWidth = cameraImage.clientWidth;
    const frameHeight = cameraImage.clientHeight;
    const picWidth = cameraImage.naturalWidth;
    const picHeight = cameraImage.naturalHeight;
    box.hidden = !(ai.box && picWidth && picHeight && (ai.state === "fire" || ai.state === "smoke"));
    if (box.hidden) return;
    const scale = Math.min(frameWidth / picWidth, frameHeight / picHeight);
    const left = (frameWidth - picWidth * scale) / 2;
    const top = (frameHeight - picHeight * scale) / 2;
    const [x1, y1, x2, y2] = ai.box;
    box.style.left = `${left + x1 * picWidth * scale}px`;
    box.style.top = `${top + y1 * picHeight * scale}px`;
    box.style.width = `${(x2 - x1) * picWidth * scale}px`;
    box.style.height = `${(y2 - y1) * picHeight * scale}px`;
  };
  const loadAiCheck = () => {
    if (document.hidden) return;
    fetch(badge.dataset.cameraAi, { cache: "no-store" })
      .then((response) => (response.ok ? response.json() : null))
      .then((ai) => { if (ai) showAiCheck(ai); })
      .catch(() => {});  // offline for a moment: keep the last result
  };
  loadAiCheck();
  window.setInterval(loadAiCheck, 2000);
}

// Count an element down once per second: "22s", "21s", ... then its data-expired text.
// Turns orange for the last 10 seconds. Returns a function that stops the countdown.
function startCountdown(el, seconds) {
  let left = seconds;
  const expiredText = el.dataset.expired || t("time up");
  const show = () => {
    el.textContent = left > 0 ? `${num(left)}${t("s")}` : expiredText;
    el.classList.toggle("text-fire", left <= 10);
  };
  show();
  if (left <= 0) return () => {};
  const timer = setInterval(() => {
    left -= 1;
    show();
    if (left <= 0) clearInterval(timer);
  }, 1000);
  return () => clearInterval(timer);
}

// ---------------------------------------------------------------------------
// 3. Countdown timers: every element with class "countdown" and data-seconds.
//    The stop function is kept on the element so a verdict can freeze it.
// ---------------------------------------------------------------------------
document.querySelectorAll(".countdown").forEach((el) => {
  const seconds = parseInt(el.dataset.seconds, 10);
  if (!Number.isNaN(seconds)) el.stopCountdown = startCountdown(el, seconds);
});

// ---------------------------------------------------------------------------
// 4. Safety Control Room
// ---------------------------------------------------------------------------

// The text is shown after a database-backed action succeeds.
const ACTION_MESSAGES = {
  cancel: "False alarm cancelled and recorded.",
  confirm: "Confirmed and saved. A 60-second guard countdown has started.",
  monitor: "Monitoring decision saved.",
  false_alarm: "False-alarm decision saved.",
  escalate: "Incident opened at the nearest station with the hazard profile attached.",
  override: "Override saved. Incident opened at the nearest station.",
  owner_escalate: "Emergency escalation saved as an incident at the nearest station.",
};

document.querySelectorAll("[data-action]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const action = btn.dataset.action;
    const message = t(ACTION_MESSAGES[action] || "Done.");

    if (btn.dataset.apiUrl) {
      btn.disabled = true;
      try {
        await apiPost(btn.dataset.apiUrl, { action });
        showToast(message);
        window.setTimeout(() => window.location.reload(), 350);
      } catch (error) {
        btn.disabled = false;
        showToast(error.message);
      }
      return;
    }

    // Show the result under the buttons (if the page has a spot for it) and as a toast.
    const feedback = document.getElementById("action-feedback");
    if (feedback) {
      feedback.textContent = `${message} ${t("(demo)")}`;
      feedback.classList.remove("hidden");
    }
    showToast(message);

    // Once a verdict is given, the 30 s "time to verify" countdown stops.
    const verifyTimer = document.querySelector("[data-verify-timer] .countdown");
    if (verifyTimer && verifyTimer.stopCountdown) {
      verifyTimer.stopCountdown();
      verifyTimer.textContent = t("done");
      verifyTimer.classList.remove("text-fire");
    }

    // After any verdict the verdict buttons are hidden, so the operator can't click twice.
    const verdictButtons = document.querySelector("[data-verdict-buttons]");
    if (verdictButtons && ["confirm", "monitor", "false_alarm", "escalate"].includes(action)) {
      verdictButtons.classList.add("hidden");
    }

    // Confirm starts the guard's 60 s window (slide 6).
    const guardPanel = document.querySelector("[data-guard-panel]");
    if (action === "confirm" && guardPanel) {
      guardPanel.classList.remove("hidden");
      guardPanel.classList.add("flex");
      const guardCountdown = guardPanel.querySelector("[data-guard-countdown]");
      guardCountdown.stopCountdown = startCountdown(guardCountdown, 60);
    }
    // Escalating from the guard panel ends the guard countdown.
    if (action === "escalate" && guardPanel) {
      const guardCountdown = guardPanel.querySelector("[data-guard-countdown]");
      if (guardCountdown.stopCountdown) guardCountdown.stopCountdown();
      guardPanel.classList.add("hidden");
      guardPanel.classList.remove("flex");
    }

    // Owner's Emergency escalate: stop the guard countdown on that alert card.
    if (action === "owner_escalate") {
      const countdown = btn.closest("[data-owner-alert]").querySelector(".countdown");
      if (countdown && countdown.stopCountdown) countdown.stopCountdown();
      if (countdown) countdown.textContent = t("incident opened");
    }

    // One-tap and override buttons only work once.
    if (["escalate", "override", "owner_escalate"].includes(action)) btn.disabled = true;
  });
});

// Switch the alert picture between the saved snapshot and the live feed.
document.querySelectorAll("[data-feed-toggle]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const view = document.querySelector("[data-feed-view]");
    const label = document.querySelector("[data-feed-label]");
    const live = view.classList.toggle("is-live");
    label.textContent = live ? label.dataset.liveText : label.dataset.snapshotText;
    document.querySelector("[data-live-dot]").classList.toggle("hidden", !live);
    btn.querySelector("span").textContent = live ? btn.dataset.showSnapshot : btn.dataset.showLive;
  });
});

// ---------------------------------------------------------------------------
// 5. Owner pages
// ---------------------------------------------------------------------------

// Add-material dialog: when the owner presses Add, put a new row in the hazard table.
document.querySelectorAll("[data-material-form]").forEach((form) => {
  const dialog = form.closest("dialog");
  dialog.addEventListener("close", async () => {
    if (dialog.returnValue !== "ok") return;
    const data = new FormData(form);
    try {
      await apiPost(form.dataset.apiUrl, Object.fromEntries(data.entries()));
      const hazardClass = form.querySelector('[name="hazard_class"]').selectedOptions[0].textContent;
      const row = document.createElement("tr");
      const cells = [
        { text: data.get("material"), cls: "font-medium" },
        { text: hazardClass, chip: true },
        { text: data.get("quantity") },
        { text: data.get("zone"), cls: "text-muted" },
      ];
      cells.forEach((c) => {
        const td = document.createElement("td");
        if (c.cls) td.className = c.cls;
        if (c.chip) {
          const chip = document.createElement("span");
          chip.className = "chip chip-fire";
          chip.textContent = c.text;
          td.appendChild(chip);
        } else {
          td.textContent = c.text;
        }
        row.appendChild(td);
      });
      document.getElementById("hazard-rows").appendChild(row);
      form.reset();
      showToast(t("Material added and saved."));
    } catch (error) {
      showToast(error.message);
    }
  });
});

// "Mark as reviewed": reset the review date to today and hide the 90-day reminder.
document.querySelectorAll("[data-mark-reviewed]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      await apiPost(btn.dataset.apiUrl, {});
      const text = document.querySelector("[data-reviewed-text]");
      if (text) text.textContent = t("today");
      const reminder = document.querySelector("[data-review-reminder]");
      if (reminder) reminder.remove();
      showToast(t("Hazard profile marked as reviewed."));
    } catch (error) {
      btn.disabled = false;
      showToast(error.message);
    }
  });
});

// ---------------------------------------------------------------------------
// 6. Platform admin
// ---------------------------------------------------------------------------

// Verification checklist: each pending request has a dropdown of submitted documents.
// The admin ticks every document after checking it; only then is Approve enabled.
document.querySelectorAll("[data-pending-row]").forEach((row) => {
  const approveButton = row.querySelector('[data-verify="approve"]');
  const checks = row.querySelectorAll("[data-review-check]");
  const countLabel = row.querySelector("[data-review-count]");
  const updateApprove = () => {
    const checked = [...checks].filter((box) => box.checked).length;
    if (countLabel) countLabel.textContent = num(checked);
    if (approveButton) approveButton.disabled = checked < checks.length;
  };
  checks.forEach((box) => box.addEventListener("change", updateApprove));
  updateApprove();
});

// Approve / Reject a premises or fire station: remove its row and update the count.
document.querySelectorAll("[data-verify]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const approved = btn.dataset.verify === "approve";
    const note = approved ? "" : window.prompt(t("Reason for rejection:"), "");
    if (!approved && note === null) return;
    btn.disabled = true;
    try {
      await apiPost(btn.dataset.apiUrl, { decision: approved ? "approved" : "rejected", note: note || "" });
      btn.closest("[data-pending-row]").remove();
      showToast(approved
        ? t("{name} approved and now live.", { name: btn.dataset.name })
        : t("{name} rejected.", { name: btn.dataset.name }));

      const left = document.querySelectorAll("[data-pending-row]").length;
      const count = document.getElementById("pending-count");
      if (count) count.textContent = num(left);
      if (left === 0) document.getElementById("pending-empty").classList.remove("hidden");
    } catch (error) {
      btn.disabled = false;
      showToast(error.message);
    }
  });
});

// Role filter above the users table.
const roleFilter = document.getElementById("role-filter");
if (roleFilter) {
  roleFilter.addEventListener("change", () => {
    document.querySelectorAll("[data-user-row]").forEach((row) => {
      const show = !roleFilter.value || row.dataset.role === roleFilter.value;
      row.classList.toggle("hidden", !show);
    });
  });
}

// Changing a user's role.
document.querySelectorAll("[data-role-select]").forEach((select) => {
  const row = select.closest("[data-user-row]");
  let pendingRole = null;
  let saving = false;
  const updateAssignmentVisibility = (role) => {
    const needsStation = role === "Station officer" || role === "Firefighter";
    const needsSite = role === "Security guard";
    row.querySelector("[data-station-scope-wrap]")?.classList.toggle("hidden", !needsStation);
    row.querySelector("[data-site-scope-wrap]")?.classList.toggle("hidden", !needsSite);
    row.querySelector("[data-no-scope]")?.classList.toggle("hidden", needsStation || needsSite);
  };
  const saveRole = async (role) => {
    if (saving) return;
    const previous = select.dataset.previousRole || "";
    const payload = { role };
    if (role === "Station officer" || role === "Firefighter") {
      const stationId = row.querySelector("[data-station-scope]")?.value;
      if (!stationId) {
        showToast(t("Choose a fire station before assigning this role."));
        pendingRole = role;
        return;
      }
      payload.station_id = Number(stationId);
    } else if (role === "Security guard") {
      const siteId = row.querySelector("[data-site-scope]")?.value;
      if (!siteId) {
        showToast(t("Choose a site before assigning the guard role."));
        pendingRole = role;
        return;
      }
      payload.site_id = Number(siteId);
    }
    pendingRole = null;
    saving = true;
    select.disabled = true;
    try {
      const result = await apiPost(select.dataset.apiUrl, payload);
      row.dataset.role = role;
      select.dataset.previousRole = role;
      const roleName = select.selectedOptions[0].textContent;
      if (!result.role_changed) {
        showToast(t("Assignment for {name} saved.", { name: select.dataset.name }));
      } else {
        // No email is sent to the user; the admin tells them about the new role.
        showToast(t("{name} is now: {role}.", { name: select.dataset.name, role: roleName }));
      }
    } catch (error) {
      select.value = previous;
      updateAssignmentVisibility(previous);
      showToast(error.message);
    } finally {
      select.disabled = false;
      saving = false;
    }
  };
  select.addEventListener("change", () => {
    updateAssignmentVisibility(select.value);
    saveRole(select.value);
  });
  row.querySelector("[data-station-scope]")?.addEventListener("change", () => {
    if (pendingRole) saveRole(pendingRole);
    else if (select.value === "Station officer" || select.value === "Firefighter") saveRole(select.value);
  });
  row.querySelector("[data-site-scope]")?.addEventListener("change", () => {
    if (pendingRole) saveRole(pendingRole);
    else if (select.value === "Security guard") saveRole(select.value);
  });
  select.dataset.previousRole = select.value;
});

// ---------------------------------------------------------------------------
// 7. Dialogs: a button with data-open-dialog="<dialog id>" opens that dialog.
// ---------------------------------------------------------------------------
document.querySelectorAll("[data-open-dialog]").forEach((btn) => {
  btn.addEventListener("click", () => document.getElementById(btn.dataset.openDialog).showModal());
});

// ---------------------------------------------------------------------------
// 8. Phone menu drawer (partials/sidebar.html)
// ---------------------------------------------------------------------------
const mobileNav = document.getElementById("mobile-nav");
if (mobileNav) {
  const openNav = () => { mobileNav.classList.remove("hidden"); document.body.classList.add("overflow-hidden"); };
  const closeNav = () => { mobileNav.classList.add("hidden"); document.body.classList.remove("overflow-hidden"); };
  document.querySelectorAll("[data-open-nav]").forEach((btn) => btn.addEventListener("click", openNav));
  mobileNav.querySelectorAll("[data-close-nav]").forEach((el) => el.addEventListener("click", closeNav));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeNav(); });
}

// ---------------------------------------------------------------------------
// 9. Light/dark switch. The starting theme is set in partials/theme_head.html.
// ---------------------------------------------------------------------------
const themeSwitches = document.querySelectorAll("[data-theme-toggle]");

// Keep aria-checked (on = dark) in step with the page, for screen readers.
function syncThemeSwitches() {
  const dark = document.documentElement.classList.contains("dark");
  themeSwitches.forEach((sw) => sw.setAttribute("aria-checked", String(dark)));
}

themeSwitches.forEach((btn) => {
  btn.addEventListener("click", () => {
    const dark = document.documentElement.classList.toggle("dark");
    try { localStorage.setItem("theme", dark ? "dark" : "light"); } catch (e) {}
    syncThemeSwitches();
  });
});
syncThemeSwitches();

// If the user never picked a theme, follow the computer's setting when it changes.
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => {
  let saved = null;
  try { saved = localStorage.getItem("theme"); } catch (err) {}
  if (!saved) {
    document.documentElement.classList.toggle("dark", e.matches);
    syncThemeSwitches();
  }
});
