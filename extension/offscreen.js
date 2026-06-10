const sessions = new Map();

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "xvt-live-start-offscreen") {
    startLive(message).then(sendResponse);
    return true;
  }
  if (message?.type === "xvt-live-stop-offscreen") {
    stopLive(message.tabId);
    sendResponse({ ok: true });
    return true;
  }
  return false;
});

async function startLive(message) {
  const tabId = message.tabId;
  stopLive(tabId);

  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        mandatory: {
          chromeMediaSource: "tab",
          chromeMediaSourceId: message.streamId
        }
      },
      video: false
    });

    const audioContext = new AudioContext();
    const source = audioContext.createMediaStreamSource(stream);
    const gain = audioContext.createGain();
    gain.gain.value = 1;
    source.connect(gain).connect(audioContext.destination);

    const recorder = new MediaRecorder(stream, {
      mimeType: pickMimeType()
    });

    recorder.addEventListener("dataavailable", async event => {
      if (!event.data || event.data.size < 1200) return;
      const buffer = await event.data.arrayBuffer();
      chrome.runtime.sendMessage({
        type: "xvt-live-audio-chunk",
        tabId,
        mimeType: event.data.type || recorder.mimeType,
        audioBase64: arrayBufferToBase64(buffer)
      });
    });

    recorder.start(message.chunkMs || 12000);
    sessions.set(tabId, { stream, recorder, audioContext });
    return { ok: true };
  } catch (error) {
    return { ok: false, error: String(error?.message || error) };
  }
}

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

function stopLive(tabId) {
  const session = sessions.get(tabId);
  if (!session) return;
  try {
    if (session.recorder.state !== "inactive") session.recorder.stop();
  } catch {}
  for (const track of session.stream.getTracks()) {
    track.stop();
  }
  session.audioContext.close().catch(() => {});
  sessions.delete(tabId);
}

function pickMimeType() {
  const candidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/mp4"
  ];
  return candidates.find(type => MediaRecorder.isTypeSupported(type)) || "";
}
