"""Optional offline Douyin ASR. The owner supplies the runtime and weights."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def runtime():
    configured = os.getenv("VIRALX_LOCAL_ASR_DIR", "")
    if not configured or os.getenv("VIRALX_RUNTIME") == "edgeone":
        return None
    folder = Path(configured)
    model = folder / "model"
    try:
        python = Path((folder / "python.txt").read_text(encoding="utf-8-sig").strip())
        if python.is_absolute() and python.is_file() and all(
                (model / item).is_file() for item in ("model.bin", "config.json", "tokenizer.json")):
            return python, model.resolve()
    except (ValueError, OSError):
        pass
    return None


def _simplify(text):
    # Whisper can alternate between traditional and simplified Chinese.
    if sys.platform == "win32":
        import ctypes
        target = ctypes.create_unicode_buffer(len(text) * 2 + 2)
        if ctypes.windll.kernel32.LCMapStringW(0x0804, 0x02000000, text, -1, target, len(target)):
            return target.value
    return text


def _phrases(segments):
    """Split a long ASR segment at actual word pauses, not equal time slices."""
    out = []
    for segment in segments:
        if segment.avg_logprob < -1 or segment.no_speech_prob > .8 or segment.compression_ratio > 2.5:
            continue
        group = []
        for word in segment.words or ():
            if group and (word.start - group[-1].end > .65 or
                          word.start - group[0].start >= 5 or
                          re.search(r"[，。？！,!?；;]$", group[-1].word)):
                out.append(group)
                group = []
            group.append(word)
        if group:
            out.append(group)
    for group in out:
        if sum(w.probability for w in group) / len(group) < .32:
            continue
        text = _simplify("".join(w.word for w in group).strip())
        if text and group[0].start < group[-1].end:
            yield [round(group[0].start, 3), round(group[-1].end, 3), text]


def _recognize(model_dir, path, output):
    from faster_whisper import WhisperModel
    model = WhisperModel(model_dir, device="cpu", compute_type="int8", cpu_threads=6,
                         local_files_only=True)
    segments, _ = model.transcribe(path, language="zh", vad_filter=True, beam_size=3,
                                  word_timestamps=True, condition_on_previous_text=False,
                                  initial_prompt="以下是普通话讲解，使用简体中文。")
    Path(output).write_text(json.dumps(list(_phrases(segments)), ensure_ascii=False), encoding="utf-8")


def _checked(rows, duration):
    if not isinstance(rows, list):
        return []
    result = []
    for entry in rows[:800]:
        if not isinstance(entry, list) or len(entry) != 3 or not isinstance(entry[2], str):
            continue
        a, b, text = entry
        if not all(isinstance(t, (int, float)) and math.isfinite(t) for t in (a, b)):
            continue
        text = re.sub(r"[\[\]#<>*|_\x00-\x1f]", " ", text[:200]).strip()
        if 0 <= a < duration and a < b <= duration + .5 and re.search(r"\w", text):
            result.append((a, min(duration, b), text))
    return sorted(result)


def transcribe(video, duration, source_hash):
    """Never reuse another post's transcript, including after a forced refresh."""
    config = runtime()
    if not config or not (0 < duration <= 180) or not Path(video).is_file():
        return [], "unavailable"
    python, model = config
    video = Path(video).resolve()
    cache = video.parent / "viralx-evidence" / "douyin-speech.json"
    key = None
    if video.name == "source.mp4" and re.fullmatch("[0-9a-f]{64}", source_hash or ""):
        try:
            key = f"v1:{source_hash}:{(model / 'model.bin').stat().st_mtime_ns}"
            if cache.stat().st_size < 1_000_000:
                payload = json.loads(cache.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and payload.get("key") == key:
                    speech = _checked(payload.get("rows"), duration)
                    if speech:
                        return speech, "completed"
        except (OSError, ValueError):
            pass
    try:
        with tempfile.TemporaryDirectory(prefix="viralx-asr-") as tmp:
            output = Path(tmp) / "words.json"
            subprocess.run([str(python), "-I", str(Path(__file__).resolve()), str(model),
                            str(video), str(output)], check=True, timeout=105, cwd=tmp,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            speech = _checked(json.loads(output.read_text(encoding="utf-8")), duration)
    except (OSError, ValueError, subprocess.SubprocessError):
        return [], "error"
    if speech and key:
        try:
            cache.parent.mkdir(exist_ok=True)
            with tempfile.NamedTemporaryFile("w", dir=cache.parent, encoding="utf-8", delete=False) as f:
                json.dump({"key": key, "rows": speech}, f, ensure_ascii=False)
            Path(f.name).replace(cache)
        except OSError:
            pass
    return speech, "completed" if speech else "no_speech"


if __name__ == "__main__":
    _recognize(*sys.argv[1:])
