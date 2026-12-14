"""Install the optional Windows inference runtime in the ignored project cache."""
import hashlib
from pathlib import Path
import platform
import zipfile

import requests

ROOT = Path(__file__).resolve().parents[1] / "cache" / "local-vision"
REPO = "https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/resolve/1cd86afb9a95c410a6038ab3b40d8b578c892266/"
RELEASE = "https://github.com/ggml-org/llama.cpp/releases/download/b13171/"
FILES = [
    ("llama-vulkan.zip", RELEASE + "llama-b13171-bin-win-vulkan-x64.zip",
     "71436f810fce3195ce5f90603184cc14da31f5401c60d1624ef8c723ff74a0cd"),
    ("model.gguf", REPO + "Qwen3VL-4B-Instruct-Q4_K_M.gguf",
     "66358cb18bb6b3b1b6675aa412c7a88ef01d228f481184d13668e5201c730a0a"),
    ("mmproj.gguf", REPO + "mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf",
     "30ba2c7dd3127a4561b6cba9d13d0f711c91bdb38742e2f56d73c8cb596bd06d"),
]


def verify(path, sha):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1024 ** 2), b""):
            digest.update(part)
    return digest.hexdigest() == sha


def install():
    if platform.system() != "Windows" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise SystemExit("This installer targets Windows x64 with Vulkan.")
    ROOT.mkdir(exist_ok=True, parents=True)
    for name, url, sha in FILES:
        path = ROOT / name
        if not path.exists() or not verify(path, sha):
            print("Downloading", name, flush=True)
            tmp = path.with_suffix(".part")
            offset = tmp.stat().st_size if tmp.is_file() else 0
            headers = {"Range": f"bytes={offset}-"} if offset else {}
            with requests.get(url, headers=headers, stream=True, timeout=(15, 60)) as response:
                if response.status_code == 416:
                    tmp.unlink(missing_ok=True)
                response.raise_for_status()
                with tmp.open("ab" if response.status_code == 206 else "wb") as out:
                    for chunk in response.iter_content(1024 ** 2):
                        out.write(chunk)
            if not verify(tmp, sha):
                tmp.unlink(missing_ok=True)
                raise ValueError(f"Invalid SHA-256 for {name}")
            tmp.replace(path)
        print("Verified", name)
    with zipfile.ZipFile(ROOT / "llama-vulkan.zip") as archive:
        for item in archive.infolist():
            name = Path(item.filename).name
            if name.endswith(".dll") or name in {"llama-cli.exe", "llama-mtmd-cli.exe"}:
                (ROOT / name).write_bytes(archive.read(item))


if __name__ == "__main__":
    install()
