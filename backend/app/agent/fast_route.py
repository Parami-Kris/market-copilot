"""Local routing for the common, unambiguous questions — "how risky is
reliance", "price of tcs", "what is a SIP", "hi" — so they skip the ~1.2s LLM
router call. Anything it isn't sure about (follow-ups with pronouns, two
companies, mixed intents, US stocks, open-ended questions) returns None and
goes to the LLM router as before. Precision over coverage: a wrong fast route
costs more than the second it saves.
"""

import re
from dataclasses import dataclass

from ml.universe import all_tickers

# Spoken and written names for the risk-model universe (ml/universe.py).
# Ambiguous stems are left out on purpose: "tata", "hdfc", "bajaj", "adani",
# "hero" each match several companies.
_ALIASES: dict[str, tuple[str, list[str]]] = {
    "TCS": ("Tata Consultancy Services", ["tata consultancy", "tata consultancy services"]),
    "INFY": ("Infosys", ["infosys"]),
    "HCLTECH": ("HCL Technologies", ["hcl", "hcl tech", "hcl technologies"]),
    "WIPRO": ("Wipro", ["wipro"]),
    "TECHM": ("Tech Mahindra", ["tech mahindra"]),
    "COFORGE": ("Coforge", ["coforge"]),
    "HDFCBANK": ("HDFC Bank", ["hdfc bank"]),
    "ICICIBANK": ("ICICI Bank", ["icici bank", "icici"]),
    "KOTAKBANK": ("Kotak Mahindra Bank", ["kotak", "kotak bank", "kotak mahindra bank"]),
    "AXISBANK": ("Axis Bank", ["axis bank"]),
    "SBIN": ("State Bank of India", ["sbi", "state bank", "state bank of india"]),
    "INDUSINDBK": ("IndusInd Bank", ["indusind", "indusind bank"]),
    "RELIANCE": ("Reliance Industries", ["reliance", "reliance industries"]),
    "ONGC": ("ONGC", ["oil and natural gas"]),
    "BPCL": ("Bharat Petroleum", ["bharat petroleum"]),
    "COALINDIA": ("Coal India", ["coal india"]),
    "MARUTI": ("Maruti Suzuki", ["maruti", "maruti suzuki"]),
    "TMPV": ("Tata Motors", ["tata motors", "tata motors passenger vehicles"]),
    "M&M": ("Mahindra & Mahindra", ["mahindra", "mahindra and mahindra", "m and m"]),
    "BAJAJ-AUTO": ("Bajaj Auto", ["bajaj auto"]),
    "EICHERMOT": ("Eicher Motors", ["eicher", "eicher motors", "iker motors", "icher motors", "aisha motors"]),
    "HEROMOTOCO": ("Hero MotoCorp", ["hero motocorp", "hero moto corp"]),
    "HINDUNILVR": ("Hindustan Unilever", ["hindustan unilever", "hul"]),
    "ITC": ("ITC", []),
    "NESTLEIND": ("Nestle India", ["nestle", "nestle india"]),
    "BRITANNIA": ("Britannia", ["britannia"]),
    "TATACONSUM": ("Tata Consumer Products", ["tata consumer", "tata consumer products"]),
    "SUNPHARMA": ("Sun Pharma", ["sun pharma", "sun pharmaceutical"]),
    "CIPLA": ("Cipla", ["cipla"]),
    "DRREDDY": ("Dr. Reddy's", ["dr reddy", "dr reddys", "doctor reddy", "doctor reddys"]),
    "DIVISLAB": ("Divi's Laboratories", ["divis", "divis lab", "divis labs", "divis laboratories"]),
    "APOLLOHOSP": ("Apollo Hospitals", ["apollo hospitals", "apollo hospital"]),
    "TATASTEEL": ("Tata Steel", ["tata steel"]),
    "JSWSTEEL": ("JSW Steel", ["jsw steel", "jsw"]),
    "HINDALCO": ("Hindalco", ["hindalco", "hindulco", "hindalko"]),
    "ULTRACEMCO": ("UltraTech Cement", ["ultratech", "ultratech cement", "ultra tech"]),
    "GRASIM": ("Grasim", ["grasim"]),
    "LT": ("Larsen & Toubro", ["larsen", "larsen and toubro", "l and t", "l&t"]),
    "BAJFINANCE": ("Bajaj Finance", ["bajaj finance"]),
    "BAJAJFINSV": ("Bajaj Finserv", ["bajaj finserv"]),
    "HDFCLIFE": ("HDFC Life", ["hdfc life"]),
    "SBILIFE": ("SBI Life", ["sbi life"]),
    "BHARTIARTL": ("Bharti Airtel", ["airtel", "bharti airtel"]),
    "POWERGRID": ("Power Grid", ["power grid", "powergrid"]),
    "NTPC": ("NTPC", []),
    "ASIANPAINT": ("Asian Paints", ["asian paints", "asian paint"]),
    "TITAN": ("Titan", ["titan"]),
    "ADANIENT": ("Adani Enterprises", ["adani enterprises"]),
    "ADANIPORTS": ("Adani Ports", ["adani ports"]),
    "UPL": ("UPL", []),
}

