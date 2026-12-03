"""Agent node implementations.

- router -> local fast path for common unambiguous questions (fast_route.py),
  else LLM intent classifier: picks the route, resolves the company to a
  ticker (works on lowercase speech transcripts and "what about its risk?"
  follow-ups), and rewrites the query to stand alone. Falls back to the
  keyword heuristic + regex ticker extraction if the LLM call fails.
- kb_search -> Chroma similarity search + grounded LLM answer over the RAG corpus;
  escalates to web_search (see graph.py) when retrieval confidence is low
- web_search -> SerpApi fallback + grounded LLM answer, only reached via that escalation
- risk_model -> trained risk-scoring model + LLM narration
- market_data -> live index/stock quote (Firstock, same feed as the app screens),
  plus news snippets when the user asks why it moved, + LLM narration
- research -> yfinance fundamentals/earnings lookup, explained in plain English
- document -> chart screenshot / filing PDF read directly by the vision model
- chat -> greetings, small talk, "what can you do"
"""

import logging
import re

from app.agent.fast_route import fast_route
from app.agent.state import AgentState
from app.ml.inference import load_meta, predict_risk, resolve_ticker
from app.rag.retrieve import is_in_scope, query_kb
from app.services.llm import (
    KB_MISS_SENTINEL,
    Prompt,
    attachment_prompt,
    chat_prompt,
    complete,
    fundamentals_prompt,
    kb_prompt,
    market_data_prompt,
    risk_prompt,
    route_query,
    web_prompt,
)
from app.services.market_research import extract_ticker, fetch_fundamentals, search_symbol
from app.services.quotes import instrument, to_yf_symbol
from app.services.web_search import search_news, search_web

log = logging.getLogger(__name__)

RISK_KEYWORDS = (
    "risk", "volatil", "beta", "correlation",
    "safe to add", "safe to buy", "safe buy", "safe investment",
)
MARKET_KEYWORDS = ("price", "quote", "ltp", "current value", "chart")
# "Why is it falling?" needs news, not just the quote.
_WANTS_REASON = re.compile(r"\b(why|reason|because|news|falling|rising|crash|rally|fell|rose|drop|jump)", re.IGNORECASE)

RESEARCH_KEYWORDS = (
    "earnings",
    "fundamentals",
    "p/e",
    "pe ratio",
    "eps",
    "revenue",
    "should i invest",
    "should i buy",
    "worth buying",
    "financials",
    "analyst rating",
)


def _keyword_route(query: str) -> str:
    query = query.lower()
    if any(kw in query for kw in RESEARCH_KEYWORDS):
        return "research"
    if any(kw in query for kw in RISK_KEYWORDS):
        return "risk"
    if any(kw in query for kw in MARKET_KEYWORDS):
        return "market"
    return "kb"


def router(state: AgentState) -> AgentState:
    query = state["query"]
    if state.get("attachment"):
        # Attachments always go to the vision path — the question is about
        # the file, whatever words it uses.
        return {**state, "route": "document", "standalone_query": query}

    focus = state.get("focus")
    fast = fast_route(query, state.get("history"), focus)
    if fast:
        return {
            **state,
            "route": fast.route,
            "ticker": fast.ticker,
            "exchange": fast.exchange,
            "company": fast.company,
            "standalone_query": query,
        }

    try:
        decision = route_query(query, state.get("history"), focus)
        route = decision.route
        ticker = decision.ticker.upper() if decision.ticker else None
        # Stock routes need a ticker, and the risk model only covers the
        # NIFTY 50. "How risky is NSE (the company)?" or "is it risky?" about
        # an unlisted name goes to the knowledge base / web search instead of
        # dead-ending in "which stock?".
        if route in ("risk", "market", "research") and not ticker:
            route = "kb"
        elif route == "risk" and not resolve_ticker(ticker):
            route = "kb"
        return {
            **state,
            "route": route,
            "ticker": ticker,
            "exchange": decision.exchange,
            "company": decision.company,
            "standalone_query": decision.standalone_query or query,
        }
    except Exception:
        log.exception("LLM router failed, falling back to keyword routing")
        return {
            **state,
            "route": _keyword_route(query),
            "ticker": extract_ticker(query),
            "exchange": None,
            "standalone_query": query,
        }


def _question(state: AgentState) -> str:
    return state.get("standalone_query") or state["query"]


def _narrate(state: AgentState, prompt: Prompt) -> tuple[str, dict]:
    # Streaming requests carry the prompt out to the endpoint, which streams
    # it token by token so speech can start on the first sentence; everything
    # else completes it here in one shot.
    if state.get("stream"):
        return "", {"narration": prompt}
    return complete(prompt), {}


def kb_search(state: AgentState) -> AgentState:
    # Also reached as a fallback from research/market_data when a company has
    # no market data, so the answer is a KB (or web) answer from here on.
    state = {**state, "route": "kb"}
    question = _question(state)
    hits = query_kb(question)
    if not is_in_scope(hits):
        return {**state, "kb_results": hits, "kb_in_scope": False}

    answer, extra = _narrate(state, kb_prompt(question, hits, state.get("voice", False), state.get("history")))
    # Retrieval distance only says the topic is nearby; the answerer is the
    # one that knows whether the excerpts actually contain the answer. (When
    # streaming, the endpoint sniffs the sentinel off the stream instead.)
    if answer.strip().startswith(KB_MISS_SENTINEL):
        return {**state, "kb_results": hits, "kb_in_scope": False}
    return {**state, **extra, "kb_results": hits, "kb_in_scope": True, "kb_answer": answer}


