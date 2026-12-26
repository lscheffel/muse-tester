(function () {
  "use strict";

  const {
    findAssistantBlocks,
    extractAssistantText,
    hasSealOutsideUserBubble,
    extractCandidateUnit,
    detectMissingSealCandidate,
    createStabilityTracker
  } = globalThis.BilateralExtractor;

  const tracker = createStabilityTracker();
  const DEBOUNCE_MS = 800;
  const HEALTH_INTERVAL_MS = 30000;
  let timerId = null;
  let healthIntervalId = null;
  let observer = null;
  let lastPathname = typeof location !== "undefined" ? location.pathname : "";

  function isContextValid() {
    return typeof chrome !== "undefined" && Boolean(chrome.runtime && chrome.runtime.id);
  }

  function teardownIfInvalid() {
    if (isContextValid()) return false;
    if (observer) observer.disconnect();
    if (timerId !== null) clearTimeout(timerId);
    if (healthIntervalId !== null) clearInterval(healthIntervalId);
    return true;
  }

  let healthState = "verificando host...";
  let healthColor = "#6b7280";
  let captureState = "observando";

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

  function renderBadge() {
    const badge = ensureBadge();
    badge.textContent = `Bilateral Ultra: ${captureState} · ${healthState}`;
    badge.style.borderColor = healthColor;
  }

  function checkHostHealth() {
    if (teardownIfInvalid()) return;
    try {
      chrome.runtime.sendMessage({ type: "PING_HOST" }, (response) => {
        if (teardownIfInvalid()) return;
        if (chrome.runtime.lastError || !response) {
          healthState = "host offline";
          healthColor = "#ef4444";
        } else if (response.status === "ok") {
          healthState = "host ok";
          healthColor = "#3b82f6";
        } else if (response.status === "nao_configurado") {
          healthState = "host nao configurado";
          healthColor = "#f59e0b";
        } else {
          healthState = "host offline";
          healthColor = "#ef4444";
        }
        renderBadge();
      });
    } catch {
      teardownIfInvalid();
    }
  }

  function resetOnSpaNavigation() {
    if (typeof location === "undefined") return;
    if (location.pathname !== lastPathname) {
      lastPathname = location.pathname;
      captureState = "observando";
      renderBadge();
    }
  }

  function scheduleScan() {
    if (teardownIfInvalid()) return;
    resetOnSpaNavigation();
    if (timerId !== null) clearTimeout(timerId);
    timerId = setTimeout(scanAssistantMessages, DEBOUNCE_MS);
  }

  function scanAssistantMessages() {
    if (teardownIfInvalid()) return;
    resetOnSpaNavigation();
    const blocks = findAssistantBlocks(document);
    if (blocks.length === 0) {
      if (hasSealOutsideUserBubble(document)) {
        captureState = "seletor nao encontrado";
        renderBadge();
      }
      return;
    }

    if (captureState === "seletor nao encontrado") {
      captureState = "observando";
      renderBadge();
    }

    let needsReschedule = false;
    blocks.forEach((el, idx) => {
      const key =
        el.getAttribute("data-turn-key") ||
        el.getAttribute("data-message-id") ||
        `assistant-${idx}`;
      const text = extractAssistantText(el);
      if (!text) return;

      const res = tracker.checkStable(key, text);
      if (!res.stable) {
        if (res.reason === "streaming_or_changed" && extractCandidateUnit(text)) {
          needsReschedule = true;
        } else if (res.reason === "no_valid_candidate") {
          const missingSeal = detectMissingSealCandidate(text);
          if (missingSeal) {
            captureState = `defeito: envelope sem selo (${missingSeal.unitId})`;
            healthColor = "#f59e0b";
            renderBadge();
          }
        } else if (res.reason === "duplicate" && res.unitId) {
          captureState = `ja capturada (${res.unitId})`;
          renderBadge();
        }
        return;
      }

      chrome.runtime.sendMessage(
        {
          type: "CAPTURE_UNIT",
          unitText: res.candidate.unitText,
          unitId: res.candidate.unitId,
          contentHash: res.contentHash
        },
        (response) => {
          if (chrome.runtime.lastError || !response) {
            healthState = "host offline";
            healthColor = "#ef4444";
            renderBadge();
            return;
          }
          if (response.status === "capturada") {
            tracker.markCaptured(res.contentHash);
            captureState = `capturada (${res.candidate.unitId})`;
            healthColor = "#10b981";
          } else if (response.status === "duplicada") {
            tracker.markCaptured(res.contentHash);
            captureState = `ja capturada (${res.candidate.unitId})`;
            healthColor = "#10b981";
          } else if (response.status === "defeito") {
            tracker.markCaptured(res.contentHash);
            captureState = `defeito devolvido (${res.candidate.unitId})`;
            healthColor = "#f59e0b";
          } else if (response.status === "rejeitada") {
            captureState = `rejeitada (${res.candidate.unitId})`;
            healthColor = "#ef4444";
          } else if (response.status === "nao_configurado") {
            healthState = "host nao configurado";
            healthColor = "#f59e0b";
          } else {
            healthState = "host offline";
            healthColor = "#ef4444";
          }
          renderBadge();
        }
      );
    });

    if (needsReschedule) {
      scheduleScan();
    }
  }

  renderBadge();
  checkHostHealth();
  scanAssistantMessages();
  healthIntervalId = setInterval(checkHostHealth, HEALTH_INTERVAL_MS);

  observer = new MutationObserver(scheduleScan);
  observer.observe(document.body, { childList: true, subtree: true, characterData: true });
})();
