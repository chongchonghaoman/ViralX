<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/viralx-wordmark-dark.svg">
    <img src="docs/assets/viralx-wordmark-light.svg" width="220" alt="ViralX">
  </picture>
</p>

<h1 align="center">把爆款拆到每一秒，把结论还给证据。</h1>

<p align="center">选抖音或 TikTok，用关键词找参考视频。对照原片的开头、节奏与构图，按你的卖点生成拍摄脚本。<br>Web 应用 · Codex Agent Skill · 开源</p>

<p align="center">
  <a href="https://github.com/chongchonghaoman/ViralX/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/chongchonghaoman/ViralX/ci.yml?branch=main&style=flat-square&label=tests"></a>
  <a href=".agents/skills/viralx-agent"><img alt="Codex Skill" src="https://img.shields.io/badge/Codex-Agent--native-4DC5E5?style=flat-square"></a>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10--3.12-3776AB?style=flat-square">
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-111111?style=flat-square"></a>
</p>

<p align="center">
  <a href="https://viralx.metrolabs.mobi">在线主页</a> ·
  <a href="https://viralx.metrolabs.mobi/#analysis-studio">搜索短视频</a> ·
  <a href="docs/public-discovery.md">公开搜索和本机模型</a> ·
  <a href="https://metrolabs.mobi/#/project/viralx">作品集案例</a> ·
  <a href="#前后对比与省掉的人工">前后对比</a> ·
  <a href="#我们怎么用-viralx-工作">工作方式</a> ·
  <a href="#在-codex-中直接调用">Codex Skill</a> ·
  <a href="#快速开始">快速开始</a>
</p>

<p align="center">
  <img src="docs/assets/readme-hero.png" alt="ViralX 短视频证据工作台：Web 端与时间线证据视图" width="960">
</p>

---

## 前后对比与省掉的人工

做电商或内容投放时，拆解一条爆款视频往往最耗精力：反复找原片、拖进度条截开头钩子和转场帧、手抄台词时间点，最后再重写成自家产品的拍摄脚本。ViralX 把整段重复体力活收成一句话输入：

<p align="center">
  <img src="docs/assets/readme-compare.png" alt="以前人工拉片 vs 现在交给 ViralX：输入视频与产品卖点，直接拿到证据报告与复刻脚本" width="960">
</p>

| 维度 | 以前靠人工 | 现在用 ViralX |
| --- | --- | --- |
| **找片与存原片** | 跨平台翻推荐流、再用工具单独保存无水印原片 | 输入关键词自动多源发现去重，或直接贴入 TikTok / 抖音链接采集原片 |
| **拉片与截图** | 在播放器里来回拖进度条暂停截图、手标第几秒 | 自动按时间戳抽帧并提取字幕 / 本地 ASR，每条观察绑定 `[FRAME:*]` |
| **爆点归因** | 写满“节奏紧凑、情绪到位”等无法回查的经验判断 | 画面、声音与评论分开取证，缺失项明确留空，不把猜测写成事实 |
| **改写复刻脚本** | 从零翻译结构，自己对时间写自家产品的分镜与文案 | 保留原片节奏比例与 CTA 落点，无缝替换你的产品卖点，一键复制 Markdown |

---

## 一份真实输出长什么样

<p align="center">
  <img src="docs/assets/readme-evidence.png" alt="12 秒画灯参考视频的逐秒取证与复刻脚本实例" width="960">
</p>

上面的 12 秒室内画灯视频示例里，ViralX 会把 **原片画面观察**、**结构解释** 和 **目标产品拍摄指令** 按时间对齐，最终交回一份可直接粘贴进飞书文档或 Obsidian 的 Markdown 文档（[查看完整前端设计规范](docs/DESIGN.md)）。

---

## 我们怎么用 ViralX 工作

### 01 · 给出参考来源和产品目标

输入产品关键词即可开始，例如“咖啡磨豆机”。填写真实卖点和用词限制，可以让脚本更贴近你的产品。已有原帖时，也可以直接粘贴 TikTok 或抖音链接。

### 02 · 等待自动采集、取证与复刻编排

网页默认搜索抖音，先核对公开原帖和原片。启用本机普通话转写后，软件教程会结合解说停顿和画面变化拆成录屏步骤。切到 TikTok 后沿用原有搜索源和 TK Note。详见[公开搜索与配置](docs/public-discovery.md)。

### 03 · 拿到报告直接进拍摄或团队协作

打开阅读视图核对关键画面、操作顺序和改写口播。可复制或下载 Markdown 脚本，也可单独下载按镜头计时的屏幕短字幕 SRT。

---

## 在 Codex 中直接调用

如果你平时就在 Codex 里工作，不需要额外购买独立视觉模型 API Key，直接安装仓库自带的 Agent-native Skill 即可用当前 Codex 会话跑通整套取证与脚本生成：

| 入口方式 | 适用场景 | 模型与配置 |
| --- | --- | --- |
| [`$viralx-agent`](.agents/skills/viralx-agent) | **日常推荐**：贴一条链接或本地 MP4 直接出拉片报告与脚本 | 复用当前 Codex 模型，**无需额外模型 API Key** |
| [`$viralx`](.agents/skills/viralx) | 调用已部署的 ViralX Web Worker 批量发现与分析 | 可用平台和模型以服务端 `health` 返回为准 |
| **Web 工作台** | 团队可视化浏览报告、切换阅读/源码视图、管理关键词任务 | 集中由 ViralX Worker 运行，支持会话级 BYOK |

把下面这段指令发给 Codex 即可安装并开始使用：

```powershell
python "$env:USERPROFILE\.codex\skills\.system\skill-installer\scripts\install-skill-from-github.py" `
  --repo chongchonghaoman/ViralX `
  --path .agents/skills/viralx-agent .agents/skills/tk-note
```

安装后直接对 Codex 说：

> 使用 `$viralx-agent` 分析这条视频 `https://www.tiktok.com/...`，目标产品是「免打孔充电画灯」，输出拉片报告和 12 秒复刻脚本。

---

## 证据边界

- **原片优先，不伪装完整观看**：Web 端优先提交原片给支持视频的视觉模型；Skill 端检查有序时间戳帧与字幕清单，重大剪辑点仍建议回看原片核对。
- **声音与评论单独取证**：台词与口播仅来自字幕或本地 ASR，不从静态画面反推声音；评论未采集时明确标记缺失。
- **迁移结构，不承诺流量**：高保真保留原片节奏、镜头功能与转化位置，严禁无依据虚构产品卖点。

---

## 快速开始

环境要求：Python 3.10–3.12、Node.js（可选前端检查）、FFmpeg。

```bash
git clone https://github.com/chongchonghaoman/ViralX.git
cd ViralX
pip install -r requirements.txt

# 启动本地 Web 工作台
python start.py
```

运行自动化测试（覆盖搜索归一化、流式进度、证据契约与检查点恢复）：

```bash
python -m unittest discover -s tests -p "test_*.py"
```

更多环境配置、Worker 边界与开发细节请查阅 [使用指南](docs/USAGE.md)、[文档索引](docs/README.md) 与 [设计合同](docs/DESIGN.md)。

---

## 许可

本项目采用 [MIT License](LICENSE) 开源。ShotLoom 适配来源与第三方组件许可见 [第三方许可说明](docs/THIRD_PARTY_NOTICES.md)。
