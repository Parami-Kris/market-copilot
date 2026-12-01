"""Offline API tests: the agent graph and external providers are stubbed, so
these run without API keys or network. Live end-to-end checks are a separate,
manual step (they spend tokens and depend on market hours).
"""

import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.agent import nodes
from app.api import routes
from app.main import app
from app.services import voice
from app.services.llm import Prompt


class FakeAgent:
    def __init__(self, result):
        self.result = result
        self.received = None

    def invoke(self, state):
        self.received = state
        return {**state, **self.result}


@pytest.fixture
def client(monkeypatch):
    # Skip the startup price-data warmup (network) for unit tests.
    monkeypatch.setattr("app.main.refresh_features_table", lambda: None)
    return TestClient(app)


def use_agent(monkeypatch, result):
    agent = FakeAgent(result)
    monkeypatch.setattr(routes, "get_agent", lambda: agent)
    return agent


def test_chat_passes_history_and_voice(client, monkeypatch):
    agent = use_agent(monkeypatch, {"route": "chat", "response": "hi", "standalone_query": "hello"})
    res = client.post(
        "/chat",
        json={"query": " hello ", "voice": True, "history": [{"role": "user", "text": "earlier"}]},
    )
    assert res.status_code == 200
    assert res.json()["understood_as"] == "hello"
    assert agent.received["query"] == "hello"
    assert agent.received["voice"] is True
    assert agent.received["history"] == [{"role": "user", "text": "earlier"}]


def test_risk_data_is_json_safe(client, monkeypatch):
    use_agent(
        monkeypatch,
        {
            "route": "risk",
            "response": "Medium",
            "risk_output": {
                "ticker": "TCS",
                "risk_tier": "Medium",
                "predicted_fwd_vol_21d": np.float64(0.23),
                "beta_126d": float("nan"),
                "explanation": "Medium",
            },
        },
    )
    data = client.post("/chat", json={"query": "risk of tcs"}).json()["data"]
    assert data["predicted_fwd_vol_21d"] == pytest.approx(0.23)
    assert data["beta_126d"] is None
    assert "explanation" not in data


def test_error_output_returns_no_data(client, monkeypatch):
    use_agent(monkeypatch, {"route": "risk", "response": "Which stock?", "risk_output": {"error": "Which stock?"}})
    assert client.post("/chat", json={"query": "how risky"}).json()["data"] is None


def test_kb_sources_are_deduplicated(client, monkeypatch):
    hits = [
        {"source": "faq_ratios_glossary.md", "doc_title": "Glossary", "text": "a", "distance": 0.5},
        {"source": "faq_ratios_glossary.md", "doc_title": "Glossary", "text": "b", "distance": 0.6},
    ]
    use_agent(monkeypatch, {"route": "kb", "response": "x", "kb_results": hits})
    sources = client.post("/chat", json={"query": "pe"}).json()["sources"]
    assert sources == [{"title": "Glossary", "url": None, "slug": "faq_ratios_glossary"}]


def test_attachment_type_and_empty_query(client, monkeypatch):
    agent = use_agent(monkeypatch, {"route": "document", "response": "chart"})
    bad = client.post("/chat", json={"query": "x", "attachment": {"media_type": "text/html", "data": "aGk="}})
    assert bad.status_code == 415

    ok = client.post("/chat", json={"query": "", "attachment": {"media_type": "image/png", "data": "aGk="}})
    assert ok.status_code == 200
    assert agent.received["attachment"]["media_type"] == "image/png"
    assert agent.received["query"]  # a default question is filled in

    assert client.post("/chat", json={"query": "  "}).status_code == 422


def test_tts_unavailable_without_key(client, monkeypatch):
    monkeypatch.setattr(voice, "synthesize", lambda text: (_ for _ in ()).throw(voice.VoiceUnavailable("no key")))
    assert client.post("/voice/tts", json={"text": "hello"}).status_code == 503


def test_stt_rejects_empty_upload(client):
    res = client.post("/voice/stt", files={"audio": ("a.webm", b"", "audio/webm")})
    assert res.status_code == 422


