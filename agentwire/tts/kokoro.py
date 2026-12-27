"""The Kokoro voice model: download, check, load, synthesize. CPU only."""

from __future__ import annotations

import hashlib
import io
import urllib.request
import wave
from pathlib import Path

VOICES = (
    "af_heart", "af_bella", "af_nicole", "af_sky", "af_sarah", "af_alloy", "af_aoede",
    "af_jessica", "af_kore", "af_nova", "af_river",
    "am_adam", "am_michael", "am_echo", "am_eric", "am_liam", "am_onyx", "am_puck",
    "bf_emma", "bf_isabella", "bm_george", "bm_lewis",
)
DEFAULT_VOICE = VOICES[0]

_RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
#: Release assets can be replaced, so each download is checked against its digest.
_MODEL = ("kokoro-v1.0.fp16.onnx", "c1610a859f3bdea01107e73e50100685af38fff88f5cd8e5c56df109ec880204")
_VOICE_DATA = ("voices-v1.0.bin", "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d")


def _fetch(name: str, sha256: str) -> Path:
    """Cached path of a model file, downloaded on first use (about 200 MB in all)."""
    destination = Path.home() / ".cache" / "kokoro_onnx" / name
    if destination.exists():
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    part = destination.with_name(name + ".part")
    digest = hashlib.sha256()
    print(f"Downloading {name}...", flush=True)
    try:
        with urllib.request.urlopen(f"{_RELEASE}/{name}", timeout=60) as response, part.open("wb") as f:
            while chunk := response.read(1 << 20):
                digest.update(chunk)
                f.write(chunk)
        if digest.hexdigest() != sha256:
            raise RuntimeError(f"{name} does not match its expected SHA-256; discarded")
        part.replace(destination)
    finally:
        part.unlink(missing_ok=True)
    return destination


class Kokoro:
    def __init__(self) -> None:
        from kokoro_onnx import Kokoro as Model

        self._model = Model(str(_fetch(*_MODEL)), str(_fetch(*_VOICE_DATA)))

    def wav(self, text: str, voice: str | None = None) -> bytes:
        """16-bit mono WAV of *text*. An unknown voice falls back to the default."""
        import numpy as np

        samples, rate = self._model.create(
            text=text, voice=voice if voice in VOICES else DEFAULT_VOICE, speed=1.0, lang="en-us",
        )
        pcm = (np.asarray(samples, dtype=np.float32).squeeze() * 32767).clip(-32768, 32767)
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(rate)
            f.writeframes(pcm.astype(np.int16).tobytes())
        return buffer.getvalue()
