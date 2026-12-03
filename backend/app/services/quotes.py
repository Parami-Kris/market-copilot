"""Market data for the app's market screens and the voice answers.

Primary feed: Firstock (live NSE/BSE quotes and OHLC history), reachable only
from the whitelisted static IP of the Compute Engine VM. If Firstock can't be
reached (not configured, IP not whitelisted, outage) every function falls
back to Yahoo Finance via yfinance, which runs about a minute behind. Every
payload says which feed it came from (`source`).

Yahoo is still the only source for the slow-moving profile (market cap, P/E,
dividend yield, sector), which Firstock doesn't provide.

Every function is cached for a few seconds: the frontend polls, and one
upstream request per cache window serves every open tab.
"""

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, time as dtime
from typing import Any, TypeVar
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from app.services import firstock_client as fs
from ml.universe import TICKER_TO_SECTOR

log = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")

INDICES: dict[str, str] = {
    "^NSEI": "NIFTY 50",
    "^BSESN": "SENSEX",
    "^NSEBANK": "BANK NIFTY",
    "^INDIAVIX": "INDIA VIX",
}

# What people (and the LLM router) call the indices -> Yahoo symbol.
INDEX_ALIASES: dict[str, str] = {
    "NIFTY": "^NSEI", "NIFTY50": "^NSEI", "NIFTYFIFTY": "^NSEI", "NSEI": "^NSEI",
    "SENSEX": "^BSESN", "BSESN": "^BSESN",
    "BANKNIFTY": "^NSEBANK", "NIFTYBANK": "^NSEBANK", "NSEBANK": "^NSEBANK",
    "INDIAVIX": "^INDIAVIX", "VIX": "^INDIAVIX",
}

# ticker -> display name for the stock universe (same 50 the risk model covers).
STOCK_NAMES: dict[str, str] = {
    "TCS": "Tata Consultancy Services", "INFY": "Infosys", "HCLTECH": "HCL Technologies",
    "WIPRO": "Wipro", "TECHM": "Tech Mahindra", "COFORGE": "Coforge", "HDFCBANK": "HDFC Bank",
    "ICICIBANK": "ICICI Bank", "KOTAKBANK": "Kotak Mahindra Bank", "AXISBANK": "Axis Bank",
    "SBIN": "State Bank of India", "INDUSINDBK": "IndusInd Bank", "RELIANCE": "Reliance Industries",
    "ONGC": "ONGC", "BPCL": "Bharat Petroleum", "COALINDIA": "Coal India", "MARUTI": "Maruti Suzuki",
    "TMPV": "Tata Motors", "M&M": "Mahindra & Mahindra", "BAJAJ-AUTO": "Bajaj Auto",
    "EICHERMOT": "Eicher Motors", "HEROMOTOCO": "Hero MotoCorp", "HINDUNILVR": "Hindustan Unilever",
    "ITC": "ITC", "NESTLEIND": "Nestle India", "BRITANNIA": "Britannia",
    "TATACONSUM": "Tata Consumer Products", "SUNPHARMA": "Sun Pharma", "CIPLA": "Cipla",
    "DRREDDY": "Dr. Reddy's", "DIVISLAB": "Divi's Laboratories", "APOLLOHOSP": "Apollo Hospitals",
    "TATASTEEL": "Tata Steel", "JSWSTEEL": "JSW Steel", "HINDALCO": "Hindalco",
    "ULTRACEMCO": "UltraTech Cement", "GRASIM": "Grasim", "LT": "Larsen & Toubro",
    "BAJFINANCE": "Bajaj Finance", "BAJAJFINSV": "Bajaj Finserv", "HDFCLIFE": "HDFC Life",
    "SBILIFE": "SBI Life", "BHARTIARTL": "Bharti Airtel", "POWERGRID": "Power Grid", "NTPC": "NTPC",
    "ASIANPAINT": "Asian Paints", "TITAN": "Titan", "ADANIENT": "Adani Enterprises",
    "ADANIPORTS": "Adani Ports", "UPL": "UPL",
}
assert set(STOCK_NAMES) == set(TICKER_TO_SECTOR), "STOCK_NAMES out of sync with ml/universe.py"

