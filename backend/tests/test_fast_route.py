import pytest

from app.agent.fast_route import fast_route

HISTORY = [{"role": "user", "text": "how risky is reliance"}, {"role": "assistant", "text": "High."}]


@pytest.mark.parametrize(
    ("query", "route", "ticker"),
    [
        ("how risky is reliance right now", "risk", "RELIANCE"),
        ("is tcs safe", "risk", "TCS"),
        ("what is the price of tcs", "market", "TCS"),
        ("how is hdfc bank doing today", "market", "HDFCBANK"),
        ("tell me about infosys", "research", "INFY"),
        ("SBI Life earnings", "research", "SBILIFE"),
        ("tech mahindra volatility", "risk", "TECHM"),
        ("Dr. Reddy's share price", "market", "DRREDDY"),
        ("tata motors fundamentals", "research", "TMPV"),
        ("L&T risk", "risk", "LT"),
        ("what is a SIP", "kb", None),
        ("explain expense ratio", "kb", None),
        ("How is the BANK NIFTY doing today, and why?", "market", "^NSEBANK"),
        ("nifty today", "market", "^NSEI"),
        ("why is sensex falling", "market", "^BSESN"),
        ("india vix level", "market", "^INDIAVIX"),
        ("hi", "chat", None),
        ("What can you do?", "chat", None),
    ],
)
def test_fast_routes(query, route, ticker):
    fast = fast_route(query)
    assert fast is not None
    assert (fast.route, fast.ticker) == (route, ticker)


@pytest.mark.parametrize(
    "query",
    [
        "what about its price",  # follow-up: needs the conversation
        "compare tcs and infosys",  # two companies
        "is reliance risky and what is its price",  # two intents
        "reliance",  # no intent
        "how risky is apple",  # outside the NSE universe
        "how risky is tata",  # ambiguous name
        "what is the nifty 50",  # a definition, not a quote
        "how risky is the nifty",  # the risk model covers stocks, not indices
        "what is the ltcg rate in 2026",  # dated figure
        "should i start a sip",  # open-ended
    ],
)
def test_defers_to_llm(query):
    assert fast_route(query, HISTORY) is None


def test_focus_answers_unnamed_questions():
    focus = {"symbol": "RELIANCE.NS", "name": "Reliance Industries"}
    assert fast_route("why is it falling today?", HISTORY, focus).ticker == "RELIANCE"
    assert fast_route("how risky is it", None, focus).route == "risk"
    # A named company still wins over the page's own.
    assert fast_route("how risky is tcs", None, focus).ticker == "TCS"
    index = fast_route("why is it down", None, {"symbol": "^NSEBANK", "name": "BANK NIFTY"})
    assert (index.route, index.ticker) == ("market", "^NSEBANK")
