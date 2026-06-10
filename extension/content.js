const state = {
  settings: null,
  video: null,
  overlay: null,
  statusEl: null,
  originalEl: null,
  translationEl: null,
  logEl: null,
  currentJobId: null,
  currentJobUrl: null,
  segments: [],
  pollTimer: null,
  startedUrls: new Set(),
  lastVideoSrc: "",
  lastStatus: "",
  liveSegments: [],
  liveTimelineBase: 0,
  liveRunning: false,
  liveStarting: false
};

init();

async function init() {
  state.settings = await getSettings();
  ensureOverlay();
  observeVideos();
  document.addEventListener("fullscreenchange", handleFullscreenChange);
  document.addEventListener("webkitfullscreenchange", handleFullscreenChange);
  window.addEventListener("resize", handleFullscreenChange, { passive: true });
  setInterval(findAndBindVideo, 1000);
  setInterval(ensureOverlayHost, 1000);
  findAndBindVideo();
}

function getSettings() {
  return chrome.runtime.sendMessage({ type: "xvt-get-settings" });
}

function ensureOverlay() {
  if (state.overlay) {
    ensureOverlayHost();
    return state.overlay;
  }

  const overlay = document.createElement("div");
  overlay.id = "xvt-subtitle-overlay";
  overlay.innerHTML = `
    <div class="xvt-subtitle-lines">
      <div class="xvt-original"></div>
      <div class="xvt-translation"></div>
      <div class="xvt-status"></div>
      <div class="xvt-log"></div>
    </div>
  `;
  overlay.setAttribute("data-xvt-overlay", "true");
  state.overlay = overlay;
  state.originalEl = overlay.querySelector(".xvt-original");
  state.translationEl = overlay.querySelector(".xvt-translation");
  state.statusEl = overlay.querySelector(".xvt-status");
  state.logEl = overlay.querySelector(".xvt-log");
  ensureOverlayHost();
  return overlay;
}

function ensureOverlayHost() {
  if (!state.overlay) return;
  const fullscreenElement = document.fullscreenElement || document.webkitFullscreenElement;
  const host = fullscreenElement || document.body || document.documentElement;
  if (state.overlay.parentElement !== host) {
    host.appendChild(state.overlay);
  } else if (host.lastElementChild !== state.overlay) {
    host.appendChild(state.overlay);
  }
  state.overlay.classList.toggle("xvt-fullscreen", Boolean(fullscreenElement));
}

function handleFullscreenChange() {
  ensureOverlayHost();
  renderSubtitle();
}

function observeVideos() {
  const observer = new MutationObserver(() => findAndBindVideo());
  observer.observe(document.documentElement, { childList: true, subtree: true });
}

function findAndBindVideo() {
  const videos = Array.from(document.querySelectorAll("video"));
  const active = videos.find(video => !video.paused && video.readyState > 0) || videos.find(video => video.readyState > 0);
  if (!active || active === state.video) return;

  state.video = active;
  state.lastVideoSrc = active.currentSrc || active.src || "";
  active.addEventListener("play", handleVideoPlay, { passive: true });
  active.addEventListener("timeupdate", renderSubtitle, { passive: true });
  active.addEventListener("seeked", renderSubtitle, { passive: true });
  active.addEventListener("loadedmetadata", () => {
    state.lastVideoSrc = active.currentSrc || active.src || state.lastVideoSrc;
  }, { passive: true });

  if (!active.paused && state.settings?.autoStart) {
    startCurrentVideo();
  }
}

function handleVideoPlay() {
  if (state.settings?.autoStart) {
    startCurrentVideo();
  }
}

async function startCurrentVideo() {
  state.settings = await getSettings();
  const url = findStatusUrlForVideo(state.video) || canonicalJobUrl();
  const videoSignature = getVideoSignature();
  const jobKey = `${url}|${videoSignature}`;
  if (!url || state.startedUrls.has(jobKey)) return;
  state.startedUrls.add(jobKey);
  state.currentJobUrl = url;
  state.segments = [];
  state.currentJobId = null;
  clearTimeout(state.pollTimer);
  clearSubtitle();
  setStatus("Preparing subtitles...");

  const existing = getExistingTextTrackSegments(state.video);
  if (existing.length) {
    await translateExistingSegments(existing);
    return;
  }

  try {
    const job = await backendRequest("/api/jobs", {
      method: "POST",
      body: {
        url,
        target_language: state.settings.targetLanguage || "zh-CN"
      }
    });
    state.currentJobId = job.id;
    pollJob();
  } catch (error) {
    setStatus(`Subtitle task failed: ${shortError(error)}`);
  }
}