# Range -> (yfinance period, interval).
RANGES: dict[str, tuple[str, str]] = {
    "1D": ("1d", "1m"),
    "1W": ("5d", "5m"),
    "1M": ("1mo", "30m"),
    "6M": ("6mo", "1d"),
    "1Y": ("1y", "1d"),
    "5Y": ("5y", "1wk"),
}

T = TypeVar("T")
_cache: dict[Any, tuple[float, Any]] = {}
_locks: dict[Any, threading.Lock] = {}
_locks_guard = threading.Lock()


def cached(key: Any, ttl: float, fetch: Callable[[], T]) -> T:
    """TTL cache with one in-flight fetch per key: concurrent pollers wait for
    the same upstream call instead of each starting one. A failed refresh
    serves the last good value if there is one."""
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    with _locks_guard:
        lock = _locks.setdefault(key, threading.Lock())
    with lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        try:
            value = fetch()
        except Exception:
            if hit:
                return hit[1]
            raise
        _cache[key] = (time.time(), value)
        return value


def to_yf_symbol(symbol: str) -> str:
    """App symbol -> yfinance symbol: indices and suffixed symbols pass
    through, bare universe tickers get .NS."""
    symbol = symbol.strip().upper()
    alias = INDEX_ALIASES.get(symbol.lstrip("^").replace(" ", "").replace("_", "").replace("-", ""))
    if alias:
        return alias
    if symbol.startswith("^") or "." in symbol:
        return symbol
    return f"{symbol}.NS" if symbol in STOCK_NAMES else symbol


def display_name(yf_symbol: str) -> str:
    if yf_symbol in INDICES:
        return INDICES[yf_symbol]
    return STOCK_NAMES.get(yf_symbol.removesuffix(".NS"), yf_symbol.removesuffix(".NS"))


def market_status(now: datetime | None = None) -> dict:
    """NSE regular session, Mon-Fri 09:15-15:30 IST. Exchange holidays aren't
    modelled; the quotes' own timestamps show when data has stopped moving."""
    now = (now or datetime.now(IST)).astimezone(IST)
    is_open = now.weekday() < 5 and dtime(9, 15) <= now.time() <= dtime(15, 30)
    return {"open": is_open, "now": now.isoformat(timespec="seconds")}




# ── Feed selection ───────────────────────────────────────────────────────────

# App index symbol -> Firstock (exchange, tradingSymbol).
FS_INDICES: dict[str, tuple[str, str]] = {
    "^NSEI": ("NSE", "NIFTY"),
    "^BSESN": ("BSE", "SENSEX"),
    "^NSEBANK": ("NSE", "BANKNIFTY"),
    "^INDIAVIX": ("NSE", "INDIAVIX"),
}

# After a failed Firstock call, use Yahoo for this long before trying again,
# so an unreachable feed doesn't add a timeout to every poll.
FIRSTOCK_RETRY_S = 60
_fs_down_until = 0.0


def _fs_pair(yf_symbol: str) -> tuple[str, str] | None:
    if yf_symbol in FS_INDICES:
        return FS_INDICES[yf_symbol]
    if yf_symbol.endswith(".NS"):
        return ("NSE", fs.to_firstock_symbol(yf_symbol))
    return None


def _firstock_ready() -> bool:
    return fs.configured() and time.time() >= _fs_down_until


def _with_fallback(primary: Callable[[], T], fallback: Callable[[], T], what: str) -> T:
    global _fs_down_until
    if _firstock_ready():
        try:
            return primary()
        except Exception as e:  # noqa: BLE001 - any Firstock failure means "use Yahoo"
            _fs_down_until = time.time() + FIRSTOCK_RETRY_S
            log.warning("Firstock %s failed (%s); using Yahoo for %ss", what, e, FIRSTOCK_RETRY_S)
    return fallback()


