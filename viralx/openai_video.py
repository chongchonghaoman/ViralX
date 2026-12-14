"""OpenAI-hosted video input. Only the official endpoint can receive this upload."""

from __future__ import annotations

import re
from pathlib import Path

import requests


ROOT = "https://api.openai.com/v1"


def supports_video(base_url: str, model: str) -> bool:
    return base_url.rstrip("/") == ROOT and model == "gpt-6.3-astra"


def analyze(path: Path, prompt: str, key: str, model: str, audit: dict) -> str:
    """Keep media IDs private, delete the remote file even on inference failure."""
    headers = {"Authorization": f"Bearer {key}"}
    attempts = audit["transport_attempts"] = []
    file_id = ""
    stage = "upload"
    audit.update(transport="openai-video-read", status="running")

    def check(response):
        attempts.append({"stage": stage, "status_code": response.status_code})
        response.raise_for_status()
        return response.json()

    try:
        with path.open("rb") as media:
            uploaded = check(requests.post(
                f"{ROOT}/files", headers=headers, data={"purpose": "user_data"},
                files={"file": ("reference.mp4", media, "video/mp4")}, timeout=(15, 180),
                allow_redirects=False,
            ))
        candidate = str(uploaded.get("id", ""))
        if not re.fullmatch(r"file[-_][a-zA-Z0-9_-]+", candidate):
            raise ValueError("missing file id")
        file_id = candidate
        stage = "responses"
        response = check(requests.post(
            f"{ROOT}/responses", headers=headers, timeout=(15, 600), allow_redirects=False,
            json={
                "model": model,
                "store": False,
                "tools": [{"type": "video_read", "execution": "server"}],
                "input": [{"role": "user", "content": [
                    {"type": "input_video_reference", "file_id": file_id, "execution": "server"},
                    {"type": "input_text", "text": prompt},
                ]}],
            },
        ))
        text = "\n".join(
            part["text"] for item in response.get("output", []) if item.get("type") == "message"
            for part in item.get("content", []) if part.get("type") == "output_text"
        ).strip()
        if not text or response.get("status", "completed") != "completed":
            raise ValueError("missing or incomplete output")
        audit["status"] = "completed"
        return text
    except (requests.RequestException, ValueError, AttributeError, TypeError, KeyError) as exc:
        audit["status"] = "error"
        status = getattr(getattr(exc, "response", None), "status_code", None)
        kind = f"HTTP {status}" if status else type(exc).__name__
        return f"OpenAI 分析失败：{stage} ({kind})"
    finally:
        if file_id:
            audit["remote_file_cleanup"] = "unconfirmed"
            try:
                deleted = requests.delete(f"{ROOT}/files/{file_id}", headers=headers, timeout=(10, 25),
                                          allow_redirects=False)
                if deleted.status_code == 200 and deleted.json().get("deleted") is True:
                    audit["remote_file_cleanup"] = "deleted"
            except (requests.RequestException, ValueError, AttributeError):
                pass
