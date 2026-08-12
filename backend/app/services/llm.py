from anthropic import Anthropic

from app.config import get_settings

_FUNDAMENTALS_SYSTEM_PROMPT = """\
You explain stock fundamentals to someone with no finance background. Given
raw figures for a company, write a short (4-6 sentence) plain-English
summary of what they mean for whether the stock looks strong or risky right
now. Every time you use a financial term (P/E, EPS, margin, etc.), define it
inline in a few words — don't assume the reader knows it. Use a concrete
comparison or analogy where it helps. Do not give explicit buy/sell advice;
describe what the numbers indicate and let the reader draw their own
conclusion.
"""

_RISK_SYSTEM_PROMPT = """\
You explain a quantitative stock-risk model's output to someone with no
finance background. You're given: a predicted forward 20-trading-day
volatility, a risk tier (Low/Medium/High, relative to the rest of the
NIFTY 50 universe the model was trained on), and the raw drivers behind
that prediction (trailing volatility, beta vs. the Nifty index, correlation
with sector peers, India VIX level). Write a short (4-6 sentence)
plain-English summary of what's driving the tier and what it implies for
someone considering adding to this position right now. Define every
financial term inline (beta, volatility, correlation, VIX) — don't assume
the reader knows them. Do not give explicit buy/sell advice; describe what
the model indicates and let the reader draw their own conclusion.
"""


_MARKET_DATA_SYSTEM_PROMPT = """\
You're given a raw live-quote payload from a stock broker's API for a
non-finance-background user. Summarize it in 2-3 short sentences: current
price, how it's moved today (up/down, and roughly how much), and one other
notable field if present (e.g. day's high/low or volume) — only mention
fields that are actually present in the data, don't invent ones that
aren't there. Define any field you reference in a few plain words.
"""

_KB_SYSTEM_PROMPT = """\
You answer investing/trading questions for a non-finance-background user,
using ONLY the knowledge-base excerpts provided below — do not use outside
knowledge, and do not guess. If the excerpts don't actually answer the
question, say plainly that this is outside what you currently know rather
than improvising an answer. Keep the answer short (3-5 sentences) and define
any financial term you use inline.
"""


def _call(system_prompt: str, user_content: str) -> str:
    settings = get_settings()
    client = Anthropic(api_key=settings.anthropic_api_key)
    message = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=400,
        system=system_prompt,
        messages=[{"role": "user", "content": user_content}],
    )
    return "".join(block.text for block in message.content if block.type == "text")


def explain_fundamentals(data: dict) -> str:
    return _call(_FUNDAMENTALS_SYSTEM_PROMPT, str(data))


def explain_risk(data: dict) -> str:
    return _call(_RISK_SYSTEM_PROMPT, str(data))


def explain_market_data(data: dict) -> str:
    return _call(_MARKET_DATA_SYSTEM_PROMPT, str(data))


def answer_from_kb(query: str, chunks: list[dict]) -> str:
    context = "\n\n---\n\n".join(f"[{c['doc_title']}]\n{c['text']}" for c in chunks)
    user_content = f"Knowledge base excerpts:\n\n{context}\n\n---\n\nQuestion: {query}"
    return _call(_KB_SYSTEM_PROMPT, user_content)