def feed() -> str:
    return "firstock" if _firstock_ready() else "yahoo"


# ── Firstock ─────────────────────────────────────────────────────────────────


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _epoch_ist(d: date) -> int:
    return int(datetime.combine(d, dtime(0), IST).timestamp())


def _bars(rows: list[dict]) -> list[dict]:
    """Firstock bars -> chart bars, oldest first. The session's closing bar
    reports the whole day's volume; zero it so it doesn't dwarf the rest."""
    bars = [
        {
            "t": int(r["epochTime"]),
            "o": round(float(r["open"]), 2),
            "h": round(float(r["high"]), 2),
            "l": round(float(r["low"]), 2),
            "c": round(float(r["close"]), 2),
            "v": int(r.get("volume") or 0),
        }
        for r in rows
        if r.get("close") is not None
    ]
    bars.sort(key=lambda b: b["t"])
    by_day: dict[date, list[dict]] = {}
    for b in bars:
        by_day.setdefault(datetime.fromtimestamp(b["t"], IST).date(), []).append(b)
    for day in by_day.values():
        if len(day) > 2 and day[-1]["v"] > 0.5 * sum(b["v"] for b in day[:-1]):
            day[-1]["v"] = 0
    return _adjust_splits(bars)


# Splits and bonus issues as price ratios (1:2 split = 2, 2:3 bonus = 1.67, ...).
SPLIT_FACTORS = (1.5, 5 / 3, 2, 2.5, 3, 4, 5, 10, 20)


def _adjust_splits(bars: list[dict]) -> list[dict]:
    """Firstock history isn't adjusted for splits or bonus issues, so a 1:2
    split looks like a 50% crash overnight. An overnight gap of 30%+ whose
    ratio matches a standard split factor (within 6%; the gap is measured to the next open, not the official adjusted price) is treated as one, and
    everything before it is scaled to post-split terms (prices divided,
    volume multiplied). Real overnight moves that size in index stocks
    essentially only happen through corporate actions."""
    for i in range(len(bars) - 1, 0, -1):
        before, after = bars[i - 1], bars[i]
        if _bar_date(before) == _bar_date(after) or not after["o"]:
            continue
        ratio = before["c"] / after["o"]
        if 0.77 < ratio < 1.3:
            continue
        factor = next((f for f in SPLIT_FACTORS if abs(ratio / f - 1) < 0.06), None)
        if factor is None:
            continue
        for b in bars[:i]:
            for k in ("o", "h", "l", "c"):
                b[k] = round(b[k] / factor, 2)
            b["v"] = int(b["v"] * factor)
    return bars


def _bar_date(bar: dict) -> date:
    return datetime.fromtimestamp(bar["t"], IST).date()


def _fs_session(pair: tuple[str, str]) -> list[dict]:
    """1-minute bars of the latest session (today once trading starts, else
    the last trading day; walks back over weekends and holidays)."""
    now = datetime.now(IST)
    day = now.date()
    if now.time() < dtime(9, 15):
        day -= timedelta(days=1)
    for _ in range(10):
        if day.weekday() < 5:
            start = datetime.combine(day, dtime(9, 15))
            end = datetime.combine(day, dtime(15, 30))
            bars = _bars(fs.time_series(*pair, start, end, "1mi"))
            if bars:
                return bars
        day -= timedelta(days=1)
    return []


def _session_bars(pair: tuple[str, str], ttl: float = 10) -> list[dict]:
    return cached(("fs-session", pair), ttl, lambda: _fs_session(pair))


def _fs_daily(pair: tuple[str, str], days: int) -> list[dict]:
    end = datetime.now(IST).replace(tzinfo=None)
    return _bars(fs.time_series(*pair, end - timedelta(days=days), end, "1d"))


def _daily_bars(pair: tuple[str, str], days: int) -> list[dict]:
    # Completed daily bars only change once a day.
    return cached(("fs-daily", pair, days), 3600, lambda: _fs_daily(pair, days))


