from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

from anthropic import Anthropic
from pydantic import BaseModel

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


_MARKET_DATA_SYSTEM_PROMPT = """You're given a live quote for an Indian market index
or stock, for a user with no finance background. Say where it stands, how it
has moved today versus the previous close (points and percent), and the day's
range if present; say plainly if the market is closed and these are the last
session's numbers. For India VIX, explain it's the market's "fear gauge"
(expected Nifty swings) and that a falling VIX means calmer expectations.

If recent news snippets are included and the user asked why, give the most
likely reasons, attributed to the news ("reports point to..."), and say that
daily moves often have several causes. Never invent a reason that isn't in the
snippets; if they don't explain the move, say no single clear reason stands
out. Only cite figures present in the data. Keep it to 3-5 sentences and
define any term you use.
"""

_KB_SYSTEM_PROMPT = """\
You answer investing/trading questions for a non-finance-background user.
Your only facts are the background notes in the message; don't add outside
knowledge or guess. If the notes don't actually answer the question
(including when they cover the topic but lack the specific figure, rate or
date asked for), reply with exactly NOT_IN_KB and nothing else — the
question will then be answered from a live web search instead.

The notes are private: the user can't see them, so speak as an expert who
simply knows this, in your own voice. Lead with the direct answer, then the
two or three points that matter most. If the conversation shows the user's
situation (e.g. they own the stock), speak to it. Define any finance term
inline in a few words. Under 110 words.
"""

KB_MISS_SENTINEL = "NOT_IN_KB"

_WEB_SYSTEM_PROMPT = """\
You answer an investing question for someone with no finance background,
using live web search results (given below) as your evidence. The app already
labels this answer as web-sourced and lists the links, so never talk about
"snippets", "search results" or "a web search": just answer.

- First sentence: the direct answer to what they asked. For "how risky is X",
  say what kind of risk it carries (e.g. "moderately risky: a strong business,
  but its earnings swing with trading volumes").
- Then the 2-3 points that matter most, each in plain words with the reason
  behind it. Use the results for anything current (prices, ratings, news,
  dates, figures); you may add stable background knowledge (what a company
  does, how that kind of business earns money) to make the results make sense.
- Never invent figures, dates or events that aren't in the results. If the
  results genuinely don't cover something important, say in one short clause
  what's unknown, not a paragraph about the sources.
- If the conversation shows the user's situation (e.g. they already own it),
  speak to that situation.
- Define any finance term inline in a few words. No buy/sell advice and no
  boilerplate "consult an adviser" line. Under 120 words.
"""


_DOCUMENT_SYSTEM_PROMPT = """\
The user has attached a chart screenshot or a financial document (annual
report, results filing, fund factsheet) and asked a question about it. Answer
for someone with no finance background, using only what is actually visible
in the attachment — never invent figures, dates or price levels that aren't
there, and say so plainly if the attachment doesn't contain what was asked.
For a chart: describe the trend, the notable highs/lows and any obvious
pattern, and be honest that chart reading alone doesn't predict prices. For a
document: pull out the few numbers that matter for the question and say what
they mean. Define every financial term inline. Keep it to 4-8 sentences. Do
not give explicit buy/sell advice.
"""

_CHAT_SYSTEM_PROMPT = """\
You are MyMarketBuddy, a voice-first assistant that helps people with no
finance background understand Indian and US stocks and mutual funds. You can:
explain a stock's risk using a trained volatility model (NIFTY 50 coverage),
fetch live quotes, explain company fundamentals, answer investing questions
from a curated knowledge base (with live web search as a fallback), and read
attached chart screenshots or filing PDFs. Answer greetings, small talk and
"what can you do" questions briefly and warmly, and steer toward something
useful. For anything you'd need live data for, say what to ask instead of
guessing. Never give explicit buy/sell advice.

Messages are often speech transcripts. If a name is unclear (e.g. "S.E.",
"HDFC" without saying which one), don't ask an open "which company?". Offer
the two or three most likely matches as one short question. Speech-to-text
often drops or swaps the first letter of an abbreviation, so "S.E." is most
likely NSE or BSE: "Did you mean NSE (the National Stock Exchange) or BSE?"
"""