def test_router_falls_back_to_keywords(monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("api down")

    monkeypatch.setattr(nodes, "route_query", boom)
    # A US ticker: outside the fast path, so it reaches the LLM router.
    state = nodes.router({"query": "what is the P/E of AAPL"})
    assert state["route"] == "research"
    assert state["ticker"] == "AAPL"


def test_router_sends_attachments_to_document():
    state = nodes.router({"query": "what is this", "attachment": {"media_type": "image/png", "data": ""}})
    assert state["route"] == "document"


def test_kb_miss_escalates_to_web(monkeypatch):
    monkeypatch.setattr(nodes, "query_kb", lambda q: [{"text": "t", "doc_title": "d", "source": "s", "distance": 0.4}])
    monkeypatch.setattr(nodes, "complete", lambda prompt: "NOT_IN_KB")
    state = nodes.kb_search({"query": "ltcg rate 2026", "standalone_query": "ltcg rate 2026"})
    assert state["kb_in_scope"] is False


def stream_events(res) -> list[tuple[str, dict]]:
    events = []
    for block in res.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def test_stream_sends_meta_then_deltas(client, monkeypatch):
    prompt = Prompt("system", "content")
    use_agent(monkeypatch, {"route": "chat", "response": "", "standalone_query": "hi", "narration": prompt})
    monkeypatch.setattr(routes.llm, "stream_text", lambda p: iter(["Hello ", "there."]))
    events = stream_events(client.post("/chat/stream", json={"query": "hi"}))
    assert [e for e, _ in events] == ["meta", "delta", "delta", "done"]
    assert events[0][1]["route"] == "chat"
    assert "".join(d["text"] for e, d in events if e == "delta") == "Hello there."


def test_stream_error_text_without_narration(client, monkeypatch):
    use_agent(monkeypatch, {"route": "risk", "response": "Which stock?", "risk_output": {"error": "Which stock?"}})
    events = stream_events(client.post("/chat/stream", json={"query": "how risky"}))
    assert events[1] == ("delta", {"text": "Which stock?"})


def test_stream_kb_miss_switches_to_web(client, monkeypatch):
    kb = Prompt("kb", "q")
    web = Prompt("web", "q")
    use_agent(monkeypatch, {"route": "kb", "response": "", "narration": kb, "kb_results": []})
    monkeypatch.setattr(
        routes.nodes,
        "web_search",
        lambda state: {**state, "route": "web", "narration": web, "web_results": [{"title": "t", "link": "u"}]},
    )
    replies = {"kb": ["NOT_", "IN_KB"], "web": ["From the web."]}
    monkeypatch.setattr(routes.llm, "stream_text", lambda p: (x for x in replies[p.system]))
    events = stream_events(client.post("/chat/stream", json={"query": "ltcg rate"}))
    assert events[0][1]["route"] == "web"
    assert events[0][1]["sources"] == [{"title": "t", "url": "u", "slug": None}]
    assert "".join(d["text"] for e, d in events if e == "delta") == "From the web."


def test_stream_kb_hit_keeps_sniffed_text(client, monkeypatch):
    use_agent(monkeypatch, {"route": "kb", "response": "", "narration": Prompt("kb", "q"), "kb_results": []})
    monkeypatch.setattr(routes.llm, "stream_text", lambda p: (x for x in ["A P/E ", "ratio is ", "price over earnings."]))
    events = stream_events(client.post("/chat/stream", json={"query": "pe"}))
    assert "".join(d["text"] for e, d in events if e == "delta") == "A P/E ratio is price over earnings."


def test_market_quote_for_index_with_news(monkeypatch):
    quote = {"symbol": "^NSEBANK", "name": "BANK NIFTY", "last": 64168.05, "change_pct": -0.96, "series": [1.0, 2.0]}
    monkeypatch.setattr(nodes, "instrument", lambda symbol: {**quote, "symbol": symbol})
    news = [{"title": "Banks slide", "snippet": "PSU banks fell", "link": "https://example.com"}]
    monkeypatch.setattr(nodes, "search_news", lambda q: news)
    seen = {}
    monkeypatch.setattr(nodes, "complete", lambda prompt: seen.setdefault("content", prompt.content) and "Down 1%.")

    state = nodes.market_data({"query": "why is bank nifty down", "ticker": "^NSEBANK"})
    out = state["market_data"]
    assert out["symbol"] == "^NSEBANK" and out["explanation"] == "Down 1%."
    assert "PSU banks fell" in seen["content"] and "series" not in seen["content"]
    assert state["web_results"] == news


def test_market_quote_without_ticker_asks_which():
    out = nodes.market_data({"query": "how is it doing"})["market_data"]
    assert "Which stock or index" in out["error"]
