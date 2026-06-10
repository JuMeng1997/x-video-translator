const DEFAULT_SETTINGS = {
  backendUrl: "http://127.0.0.1:8766",
  targetLanguage: "zh-CN"
};

const fields = {
  backendUrl: document.getElementById("backendUrl"),
  provider: document.getElementById("provider"),
  baseUrl: document.getElementById("baseUrl"),
  apiKey: document.getElementById("apiKey"),
  apiKeyHint: document.getElementById("apiKeyHint"),
  model: document.getElementById("model"),
  targetLanguage: document.getElementById("targetLanguage"),
  sampleText: document.getElementById("sampleText")
};
const statusEl = document.getElementById("status");
let presets = [];
const FALLBACK_PRESETS = [
  { id: "sub2api", label: "sub2api / NewAPI (local)", base_url: "http://127.0.0.1:8080/v1", model: "gpt-5.4-mini" },
  { id: "custom", label: "Custom OpenAI-compatible", base_url: "", model: "" }
];

document.getElementById("save").addEventListener("click", saveSettings);
document.getElementById("test").addEventListener("click", testProvider);
document.getElementById("openX").addEventListener("click", () => chrome.tabs.create({ url: "https://x.com/home" }));
fields.provider.addEventListener("change", applySelectedPreset);

load();

async function load() {
  setStatus("Loading settings...");
  const extensionSettings = await chrome.storage.local.get(DEFAULT_SETTINGS);
  fields.backendUrl.value = extensionSettings.backendUrl || DEFAULT_SETTINGS.backendUrl;
  fields.targetLanguage.value = extensionSettings.targetLanguage || DEFAULT_SETTINGS.targetLanguage;

  try {
    presets = await backendRequest("/api/providers");
    renderPresets();
    const providerSettings = await backendRequest("/api/settings");
    fields.provider.value = providerSettings.provider || "custom";
    fields.baseUrl.value = providerSettings.base_url || "";
    fields.model.value = providerSettings.model || "";
    fields.targetLanguage.value = providerSettings.target_language || fields.targetLanguage.value;
    fields.apiKeyHint.textContent = providerSettings.api_key_configured
      ? `Saved key: ${providerSettings.api_key_hint}`
      : "No API key saved.";
    setStatus("Ready");
  } catch (error) {
    renderPresets();
    setStatus(`Backend is offline or not ready.\n${shortError(error)}`);
  }
}

function renderPresets() {
  const items = presetItems();
  fields.provider.innerHTML = "";
  for (const item of items) {
    const option = document.createElement("option");
    option.value = item.id;
    option.textContent = item.label;
    fields.provider.appendChild(option);
  }
}

function applySelectedPreset() {
  const preset = presetItems().find(item => item.id === fields.provider.value);
  if (!preset) return;
  fields.baseUrl.value = preset.base_url || "";
  fields.model.value = preset.model || "";
}

function presetItems() {
  return presets.length ? presets : FALLBACK_PRESETS;
}

async function saveSettings() {
  try {
    await chrome.storage.local.set({
      backendUrl: normalizeBackendUrl(fields.backendUrl.value),
      targetLanguage: fields.targetLanguage.value
    });
    const saved = await backendRequest("/api/settings", {
      method: "PUT",
      body: readProviderForm()
    });
    fields.apiKey.value = "";
    fields.apiKeyHint.textContent = saved.api_key_configured ? `Saved key: ${saved.api_key_hint}` : "No API key saved.";
    setStatus("Saved.");
  } catch (error) {
    setStatus(`Save failed.\n${shortError(error)}`);
  }
}

async function testProvider() {
  try {
    setStatus("Testing API...");
    const result = await backendRequest("/api/test-provider", {
      method: "POST",
      body: {
        ...readProviderForm(),
        sample_text: fields.sampleText.value.trim() || "Hello, this is a subtitle translation test.",
        use_saved_api_key: true
      }
    });
    if (result.ok) {
      setStatus(`OK\n${result.translation}`);
    } else {
      setStatus(`API test failed.\n${result.error || "Unknown error"}`);
    }
  } catch (error) {
    setStatus(`API test failed.\n${shortError(error)}`);
  }
}

function readProviderForm() {
  return {
    provider: fields.provider.value || "custom",
    base_url: fields.baseUrl.value.trim(),
    api_key: fields.apiKey.value.trim(),
    model: fields.model.value.trim(),
    target_language: fields.targetLanguage.value
  };
}

async function backendRequest(path, options = {}) {
  const backendUrl = normalizeBackendUrl(fields.backendUrl.value || DEFAULT_SETTINGS.backendUrl);
  const init = {
    method: options.method || "GET",
    headers: { "Content-Type": "application/json" }
  };
  if (options.body !== undefined) {
    init.body = JSON.stringify(options.body);
  }
  const response = await fetch(`${backendUrl}${path}`, init);
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!response.ok) {
    throw new Error(data?.detail || text || `HTTP ${response.status}`);
  }
  return data;
}

function normalizeBackendUrl(url) {
  return String(url || DEFAULT_SETTINGS.backendUrl).replace(/\/$/, "");
}

function shortError(error) {
  return String(error?.message || error).slice(0, 320);
}

function setStatus(text) {
  statusEl.textContent = text;
}
