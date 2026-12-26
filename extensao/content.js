(function () {
  "use strict";

  const { createStabilityTracker } = globalThis.BilateralExtractor;
  const tracker = createStabilityTracker();
  const DEBOUNCE_MS = 1200;
  const HEALTH_INTERVAL_MS = 30000;
  let timerId = null;

  function ensureBadge() {
    let badge = document.getElementById("bilateral-ultra-badge");
    if (!badge) {
      badge = document.createElement("div");
      badge.id = "bilateral-ultra-badge";
      badge.style.cssText =
        "position:fixed;bottom:14px;right:14px;z-index:99999;padding:6px 12px;" +
        "border-radius:8px;font-family:monospace;font-size:12px;font-weight:600;" +
        "background:#111827;color:#e5e7eb;border:1px solid #374151;box-shadow:0 2px 8px rgba(0,0,0,0.3);";
      document.body.appendChild(badge);
    }
    return badge;
  }

  function setBadge(stateText, color) {
    const badge = ensureBadge();
    badge.textContent = `Bilateral Ultra: ${stateText}`;
    badge.style.borderColor = color || "#374151";
  }

  function checkHostHealth() {
    chrome.runtime.sendMessage({ type: "PING_HOST" }, (response) => {
      if (chrome.runtime.lastError || !response) {
        setBadge("host offline", "#ef4444");
        return;
      }
      if (response.status === "ok") {
        setBadge("observando (host ok)", "#3b82f6");
      } else if (response.status === "nao_configurado") {
        setBadge("host nao configurado", "#f59e0b");
      } else {
        setBadge("host offline", "#ef4444");
      }
    });
  }

  function scanAssistantMessages() {
    const blocks = document.querySelectorAll('[data-message-author-role="assistant"]');
    blocks.forEach((el, idx) => {
      const key = el.getAttribute("data-message-id") || `assistant-${idx}`;
      const text = (el.innerText || el.textContent || "").trim();
      if (!text) return;

      const res = tracker.checkStable(key, text);
      if (!res.stable) return;

      chrome.runtime.sendMessage(
        {
          type: "CAPTURE_UNIT",
          unitText: res.candidate.unitText,
          unitId: res.candidate.unitId,
          contentHash: res.contentHash
        },
        (response) => {
          if (chrome.runtime.lastError || !response) {
            setBadge("host offline", "#ef4444");
            return;
          }
          if (response.status === "capturada" || response.status === "duplicada") {
            tracker.markCaptured(res.contentHash);
            setBadge(`capturada (${res.candidate.unitId})`, "#10b981");
          } else if (response.status === "defeito") {
            tracker.markCaptured(res.contentHash);
            setBadge(`defeito devolvido (${res.candidate.unitId})`, "#f59e0b");
          } else if (response.status === "rejeitada") {
            setBadge(`rejeitada (${res.candidate.unitId})`, "#ef4444");
          } else if (response.status === "nao_configurado") {
            setBadge("host nao configurado", "#f59e0b");
          } else {
            setBadge("host offline", "#ef4444");
          }
        }
      );
    });
  }

  function scheduleScan() {
    if (timerId !== null) clearTimeout(timerId);
    timerId = setTimeout(scanAssistantMessages, DEBOUNCE_MS);
  }

  setBadge("verificando host...", "#6b7280");
  checkHostHealth();
  setInterval(checkHostHealth, HEALTH_INTERVAL_MS);

  const observer = new MutationObserver(scheduleScan);
  observer.observe(document.body, { childList: true, subtree: true, characterData: true });
})();
