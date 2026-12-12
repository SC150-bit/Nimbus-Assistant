"""FastAPI app: /chat, health probes, Prometheus metrics and the demo UI."""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

from . import config
from .agent import run_agent
from .llm import LLMError, build_llm
from .rag import Retriever

log = logging.getLogger("app")

REQUESTS = Counter("chat_requests_total", "Chat requests")
BLOCKS = Counter("guardrail_blocks_total", "Guardrail interventions", ["type"])
TOOLS = Counter("tool_calls_total", "Tool calls", ["tool"])
LLM_ERRORS = Counter("llm_errors_total", "Failed model calls")
LATENCY = Histogram("chat_latency_seconds", "End to end chat latency")

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.retriever = Retriever(config.DOCS_DIR)
    app.state.llm = build_llm()
    yield


app = FastAPI(title="Agentic RAG Platform", version="1.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=config.MAX_INPUT_CHARS)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz(request: Request):
    ready = hasattr(request.app.state, "retriever")
    return Response(status_code=200 if ready else 503, content="ready" if ready else "starting")


@app.get("/api/info")
def info(request: Request):
    live = request.app.state.llm.mode == "gemini"
    return {
        "mode": request.app.state.llm.mode,
        "model": config.LLM_MODEL if live else "offline mock",
        "chunks": len(request.app.state.retriever.chunks),
        "documents": len({c.source for c in request.app.state.retriever.chunks}),
        "grounding_threshold": config.GROUNDING_THRESHOLD,
    }


@app.post("/chat")
def chat(body: ChatRequest, request: Request):
    REQUESTS.inc()
    try:
        with LATENCY.time():
            result = run_agent(body.message, request.app.state.retriever, request.app.state.llm)
    except LLMError as exc:
        LLM_ERRORS.inc()
        log.warning("model call failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc))

    for step in result.trace:
        TOOLS.labels(step["tool"]).inc()
    if result.guardrails["injection_blocked"]:
        BLOCKS.labels("injection").inc()
    if result.guardrails["pii_redacted"]:
        BLOCKS.labels("pii").inc()
    if result.guardrails["ungrounded_blocked"]:
        BLOCKS.labels("ungrounded").inc()
    return result


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
