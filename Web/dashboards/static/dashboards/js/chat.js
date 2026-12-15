// Chat page (templates/dashboards/chat.html).
//
// - Sends a message through the chat API instead of reloading the page.
// - Every 5 seconds, asks for messages newer than the last one shown and adds them.
// Uses t(), showToast() and apiPost() from app.js, which is loaded first.

(function () {
  const log = document.querySelector("[data-chat-log]");
  const form = document.querySelector("[data-chat-form]");
  if (!log || !form) return;

  const apiUrl = log.dataset.apiUrl;
  let lastId = Number(log.dataset.lastId || 0);
  let busy = false;

  // Build one message bubble. textContent keeps any HTML in a message as plain text.
  function addMessage(message) {
    if (log.querySelector(`[data-message-id="${message.id}"]`)) return; // already shown
    log.querySelector("[data-chat-empty]")?.remove();

    const item = document.createElement("li");
    const sideClass = message.mine ? "chat-mine" : message.side === "station" ? "chat-station" : "chat-site";
    item.className = `chat-msg ${sideClass}`;
    item.dataset.messageId = message.id;

    const meta = document.createElement("p");
    meta.className = "chat-meta";
    const side = message.side === "station" ? t("Fire station") : t("Site");
    meta.textContent = `${message.author} · ${side} · ${message.time}`;

    const body = document.createElement("p");
    body.className = "chat-body";
    body.textContent = message.body;

    item.append(meta, body);
    log.append(item);
    lastId = Math.max(lastId, message.id);
  }

  function scrollToBottom() {
    log.scrollTop = log.scrollHeight;
  }

  // Fetch messages newer than the last one on screen.
  async function refresh() {
    if (busy || document.hidden) return;
    busy = true;
    try {
      const response = await fetch(`${apiUrl}?after=${lastId}`, {
        credentials: "same-origin",
        headers: { "X-Requested-With": "XMLHttpRequest" },
      });
      if (!response.ok) return;
      const data = await response.json();
      const nearBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
      (data.messages || []).forEach(addMessage);
      if (nearBottom && data.messages?.length) scrollToBottom();
    } catch (_) {
      // Offline for a moment: try again on the next tick.
    } finally {
      busy = false;
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const field = form.querySelector("textarea[name=body]");
    const button = form.querySelector("button[type=submit]");
    const text = field.value.trim();
    if (!text) return;
    button.disabled = true;
    try {
      const data = await apiPost(apiUrl, { body: text });
      addMessage(data.message);
      field.value = "";
      scrollToBottom();
    } catch (error) {
      showToast(t(error.message));
    } finally {
      button.disabled = false;
      field.focus();
    }
  });

  // Enter sends, Shift+Enter starts a new line.
  form.querySelector("textarea[name=body]").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  scrollToBottom();
  window.setInterval(refresh, 5000);
})();