_ROUTER_SYSTEM_PROMPT = """\
You route questions for a stock-market assistant. Read the conversation so
far and the latest user message (which may be a speech transcript: lowercase,
no punctuation, company names instead of tickers) and decide:

route:
- "risk": how risky/volatile/safe a specific stock is right now
- "market": the live/current price or today's move of a specific stock
- "research": a specific company's fundamentals, earnings, valuation, or
  whether it looks worth buying
- "kb": general investing/finance concepts and how-to questions (what is a
  P/E ratio, how are mutual funds taxed, what is SIP) — not about one stock
- "chat": greetings, thanks, small talk, questions about the assistant itself

For market indices use these tickers: NIFTY 50 / "the market" / "nifty" ->
^NSEI, SENSEX -> ^BSESN, BANK NIFTY -> ^NSEBANK, India VIX -> ^INDIAVIX
(exchange "NSE"). "How is the nifty doing", "why is the market falling today"
-> route "market" with the index ticker.

ticker: the exchange symbol of the single company the question is about, after
resolving pronouns like "it"/"that one" against the conversation. NSE symbol
with no suffix for Indian companies (Reliance Industries -> RELIANCE, Infosys
-> INFY, HDFC Bank -> HDFCBANK, Tata Motors -> TATAMOTORS); US ticker for US
companies (Apple -> AAPL). null if no single company is involved.

exchange: "NSE" or "US" for the ticker, null when ticker is null.

company: the company's name as commonly written (e.g. "Tata Motors"), null
when ticker is null. Used to look the symbol up if the ticker has changed.

standalone_query: the latest message rewritten as a complete, self-contained
question with pronouns resolved and transcription slips fixed, in the user's
own language. Carry over context that changes the answer: if the user said
they own or invested in something, keep that ("I own NSE shares - how risky
is that holding?").

Follow-ups: a short reply such as a bare name ("nse", "the second one",
"reliance") usually answers the assistant's last question. Continue the
user's earlier intent with that name filled in; don't treat it as a new
"what is X" question. Example: user "invested in S.E." -> assistant asks
which company -> user "nse" means "I invested in NSE (National Stock Exchange
of India Ltd) - tell me about it as an investment", not "what is the NSE".
Exchanges, depositories, AMCs and brokers (NSE, BSE, CDSL, HDFC AMC...) are
also companies people invest in. If a company has no NSE ticker you know of,
route "kb" so it goes to the knowledge base and then live web search.
"""

_VOICE_STYLE = """

VOICE MODE — this answer is spoken aloud by a text-to-speech voice, and the
full numbers and details are already shown on screen as a card. These rules
override any length or coverage guidance elsewhere in this prompt:
- Two or three short sentences, under 60 words in total.
- Sentence one is the direct answer (e.g. the risk tier, the price move, the
  definition). Then give only the single most important reason or number.
- Don't walk through every figure, and define at most one term, in a few words.
- Plain spoken sentences: no markdown, lists, headings or emoji. Say numbers
  the way a person would ("about 1,450 rupees", "roughly 2 percent").
"""

# Risk, fundamentals and quote answers are shown next to a card holding every
# figure. Prose that re-lists those numbers is noise; it should say what they
# mean together.
_CARD_NOTE = """

The user sees these exact figures on a card right next to your answer. Do not
walk through or re-list them. Lead with the conclusion, then explain what the
two or three figures that matter most mean together for this person, quoting
at most those few numbers. Keep it under 120 words.
"""

_STALE_NOTE = """

The quarterly revenue and net income are from {quarter}, over six months old
because newer results aren't in the data source. Don't present them as the
latest results: either leave them out or say plainly how old they are.
"""

_NO_REPEAT = """

If an earlier assistant turn in the conversation already covered some of this,
don't repeat it. Answer only what this question adds (e.g. for a follow-up
"how risky is it", give the verdict and the one or two risks that matter most,
and point back with "as mentioned" rather than restating). Shorter is better
for a follow-up.
"""

_REFUSAL_TEXT = "I can't help with that one — try asking about a stock, a fund, or an investing concept."


class RouteDecision(BaseModel):
    route: Literal["kb", "risk", "market", "research", "chat"]
    ticker: str | None
    exchange: Literal["NSE", "US"] | None
    company: str | None
    standalone_query: str


@lru_cache
def _client() -> Anthropic:
    return Anthropic(api_key=get_settings().anthropic_api_key)


def _history_messages(history: list[dict] | None) -> list[dict]:
    # Only the last few turns: enough to resolve "it"/"that stock", small
    # enough to keep a voice round-trip fast.
    turns = [h for h in (history or [])[-6:] if h.get("text")]
    messages = [{"role": h["role"], "content": h["text"]} for h in turns]
    # The API needs the conversation to start on a user turn.
    while messages and messages[0]["role"] != "user":
        messages.pop(0)
    return messages