def _fs_quote_rows(pairs: tuple[tuple[str, str], ...]) -> dict[tuple[str, str], dict]:
    return cached(("fs-quotes", pairs), 4, lambda: fs.multi_quotes(list(pairs)))


def _from_row(yf_symbol: str, row: dict, series: list[dict] | None = None) -> dict:
    last = _num(row.get("lastTradedPrice")) or 0.0
    prev = _num(row.get("dayClosePrice")) or last
    traded = int(_num(row.get("lastTradeTime")) or 0)
    if not traded and series:
        traded = series[-1]["t"]
    updated = datetime.fromtimestamp(traded, IST) if traded else datetime.now(IST)
    closes = [b["c"] for b in series or []]
    return {
        "symbol": yf_symbol,
        "name": display_name(yf_symbol),
        "last": round(last, 2),
        "prev_close": round(prev, 2),
        "change": round(last - prev, 2),
        "change_pct": round((last / prev - 1) * 100, 2) if prev else 0.0,
        "updated": updated.isoformat(),
        "series": closes[-200:],
        "open": _num(row.get("dayOpenPrice")),
        "high": _num(row.get("dayHighPrice")),
        "low": _num(row.get("dayLowPrice")),
        "volume": int(_num(row.get("volume")) or 0),
        "source": "firstock",
    }


def _fs_quotes(symbols: tuple[str, ...]) -> list[dict]:
    pairs = {s: _fs_pair(s) for s in symbols}
    known = tuple(p for p in pairs.values() if p)
    if not known:
        return _yf_quotes(symbols)
    rows = _fs_quote_rows(known)
    if not rows:
        raise fs.FirstockError("no quotes returned")
    wanted = [(s, p) for s, p in pairs.items() if p in rows]
    # Sparklines: today's 1-minute closes, fetched in parallel, 30 s cache.
    with ThreadPoolExecutor(max_workers=4) as pool:
        series = dict(zip(wanted, pool.map(lambda sp: _session_bars(sp[1], 30), wanted)))
    out = [_from_row(s, rows[p], series[(s, p)]) for s, p in wanted]
    # Symbols Firstock doesn't carry (US tickers, odd listings) come from Yahoo.
    missing = tuple(s for s in symbols if pairs[s] not in rows)
    return out + (_yf_quotes(missing) if missing else [])


# ── Yahoo (fallback, and profile data) ──────────────────────────────────────


def _closes(frame: pd.DataFrame, symbol: str) -> pd.Series:
    if isinstance(frame.columns, pd.MultiIndex):
        if ("Close", symbol) not in frame.columns:
            return pd.Series(dtype=float)
        return frame[("Close", symbol)].dropna()
    return frame["Close"].dropna() if "Close" in frame else pd.Series(dtype=float)


def _download(symbols: list[str], period: str, interval: str) -> pd.DataFrame:
    return yf.download(
        symbols, period=period, interval=interval, progress=False, auto_adjust=False, group_by="column", threads=True
    )


def _yf_quotes(symbols: tuple[str, ...]) -> list[dict]:
    daily = _download(list(symbols), "10d", "1d")
    intraday = _download(list(symbols), "1d", "2m")
    out = []
    for symbol in symbols:
        days = _closes(daily, symbol)
        bars = _closes(intraday, symbol)
        if days.empty:
            continue
        last = float(bars.iloc[-1]) if not bars.empty else float(days.iloc[-1])
        session = (bars.index[-1] if not bars.empty else days.index[-1]).date()
        before = days[[d.date() < session for d in days.index]]
        prev_close = float(before.iloc[-1]) if not before.empty else float(days.iloc[0])
        updated = bars.index[-1] if not bars.empty else days.index[-1]
        out.append(
            {
                "symbol": symbol,
                "name": display_name(symbol),
                "last": round(last, 2),
                "prev_close": round(prev_close, 2),
                "change": round(last - prev_close, 2),
                "change_pct": round((last / prev_close - 1) * 100, 2),
                "updated": pd.Timestamp(updated).isoformat(),
                "series": [round(float(v), 2) for v in bars.tolist()][-200:],
                "source": "yahoo",
            }
        )
    return out


