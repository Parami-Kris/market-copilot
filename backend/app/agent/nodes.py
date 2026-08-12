"""Agent node implementations.

Still stubs, replaced incrementally:
- router -> LLM-based intent classifier (currently keyword heuristic)
- web_search -> SerpApi fallback call
- market_data -> Firstock live quote/lookup

Wired for real:
- kb_search -> Chroma similarity search + grounded LLM answer over the RAG corpus
- risk_model -> trained risk-scoring model + LLM narration
- research -> yfinance fundamentals/earnings lookup, explained in plain English
"""

from app.agent.state import AgentState
from app.ml.inference import predict_risk, resolve_ticker
from app.rag.retrieve import is_in_scope, query_kb
from app.services.firstock_client import get_quote, to_firstock_symbol
from app.services.llm import answer_from_kb, explain_fundamentals, explain_market_data, explain_risk
from app.services.market_research import extract_ticker, fetch_fundamentals

RISK_KEYWORDS = (
    "risk", "volatil", "beta", "correlation",
    "safe to add", "safe to buy", "safe buy", "safe investment",
)
MARKET_KEYWORDS = ("price", "quote", "ltp", "current value", "chart")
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


def router(state: AgentState) -> AgentState:
    query = state["query"].lower()
    if any(kw in query for kw in RESEARCH_KEYWORDS):
        route = "research"
    elif any(kw in query for kw in RISK_KEYWORDS):
        route = "risk"
    elif any(kw in query for kw in MARKET_KEYWORDS):
        route = "market"
    else:
        # TODO: replace with a real KB-scope classifier; defaulting to KB-first,
        # web is the escalation path when KB confidence is low.
        route = "kb"
    return {**state, "route": route}


def kb_search(state: AgentState) -> AgentState:
    hits = query_kb(state["query"])
    if not is_in_scope(hits):
        # TODO: escalate to web_search once that node is wired (Week 2).
        return {**state, "kb_results": hits, "kb_in_scope": False}

    answer = answer_from_kb(state["query"], hits)
    return {**state, "kb_results": hits, "kb_in_scope": True, "kb_answer": answer}


def web_search(state: AgentState) -> AgentState:
    # TODO: call SerpApi and summarize results.
    return {**state, "web_results": []}


def risk_model(state: AgentState) -> AgentState:
    raw_ticker = extract_ticker(state["query"])
    if not raw_ticker:
        return {**state, "risk_output": {"error": "couldn't find a ticker in that question"}}

    ticker = resolve_ticker(raw_ticker)
    if not ticker:
        return {
            **state,
            "risk_output": {
                "error": (
                    f"the risk model currently only covers NIFTY 50 stocks — "
                    f"'{raw_ticker}' isn't in that universe yet"
                )
            },
        }

    data = predict_risk(ticker)
    explanation = explain_risk(data)
    return {**state, "risk_output": {**data, "explanation": explanation}}


def market_data(state: AgentState) -> AgentState:
    raw_ticker = extract_ticker(state["query"])
    if not raw_ticker:
        return {**state, "market_data": {"error": "couldn't find a ticker in that question"}}

    ticker = resolve_ticker(raw_ticker)
    if not ticker:
        return {
            **state,
            "market_data": {
                "error": (
                    f"live quotes currently only cover NIFTY 50 stocks — "
                    f"'{raw_ticker}' isn't in that universe yet"
                )
            },
        }

    quote = get_quote(to_firstock_symbol(ticker))
    if str(quote.get("status", "")).lower() != "success":
        return {**state, "market_data": {"error": quote.get("data") or "couldn't fetch a live quote right now"}}

    explanation = explain_market_data(quote)
    return {**state, "market_data": {"ticker": ticker, "raw": quote, "explanation": explanation}}


def research(state: AgentState) -> AgentState:
    ticker = extract_ticker(state["query"])
    if not ticker:
        return {**state, "research_output": {"error": "couldn't find a ticker in that question"}}

    data = fetch_fundamentals(ticker)
    if "error" in data:
        # yfinance needs the NSE suffix for Indian tickers (TCS -> TCS.NS)
        # but bare US tickers (AAPL, TSLA) resolve directly — try the bare
        # ticker first since it's unambiguous when it works, fall back to NSE.
        nse_data = fetch_fundamentals(f"{ticker}.NS")
        data = nse_data if "error" not in nse_data else data
    if "error" in data:
        return {**state, "research_output": data}

    explanation = explain_fundamentals(data)
    return {**state, "research_output": {**data, "explanation": explanation}}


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
        if state.get("kb_in_scope"):
            response = state.get("kb_answer", "no answer generated")
        else:
            # TODO: once web_search is wired, escalate here instead of this message.
            response = (
                "that's outside what's in the knowledge base right now — "
                "web-search escalation isn't wired up yet"
            )
    else:
        response = f"[stub] routed to '{route}' — no downstream integrations wired up yet."
    return {**state, "response": response}