# Bare tickers matched as plain words; ones that are also everyday words or
# initials ("lt", "m&m") rely on the spoken aliases above instead.
assert set(_ALIASES) == set(all_tickers()), "fast_route aliases out of sync with ml/universe.py"

_TICKER_WORDS = {
    "tcs", "infy", "hcltech", "wipro", "techm", "hdfcbank", "icicibank", "kotakbank", "axisbank",
    "sbin", "indusindbk", "ongc", "bpcl", "coalindia", "tmpv", "eichermot", "heromotoco",
    "hindunilvr", "itc", "nestleind", "tataconsum", "sunpharma", "drreddy", "divislab",
    "apollohosp", "tatasteel", "jswsteel", "ultracemco", "bajfinance", "bajajfinsv", "hdfclife",
    "sbilife", "bhartiartl", "ntpc", "asianpaint", "adanient", "adaniports", "upl",
}

_RISK = ("risk", "risky", "volatil", "beta", "safe")
_MARKET = ("price", "quote", "trading at", "ltp", "how much is", "today")
_RESEARCH = (
    "fundamental", "earning", "result", "revenue", "profit", "p/e", "pe ratio", "valuation",
    "valued", "eps", "worth buying", "should i buy", "should i invest", "good investment",
    "analyst", "tell me about", "overvalued", "undervalued", "dividend", "debt",
)

# Follow-ups lean on the conversation; the LLM router resolves those.
_REFERENCES = re.compile(r"\b(it|its|it's|that|this|those|these|they|them|their|same|also|what about|how about)\b")

_GREETING = re.compile(
    r"^(hi|hello|hey|hii|namaste|good (morning|afternoon|evening)|thanks|thank you|ok|okay|"
    r"(hi |hello |hey )?(what can you do|who are you|what are you|help))( there)?$"
)

_DEFINITION = re.compile(
    r"^(what is|what are|whats|what's|what does|what do|explain|define|meaning of|how does|how do|"
    r"difference between|whats the difference between|what is the difference between)\b"
)
# Questions that read like definitions but want live or personal data.
_NOT_DEFINITION = re.compile(
    r"\b(today|now|current|latest|this week|this year|price|best|top|should i|my|nifty|sensex|"
    r"market doing|rate in|rate for|20\d\d)\b"
    # "what is the p/e of apple" is about a company the fast path doesn't
    # know, not a definition; "meaning of" is the one harmless "of".
    r"|\b(of|for)\b(?<!meaning of)"
)


