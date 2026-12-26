const HOST_NAME = "com.bilateral_ultra.host";
const STORAGE_KEY = "captured_hashes_v1";

let storageQueue = Promise.resolve();
const inFlightHashes = new Set();

function serializeStorage(fn) {
  const next = storageQueue.then(fn, fn);
  storageQueue = next.catch(() => {});
  return next;
}

async function getCapturedSet() {
  const data = await chrome.storage.local.get(STORAGE_KEY);
  const list = Array.isArray(data[STORAGE_KEY]) ? data[STORAGE_KEY] : [];
  return new Set(list);
}

async function saveCapturedHash(hash) {
  return serializeStorage(async () => {
    const set = await getCapturedSet();
    set.add(hash);
    await chrome.storage.local.set({ [STORAGE_KEY]: Array.from(set) });
  });
}

async function handlePingHost() {
  try {
    const response = await chrome.runtime.sendNativeMessage(HOST_NAME, {
      type: "PING",
      extension_id: chrome.runtime.id
    });
    if (response && response.ok) {
      return { status: "ok" };
    }
    if (response && response.code === "not_configured") {
      return { status: "nao_configurado", error: response.error };
    }
    return { status: "offline", error: response ? response.error : "ping_failed" };
  } catch (err) {
    return { status: "offline", error: String(err) };
  }
}

async function handleCaptureUnit(message) {
  if (inFlightHashes.has(message.contentHash)) {
    return { status: "duplicada", unitId: message.unitId };
  }
  inFlightHashes.add(message.contentHash);

  try {
    const alreadyCaptured = await serializeStorage(async () => {
      const captured = await getCapturedSet();
      return captured.has(message.contentHash);
    });
    if (alreadyCaptured) {
      return { status: "duplicada", unitId: message.unitId };
    }

    const response = await chrome.runtime.sendNativeMessage(HOST_NAME, {
      extension_id: chrome.runtime.id,
      unit_text: message.unitText
    });

    if (response && response.ok) {
      await saveCapturedHash(message.contentHash);
      return {
        status: response.kind === "defect" ? "defeito" : "capturada",
        unitId: message.unitId,
        actId: response.act_id
      };
    }

    if (response && response.code === "not_configured") {
      return {
        status: "nao_configurado",
        unitId: message.unitId,
        error: response.error
      };
    }

    return {
      status: "rejeitada",
      unitId: message.unitId,
      error: response ? response.error : "unknown_host_error"
    };
  } catch (err) {
    return {
      status: "offline",
      unitId: message.unitId,
      error: String(err)
    };
  } finally {
    inFlightHashes.delete(message.contentHash);
  }
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message) return false;

  if (message.type === "PING_HOST") {
    handlePingHost().then(sendResponse);
    return true;
  }

  if (message.type === "CAPTURE_UNIT") {
    handleCaptureUnit(message).then(sendResponse);
    return true;
  }

  return false;
});

if (typeof module === "object" && module.exports) {
  module.exports = { handlePingHost, handleCaptureUnit, serializeStorage };
}