async function translateExistingSegments(segments) {
  setStatus("Translating existing captions...");
  try {
    const data = await backendRequest("/api/translate/segments", {
      method: "POST",
      body: {
        segments,
        target_language: state.settings.targetLanguage || "zh-CN"
      }
    });
    state.segments = data.segments || [];
    setStatus("");
    renderSubtitle();
  } catch (error) {
    setStatus(`Caption translation failed: ${shortError(error)}`);
  }
}

async function pollJob() {
  clearTimeout(state.pollTimer);
  if (!state.currentJobId) return;

  try {
    const job = await backendRequest(`/api/jobs/${state.currentJobId}`);
    state.segments = job.segments || state.segments;
    showLatestLog(job);
    if (job.status === "completed") {
      setStatus("");
      state.logEl.textContent = "";
      renderSubtitle();
      return;
    }
    if (job.status === "failed") {
      setStatus(`Subtitle generation failed: ${job.error || "unknown error"}`);
      return;
    }
    setStatus(`${job.message || job.status} ${Math.round((job.progress || 0) * 100)}%`);
  } catch (error) {
    setStatus(`Backend connection failed: ${shortError(error)}`);
  }

  const hasTranslated = state.segments.some(segment => segment.translation);
  state.pollTimer = setTimeout(pollJob, hasTranslated ? 1500 : 500);
}

function renderSubtitle() {
  ensureOverlayHost();
  const segments = state.liveSegments.length ? state.liveSegments : state.segments;
  if (!state.video || !segments.length) {
    clearSubtitle();
    return;
  }
  const time = state.liveSegments.length ? (performance.now() - state.liveTimelineBase) / 1000 : (state.video.currentTime || 0);
  const segment = segments.find(item => time >= item.start && time <= item.end + 1.25);

  if (!segment) {
    clearSubtitle();
    return;
  }

  state.originalEl.textContent = state.settings?.showOriginal ? segment.text : "";
  state.translationEl.textContent = segment.translation || segment.text;
}

function clearSubtitle() {
  if (!state.originalEl || !state.translationEl) return;
  state.originalEl.textContent = "";
  state.translationEl.textContent = "";
}