def web_search(state: AgentState) -> AgentState:
    # This is only ever reached as a kb_search escalation (see graph.py), so
    # overwrite route -> "web" here: the response actually came from a live
    # search, not the KB, and callers/the frontend route badge should reflect
    # that rather than showing the original "kb" classification.
    question = _question(state)
    results = search_web(question)
    if not results:
        return {**state, "route": "web", "web_results": []}

    answer, extra = _narrate(state, web_prompt(question, results, state.get("voice", False), state.get("history")))
    return {**state, **extra, "route": "web", "web_results": results, "web_answer": answer}


def risk_model(state: AgentState) -> AgentState:
    raw_ticker = state.get("ticker")
    if not raw_ticker:
        return {**state, "risk_output": {"error": "Which stock? I couldn't tell which company you meant."}}

    ticker = resolve_ticker(raw_ticker)
    if not ticker:
        return {
            **state,
            "risk_output": {
                "error": (
                    f"The risk model currently only covers NIFTY 50 stocks — "
                    f"{raw_ticker} isn't in that universe yet."
                )
            },
        }

    data = predict_risk(ticker)
    explanation, extra = _narrate(state, risk_prompt(data, state.get("voice", False)))
    thresholds = load_meta()["tier_thresholds"]
    return {**state, **extra, "risk_output": {**data, "tier_thresholds": thresholds, "explanation": explanation}}


def market_data(state: AgentState) -> AgentState:
    raw_ticker = state.get("ticker")
    if not raw_ticker:
        return {**state, "market_data": {"error": "Which stock or index? I couldn't tell which one you meant."}}

    # Same feed (Firstock, Yahoo fallback) the app's charts use, so the spoken numbers
    # match the screen. Bare non-universe tickers get an NSE try first.
    candidates = [to_yf_symbol(raw_ticker)]
    if "." not in raw_ticker and not candidates[0].startswith("^") and state.get("exchange") != "US":
        candidates.append(f"{raw_ticker.upper()}.NS")
    data = None
    for symbol in dict.fromkeys(candidates):
        try:
            data = instrument(symbol)
            break
        except Exception:
            log.info("no quote for %s", symbol)
    if data is None:
        name = state.get("company") or raw_ticker
        return {**state, "market_data": {"error": f"I couldn't get a live quote for {name}."}}

    question = _question(state)
    news = search_news(f"{data['name']} stock market") if _WANTS_REASON.search(question) else []
    brief = {k: v for k, v in data.items() if k != "series"}
    explanation, extra = _narrate(state, market_data_prompt(question, brief, news, state.get("voice", False)))
    return {**state, **extra, "web_results": news, "market_data": {**data, "explanation": explanation}}


def research(state: AgentState) -> AgentState:
    ticker = state.get("ticker")
    if not ticker:
        return {**state, "research_output": {"error": "Which company? I couldn't tell which one you meant."}}

    # yfinance needs the NSE suffix for Indian tickers (TCS -> TCS.NS) but
    # bare US tickers (AAPL, TSLA) resolve directly. Try the router's exchange
    # guess first, then the other one.
    candidates = [f"{ticker}.NS", ticker] if state.get("exchange") != "US" else [ticker, f"{ticker}.NS"]
    data = {}
    for candidate in candidates:
        data = fetch_fundamentals(candidate)
        if "error" not in data:
            break
    if "error" in data:
        # Symbols change (demergers, renames — TATAMOTORS became TMPV/TMCV in
        # 2025) and the router's knowledge can lag; look the name up live.
        found = search_symbol(state.get("company") or ticker, prefer_nse=state.get("exchange") != "US")
        if found:
            data = fetch_fundamentals(found)
    if "error" in data:
        name = state.get("company") or ticker
        return {**state, "research_output": {"error": f"I couldn't find market data for {name}."}}

    explanation, extra = _narrate(state, fundamentals_prompt(data, state.get("voice", False)))
    return {**state, **extra, "research_output": {**data, "explanation": explanation}}


def document(state: AgentState) -> AgentState:
    prompt = attachment_prompt(_question(state), state["attachment"], state.get("history"), state.get("voice", False))
    answer, extra = _narrate(state, prompt)
    return {**state, **extra, "document_answer": answer}


def chat(state: AgentState) -> AgentState:
    answer, extra = _narrate(state, chat_prompt(state["query"], state.get("history"), state.get("voice", False)))
    return {**state, **extra, "chat_answer": answer}


def respond(state: AgentState) -> AgentState:
    route = state.get("route")
    if route == "research":
        output = state.get("research_output", {})
        response = output.get("error") or output.get("explanation", "no explanation generated")
    elif route == "risk":
        output = state.get("risk_output", {})
        response = output.get("error") or output.get("explanation", "no explanation generated")
    elif route == "market":
        output = state.get("market_data", {})
        response = output.get("error") or output.get("explanation", "no explanation generated")
    elif route == "kb":
        response = state.get("kb_answer", "no answer generated")
    elif route == "web":
        response = state.get("web_answer") or "Couldn't find anything useful on the web for that either."
    elif route == "document":
        response = state.get("document_answer", "no answer generated")
    elif route == "chat":
        response = state.get("chat_answer", "no answer generated")
    else:
        response = f"[stub] routed to '{route}' — no downstream integrations wired up yet."
    return {**state, "response": response}
