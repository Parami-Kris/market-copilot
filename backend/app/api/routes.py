import itertools
import json
import logging
import math
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.agent import nodes
from app.agent.graph import get_agent
from app.config import get_settings
from app.rag.ingest import KB_DIR
from app.services import llm, voice
from app.services.llm import KB_MISS_SENTINEL
from app.ml.inference import load_meta, predict_risk, resolve_ticker
from app.services import quotes
from app.services.market_research import fetch_fundamentals

log = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


class KbDocSummary(BaseModel):
    slug: str
    title: str


class KbDoc(KbDocSummary):
    content: str


def _doc_title(path) -> str:
    first_line = path.read_text(encoding="utf-8").splitlines()[0]
    return first_line.lstrip("#").strip() if first_line.startswith("#") else path.stem


@router.get("/kb/docs", response_model=list[KbDocSummary])
def list_kb_docs():
    return [KbDocSummary(slug=p.stem, title=_doc_title(p)) for p in sorted(KB_DIR.glob("*.md"))]


@router.get("/kb/docs/{slug}", response_model=KbDoc)
def get_kb_doc(slug: str):
    path = (KB_DIR / f"{slug}.md").resolve()
    if path.parent != KB_DIR.resolve() or not path.exists():
        raise HTTPException(status_code=404, detail="doc not found")
    return KbDoc(slug=slug, title=_doc_title(path), content=path.read_text(encoding="utf-8"))


def _market(fetch, *args):
    # Upstream market-data hiccups shouldn't surface as 500s with a stack trace.
    try:
        return fetch(*args)
    except (LookupError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        log.warning("market data failed: %s", exc)
        raise HTTPException(status_code=502, detail="market data unavailable") from exc


@router.get("/market/status")
def get_market_status():
    return quotes.market_status()


@router.get("/market/universe")
def get_universe():
    return quotes.universe()


@router.get("/market/indices")
def get_indices():
    return _market(quotes.index_quotes)


@router.get("/market/quotes")
def get_quotes(symbols: str = Query(..., description="comma-separated symbols")):
    wanted = [s for s in symbols.split(",") if s.strip()][:60]
    return _market(quotes.live_quotes, wanted)


@router.get("/market/movers")
def get_movers():
    return _market(quotes.stock_movers)


@router.get("/market/chart")
def get_chart(symbol: str, range: str = "1D"):  # noqa: A002 - matches the query param
    return _market(quotes.chart, symbol, range)


@router.get("/market/instrument")
def get_instrument(symbol: str):
    return _jsonable(_market(quotes.instrument, symbol))


@router.get("/stocks/risk")
def get_stock_risk(ticker: str):
    resolved = resolve_ticker(ticker.removesuffix(".NS"))
    if not resolved:
        raise HTTPException(status_code=404, detail="the risk model covers NIFTY 50 stocks only")
    data = predict_risk(resolved)
    return _jsonable({**data, "tier_thresholds": load_meta()["tier_thresholds"]})


@router.get("/stocks/fundamentals")
def get_stock_fundamentals(symbol: str):
    data = _market(lambda: _fundamentals_cached(quotes.to_yf_symbol(symbol)))
    if "error" in data:
        raise HTTPException(status_code=404, detail=data["error"])
    return _jsonable(data)


def _fundamentals_cached(yf_symbol: str) -> dict:
    return quotes.cached(("fundamentals", yf_symbol), 1800, lambda: fetch_fundamentals(yf_symbol))


ATTACHMENT_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif", "application/pdf"}
# Base64 inflates by ~4/3, so this is roughly a 15 MB file.
MAX_ATTACHMENT_B64 = 20_000_000


class HistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str


class Attachment(BaseModel):
    media_type: str
    data: str
    name: str = ""


class Focus(BaseModel):
    symbol: str
    name: str


class ChatRequest(BaseModel):
    query: str
    history: list[HistoryTurn] = []
    voice: bool = False
    attachment: Attachment | None = None
    # The instrument page the question was asked from, if any: questions that
    # name no company ("why is it falling?") are about this one.
    focus: Focus | None = None


class Source(BaseModel):
    title: str
    url: str | None = None
    slug: str | None = None


class ChatResponse(BaseModel):
    route: str
    response: str
    # The standalone question the router actually answered — lets the UI show
    # how a follow-up like "and its risk?" was understood.
    understood_as: str | None = None
    # Structured numbers behind the answer (risk drivers, fundamentals,
    # quote) so the UI can render them instead of re-parsing prose.
    data: dict[str, Any] | None = None
    sources: list[Source] = []


def _jsonable(value):
    # Model/yfinance outputs carry numpy scalars and NaNs that FastAPI's
    # encoder chokes on or turns into invalid JSON.
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _structured(result: dict) -> tuple[dict | None, list[Source]]:
    route = result["route"]
    if route in ("risk", "research", "market"):
        key = {"risk": "risk_output", "research": "research_output", "market": "market_data"}[route]
        output = result.get(key) or {}
        if "error" in output:
            return None, []
        news = [Source(title=r["title"], url=r["link"]) for r in result.get("web_results", [])[:5]]
        return _jsonable({k: v for k, v in output.items() if k != "explanation"}), news if route == "market" else []
    if route == "kb":
        # Only guides close to the best match: the rest were retrieved but
        # didn't inform the answer, and listing them reads as padding.
        hits = result.get("kb_results", [])
        best = min((h["distance"] for h in hits), default=0)
        seen, sources = set(), []
        for hit in hits:
            if hit["distance"] <= best + 0.15 and len(sources) < 2 and hit["source"] not in seen:
                seen.add(hit["source"])
                sources.append(Source(title=hit["doc_title"], slug=Path(hit["source"]).stem))
        return None, sources
    if route == "web":
        return None, [Source(title=r["title"], url=r["link"]) for r in result.get("web_results", [])[:5]]
    return None, []


def _initial_state(request: ChatRequest) -> dict[str, Any]:
    state: dict[str, Any] = {
        "query": request.query.strip(),
        "history": [turn.model_dump() for turn in request.history],
        "voice": request.voice,
    }
    if request.focus:
        state["focus"] = request.focus.model_dump()
    if request.attachment:
        if request.attachment.media_type not in ATTACHMENT_TYPES:
            raise HTTPException(status_code=415, detail="attach a PNG/JPEG/WebP/GIF image or a PDF")
        if len(request.attachment.data) > MAX_ATTACHMENT_B64:
            raise HTTPException(status_code=413, detail="attachment too large (max ~15 MB)")
        state["attachment"] = request.attachment.model_dump()
    if not state["query"]:
        if not request.attachment:
            raise HTTPException(status_code=422, detail="empty query")
        state["query"] = "What does this show? Explain the key points."
    return state


@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    result = get_agent().invoke(_initial_state(request))
    data, sources = _structured(result)
    return ChatResponse(
        route=result["route"],
        response=result["response"],
        understood_as=result.get("standalone_query"),
        data=data,
        sources=sources,
    )


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload)}\n\n"


