---
name: viralx
description: Call the ViralX web API from Codex to search Douyin or TikTok topics, collect video evidence, run shot analysis, and return reports. Use when the user asks to invoke ViralX or analyze a TikTok/Douyin video with ViralX; do not use for generic frontend work.
---

# ViralX

Use ViralX through its web API contract. A configured worker performs media collection and analysis. Check the hosted worker or a local ViralX runtime with `health` before starting.

## Route the request

- For a TikTok or Douyin URL, call `analyze` directly. RapidAPI discovery is not involved.
- Check `keyword_search_platforms` in health. Use `--platform douyin` to search original public Douyin posts with the exact phrase, or `--platform tiktok` to search TikTok. The website starts on Douyin. Omitting the CLI option keeps the legacy TikTok default. Only TikTok uses RapidAPI or translated keywords.
- Douyin uses public post verification and original media, TikTok uses TK Note. Both require shot evidence before synthesis. Do not treat unverified index links as completed analyses.
- Before `analyze`, check the configured service with `health`. A standalone Flask server can run at `VIRALX_BASE_URL=http://127.0.0.1:5001`. Use the local vision provider or configure `MODEL_PROVIDER`, `MODEL_API_KEY` and `MODEL_NAME`. Connect LibTV from `/settings` only when `libtv` is selected or wanted as an `auto` fallback.
- The hosted website may call an owner-operated ViralX Worker, but an Agent should use the configured Web API or run ViralX locally. Never send a LibTV token or local-management credential to a hosted endpoint.
- Use `health` before analysis when credential or service readiness is unknown.
- Use `keywords` only when the user asks for existing or suggested topics.

## Run the bundled client

Resolve paths relative to this `SKILL.md`, then run the script with Python 3:

```bash
python scripts/viralx.py health
python scripts/viralx.py keywords
python scripts/viralx.py analyze "腾讯元宝" --platform douyin
python scripts/viralx.py analyze "https://www.tiktok.com/@creator/video/123"
python scripts/viralx.py analyze "camping light" --min-likes 5000
```

The `analyze` command writes ViralX NDJSON events to stdout. Preserve `shot_provider`, `shot_status`, `shot_evidence_quality`, `shot_block_reason`, `fallback_chain`, evidence fields, and report content when summarizing. Treat `blocked` as a failed analysis even when TK Note collection succeeded; never invent a report.

Use `--output <path>` only when the user asks to save the NDJSON stream. Set `VIRALX_BASE_URL=http://127.0.0.1:5001` to call a local ViralX web server instead of production.

## Credentials and safety

- Read credentials from environment variables only. Never request that a user paste a key into chat when they can set it locally.
- Never pass secrets as CLI arguments, print request headers, or write credentials to output files.
- Direct URLs skip discovery. The local Qwen3-VL provider reads timestamped frames without a visitor model key. A separate optional local recognizer transcribes Douyin speech. Check the actual report for transcript availability before describing audio.
- For a keyword request check `configured.keyword_search` and `analysis_ready` before requesting any keys. Follow the public worker setup in `docs/public-discovery.md` for the optional local provider.
- EdgeOne relays analysis requests to a configured worker. Check the returned per-video status and evidence before claiming completion.

Read [references/runtime.md](references/runtime.md) only for credential mapping, output contracts, installation, or troubleshooting.
