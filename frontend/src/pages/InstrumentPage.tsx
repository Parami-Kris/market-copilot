import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getInstrument, getStockFundamentals, getStockRisk } from "../api";
import Conversation from "../components/Conversation";
import FundamentalsCard, { type FundamentalsData } from "../components/FundamentalsCard";
import { ArrowLeftIcon } from "../components/Icons";
import { LivePrice, RangeBar } from "../components/Market";
import PriceChart from "../components/PriceChart";
import RiskCard, { type RiskData } from "../components/RiskCard";
import { ago, crore, pct, price, signed, toneOf, volume } from "../format";
import { usePoll } from "../hooks/usePoll";

const POLL_MS = 5000;

function useNow(ms = 1000) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}

function suggestionsFor(name: string, kind: "index" | "stock", vix: boolean): string[] {
  if (vix) return ["What is India VIX telling us today?", "Is a VIX at this level high or low?", "How does VIX affect my stocks?"];
  if (kind === "index")
    return [`Why is ${name} moving today?`, `What does ${name} measure?`, `Which stocks pulled ${name} today?`];
  return [`Why is ${name} moving today?`, `How risky is ${name} right now?`, `Is ${name} expensive at this price?`];
}

export default function InstrumentPage() {
  const { symbol: raw = "" } = useParams<{ symbol: string }>();
  const symbol = decodeURIComponent(raw);
  const { data: inst, error, updatedAt } = usePoll(() => getInstrument(symbol), POLL_MS, symbol);
  const now = useNow();

  // Slow-moving context for stocks: loaded once per symbol, not polled.
  const [risk, setRisk] = useState<RiskData | null>(null);
  const [fundamentals, setFundamentals] = useState<FundamentalsData | null>(null);
  const isStock = inst?.kind === "stock";
  const inUniverse = Boolean(inst?.in_risk_universe);
  useEffect(() => {
    setRisk(null);
    setFundamentals(null);
  }, [symbol]);
  useEffect(() => {
    if (!isStock) return;
    let alive = true;
    if (inUniverse)
      getStockRisk(inst!.ticker)
        .then((r) => alive && setRisk(r as unknown as RiskData))
        .catch(() => undefined);
    getStockFundamentals(symbol)
      .then((f) => alive && setFundamentals(f as unknown as FundamentalsData))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol, isStock, inUniverse]);

  if (error && !inst) {
    return (
      <div className="page page--narrow">
        <Link to="/" className="back-link">
          <ArrowLeftIcon size={15} /> Markets
        </Link>
        <div className="banner banner--error">Couldn't load {symbol}: {error}</div>
      </div>
    );
  }

  if (!inst) {
    return (
      <div className="page instrument">
        <div className="instrument__skeleton" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
      </div>
    );
  }

  const vix = inst.symbol.includes("VIX");
  const tone = toneOf(inst.symbol, inst.change);
  const name = inst.name;
  // Day and 52-week highs/lows are the ends of the range bars below, so
  // they aren't repeated as rows.
  const stats: [string, string][] = [
    ["Open", price(inst.open)],
    ["Prev. close", price(inst.prev_close)],
    ...(isStock
      ? ([
          ["Volume", volume(inst.volume)],
          ["Market cap", crore(inst.market_cap)],
          ["P/E (TTM)", inst.trailing_pe ? inst.trailing_pe.toFixed(1) : "—"],
          ["Dividend yield", inst.dividend_yield != null ? `${Number(inst.dividend_yield).toFixed(2)}%` : "—"],
        ] as [string, string][])
      : []),
  ];

  return (
    <div className="page instrument">
      <Link to="/" className="back-link">
        <ArrowLeftIcon size={15} /> Markets
      </Link>

      <header className="instrument__head">
        <div className="instrument__title">
          <span className="instrument__avatar" aria-hidden="true">
            {inst.kind === "index"
              ? inst.name
                  .split(/\s+/)
                  .map((w) => w[0])
                  .join("")
                  .slice(0, 2)
              : inst.ticker.slice(0, 2)}
          </span>
          <div>
            <h1>{inst.long_name && isStock ? inst.long_name : inst.name}</h1>
            <div className="instrument__tags">
              <span className="tag">{inst.kind === "index" ? "Index" : inst.exchange ?? "NSE"}</span>
              <span className="tag tag--plain">{inst.ticker.replace("^", "")}</span>
              {inst.sector && <span className="tag tag--plain">{inst.sector}</span>}
            </div>
          </div>
        </div>
        <div className="instrument__quote">
          <LivePrice value={inst.last} className="instrument__price" />
          <span className={`instrument__chg tone-${tone}`}>
            {signed(inst.change)} ({pct(inst.change_pct)}) <span className="muted">today</span>
          </span>
          <span className="instrument__updated muted">
            {inst.status.open ? "Live" : "Last close"} · as of{" "}
            {new Date(inst.updated).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" })}{" "}
            IST{updatedAt && ` · checked ${ago(updatedAt, now)}`}
          </span>
        </div>
      </header>

      <div className="instrument__grid">
        <section className="panel chart-panel">
          <PriceChart symbol={inst.symbol} prevClose={inst.prev_close} invertTone={vix} />
        </section>

        <section className="panel stats-panel">
          <header className="panel__head">
            <h2>Overview</h2>
          </header>
          <dl className="stat-list">
            {stats.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <RangeBar label="Today's range" low={inst.low} high={inst.high} value={inst.last} />
          <RangeBar label="52-week range" low={inst.week52_low} high={inst.week52_high} value={inst.last} />
          {vix && (
            <p className="stats-panel__note">
              India VIX is the market's “fear gauge”: the Nifty swing traders expect over the next 30 days. Under ~15 is calm,
              above ~20 is nervous.
            </p>
          )}
        </section>
      </div>

      {isStock && (risk || fundamentals) && (
        <div className="instrument__insights">
          {risk && <RiskCard data={risk} inPage />}
          {fundamentals && <FundamentalsCard data={fundamentals} inPage />}
        </div>
      )}
      {isStock && !inUniverse && (
        <p className="muted instrument__note">The risk model covers NIFTY 50 stocks; this one isn't rated yet.</p>
      )}

      <section className="panel ask-panel" id="ask">
        <Conversation
          key={inst.symbol}
          variant="embedded"
          focus={{ symbol: inst.symbol, name }}
          suggestions={suggestionsFor(name, inst.kind, vix)}
        />
      </section>
    </div>
  );
}