def _yf_movers() -> list[dict]:
    symbols = [f"{t}.NS" for t in STOCK_NAMES]
    daily = _download(symbols, "10d", "1d")
    out = []
    for symbol in symbols:
        days = _closes(daily, symbol)
        if len(days) < 2:
            continue
        last, prev = float(days.iloc[-1]), float(days.iloc[-2])
        week_ago = float(days.iloc[-6]) if len(days) >= 6 else float(days.iloc[0])
        out.append(_mover(symbol, last, prev, week_ago, "yahoo"))
    return out


def _yf_chart(symbol: str, range_: str) -> list[dict]:
    period, interval = RANGES[range_]
    hist = yf.Ticker(symbol).history(period=period, interval=interval, auto_adjust=False)
    hist = hist.dropna(subset=["Close"])
    return [
        {
            "t": int(ts.timestamp()),
            "o": round(float(row.Open), 2),
            "h": round(float(row.High), 2),
            "l": round(float(row.Low), 2),
            "c": round(float(row.Close), 2),
            "v": int(row.Volume) if pd.notna(row.Volume) else 0,
        }
        for ts, row in hist.iterrows()
    ]


def _yf_session(symbol: str) -> dict:
    bars = yf.Ticker(symbol).history(period="1d", interval="1m", auto_adjust=False).dropna(subset=["Close"])
    if bars.empty:
        return {}
    return {
        "open": round(float(bars["Open"].iloc[0]), 2),
        "high": round(float(bars["High"].max()), 2),
        "low": round(float(bars["Low"].min()), 2),
        "volume": int(bars["Volume"].sum()),
    }


def _profile(symbol: str) -> dict:
    info = yf.Ticker(symbol).info or {}
    return {
        "long_name": info.get("longName") or info.get("shortName"),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "currency": info.get("currency"),
        "market_cap": info.get("marketCap"),
        "trailing_pe": info.get("trailingPE"),
        "dividend_yield": info.get("dividendYield"),
        "week52_high": info.get("fiftyTwoWeekHigh"),
        "week52_low": info.get("fiftyTwoWeekLow"),
    }


# ── Public API ───────────────────────────────────────────────────────────────


def live_quotes(symbols: list[str]) -> list[dict]:
    key = tuple(sorted({to_yf_symbol(s) for s in symbols}))
    return cached(
        ("quotes", key), 4, lambda: _with_fallback(lambda: _fs_quotes(key), lambda: _yf_quotes(key), "quotes")
    )


def index_quotes() -> list[dict]:
    order = list(INDICES)
    quotes = {q["symbol"]: q for q in live_quotes(order)}
    return [quotes[s] for s in order if s in quotes]


def _mover(symbol: str, last: float, prev: float, week_ago: float, source: str) -> dict:
    ticker = symbol.removesuffix(".NS")
    return {
        "symbol": symbol,
        "ticker": ticker,
        "name": STOCK_NAMES[ticker],
        "sector": TICKER_TO_SECTOR[ticker],
        "last": round(last, 2),
        "change": round(last - prev, 2),
        "change_pct": round((last / prev - 1) * 100, 2) if prev else 0.0,
        "change_5d_pct": round((last / week_ago - 1) * 100, 2) if week_ago else 0.0,
        "source": source,
    }


def _yf_daily_closes() -> dict[str, list[tuple[date, float]]]:
    """Split-adjusted daily closes for the universe, one batched Yahoo call.
    Firstock's daily stock bars are mis-dated (Fridays go missing), so they
    can't anchor a "5 sessions ago" comparison; its index history is fine."""
    symbols = [f"{t}.NS" for t in STOCK_NAMES]
    frame = _download(symbols, "1mo", "1d")
    return {s: [(ts.date(), float(v)) for ts, v in _closes(frame, s).items()] for s in symbols}


