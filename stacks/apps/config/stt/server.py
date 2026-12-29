"""Minimal OpenAI-compatible Parakeet Ultra STT server (GPU, single model)."""
import os
import subprocess
import threading
import time

import imageio_ffmpeg
import numpy as np
import torch
import uvicorn
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from transformers import AutoProcessor, GenerationConfig, ParakeetForTDT

from bodylimit import MaxBodySize

MODEL_ID = os.environ.get("STT_MODEL", "moondream/parakeet-ultra")
PROC_ID = os.environ.get("STT_PROCESSOR", "nvidia/parakeet-tdt-0.6b-v3")
API_KEY = os.environ.get("STT_API_KEY", "")
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
MAX_BYTES = 200 * 1024 * 1024
MAX_BODY_BYTES = MAX_BYTES + 1024 * 1024  # multipart boundaries and form fields
MAX_SECONDS = 3600

processor = AutoProcessor.from_pretrained(PROC_ID)
generation_config = GenerationConfig.from_pretrained(PROC_ID)
model = (
    ParakeetForTDT.from_pretrained(MODEL_ID, dtype=torch.float32)
    .to(DEVICE)
    .eval()
)
model.generation_config = generation_config
_ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
_lock = threading.Lock()
_loaded_at = time.time()

app = FastAPI(title="parakeet-ultra")


app.add_middleware(MaxBodySize, limit=MAX_BODY_BYTES)


def require_key(authorization: str | None = Header(default=None)) -> None:
    if API_KEY and authorization != f"Bearer {API_KEY}":
        raise HTTPException(status_code=401, detail="Invalid API key")


@app.get("/health")
def health() -> dict:
    vram = (
        torch.cuda.memory_allocated() // (1024 * 1024)
        if DEVICE == "cuda"
        else 0
    )
    return {
        "status": "ok",
        "model_loaded": True,
        "model": MODEL_ID,
        "device": DEVICE,
        "vram_mib": vram,
        "load_seconds": round(time.time() - _loaded_at, 1),
    }


@app.get("/v1/models")
def models(_: None = Depends(require_key)) -> dict:
    return {
        "object": "list",
        "data": [
            {
                "id": "parakeet-ultra",
                "object": "model",
                "created": 0,
                "owned_by": "local",
            }
        ],
    }


def _decode_audio(data: bytes) -> np.ndarray:
    proc = subprocess.run(
        [
            _ffmpeg,
            "-v",
            "error",
            "-i",
            "pipe:0",
            "-f",
            "f32le",
            "-ac",
            "1",
            "-ar",
            "16000",
            "pipe:1",
        ],
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout:
        detail = proc.stderr.decode(errors="replace").strip()[-200:]
        raise HTTPException(status_code=400, detail=f"could not decode audio: {detail}")
    audio = np.frombuffer(proc.stdout, dtype=np.float32)
    if audio.size == 0:
        raise HTTPException(status_code=400, detail="empty audio")
    if audio.size > 16000 * MAX_SECONDS:
        raise HTTPException(status_code=413, detail="audio too long")
    return audio


@app.post("/v1/audio/transcriptions")
async def transcribe(
    file: UploadFile = File(...),
    model_name: str = Form("parakeet-ultra", alias="model"),
    response_format: str = Form("json"),
    language: str | None = Form(None),
    _: None = Depends(require_key),
):
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty upload")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="upload too large")
    audio = _decode_audio(data)
    inputs = processor(audio, sampling_rate=16000, return_tensors="pt")
    inputs = {
        k: (v.to(DEVICE) if torch.is_tensor(v) else v) for k, v in inputs.items()
    }
    started = time.time()
    with _lock, torch.inference_mode():
        out = model.generate(**inputs)
    sequences = getattr(out, "sequences", out)
    text = processor.batch_decode(sequences, skip_special_tokens=True)[0]
    elapsed = round(time.time() - started, 2)
    if response_format == "text":
        return PlainTextResponse(text)
    if response_format in ("json", "verbose_json", ""):
        body = {"text": text}
        if response_format == "verbose_json":
            body.update(
                {
                    "task": "transcribe",
                    "language": language or "en",
                    "duration": round(audio.size / 16000.0, 2),
                    "inference_seconds": elapsed,
                }
            )
        return body
    raise HTTPException(status_code=400, detail="unsupported response_format")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8400)