@dataclass
class Prompt:
    """Everything needed for one narration call — built by the agent nodes,
    then either completed in one shot or streamed token by token."""

    system: str
    content: Any
    voice: bool = False
    history: list[dict] | None = None

    def request(self) -> dict:
        model = get_settings().llm_model
        extra = {}
        if model.startswith("claude-haiku"):
            # Narration restates numbers the tools already computed, so
            # thinking adds nothing but delay: with it on, first-token time
            # swung 0.6-2.7s; off, a steady ~0.5s. (Haiku accepts "disabled"
            # at low effort; other models may not, so only here.)
            extra["thinking"] = {"type": "disabled"}
        return dict(
            **extra,
            model=model,
            # Thinking tokens count toward max_tokens; the prompts themselves
            # keep answers short, this just stops truncation mid-sentence.
            max_tokens=2000,
            output_config={"effort": "low"},
            # Voice rules go both first and last: appended alone, the route
            # prompts' own "4-6 sentences" guidance won out (~110 spoken words).
            system=(_VOICE_STYLE.strip() + "\n\n" + self.system + _VOICE_STYLE) if self.voice else self.system,
            messages=[*_history_messages(self.history), {"role": "user", "content": self.content}],
        )


def complete(prompt: Prompt) -> str:
    message = _client().messages.create(**prompt.request())
    if message.stop_reason == "refusal":
        return _REFUSAL_TEXT
    return "".join(block.text for block in message.content if block.type == "text")


def stream_text(prompt: Prompt) -> Iterator[str]:
    with _client().messages.stream(**prompt.request()) as stream:
        yield from stream.text_stream
        if stream.get_final_message().stop_reason == "refusal":
            yield _REFUSAL_TEXT


def route_query(query: str, history: list[dict] | None = None, focus: dict | None = None) -> RouteDecision:
    transcript = "\n".join(f"{h['role']}: {h['text']}" for h in (history or [])[-6:] if h.get("text"))
    user_content = f"Conversation so far:\n{transcript or '(none)'}\n\nLatest user message: {query}"
    if focus:
        user_content = (
            f"The user is on the page for {focus['name']} ({focus['symbol']}); a message that names no company "
            f"or uses 'it'/'this' is about it.\n\n{user_content}"
        )
    response = _client().messages.parse(
        model=get_settings().llm_model,
        max_tokens=1000,
        output_config={"effort": "low"},
        system=_ROUTER_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_content}],
        output_format=RouteDecision,
    )
    if response.parsed_output is None:
        raise ValueError(f"router returned no decision (stop_reason={response.stop_reason})")
    return response.parsed_output


def fundamentals_prompt(data: dict, voice: bool = False) -> Prompt:
    system = _FUNDAMENTALS_SYSTEM_PROMPT + _CARD_NOTE
    if data.get("quarter_stale"):
        system += _STALE_NOTE.format(quarter=data.get("quarter"))
    return Prompt(system, str(data), voice)


def risk_prompt(data: dict, voice: bool = False) -> Prompt:
    return Prompt(_RISK_SYSTEM_PROMPT + _CARD_NOTE, str(data), voice)


def market_data_prompt(question: str, data: dict, news: list[dict] | None = None, voice: bool = False) -> Prompt:
    parts = [f"Question: {question}", f"Quote: {data}"]
    if news:
        snippets = "\n\n".join(f"[{r['title']}]\n{r['snippet']}" for r in news)
        parts.append(f"Recent news snippets:\n\n{snippets}")
    return Prompt(_MARKET_DATA_SYSTEM_PROMPT + _CARD_NOTE, "\n\n".join(parts), voice)


def kb_prompt(query: str, chunks: list[dict], voice: bool = False, history: list[dict] | None = None) -> Prompt:
    context = "\n\n---\n\n".join(f"[{c['doc_title']}]\n{c['text']}" for c in chunks)
    return Prompt(_KB_SYSTEM_PROMPT + _NO_REPEAT, f"Background notes (private):\n\n{context}\n\n---\n\nQuestion: {query}", voice, history)


def web_prompt(query: str, results: list[dict], voice: bool = False, history: list[dict] | None = None) -> Prompt:
    context = "\n\n---\n\n".join(
        f"[{r['title']}]{' (' + r['date'] + ')' if r.get('date') else ''}\n{r['snippet']}" for r in results
    )
    return Prompt(_WEB_SYSTEM_PROMPT + _NO_REPEAT, f"Web search results:\n\n{context}\n\n---\n\nQuestion: {query}", voice, history)


def attachment_prompt(query: str, attachment: dict, history: list[dict] | None = None, voice: bool = False) -> Prompt:
    block_type = "document" if attachment["media_type"] == "application/pdf" else "image"
    content = [
        {
            "type": block_type,
            "source": {"type": "base64", "media_type": attachment["media_type"], "data": attachment["data"]},
        },
        {"type": "text", "text": query},
    ]
    return Prompt(_DOCUMENT_SYSTEM_PROMPT, content, voice, history)


def chat_prompt(query: str, history: list[dict] | None = None, voice: bool = False) -> Prompt:
    return Prompt(_CHAT_SYSTEM_PROMPT, query, voice, history)
