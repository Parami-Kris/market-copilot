import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { getIndices, getMovers, type Mover } from "../api";
import { ArrowRightIcon, SparkIcon } from "../components/Icons";
import { LivePrice, Sparkline } from "../components/Market";
import { ago, instrumentPath, pct, price, signed, toneOf } from "../format";
import { usePoll } from "../hooks/usePoll";

const SECTOR_NAMES: Record<string, string> = {
  IT: "IT",
  BANKING: "Banks",
  ENERGY: "Energy",
  AUTO: "Auto",
  FMCG: "FMCG",
  PHARMA: "Pharma",
  METALS: "Metals",
  CEMENT_CONSTRUCTION: "Cement & Infra",
  FINANCIAL_SERVICES: "Financials",
  UTILITIES_TELECOM: "Utilities & Telecom",
  CONSUMER_INDUSTRIAL: "Consumer & Industrial",
};

// Heatmap colour: full strength at ±3%, which covers almost every NIFTY day.
function heat(changePct: number): string {
  const strength = Math.min(1, Math.abs(changePct) / 3);
  const color = changePct >= 0 ? "var(--up)" : "var(--down)";
  return `color-mix(in srgb, ${color} ${Math.round(12 + strength * 68)}%, var(--surface-2))`;
}

function useNow(ms = 1000) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}

