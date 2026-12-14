# 用产品词自动找 TikTok 参考

打开[关键词搜索](https://viralx.metrolabs.mobi/#analysis-studio)，输入「咖啡磨豆机」，可选填产品名称、卖点和限制，按回车。结果会先列出参考原帖，再给出画面分析和改编脚本。直接粘贴 TikTok 或抖音链接会跳过搜索。

## 搜索与证据

- 配置 RapidAPI 时沿用现有多源搜索链。未配置且服务端启用公开搜索时，使用 [Exa 的公开网页索引](https://exa.ai/docs/get-started/exa-mcp) 找到 TikTok 原帖。只有检索词发送给索引，产品名称、卖点和模型配置不随请求发送。中文品类会尝试转成英文检索词。
- 索引可能限流或漏收，无法代表 TikTok 站内实时榜单。每个检索词最多核实 8 个索引链接，另可核对匹配的历史收录与近 6 小时核实过的同义词结果。部分品类没有相关原帖时会尝试一次同义词，限流时停止。比如“磁轴键盘”会检索 Hall effect keyboard，核对磁轴、霍尔开关或具体型号的证据，避免把磁吸外壳算成磁轴。公开模式限 2 到 180 秒，默认至少 5,000 赞。点赞量不足可选择单次放宽筛选。
- 原帖链接与已核实的公开元数据复用 6 小时，重新搜索会尝试刷新。若新索引不可用，会标记近期搜索或历史收录。缺少可读原片时不生成成功报告。公开模式每次最多分析 2 条。
- Worker 本机模式使用 [Qwen3-VL-4B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF) 和 [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13171)。先提取最多 9 张带原视频时间戳的画面并单独记录观察，再传入卖点生成 15 秒脚本。采样可能遗漏转场和快速动作，不核实音频。发布前请核对原帖、口播和商品宣称。

## 自托管

Windows x64、可用 Vulkan 显卡、FFmpeg、ffprobe 及项目 Python 依赖齐备后，在仓库根目录执行以下命令。安装器下载约 3 GB 文件，按固定 SHA-256 校验并写入被 Git 忽略的项目缓存。推理使用本地子进程，不开放模型端口。

```powershell
.\venv\Scripts\python.exe scripts\install-local-vision.py
$env:VIRALX_LOCAL_VISION_DIR = (Resolve-Path .\cache\local-vision).Path
$env:VIRALX_PUBLIC_DISCOVERY = "1"
.\venv\Scripts\python.exe worker_server.py
```

项目自带的 `scripts/run-worker.ps1` 会设置以上变量。未安装文件时不启用本机推理。自带视觉模型 Key 优先，本机推理仅支持 direct 模式。健康检查 `/api/health` 返回 `keyword_search_provider`、`analysis_provider` 和 `analysis_ready`。已启用表示本机配置就绪，外部索引的当次可用性以检索结果为准。

如需重查历史收录，可在 `VIRALX_CACHE_DIR` 指向的目录放置 `references.json`，使用小写英文检索词作为键，值为公开 TikTok 帖子 URL 数组。只保存公开链接，不存媒体下载地址或凭据。默认不附带收录数据。