function getExistingTextTrackSegments(video) {
  if (!video?.textTracks) return [];
  const tracks = Array.from(video.textTracks).filter(track => track.kind === "captions" || track.kind === "subtitles");
  const segments = [];
  for (const track of tracks) {
    track.mode = "hidden";
    const cues = Array.from(track.cues || []);
    for (const cue of cues) {
      const text = (cue.text || "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
      if (text) {
        segments.push({ start: cue.startTime, end: cue.endTime, text, translation: "" });
      }
    }
  }
  return segments;
}

function canonicalJobUrl() {
  const url = new URL(location.href);
  url.search = "";
  url.hash = "";
  return url.toString();
}

function findStatusUrlForVideo(video) {
  const article = video?.closest?.("article");
  const root = article || video?.parentElement || document;
  const links = Array.from(root.querySelectorAll?.("a[href]") || []);
  const statusLink = links
    .map(link => new URL(link.getAttribute("href"), location.href))
    .find(url => /^\/[^/]+\/status\/\d+/.test(url.pathname));
  if (!statusLink) return "";
  statusLink.search = "";
  statusLink.hash = "";
  statusLink.hostname = "x.com";
  return statusLink.toString();
}

function getVideoSignature() {
  const src = state.video?.currentSrc || state.video?.src || state.lastVideoSrc || "";
  const duration = Number.isFinite(state.video?.duration) ? state.video.duration.toFixed(1) : "";
  return `${src.slice(0, 140)}|${duration}`;
}

function setStatus(text) {
  ensureOverlay();
  state.lastStatus = text || "";
  state.statusEl.textContent = text || "";
}

function showLatestLog(job) {
  if (!state.logEl) return;
  const logs = Array.isArray(job.logs) ? job.logs : [];
  const latest = logs[logs.length - 1] || "";
  state.logEl.textContent = latest && latest !== state.lastStatus ? latest : "";
}

function shortError(error) {
  return String(error?.message || error).slice(0, 180);
}

async function backendRequest(path, options = {}) {
  const response = await chrome.runtime.sendMessage({
    type: "xvt-backend-request",
    path,
    method: options.method || "GET",
    body: options.body,
    headers: options.headers
  });
  if (!response?.ok) {
    throw new Error(response?.error || response?.text || `Backend request failed (${response?.status || 0})`);
  }
  return response.data;
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "xvt-start-current-video") {
    state.startedUrls.clear();
    startCurrentVideo();
    sendResponse({ ok: true });
    return true;
  }
  if (message?.type === "xvt-get-page-status") {
    sendResponse({
      ok: true,
      hasVideo: Boolean(state.video),
      jobId: state.currentJobId,
      status: state.lastStatus,
      segments: state.segments.length,
      url: state.currentJobUrl
    });
    return true;
  }
  if (message?.type === "xvt-live-start-from-page") {
    startLiveMode().then(sendResponse);
    return true;
  }
  if (message?.type === "xvt-live-stop-from-page") {
    stopLiveMode().then(sendResponse);
    return true;
  }
  if (message?.type === "xvt-live-state") {
    state.liveRunning = Boolean(message.running);
    setStatus(message.status || (message.running ? "Live listening..." : ""));
    sendResponse({ ok: true });
    return true;
  }
  if (message?.type === "xvt-live-segments") {
    appendLiveSegments(message.segments || []);
    sendResponse({ ok: true });
    return true;
  }
  if (message?.type === "xvt-live-error") {
    setStatus(`Live error: ${shortError(message.error)}`);
    sendResponse({ ok: true });
    return true;
  }
  return false;
});

async function startLiveMode() {
  state.settings = await getSettings();
  if (state.liveRunning || state.liveStarting) return { ok: true };
  state.liveStarting = true;
  state.liveSegments = [];
  state.liveTimelineBase = 0;
  state.liveRunning = false;
  state.segments = [];
  clearSubtitle();
  setStatus("Starting live mode...");
  try {
    const response = await chrome.runtime.sendMessage({ type: "xvt-live-start" });
    if (response?.ok) {
      state.liveRunning = true;
    } else {
      setStatus(`Live start failed: ${shortError(response?.error || "unknown")}`);
    }
    return response || { ok: false, error: "No response" };
  } finally {
    state.liveStarting = false;
  }
}

async function stopLiveMode() {
  const response = await chrome.runtime.sendMessage({ type: "xvt-live-stop" });
  state.liveSegments = [];
  state.liveTimelineBase = 0;
  state.liveRunning = false;
  state.liveStarting = false;
  setStatus("");
  clearSubtitle();
  return response || { ok: false, error: "No response" };
}

function appendLiveSegments(segments) {
  if (!segments.length) {
    if (state.liveRunning) setStatus("Live listening...");
    return;
  }
  let offset = state.liveSegments.length ? Math.max(...state.liveSegments.map(segment => segment.end)) + 0.1 : 0;
  if (state.liveTimelineBase) {
    const currentTime = (performance.now() - state.liveTimelineBase) / 1000;
    const firstIncomingStart = Number(segments[0]?.start || 0);
    const projectedStart = offset + firstIncomingStart;
    if (projectedStart < currentTime - 0.25) {
      offset += currentTime - projectedStart + 0.25;
    }
  }
  for (const segment of segments) {
    state.liveSegments.push({
      ...segment,
      start: offset + Number(segment.start || 0),
      end: offset + Number(segment.end || 0)
    });
  }
  state.liveSegments = state.liveSegments.slice(-80);
  if (!state.liveTimelineBase) {
    const firstStart = state.liveSegments[0]?.start || 0;
    state.liveTimelineBase = performance.now() - firstStart * 1000;
  }
  setStatus(`Live subtitles ${state.liveSegments.length}`);
  renderSubtitle();
}