def _sniff_kb_miss(pieces: Iterator[str]) -> tuple[bool, str]:
    # Read just enough of the KB answer to tell whether it opens with the
    # NOT_IN_KB sentinel, without holding back a real answer any longer.
    head = ""
    for piece in pieces:
        head += piece
        stripped = head.lstrip()
        if len(stripped) >= len(KB_MISS_SENTINEL) or not KB_MISS_SENTINEL.startswith(stripped):
            break
    return head.lstrip().startswith(KB_MISS_SENTINEL), head


@router.post("/chat/stream")
def chat_stream(request: ChatRequest):
    """Same agent as /chat, but the final answer streams as server-sent events:
    `meta` (route, data cards, sources) as soon as the tools have run, then
    `delta` text chunks, then `done`. Lets the client start speaking on the
    first sentence instead of waiting for the whole answer."""
    state = {**_initial_state(request), "stream": True}

    def events() -> Iterator[str]:
        started = time.perf_counter()
        try:
            result = get_agent().invoke(state)
            prompt = result.get("narration")
            pieces = llm.stream_text(prompt) if prompt else iter([result["response"]])

            if prompt and result["route"] == "kb":
                missed, head = _sniff_kb_miss(pieces)
                if missed:
                    pieces.close()
                    result = nodes.web_search({**result, "narration": None})
                    prompt = result.get("narration")
                    pieces = llm.stream_text(prompt) if prompt else iter([nodes.respond(result)["response"]])
                else:
                    pieces = itertools.chain([head], pieces)

            data, sources = _structured(result)
            yield _sse(
                "meta",
                {
                    "route": result["route"],
                    "understood_as": result.get("standalone_query"),
                    "data": data,
                    "sources": [s.model_dump() for s in sources],
                    "prepared_ms": round((time.perf_counter() - started) * 1000),
                },
            )
            for piece in pieces:
                if piece:
                    yield _sse("delta", {"text": piece})
            yield _sse("done", {"total_ms": round((time.perf_counter() - started) * 1000)})
        except Exception:
            log.exception("streamed chat failed")
            yield _sse("error", {"detail": "Something went wrong answering that — please try again."})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class VoiceConfig(BaseModel):
    stt: bool
    # "server" = /voice/tts returns audio; "browser" = use speechSynthesis.
    tts: Literal["server", "browser"]


class TranscriptResponse(BaseModel):
    text: str


class TtsRequest(BaseModel):
    text: str


@router.get("/voice/config", response_model=VoiceConfig)
def voice_config():
    return VoiceConfig(stt=bool(get_settings().groq_api_key), tts="server" if voice.tts_available() else "browser")


@router.post("/voice/stt", response_model=TranscriptResponse)
async def speech_to_text(audio: UploadFile = File(...)):
    payload = await audio.read()
    if not payload:
        raise HTTPException(status_code=422, detail="empty recording")
    if len(payload) > 25_000_000:
        raise HTTPException(status_code=413, detail="recording too long")
    try:
        text = await run_in_threadpool(
            voice.transcribe, payload, audio.filename or "speech.webm", audio.content_type or "audio/webm"
        )
    except voice.VoiceUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="speech-to-text provider failed") from exc
    return TranscriptResponse(text=text)


@router.post("/voice/tts")
def text_to_speech(request: TtsRequest):
    text = request.text.strip()[:2500]
    if not text:
        raise HTTPException(status_code=422, detail="empty text")
    try:
        audio = voice.synthesize(text)
    except voice.VoiceUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="text-to-speech provider failed") from exc
    return Response(content=audio, media_type="audio/mpeg")


@router.get("/voice/tts/stream")
def text_to_speech_stream(text: str = Query(..., min_length=1, max_length=1000)):
    # GET so the browser can point an <audio> element straight at it and
    # start playing while bytes are still arriving — one call per sentence.
    try:
        chunks = voice.open_speech_stream(text.strip())
    except voice.VoiceUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        log.warning("%s", exc)
        raise HTTPException(status_code=502, detail="text-to-speech provider failed") from exc
    return StreamingResponse(chunks, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
