# 在抖音或 TikTok 搜参考视频

打开[关键词搜索](https://viralx.metrolabs.mobi/#analysis-studio)，输入「咖啡磨豆机」，可选填产品名称、卖点和限制，按回车。结果会先列出参考原帖，再给出画面分析和改编脚本。直接粘贴 TikTok 或抖音链接会跳过搜索。

## 搜索与证据

- 网页默认选抖音。抖音保留原词，用公开索引查找视频，核实原帖编号、描述、时长和原片可读性后再分析。默认不限赞数，用户设置的最低赞数仍然生效。未公开的互动量不能作为达到门槛的依据。仅有索引标题时只提供链接。
- TikTok 有 RapidAPI 配置时沿用原多源搜索链，未配置时可用公开索引，中文品类会尝试转成英文检索词。两平台使用 [Exa 的公开网页索引](https://exa.ai/docs/get-started/exa-mcp) 时只发送检索词，不发送额外填写的产品说明和模型配置。
- 接口 `POST /api/analyze` 和 `POST /api/jobs` 支持顶层 `platform` 字段，取值为 `douyin` 或 `tiktok`。旧客户端省略时仍搜 TikTok。可用平台由 `/api/health` 的 `keyword_search_platforms` 返回。
- 索引可能限流或漏收，无法代表 TikTok 站内实时榜单。每个检索词最多核实 8 个索引链接，另可核对匹配的历史收录与近 6 小时核实过的同义词结果。部分品类没有相关原帖时会尝试一次同义词，限流时停止。比如“磁轴键盘”会检索 Hall effect keyboard，核对磁轴、霍尔开关或具体型号的证据，避免把磁吸外壳算成磁轴。公开模式限 2 到 180 秒，默认至少 5,000 赞。点赞量不足可选择单次放宽筛选。
- 原帖链接与已核实的公开元数据复用 6 小时，重新搜索会尝试刷新。若新索引不可用，会标记近期搜索或历史收录。缺少可读原片时不生成成功报告。公开模式每次最多分析 2 条。
- Worker 本机模式使用 [Qwen3-VL-4B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF) 和 [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13171) 分析带时间戳的画面，先记录原片，再按原片时长和步骤写复刻脚本。仅在末尾短转场的画面能确认是抖音平台尾卡时，才从脚本中去掉该段。
- 抖音可启用本机普通话转写。对识别出的 10 至 180 秒软件教程，按解说停顿、操作和画面变化分组，每组取一帧，最多 32 组。脚本里的镜号代表拍摄步骤，可能包含多次原片切换。缺少可靠转写时会注明，无法核实的解说留空。TikTok 沿用 TK Note 分时字幕。
- Markdown 包含画面、改写口播和屏幕字幕。SRT 导出逐镜的短屏幕字幕。两者都按参考视频的时间轴编排。采样可能漏掉快速操作，语音识别也可能听错专名和数字，发布前请对照原片核对按钮、说法和产品宣称。

## 自托管

抖音分享页需要 JavaScript 时可安装 Google Chrome 和 `python -m pip install -r requirements/douyin.txt`。加载公开页面时使用临时浏览器环境，不读取已有登录会话。

Windows x64、可用 Vulkan 显卡、FFmpeg、ffprobe 及项目 Python 依赖齐备后，在仓库根目录执行以下命令。安装器下载约 3 GB 文件，按固定 SHA-256 校验并写入被 Git 忽略的项目缓存。推理使用本地子进程，不开放模型端口。

```powershell
.\venv\Scripts\python.exe scripts\install-local-vision.py
$env:VIRALX_LOCAL_VISION_DIR = (Resolve-Path .\cache\local-vision).Path
$env:VIRALX_PUBLIC_DISCOVERY = "1"
.\venv\Scripts\python.exe worker_server.py
```

项目自带的 `scripts/run-worker.ps1` 会设置以上变量。未安装文件时不启用本机推理。自带视觉模型 Key 优先，本机推理仅支持 direct 模式。健康检查 `/api/health` 返回 `keyword_search_provider`、`analysis_provider` 和 `analysis_ready`。已启用表示本机配置就绪，外部索引的当次可用性以检索结果为准。

如需重查历史收录，可在 `VIRALX_CACHE_DIR` 指向的目录放置 `references.json`，使用小写英文检索词作为键，值为公开 TikTok 帖子 URL 数组。只保存公开链接，不存媒体下载地址或凭据。默认不附带收录数据。

### 可选的抖音本机转写

使用独立的 Python 环境安装 CPU 版转写依赖。将 [faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small) 的 `model.bin`、`config.json`、`tokenizer.json` 和 `vocabulary.txt` 放入 `cache/local-asr/model/`。推理时只读取本机文件。

```powershell
python -m venv .\cache\asr-venv
.\cache\asr-venv\Scripts\python.exe -m pip install -r .\requirements\local-asr.txt
New-Item -ItemType Directory -Force .\cache\local-asr\model | Out-Null
(Resolve-Path .\cache\asr-venv\Scripts\python.exe).Path | Set-Content -Encoding utf8 .\cache\local-asr\python.txt
$env:VIRALX_LOCAL_ASR_DIR = (Resolve-Path .\cache\local-asr).Path
```

已有转写环境时，可直接将其 Python 解释器的绝对路径写入 `python.txt`。启动脚本 `scripts/run-worker.ps1` 自动指向上述目录。重启后查看 `/api/health` 的 `douyin_local_asr`，该值只表示本机模式已找到运行文件。每条视频的实际转写状态记录在证据包的 `video_input.asr_status` 中。超时、无可用人声或未安装时仍能分析取样画面。
