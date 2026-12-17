import logging
import os

from contextlib import asynccontextmanager

import httpx

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.datastructures import UploadFile


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger("image-router")


UPSTREAM_URL = os.environ["UPSTREAM_URL"].rstrip("/")
UPSTREAM_API_KEY = os.getenv("UPSTREAM_API_KEY", "")

GENERATION_MODEL = os.getenv(
    "GENERATION_MODEL",
    "z-image-turbo",
)

EDIT_MODEL = os.getenv(
    "EDIT_MODEL",
    "flux-2-klein",
)

REQUEST_TIMEOUT = float(
    os.getenv("REQUEST_TIMEOUT", "900")
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.client = httpx.AsyncClient(
        timeout=httpx.Timeout(
            REQUEST_TIMEOUT,
            connect=10.0,
        ),
        trust_env=False,
    )

    logger.info("Upstream: %s", UPSTREAM_URL)
    logger.info("Generation model: %s", GENERATION_MODEL)
    logger.info("Editing model: %s", EDIT_MODEL)

    yield

    await app.state.client.aclose()


app = FastAPI(
    title="Image Router",
    version="1.0.0",
    lifespan=lifespan,
)


def api_error(status_code: int, message: str):
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "message": message,
                "type": "image_router_error",
                "code": None,
            }
        },
    )


async def forward_request(
    request: Request,
    endpoint: str,
    model: str,
):
    client: httpx.AsyncClient = request.app.state.client

    url = f"{UPSTREAM_URL}{endpoint}"

    headers = {
        "Accept": request.headers.get(
            "accept",
            "application/json",
        ),
    }

    if UPSTREAM_API_KEY:
        headers["Authorization"] = (
            f"Bearer {UPSTREAM_API_KEY}"
        )

    content_type = request.headers.get(
        "content-type",
        "",
    ).lower()

    logger.info(
        "Routing %s to model %s",
        endpoint,
        model,
    )

    try:
        if content_type.startswith("application/json"):
            try:
                payload = await request.json()
            except ValueError:
                return api_error(400, "Invalid JSON request")

            if not isinstance(payload, dict):
                return api_error(
                    400,
                    "Expected a JSON object",
                )

            payload["model"] = model

            upstream_response = await client.post(
                url,
                json=payload,
                headers=headers,
                params=request.query_params.multi_items(),
            )

        elif content_type.startswith("multipart/form-data"):
            async with request.form(
                max_files=32,
                max_fields=128,
                max_part_size=16 * 1024 * 1024,
            ) as form:

                parts = []

                for key, value in form.multi_items():

                    if key == "model":
                        continue

                    if isinstance(value, UploadFile):
                        parts.append(
                            (
                                key,
                                (
                                    value.filename or "image",
                                    await value.read(),
                                    value.content_type
                                    or "application/octet-stream",
                                ),
                            )
                        )

                    else:
                        parts.append(
                            (key, (None, value))
                        )

                parts.append(
                    ("model", (None, model))
                )

                upstream_response = await client.post(
                    url,
                    files=parts,
                    headers=headers,
                    params=request.query_params.multi_items(),
                )

        else:
            return api_error(
                415,
                "Unsupported content type",
            )

        logger.info(
            "Model %s returned HTTP %s",
            model,
            upstream_response.status_code,
        )

        response_headers = {}

        for name in ("content-type", "retry-after"):
            if name in upstream_response.headers:
                response_headers[name] = (
                    upstream_response.headers[name]
                )

        return Response(
            content=upstream_response.content,
            status_code=upstream_response.status_code,
            headers=response_headers,
        )

    except httpx.TimeoutException:
        logger.error("Upstream request timed out")

        return api_error(
            504,
            "Image generation server timed out",
        )

    except httpx.RequestError as exc:
        logger.error("Upstream connection failed: %s", exc)

        return api_error(
            502,
            "Could not communicate with image generation server",
        )


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/v1/images/generations")
async def generate(request: Request):
    return await forward_request(
        request,
        "/v1/images/generations",
        GENERATION_MODEL,
    )


@app.post("/v1/images/edits")
async def edit(request: Request):
    return await forward_request(
        request,
        "/v1/images/edits",
        EDIT_MODEL,
    )
