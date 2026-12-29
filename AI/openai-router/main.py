from contextlib import asynccontextmanager
import os
import json
import logging

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from starlette.datastructures import UploadFile


LLAMA_SWAP_URL = os.getenv("LLAMA_SWAP_URL", "http://10.0.3.204:8080")
ORPHEUS_URL = os.getenv("ORPHEUS_URL", "http://orpheus_fastapi:5005")

ROUTES = {
    "chat_default": "llm-qwen35-9b",
    "chat_fast": "llm-qwen35-08b",
    "embed": "embed-nomic",
    "img_gen": "img-moss-gen",
    "img_edit": "img-moss-edit",
}

client: httpx.AsyncClient


@asynccontextmanager
async def lifespan(app: FastAPI):
    global client
    # Long read timeout so cold swaps on macOS unified memory don't 504
    client = httpx.AsyncClient(
        timeout=httpx.Timeout(300.0, connect=10.0, read=1200.0),
    )
    try:
        yield
    finally:
        await client.aclose()


logger = logging.getLogger("uvicorn.error")
app = FastAPI(title="Local AI Router", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/v1/models")
async def list_models():
    resp = await client.get(f"{LLAMA_SWAP_URL}/v1/models")
    resp.raise_for_status()
    return Response(content=resp.content, media_type="application/json")

@app.get("/v1/models/{model_id:path}")
async def get_model(model_id: str):
    resp = await client.get(f"{LLAMA_SWAP_URL}/v1/models")
    resp.raise_for_status()
    data = resp.json()
    for m in data.get("data", []):
        if m.get("id") == model_id:
            return m
    raise HTTPException(status_code=404, detail=f"Model '{model_id}' not found")

@app.post("/v1/chat/completions")
async def chat_completions(payload: dict):
    tier = payload.pop("x_route", None)
    if tier == "fast":
        payload["model"] = ROUTES["chat_fast"]
    else:
        payload.setdefault("model", ROUTES["chat_default"])

    if payload.get("stream"):
        async def stream_upstream():
            async with client.stream(
                "POST",
                f"{LLAMA_SWAP_URL}/v1/chat/completions",
                json=payload,
            ) as resp:
                resp.raise_for_status()
                async for chunk in resp.aiter_bytes():
                    yield chunk

        return StreamingResponse(stream_upstream(), media_type="text/event-stream")

    resp = await client.post(f"{LLAMA_SWAP_URL}/v1/chat/completions", json=payload)
    resp.raise_for_status()
    return Response(content=resp.content, media_type="application/json")


@app.post("/v1/embeddings")
async def embeddings(payload: dict):
    payload["model"] = ROUTES["embed"]
    resp = await client.post(f"{LLAMA_SWAP_URL}/v1/embeddings", json=payload)
    resp.raise_for_status()
    return Response(content=resp.content, media_type="application/json")


@app.post("/v1/images/generations")
async def image_generations(payload: dict):
    payload["model"] = ROUTES["img_gen"]
    resp = await client.post(f"{LLAMA_SWAP_URL}/v1/images/generations", json=payload)
    resp.raise_for_status()
    return proxy_response(resp)


@app.post("/v1/images/edits")
async def image_edits(request: Request):
    async with request.form() as form:
        images = form.getlist("image[]") + form.getlist("image")
        prompt = form.get("prompt")
        mask = form.get("mask")

        if not images or not all(
            isinstance(image, UploadFile) for image in images
        ):
            raise HTTPException(
                status_code=422,
                detail="Missing or invalid image upload",
            )

        if not isinstance(prompt, str) or not prompt.strip():
            raise HTTPException(
                status_code=422,
                detail="Missing or invalid prompt",
            )

        files = [
            (
                "image[]",
                (
                    image.filename or "input.png",
                    image.file,
                    image.content_type or "image/png",
                ),
            )
            for image in images
        ]

        if isinstance(mask, UploadFile):
            files.append(
                (
                    "mask",
                    (
                        mask.filename or "mask.png",
                        mask.file,
                        mask.content_type or "image/png",
                    ),
                )
            )

        extra_args = {
            "lora": [
                {
                    "path": "armV5-moss-edit-lora.safetensors",
                    "multiplier": 1.0,
                }
            ]
        }

        data = {
            "model": ROUTES["img_edit"],
            "prompt": (
                f"{prompt} "
                f"<sd_cpp_extra_args>"
                f"{json.dumps(extra_args)}"
                f"</sd_cpp_extra_args>"
            ),
        }

        for key in ("size", "n", "output_format", "output_compression"):
            value = form.get(key)
            if isinstance(value, str):
                data[key] = value

        try:
            resp = await client.post(
                f"{LLAMA_SWAP_URL}/v1/images/edits",
                data=data,
                files=files,
                timeout=httpx.Timeout(
                    300.0,
                    connect=10.0,
                    read=1200.0,
                ),
            )
        except httpx.ReadTimeout as exc:
            raise HTTPException(
                status_code=504,
                detail="Image editing timed out waiting for llama-swap.",
            ) from exc

        return proxy_response(resp)


@app.post("/v1/audio/speech")
async def audio_speech(payload: dict):
    text = payload.get("input")
    if not text:
        raise HTTPException(status_code=400, detail="input is required")

    req = {
        "model": payload.get("model", "orpheus"),
        "input": text,
        "voice": payload.get("voice", "tara"),
        "response_format": "wav",
    }
    resp = await client.post(f"{ORPHEUS_URL}/v1/audio/speech", json=req)
    resp.raise_for_status()
    return Response(content=resp.content, media_type="audio/wav")

def proxy_response(resp: httpx.Response) -> Response:
    if resp.is_error:
        logger.error(
            "Upstream error: %s %s returned %s: %s",
            resp.request.method,
            resp.request.url,
            resp.status_code,
            resp.text[:2000],
        )

    return Response(
        content=resp.content,
        status_code=resp.status_code,
        media_type=resp.headers.get(
            "content-type", "application/json"
        ),
    )
