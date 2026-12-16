# ViralX Skill Runtime

## Installation from GitHub

Codex's built-in `skill-installer` can install this directory directly:

```bash
python ~/.codex/skills/.system/skill-installer/scripts/install-skill-from-github.py \
  --repo chongchonghaoman/ViralX \
  --path .agents/skills/viralx
```

On Windows PowerShell, the default installer path is:

```powershell
python "$env:USERPROFILE\.codex\skills\.system\skill-installer\scripts\install-skill-from-github.py" `
  --repo chongchonghaoman/ViralX `
  --path .agents/skills/viralx
```

The skill becomes available to Codex on the next turn as `$viralx`.

## Environment variables

The client converts these environment variables to session-only `X-ViralX-*` request headers:

| Environment variable | Purpose |
| --- | --- |
| `VIRALX_BASE_URL` | Override the default `https://viralx.metrolabs.mobi` server |
| `RAPIDAPI_KEY` | Shared key for the subscribed multi-source keyword-discovery chain; not used for direct URLs |
| `ANALYSIS_MODE` | Fixed value `pipeline`; legacy mode values are migrated |
| `MODEL_PROVIDER` | `openai`, `anthropic`, `gemini`, `deepseek`, `openrouter`, or `custom` |
| `MODEL_API_KEY`, `MODEL_NAME` | Key and model ID for the selected provider |
| `MODEL_BASE_URL`, `MODEL_PROTOCOL` | Custom endpoint root and `openai` / `anthropic` protocol |
| `VIRALX_SHOT_ENGINE` | `auto`, `shotloom`, `libtv`, or `skip` |
| `SHOT_MODEL_SOURCE` | `inherit`, `qwen`, or `custom` |
| `SHOT_MODEL_API_KEY`, `SHOT_MODEL_NAME` | Independent OpenAI-compatible vision model for ShotLoom |
| `SHOT_MODEL_BASE_URL`, `SHOT_SCENE_THRESHOLD` | Shot-model root and local scene threshold |
| `GEMINI_*`, `OPENROUTER_*`, `MINIMAX_*` | Legacy compatibility; MiniMax remains available to script generation |
| `MIN_LIKES` | Default popularity threshold applied consistently to both search providers |
| `TK_NOTE_ASR_BACKEND`, `TK_NOTE_LANGUAGE`, `TK_NOTE_TIMEOUT` | TK Note collection controls |
| `TK_NOTE_PROXY` | Explicit proxy override; blank uses the Windows/system proxy |
| `TK_NOTE_COOKIES_FROM_BROWSER` | Optional yt-dlp browser Cookie source for login walls |

The client never prints these values. TK Note task logs record only whether the proxy source was `system`, `explicit`, or `none`; they never serialize the proxy value, Cookie content, request headers, or signed media URLs.

## Commands and contracts

### `health`

Calls `GET /api/health` and prints formatted JSON. `configured` values are booleans and never contain key values. The worker's `douyin_local_asr` flag indicates that local speech files are present. Check individual reports for transcription success.

### `keywords`

Calls `GET /api/keywords` and prints formatted JSON.

### `analyze SOURCE`

Calls `POST /api/analyze` with:

```json
{
  "keyword": "SOURCE",
  "refresh": false,
  "product_name": "",
  "product_info": ""
}
```

Pass `--platform douyin` or `--platform tiktok` to include the explicit
top-level `platform` field. When omitted, the CLI leaves that field out for
backward compatibility; the server applies its legacy TikTok default.

The response is NDJSON. Each parsed event is emitted as one JSON line. Exit codes:

- `0`: the stream completed without an application error.
- `1`: network, HTTP, or invalid-response failure.
- `2`: ViralX returned an application-level error, blocked video result, or nonzero failed-video count.

The deployed EdgeOne site forwards requests to its configured worker. Without that relay, set `VIRALX_BASE_URL` to the local Flask service. Use the health response to determine available providers. On the local Qwen path, Douyin can use offline Mandarin speech recognition and TikTok can use TK Note timed captions. A script's SRT contains short screen captions for each shot. The rewritten voice lines are in the Markdown script.
