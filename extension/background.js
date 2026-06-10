const DEFAULT_SETTINGS = {
  backendUrl: "http://127.0.0.1:8766",
  autoStart: true,
  targetLanguage: "zh-CN",
  showOriginal: false,
  liveMode: false
};

const OFFSCREEN_URL = "offscreen.html";
const liveTabs = new Set();
const liveProcessingTabs = new Set();

chrome.runtime.onInstalled.addListener(async () => {
  const existing = await chrome.storage.local.get(Object.keys(DEFAULT_SETTINGS));
  const next = { ...DEFAULT_SETTINGS };
  for (const [key, value] of Object.entries(existing)) {
    if (value !== undefined) next[key] = value;
  }
  await chrome.storage.local.set(next);
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type === "xvt-get-settings") {
    chrome.storage.local.get(DEFAULT_SETTINGS).then(sendResponse);
    return true;
  }
  if (message?.type === "xvt-save-settings") {
    chrome.storage.local.set(message.settings || {}).then(() => sendResponse({ ok: true }));
    return true;
  }
  if (message?.type === "xvt-manual-start" && sender.tab?.id) {
    chrome.tabs.sendMessage(sender.tab.id, { type: "xvt-start-current-video" }).then(sendResponse);
    return true;
  }
  if (message?.type === "xvt-backend-request") {
    handleBackendRequest(message).then(sendResponse);
    return true;
  }
  if (message?.type === "xvt-live-start") {
    startLive(sender.tab?.id).then(sendResponse);
    return true;
  }
  if (message?.type === "xvt-live-stop") {
    stopLive(sender.tab?.id).then(sendResponse);
    return true;
  }
  if (message?.type === "xvt-live-audio-chunk") {
    handleLiveAudioChunk(message).then(sendResponse);
    return true;
  }
  return false;
});

async function handleBackendRequest(message) {
  const settings = await chrome.storage.local.get(DEFAULT_SETTINGS);
  const backendUrl = (settings.backendUrl || DEFAULT_SETTINGS.backendUrl).replace(/\/$/, "");
  const path = String(message.path || "");
  if (!path.startsWith("/")) {
    return { ok: false, status: 0, error: "Invalid backend path" };
  }

  const init = {
    method: message.method || "GET",
    headers: {
      "Content-Type": "application/json",
      ...(message.headers || {})
    }
  };
  if (message.body !== undefined) {
    init.body = typeof message.body === "string" ? message.body : JSON.stringify(message.body);
  }

  try {
    const response = await fetch(`${backendUrl}${path}`, init);
    const text = await response.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = null;
    }
    return {
      ok: response.ok,
      status: response.status,
      data,
      text,
      error: response.ok ? "" : (data?.detail || text || `HTTP ${response.status}`)
    };
  } catch (error) {
    return {
      ok: false,
      status: 0,
      error: String(error?.message || error)
    };
  }
}

async function ensureOffscreenDocument() {
  if (await chrome.offscreen.hasDocument()) return;
  await chrome.offscreen.createDocument({
    url: OFFSCREEN_URL,
    reasons: ["USER_MEDIA"],
    justification: "Capture current tab audio for live subtitle translation."
  });
}

async function startLive(tabId) {
  if (!tabId) return { ok: false, error: "No active tab" };
  await ensureOffscreenDocument();
  const streamId = await getMediaStreamId(tabId);
  const response = await chrome.runtime.sendMessage({
    type: "xvt-live-start-offscreen",
    tabId,
    streamId,
    chunkMs: 6000
  });
  if (response?.ok) {
    liveTabs.add(tabId);
    chrome.tabs.sendMessage(tabId, {
      type: "xvt-live-state",
      running: true,
      status: "Live listening..."
    }).catch(() => {});
  }
  return response || { ok: false, error: "No offscreen response" };
}

async function stopLive(tabId) {
  if (!tabId) return { ok: false, error: "No active tab" };
  liveTabs.delete(tabId);
  liveProcessingTabs.delete(tabId);
  await chrome.runtime.sendMessage({ type: "xvt-live-stop-offscreen", tabId });
  chrome.tabs.sendMessage(tabId, { type: "xvt-live-state", running: false }).catch(() => {});
  return { ok: true };
}

async function handleLiveAudioChunk(message) {
  const tabId = message.tabId;
  if (!liveTabs.has(tabId)) return { ok: false, error: "Live session is not running" };
  if (liveProcessingTabs.has(tabId)) return { ok: true, dropped: true };
  liveProcessingTabs.add(tabId);
  try {
    const settings = await chrome.storage.local.get(DEFAULT_SETTINGS);
    chrome.tabs.sendMessage(tabId, {
      type: "xvt-live-state",
      running: true,
      status: "Live transcribing..."
    }).catch(() => {});
    const result = await handleBackendRequest({
      path: "/api/live/chunk",
      method: "POST",
      body: {
        audio_base64: message.audioBase64 || bytesToBase64(message.chunk || []),
        mime_type: message.mimeType || "audio/webm",
        target_language: settings.targetLanguage || "zh-CN"
      }
    });
    if (result.ok) {
      chrome.tabs.sendMessage(tabId, {
        type: "xvt-live-segments",
        segments: result.data?.segments || []
      }).catch(() => {});
      if (!result.data?.segments?.length) {
        chrome.tabs.sendMessage(tabId, {
          type: "xvt-live-state",
          running: true,
          status: "Live listening..."
        }).catch(() => {});
      }
    } else {
      chrome.tabs.sendMessage(tabId, {
        type: "xvt-live-error",
        error: result.error
      }).catch(() => {});
    }
    return result;
  } catch (error) {
    return { ok: false, error: String(error?.message || error) };
  } finally {
    liveProcessingTabs.delete(tabId);
  }
}

function getMediaStreamId(tabId) {
  return new Promise((resolve, reject) => {
    chrome.tabCapture.getMediaStreamId({ targetTabId: tabId }, streamId => {
      if (chrome.runtime.lastError) {
        reject(new Error(chrome.runtime.lastError.message));
        return;
      }
      resolve(streamId);
    });
  });
}

function bytesToBase64(bytes) {
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const chunk = bytes.slice(i, i + chunkSize);
    binary += String.fromCharCode(...chunk);
  }
  return btoa(binary);
}
