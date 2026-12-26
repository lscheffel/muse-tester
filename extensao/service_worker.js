const HOST_NAME = "com.bilateral_ultra.host";
const STORAGE_KEY = "captured_hashes_v1";

async function getCapturedSet() {
  const data = await chrome.storage.local.get(STORAGE_KEY);
  const list = Array.isArray(data[STORAGE_KEY]) ? data[STORAGE_KEY] : [];
  return new Set(list);
}

async function saveCapturedHash(hash) {
  const set = await getCapturedSet();
  set.add(hash);
  await chrome.storage.local.set({ [STORAGE_KEY]: Array.from(set).slice(-500) });
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || message.type !== "CAPTURE_UNIT") {
    return false;
  }

  (async () => {
    const captured = await getCapturedSet();
    if (captured.has(message.contentHash)) {
      sendResponse({ status: "duplicada", unitId: message.unitId });
      return;
    }

    try {
      const response = await chrome.runtime.sendNativeMessage(HOST_NAME, {
        extension_id: chrome.runtime.id,
        unit_text: message.unitText
      });

      if (response && response.ok) {
        await saveCapturedHash(message.contentHash);
        sendResponse({
          status: response.kind === "defect" ? "defeito" : "capturada",
          unitId: message.unitId,
          actId: response.act_id
        });
      } else {
        sendResponse({
          status: "defeito",
          unitId: message.unitId,
          error: response ? response.error : "unknown_host_error"
        });
      }
    } catch (err) {
      sendResponse({
        status: "offline",
        error: String(err)
      });
    }
  })();

  return true;
});
