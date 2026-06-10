# X Video Translator

Edge extension + local backend for translating X/Twitter videos into subtitles.

The project is designed for personal local use: every user runs their own backend on `127.0.0.1`, keeps their own API key locally, and connects the Edge extension to that backend.

```text
X video page -> Edge extension -> local backend -> yt-dlp -> faster-whisper -> OpenAI-compatible translation API -> subtitle overlay
```

## Features

- Detects X/Twitter videos and overlays translated subtitles in the page.
- Uses local `yt-dlp` + `faster-whisper` to generate timestamped subtitles when a video has no captions.
- Translates existing video captions when X exposes them.
- Caches generated subtitles under `backend/data/cache` for faster repeat viewing.
- Keeps subtitles visible in expanded/fullscreen video mode.
- Supports OpenAI-compatible translation APIs, including local sub2api/NewAPI/OneAPI-style gateways and custom endpoints.
- Provides a manual audio fallback mode through Edge tab audio capture.

## Quick Start

### 1. Install backend dependencies

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Start the backend

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --host 127.0.0.1 --port 8766 --reload
```

Check:

```powershell
Invoke-RestMethod http://127.0.0.1:8766/health
```

Or run:

```powershell
.\scripts\start-backend.ps1
```

### 3. Load the Edge extension

1. Open `edge://extensions`.
2. Enable Developer mode.
3. Click "Load unpacked".
4. Select the `extension` folder.
5. After pulling a version that changes `manifest.json`, click Reload on the extension page.

### 4. Configure translation API

Open the extension popup and click `Settings`.

For local sub2api/NewAPI:

```text
Provider preset: sub2api / NewAPI (local)
API base URL: http://127.0.0.1:8080/v1
Model: your translation model name
API key: your local API key
```

For another provider, choose `Custom OpenAI-compatible` and enter its `/v1` API base URL, model, and key.

Settings are saved locally in `backend/data/settings.json`, which is ignored by Git.

### 5. Use it on X

Open an X/Twitter video and play it. If `Auto start` is enabled, the extension starts a subtitle task automatically. Otherwise click `Start` in the popup.

## One-Click Launcher

On the original development machine, `scripts/launch-x-translator.ps1` and the desktop shortcut start sub2api, start the local backend, and open X in Edge.

For a fresh clone, the generic flow is:

```powershell
.\scripts\start-backend.ps1
```

Then open Edge and use the extension.

## Popup Buttons

- `Save`: saves popup settings such as backend URL, target language, auto start, and subtitle display preferences.
- `Start`: manually starts subtitle generation for the current X video.
- `Diagnostics`: checks backend, translation provider, ASR, and yt-dlp status.
- `Page`: checks whether the current X tab has a detected video and active subtitle task.
- `Live Start`: starts manual audio fallback mode.
- `Live Stop`: stops audio fallback mode.
- `Settings`: opens the provider/API settings page.

`Audio fallback` is a manual fallback, not the recommended default. Normal `Start` is usually faster and better synchronized for regular X videos.

## Notes

- The backend uses `yt-dlp`. Some X videos may need browser cookies. Keep `YTDLP_COOKIES_FROM_BROWSER=edge` if you are logged into X in Edge.
- The default ASR model is `tiny` for responsiveness on CPU. You can try `base` or `small` for better recognition if your machine can handle it.
- The default ASR runtime is CPU + int8 for compatibility. If CUDA is fully configured, try `ASR_DEVICE=cuda` and `ASR_COMPUTE_TYPE=float16`.
- A slow first subtitle usually means media extraction or ASR is still running. Cached videos should load much faster.
- API keys should stay local. Do not commit `backend/.env` or `backend/data/settings.json`.

## Diagnostics

With the backend running:

```powershell
.\scripts\diagnose.ps1
.\scripts\test-translation.ps1
```
