// Shared front-end behaviour for the dashboards (no backend calls yet).

// 1. Countdown timers: any element with data-seconds counts down once per second.
document.querySelectorAll(".countdown").forEach((el) => {
  let left = parseInt(el.dataset.seconds, 10);
  if (Number.isNaN(left) || left <= 0) return;
  const tick = () => {
    left -= 1;
    el.textContent = left > 0 ? `${left}s` : "auto-escalated";
    if (left <= 10) el.classList.add("text-fire");
    if (left <= 0) clearInterval(timer);
  };
  const timer = setInterval(tick, 1000);
});

// 2. Control-room verdict buttons: show what would happen. The backend will replace this
//    with a real POST to the API.
const feedback = document.getElementById("action-feedback");
const MESSAGES = {
  confirm: "Confirmed. Siren sent to the guard post and the owner has been alerted (demo).",
  monitor: "Marked as monitor. You'll be reminded if the temperature keeps rising (demo).",
  false_alarm: "Marked as a false alarm. The snapshot is saved as a training example (demo).",
};
document.querySelectorAll("[data-action]").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (!feedback) return;
    feedback.textContent = MESSAGES[btn.dataset.action] || "Done (demo).";
    feedback.classList.remove("hidden");
  });
});

// 3. Dispatch board: open the assign-team dialog.
const dialog = document.getElementById("assign-dialog");
document.querySelectorAll("[data-open-assign]").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (!dialog) return;
    document.getElementById("assign-site").textContent = btn.dataset.site;
    dialog.showModal();
  });
});

// 4. Light/dark mode toggle. The starting theme is set in partials/theme_head.html.
document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const dark = document.documentElement.classList.toggle("dark");
    try { localStorage.setItem("theme", dark ? "dark" : "light"); } catch (e) {}
  });
});
// If the user never picked a theme, follow the computer's setting when it changes.
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => {
  let saved = null;
  try { saved = localStorage.getItem("theme"); } catch (err) {}
  if (!saved) document.documentElement.classList.toggle("dark", e.matches);
});