def _week_ago_close(symbol: str, session: date) -> float | None:
    """Close five sessions before `session`."""
    history = cached("yf-daily-closes", 3600, _yf_daily_closes).get(symbol, [])
    closes = [c for d, c in history if d < session]
    return closes[-5] if len(closes) >= 5 else (closes[0] if closes else None)


def _fs_movers() -> list[dict]:
    symbols = [f"{t}.NS" for t in STOCK_NAMES]
    pairs = {s: _fs_pair(s) for s in symbols}
    rows = _fs_quote_rows(tuple(pairs.values()))
    if not rows:
        raise fs.FirstockError("no quotes returned")

    def one(symbol: str) -> dict | None:
        row = rows.get(pairs[symbol])
        if not row:
            return None
        last, prev = _num(row.get("lastTradedPrice")), _num(row.get("dayClosePrice"))
        if not last or not prev:
            return None
        traded = int(_num(row.get("lastTradeTime")) or 0)
        session = datetime.fromtimestamp(traded, IST).date() if traded else datetime.now(IST).date()
        week_ago = _week_ago_close(symbol, session) or prev
        return _mover(symbol, last, prev, week_ago, "firstock")

    return [m for m in map(one, symbols) if m]


def stock_movers() -> list[dict]:
    """Day and 5-session change for every universe stock."""
    return cached("movers", 10, lambda: _with_fallback(_fs_movers, _yf_movers, "movers"))


# Range -> how to build it from Firstock: (interval, calendar days back,
# sessions to keep or None for all, weekly resample).
FS_RANGES: dict[str, tuple[str, int, int | None, bool]] = {
    "1W": ("5mi", 10, 5, False),
    "1M": ("30mi", 31, None, False),
    "6M": ("1d", 183, None, False),
    "1Y": ("1d", 366, None, False),
    "5Y": ("1d", 5 * 366, None, True),
}


def _weekly(bars: list[dict]) -> list[dict]:
    weeks: dict[tuple[int, int], list[dict]] = {}
    for b in bars:
        weeks.setdefault(_bar_date(b).isocalendar()[:2], []).append(b)
    return [
        {
            "t": w[0]["t"],
            "o": w[0]["o"],
            "h": max(b["h"] for b in w),
            "l": min(b["l"] for b in w),
            "c": w[-1]["c"],
            "v": sum(b["v"] for b in w),
        }
        for w in weeks.values()
    ]


def _covers(bars: list[dict], days: int) -> bool:
    """Whether daily history reaches back (nearly) as far as asked. Firstock
    sometimes restarts a symbol's history after a corporate action (Tech
    Mahindra's Nov 2026 split left it with a week of bars); those symbols
    use Yahoo's adjusted history instead."""
    if not bars:
        return False
    wanted = datetime.now(IST).date() - timedelta(days=days)
    # ~5 sessions a week less ~4% exchange holidays; Firstock's stock history
    # can also skip days (RELIANCE: 97 of ~124 sessions over 6 months).
    expected = days * 5 / 7 * 0.96
    return (_bar_date(bars[0]) - wanted).days <= 15 and len(bars) >= 0.85 * expected


def _fs_chart(yf_symbol: str, range_: str) -> list[dict]:
    pair = _fs_pair(yf_symbol)
    if not pair:
        return _yf_chart(yf_symbol, range_)
    session = _session_bars(pair)
    if range_ == "1D":
        if not session:
            raise fs.FirstockError("no intraday bars")
        return session
    interval, days, keep, weekly = FS_RANGES[range_]
    if interval == "1d":
        bars = _daily_bars(pair, days)
        if not _covers(bars, days):
            return _yf_chart(yf_symbol, range_)
        # Today's daily bar only appears after the close; build it from the
        # live session so the chart ends at the current price.
        if session and (not bars or _bar_date(session[-1]) > _bar_date(bars[-1])):
            day = _bar_date(session[-1])
            bars = bars + [
                {
                    "t": _epoch_ist(day),
                    "o": session[0]["o"],
                    "h": max(b["h"] for b in session),
                    "l": min(b["l"] for b in session),
                    "c": session[-1]["c"],
                    "v": sum(b["v"] for b in session),
                }
            ]
    else:
        end = datetime.now(IST).replace(tzinfo=None)
        bars = _bars(fs.time_series(*pair, end - timedelta(days=days), end, interval))
    if keep:
        sessions = sorted({_bar_date(b) for b in bars})[-keep:]
        bars = [b for b in bars if _bar_date(b) >= sessions[0]] if sessions else bars
    if not bars:
        raise fs.FirstockError("no bars")
    return _weekly(bars) if weekly else bars


