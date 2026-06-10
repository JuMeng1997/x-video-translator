# X Video Translator 项目计划书

## 1. 项目目标

在 Microsoft Edge 中观看 X/Twitter 视频时，自动生成并显示中文字幕，体验尽量接近“沉浸式翻译”的视频字幕效果。

第一版目标不是追求纯实时同传，而是优先实现更稳定的“字幕预生成 + 播放同步”：

1. 检测 X 页面中的视频。
2. 尝试根据当前帖子 URL 提取视频/音频。
3. 使用本地 ASR 生成带时间轴的原文字幕。
4. 使用本地 sub2api 翻译为中文。
5. Edge 扩展按视频播放进度覆盖显示字幕。
6. 后续再补充流式 ASR 作为直播或无法下载视频时的 fallback。

## 2. 背景与结论

调研后确认，成熟工具通常不是只走“边听边翻”一条路，而是分层处理：

- 有已有字幕时，直接翻译字幕，延迟最低。
- 无字幕短视频时，先生成带时间轴的字幕，再同步播放。
- 直播或无法提取媒体时，才使用流式 ASR 实时听译。

本地 sub2api 已验证：

- `http://127.0.0.1:8080/health` 可用。
- `/v1/models` 可用。
- `/v1/chat/completions` 使用 `gpt-5.4-mini` 翻译成功。
- `/responses` 可用。
- `/v1/audio/transcriptions` 当前返回 `404`，暂不能作为 ASR 服务。

因此第一版采用：

```text
Edge 扩展
  检测 X 视频并显示字幕层
        |
        v
本地适配后端
  yt-dlp 提取媒体
  faster-whisper 生成字幕
  调 sub2api 翻译字幕
        |
        v
Edge 页面按 video.currentTime 同步显示字幕
```

## 3. 用户体验目标

### 第一版体验

- 用户打开 X 视频。
- 视频开始播放后，扩展自动向本地后端创建字幕任务。
- 首次处理需要等待数秒到几十秒，取决于视频长度、ASR 模型和硬件。
- 字幕生成完成后，播放过程中自动显示中文字幕。
- 用户拖动进度条后，字幕仍能按当前时间同步。

### 后续体验

- 有字幕的视频几乎即时翻译。
- 无法提取媒体的视频自动切到实时听译模式。
- 支持双语字幕、字号、透明背景、位置调整、缓存字幕。

## 4. MVP 范围

### 包含

- Edge Manifest V3 扩展。
- X/Twitter 页面视频检测。
- 固定底部字幕覆盖层。
- 本地 FastAPI 后端。
- yt-dlp 媒体提取。
- faster-whisper 本地 ASR。
- sub2api 文本翻译。
- 简单任务状态轮询。
- `.env` 配置。

### 暂不包含

- Chrome Web Store/Edge Add-ons 打包发布。
- 真正流式 ASR。
- 多用户部署。
- 大规模字幕缓存。
- 自动绕过 X 登录/权限限制。
- 复杂字幕编辑器。

## 5. 技术架构

### Edge 扩展

- `manifest.json`
- `content.js`
  - 检测当前页面 video。
  - 注入字幕 overlay。
  - 创建后端字幕任务。
  - 轮询任务状态。
  - 按 `video.currentTime` 显示字幕。
- `popup.html` / `popup.js`
  - 显示后端连接状态。
  - 开关自动字幕。
  - 手动触发当前页面处理。

### 本地后端

- FastAPI 服务，默认端口 `8766`。
- 核心接口：
  - `GET /health`
  - `POST /api/jobs`
  - `GET /api/jobs/{job_id}`
  - `POST /api/translate/segments`
- 处理流程：
  1. 下载或提取媒体。
  2. 本地转写。
  3. 批量翻译。
  4. 返回带时间轴的双语 segments。

### sub2api

- 默认地址：`http://127.0.0.1:8080`
- 默认翻译模型：`gpt-5.4-mini`
- 使用 OpenAI 兼容 `/v1/chat/completions`。

## 6. 配置项

后端 `.env`：

```env
SUB2API_BASE_URL=http://127.0.0.1:8080
SUB2API_API_KEY=your-api-key
SUB2API_MODEL=gpt-5.4-mini
ASR_MODEL=small
ASR_DEVICE=auto
ASR_COMPUTE_TYPE=auto
YTDLP_COOKIES_FROM_BROWSER=edge
```

## 7. 风险与应对

| 风险 | 影响 | 应对 |
|---|---|---|
| X 视频需要登录或鉴权 | yt-dlp 可能无法下载 | 支持 `YTDLP_COOKIES_FROM_BROWSER=edge` |
| 本地 CPU ASR 慢 | 字幕等待时间变长 | 默认用 `small`，低配可切 `base` 或 `tiny` |
| sub2api 文本模型不稳定 | 翻译失败 | 分批重试，保留原文字幕 |
| 视频 URL 与媒体时间轴不一致 | 字幕不同步 | 第一版基于单视频页面优化，后续增加媒体 URL 捕获 |
| 直播无法预生成 | 无法沉浸式同步 | 后续加入流式 ASR fallback |

## 8. 里程碑

### M1：可运行骨架

- 创建项目结构。
- 完成计划书。
- 后端健康检查接口可运行。
- Edge 扩展可加载。
- X 页面可显示字幕 overlay。

### M2：字幕任务链路

- 后端创建任务。
- yt-dlp 提取 X 视频音频。
- faster-whisper 生成 segments。
- sub2api 翻译 segments。
- 扩展轮询并显示任务结果。

### M3：体验优化

- 字幕缓存。
- 已有字幕优先。
- 双语显示。
- 位置/字号/透明度设置。
- 错误提示和重试。

### M4：实时 fallback

- tabCapture 捕获当前标签页音频。
- WebSocket 发送音频流。
- 流式 ASR 或滚动窗口 ASR。
- 实时字幕合并与去重。

## 9. 当前执行计划

1. 创建后端 FastAPI 骨架。
2. 创建 Edge 扩展骨架。
3. 接入 sub2api 翻译客户端。
4. 接入 yt-dlp 和 faster-whisper 的任务管线。
5. 编写运行说明。
6. 做基础语法检查和健康检查验证。

## 10. GitHub 发布版增强计划

为了让项目适合公开发布，插件不再只绑定本机 sub2api，而是把翻译层抽象为 OpenAI-compatible Provider：

1. 后端保留本地运行模式，用户各自运行自己的 `127.0.0.1:8766` 服务。
2. 翻译 API key 只保存在用户本机的 `backend/data/settings.json`，不进入 Git。
3. 扩展提供 `Settings` 页面，支持配置：
   - Backend URL
   - Provider preset
   - API base URL
   - API key
   - Model
   - Default target language
4. 后端新增设置和测试接口：
   - `GET /api/providers`
   - `GET /api/settings`
   - `PUT /api/settings`
   - `POST /api/test-provider`
5. 默认预设覆盖：
   - sub2api / NewAPI local
   - OpenAI-compatible
   - DeepSeek-compatible
   - OpenRouter-compatible
   - Custom OpenAI-compatible

这意味着公开给别人使用时，不需要由项目作者维护公共后端，也不需要承担别人的 API 成本。每个用户安装扩展后，启动本地后端并填入自己的 OpenAI 兼容服务即可。
