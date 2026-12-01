from typing import Any, Literal, TypedDict

Route = Literal["kb", "web", "risk", "market", "research", "document", "chat"]


class AgentState(TypedDict, total=False):
    query: str
    # Prior turns as [{"role": "user"|"assistant", "text": ...}] — the client
    # holds the conversation, the server stays stateless.
    history: list[dict]
    # When true, answers are written to be spoken: no markdown, short sentences.
    voice: bool
    # {"media_type": ..., "data": <base64>, "name": ...} for a chart screenshot
    # or filing PDF attached to this turn.
    attachment: dict
    # {"symbol", "name"} of the instrument page the user asked from.
    focus: dict
    # The query rewritten by the router to stand alone (resolves "its",
    # "that one" against history); every downstream node answers this.
    standalone_query: str
    # Streaming mode: nodes leave their final LLM prompt in `narration` for the
    # /chat/stream endpoint to stream, instead of completing it themselves.
    stream: bool
    narration: Any
    ticker: str | None
    company: str | None
    exchange: str | None
    route: Route
    kb_results: list[dict]
    kb_in_scope: bool
    kb_answer: str
    web_results: list[dict]
    web_answer: str
    risk_output: dict
    market_data: dict
    research_output: dict
    document_answer: str
    chat_answer: str
    response: str