def chart(symbol: str, range_: str) -> list[dict]:
    if range_ not in RANGES:
        raise ValueError(f"unknown range {range_!r}")
    yf_symbol = to_yf_symbol(symbol)
    ttl = 10 if range_ == "1D" else 60 if range_ in ("1W", "1M") else 300
    return cached(
        ("chart", yf_symbol, range_),
        ttl,
        lambda: _with_fallback(lambda: _fs_chart(yf_symbol, range_), lambda: _yf_chart(yf_symbol, range_), "chart"),
    )


def _fs_52w(yf_symbol: str, quote: dict) -> dict:
    pair = _fs_pair(yf_symbol)
    if not pair or quote.get("source") != "firstock":
        return {}
    bars = _daily_bars(pair, 366)
    if not _covers(bars, 366):
        return {}  # the Yahoo profile's 52-week range is used instead
    highs = [b["h"] for b in bars] + [quote["high"] or quote["last"]]
    lows = [b["l"] for b in bars] + [quote["low"] or quote["last"]]
    return {"week52_high": round(max(highs), 2), "week52_low": round(min(lows), 2)}


def instrument(symbol: str) -> dict:
    """Quote + day stats + slow-moving profile for one index or stock."""
    yf_symbol = to_yf_symbol(symbol)
    quotes = live_quotes([yf_symbol])
    if not quotes:
        raise LookupError(f"no market data for {symbol}")
    quote = quotes[0]
    if quote.get("source") == "firstock":
        session: dict = {}
        try:
            week52 = _fs_52w(yf_symbol, quote)
        except Exception:  # noqa: BLE001 - the Yahoo profile still has a 52-week range
            week52 = {}
    else:
        session = cached(("session", yf_symbol), 15, lambda: _yf_session(yf_symbol))
        week52 = {}
    try:
        profile = cached(("profile", yf_symbol), 1800, lambda: _profile(yf_symbol))
    except Exception:  # noqa: BLE001 - profile is optional context
        profile = {}
    ticker = yf_symbol.removesuffix(".NS")
    return {
        **profile,
        **quote,
        **session,
        **week52,
        "kind": "index" if yf_symbol in INDICES else "stock",
        "ticker": ticker,
        "exchange": "NSE" if yf_symbol.endswith(".NS") or yf_symbol in ("^NSEI", "^NSEBANK", "^INDIAVIX") else (
            "BSE" if yf_symbol == "^BSESN" else None
        ),
        "in_risk_universe": ticker in STOCK_NAMES,
        "universe_sector": TICKER_TO_SECTOR.get(ticker),
        "status": market_status(),
    }


def universe() -> list[dict]:
    """Everything the search box can jump to."""
    indices = [{"symbol": s, "ticker": s, "name": n, "kind": "index", "sector": None} for s, n in INDICES.items()]
    stocks = [
        {"symbol": f"{t}.NS", "ticker": t, "name": n, "kind": "stock", "sector": TICKER_TO_SECTOR[t]}
        for t, n in STOCK_NAMES.items()
    ]
    return indices + stocks


def warm() -> None:
    """Prime the caches at startup so the first page load is instant."""
    for fn in (index_quotes, stock_movers):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            log.warning("market cache warm-up: %s failed: %s", fn.__name__, e)