function MoverList({ title, rows }: { title: string; rows: Mover[] }) {
  return (
    <section className="panel">
      <header className="panel__head">
        <h2>{title}</h2>
        <span className="panel__sub">Last 5 sessions</span>
      </header>
      <ul className="mover-list">
        {rows.map((m) => (
          <li key={m.symbol}>
            <Link to={instrumentPath(m.symbol)} className="mover">
              <span className="mover__avatar" aria-hidden="true">
                {m.ticker.slice(0, 2)}
              </span>
              <span className="mover__name">
                <strong>{m.name}</strong>
                <span>{m.ticker}</span>
              </span>
              <span className="mover__price">
                <LivePrice value={m.last} />
                <span className={`tone-${m.change_5d_pct >= 0 ? "up" : "down"}`}>{pct(m.change_5d_pct)}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function MarketsPage() {
  const indices = usePoll(getIndices, 5000);
  const movers = usePoll(getMovers, 20000);
  const now = useNow();

  const weekly = useMemo(() => [...(movers.data ?? [])].sort((a, b) => b.change_5d_pct - a.change_5d_pct), [movers.data]);
  const sectors = useMemo(() => {
    const groups = new Map<string, Mover[]>();
    for (const m of movers.data ?? []) groups.set(m.sector, [...(groups.get(m.sector) ?? []), m]);
    return [...groups.entries()]
      .map(([sector, rows]) => ({
        sector,
        rows: rows.sort((a, b) => b.change_pct - a.change_pct),
        avg: rows.reduce((sum, r) => sum + r.change_pct, 0) / rows.length,
      }))
      .sort((a, b) => b.avg - a.avg);
  }, [movers.data]);
  const breadth = useMemo(() => {
    const rows = movers.data ?? [];
    return { up: rows.filter((r) => r.change > 0).length, down: rows.filter((r) => r.change < 0).length, total: rows.length };
  }, [movers.data]);
  const maxSector = Math.max(0.5, ...sectors.map((s) => Math.abs(s.avg)));

  return (
    <div className="page markets">
      <header className="markets__head">
        <div>
          <h1>Markets</h1>
          <p className="muted">
            Indian markets at a glance · {indices.data?.[0]?.source === "yahoo" ? "Firstock unreachable, showing Yahoo Finance (about a minute behind)" : "live NSE/BSE prices via Firstock"}
            {indices.updatedAt && ` · updated ${ago(indices.updatedAt, now)}`}
          </p>
        </div>
      </header>

      <section className="index-grid">
        {(indices.data ?? Array.from({ length: 4 }, () => null)).map((q, i) =>
          q ? (
            <Link key={q.symbol} to={instrumentPath(q.symbol)} className="index-card">
              <div className="index-card__top">
                <span className="index-card__name">{q.name}</span>
                <ArrowRightIcon size={15} />
              </div>
              <LivePrice value={q.last} className="index-card__last" />
              <span className={`index-card__chg tone-${toneOf(q.symbol, q.change)}`}>
                {signed(q.change)} ({pct(q.change_pct)})
              </span>
              <Sparkline series={q.series} tone={toneOf(q.symbol, q.change)} baseline={q.prev_close} width={260} height={64} />
            </Link>
          ) : (
            <span key={i} className="index-card index-card--loading" aria-hidden="true" />
          ),
        )}
      </section>

      <Link to="/ask" className="copilot-banner">
        <span className="copilot-banner__orb" aria-hidden="true" />
        <span className="copilot-banner__text">
          <strong>Ask anything. Just talk.</strong>
          <span>“Why is the market down today?” · “How risky is HDFC Bank?” · “Explain P/E simply”</span>
        </span>
        <span className="copilot-banner__go">
          <SparkIcon size={16} /> Ask now
        </span>
      </Link>

      <div className="markets__cols">
        <MoverList title="Week's leaders" rows={weekly.slice(0, 5)} />
        <MoverList title="Week's laggards" rows={weekly.slice(-5).reverse()} />
        <section className="panel">
          <header className="panel__head">
            <h2>Sectors</h2>
            {breadth.total > 0 && (
              <span className="panel__sub">
                <span className="tone-up">{breadth.up} up</span> · <span className="tone-down">{breadth.down} down</span>
              </span>
            )}
          </header>
          {breadth.total > 0 && (
            <div className="breadth" aria-label={`${breadth.up} advancing, ${breadth.down} declining`}>
              <span style={{ flex: breadth.up }} className="tone-up-bg" />
              <span style={{ flex: breadth.total - breadth.up - breadth.down }} className="breadth__flat" />
              <span style={{ flex: breadth.down }} className="tone-down-bg" />
            </div>
          )}
          <ul className="sector-bars">
            {sectors.map((s) => (
              <li key={s.sector}>
                <span className="sector-bars__name">{SECTOR_NAMES[s.sector] ?? s.sector}</span>
                <span className="sector-bars__track">
                  <span
                    className={`sector-bars__fill ${s.avg >= 0 ? "tone-up-bg" : "tone-down-bg"}`}
                    style={{
                      width: `${(Math.abs(s.avg) / maxSector) * 50}%`,
                      [s.avg >= 0 ? "left" : "right"]: "50%",
                    }}
                  />
                </span>
                <span className={`sector-bars__val tone-${s.avg >= 0 ? "up" : "down"}`}>{pct(s.avg)}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>

      <section className="panel heatmap-panel">
        <header className="panel__head">
          <h2>NIFTY 50 heatmap</h2>
          <span className="panel__sub">Today's change · tap a stock for its chart</span>
        </header>
        <div className="heatmap">
          {sectors.map((s) => (
            <div key={s.sector} className="heatmap__sector">
              <span className="heatmap__label">{SECTOR_NAMES[s.sector] ?? s.sector}</span>
              <div className="heatmap__tiles">
                {s.rows.map((m) => (
                  <Link
                    key={m.symbol}
                    to={instrumentPath(m.symbol)}
                    className="heat-tile"
                    style={{ background: heat(m.change_pct) }}
                    title={`${m.name}: ${price(m.last)} (${pct(m.change_pct)})`}
                  >
                    <strong>{m.ticker}</strong>
                    <span>{pct(m.change_pct)}</span>
                  </Link>
                ))}
              </div>
            </div>
          ))}
          {!movers.data && Array.from({ length: 12 }, (_, i) => <span key={i} className="heat-tile heat-tile--loading" />)}
        </div>
      </section>
    </div>
  );
}