# Indices: answered from the live quote ("how is the nifty doing", "why is
# bank nifty falling"). "nifty" alone means the NIFTY 50.
_INDEX_ALIASES: dict[str, tuple[str, list[str]]] = {
    "^NSEI": ("NIFTY 50", ["nifty", "nifty 50", "nifty fifty"]),
    "^BSESN": ("SENSEX", ["sensex"]),
    "^NSEBANK": ("BANK NIFTY", ["bank nifty", "banknifty", "nifty bank"]),
    "^INDIAVIX": ("INDIA VIX", ["india vix", "vix", "india vicks", "vicks"]),
}
_LIVE = re.compile(r"\b(today|now|doing|level|moving|why|falling|rising|up|down|price|trading|at|move|moved)\b")


@dataclass
class FastRoute:
    route: str
    ticker: str | None = None
    exchange: str | None = None
    company: str | None = None


def _normalize(text: str) -> str:
    # "reliance's" -> "reliance" (so the alias still matches), then the
    # remaining apostrophes go: "dr. reddy's" -> "dr reddys".
    text = re.sub(r"['’]s\b", "", text.lower()).replace("&", " and ").replace("'", "").replace("’", "")
    text = re.sub(r"[^a-z0-9/\-\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


_ALIAS_PATTERNS: list[tuple[re.Pattern, str]] = sorted(
    (
        (re.compile(rf"\b{re.escape(_normalize(alias))}\b"), ticker)
        for ticker, (_, aliases) in {**_ALIASES, **_INDEX_ALIASES}.items()
        for alias in [*aliases, *([ticker.lower()] if ticker.lower() in _TICKER_WORDS else [])]
    ),
    key=lambda p: -len(p[0].pattern),
)


def _companies(text: str) -> set[str]:
    # Longest alias first, blanking each match, so "sbi life" doesn't also
    # count as "sbi" and "tech mahindra" doesn't also count as "mahindra".
    found = set()
    for pattern, ticker in _ALIAS_PATTERNS:
        if pattern.search(text):
            found.add(ticker)
            text = pattern.sub(" ", text)
    return found


def _name(ticker: str) -> str:
    return (_INDEX_ALIASES.get(ticker) or _ALIASES[ticker])[0]


def _focus_ticker(focus: dict | None) -> str | None:
    if not focus:
        return None
    symbol = focus.get("symbol", "").upper()
    ticker = symbol if symbol in _INDEX_ALIASES else symbol.removesuffix(".NS")
    return ticker if ticker in _INDEX_ALIASES or ticker in _ALIASES else None


def fast_route(query: str, history: list[dict] | None = None, focus: dict | None = None) -> FastRoute | None:
    text = _normalize(query)
    if not text:
        return None

    if _GREETING.match(text):
        return FastRoute("chat")

    companies = _companies(text)
    focused = _focus_ticker(focus)
    # On an instrument page, "why is it falling?" is about that instrument;
    # elsewhere a pronoun leans on the conversation and needs the LLM.
    if not companies and focused and (_REFERENCES.search(text) or not _DEFINITION.match(text)):
        companies = {focused}
    elif history and _REFERENCES.search(text):
        return None

    if len(companies) > 1:
        return None
    if companies:
        ticker = companies.pop()
        if ticker in _INDEX_ALIASES:
            # Risk questions and "what is the nifty" aren't quote questions.
            if any(w in text for w in _RISK) or (_DEFINITION.match(text) and not _LIVE.search(text)):
                return None
            return FastRoute("market", ticker, "NSE", _name(ticker))
        intents = {
            route
            for route, words in (("risk", _RISK), ("market", _MARKET), ("research", _RESEARCH))
            if any(w in text for w in words)
        }
        if len(intents) != 1:
            return None
        return FastRoute(intents.pop(), ticker, "NSE", _name(ticker))

    if _DEFINITION.match(text) and not _NOT_DEFINITION.search(text) and not _REFERENCES.search(text):
        return FastRoute("kb")
    return None
