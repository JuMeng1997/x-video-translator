const fields = {
  backendUrl: document.getElementById("backendUrl"),
  autoStart: document.getElementById("autoStart"),
  showOriginal: document.getElementById("showOriginal"),
  liveMode: document.getElementById("liveMode"),
  targetLanguage: document.getElementById("targetLanguage")
};
const statusEl = document.getElementById("status");

load();

document.getElementById("save").addEventListener("click", save);
document.getElementById("start").addEventListener("click", startCurrentTab);
document.getElementById("diagnostics").addEventListener("click", runDiagnostics);
document.getElementById("pageStatus").addEventListener("click", getPageStatus);
document.getElementById("liveStart").addEventListener("click", liveStart);
document.getElementById("liveStop").addEventListener("click", liveStop);
document.getElementById("settings").addEventListener("click", () => chrome.runtime.openOptionsPage());

async function load() {
  const settings = await chrome.runtime.sendMessage({ type: "xvt-get-settings" });
  fields.backendUrl.value = settings.backendUrl || "http://127.0.0.1:8766";
  fields.autoStart.checked = Boolean(settings.autoStart);
  fields.showOriginal.checked = Boolean(settings.showOriginal);
  fields.liveMode.checked = Boolean(settings.liveMode);
  fields.liveMode.title = "Fallback only. Normal Start is faster for regular X videos.";
  fields.targetLanguage.value = settings.targetLanguage || "zh-CN";
  checkBackend();
}

async function save() {
  await chrome.runtime.sendMessage({
    type: "xvt-save-settings",
    settings: readForm()
  });
  statusEl.textContent = "Saved";
}

async function startCurrentTab() {
  await save();
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) return;
  try {
    await chrome.tabs.sendMessage(tab.id, { type: "xvt-start-current-video" });
    statusEl.textContent = "Started";
  } catch (error) {
    statusEl.textContent = "Open an X video page first";
  }
}

async function checkBackend() {
  try {
    const response = await fetch(`${fields.backendUrl.value.replace(/\/$/, "")}/health`);
    if (!response.ok) throw new Error(response.status);
    const data = await response.json();
    statusEl.textContent = `Backend ok, ASR ${data.asr_model}`;
  } catch {
    statusEl.textContent = "Backend offline";
  }
}

async function runDiagnostics() {
  await save();
  try {
    const response = await fetch(`${fields.backendUrl.value.replace(/\/$/, "")}/api/diagnostics`);
    if (!response.ok) throw new Error(response.status);
    const data = await response.json();
    const provider = data.settings?.provider || "provider";
    const key = data.settings?.translator_api_key || "unknown";
    statusEl.textContent = `${provider} ${data.provider_health || data.sub2api_health}; models ${data.provider_models || data.sub2api_models}; key ${key}`;
  } catch (error) {
    statusEl.textContent = `Diagnostics failed: ${String(error.message || error).slice(0, 80)}`;
  }
}

async function getPageStatus() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) return;
  try {
    const data = await chrome.tabs.sendMessage(tab.id, { type: "xvt-get-page-status" });
    statusEl.textContent = data.hasVideo
      ? `video ok, segments ${data.segments}, ${data.status || "idle"}`
      : "No video detected";
  } catch {
    statusEl.textContent = "Open an X video page first";
  }
}

async function liveStart() {
  await save();
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) return;
  try {
    if (!fields.liveMode.checked) {
      statusEl.textContent = "Enable Audio fallback first";
      return;
    }
    const response = await chrome.tabs.sendMessage(tab.id, { type: "xvt-live-start-from-page" });
    statusEl.textContent = response?.ok ? "Live started" : `Live failed: ${response?.error || "unknown"}`;
  } catch (error) {
    statusEl.textContent = `Live failed: ${String(error.message || error).slice(0, 80)}`;
  }
}

async function liveStop() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.id) return;
  try {
    const response = await chrome.tabs.sendMessage(tab.id, { type: "xvt-live-stop-from-page" });
    statusEl.textContent = response?.ok ? "Live stopped" : `Stop failed: ${response?.error || "unknown"}`;
  } catch (error) {
    statusEl.textContent = `Stop failed: ${String(error.message || error).slice(0, 80)}`;
  }
}

function readForm() {
  return {
    backendUrl: fields.backendUrl.value.replace(/\/$/, ""),
    autoStart: fields.autoStart.checked,
    showOriginal: fields.showOriginal.checked,
    liveMode: fields.liveMode.checked,
    targetLanguage: fields.targetLanguage.value
  };
}
