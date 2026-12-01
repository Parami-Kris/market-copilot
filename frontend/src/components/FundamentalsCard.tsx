import { ChartIcon } from "./Icons";
import type { GlossaryId } from "./glossary";
import InfoTip from "./InfoTip";

export interface FundamentalsData {
  ticker: string;
  company_name?: string | null;
  sector?: string | null;
  current_price?: number | null;
  market_cap?: number | null;
  trailing_pe?: number | null;
  forward_pe?: number | null;
  trailing_eps?: number | null;
  profit_margin?: number | null;
  analyst_recommendation?: string | null;
  analyst_target_mean_price?: number | null;
  currency?: string | null;
  financial_currency?: string | null;
  quarter?: string | null;
  quarter_revenue?: number | null;
  quarter_net_income?: number | null;
  quarter_stale?: boolean;
}

function money(v: number | null | undefined, currency: string): string {
  if (v == null) return "—";
  const sign = v < 0 ? "-" : "";
  const abs = Math.abs(v);
  if (currency === "INR") {
    // Indian convention: crore (1e7) / lakh crore (1e12).
    if (abs >= 1e12) return `${sign}₹${(abs / 1e12).toFixed(2)} L Cr`;
    if (abs >= 1e7) return `${sign}₹${(abs / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 0 })} Cr`;
    return `${sign}₹${abs.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
  }
  if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(1)}M`;
  return `${sign}$${abs.toLocaleString("en-US", { maximumFractionDigits: 2 })}`;
}

// "2026-09-30" -> "Sep 2026 qtr"
function quarterLabel(quarter?: string | null): string {
  if (!quarter) return "last qtr";
  const d = new Date(quarter);
  return Number.isNaN(d.getTime()) ? "last qtr" : `${d.toLocaleString("en-IN", { month: "short", year: "numeric" })} qtr`;
}

const fixed = (v: number | null | undefined, d = 1) => (v == null ? "—" : v.toFixed(d));

const CONSENSUS_TONE: Record<string, string> = {
  strong_buy: "up",
  buy: "up",
  hold: "neutral",
  underperform: "down",
  sell: "down",
  strong_sell: "down",
};

interface Props {
  data: FundamentalsData;
  onAsk?: (question: string) => void;
  /** On an instrument page: price, market cap and trailing P/E are already
   * in its header and overview, so the card leaves them out. */
  inPage?: boolean;
}

type Metric = { label: string; value: string; tip: GlossaryId; stale?: boolean; skipInPage?: boolean };

export default function FundamentalsCard({ data, onAsk, inPage = false }: Props) {
  const fallback = data.ticker.endsWith(".NS") || data.ticker.endsWith(".BO") ? "INR" : "USD";
  const cur = data.currency ?? fallback;
  const fin = data.financial_currency ?? cur;
  const price = data.current_price;
  const target = data.analyst_target_mean_price;
  const upside = target != null && price ? (target / price - 1) * 100 : null;

  const stale = Boolean(data.quarter_stale);
  const allMetrics: Metric[] = [
    { label: "Market cap", value: money(data.market_cap, cur), tip: "market_cap", skipInPage: true },
    { label: "P/E · trailing", value: fixed(data.trailing_pe), tip: "pe", skipInPage: true },
    { label: "P/E · forward", value: fixed(data.forward_pe), tip: "pe" },
    { label: "EPS · trailing", value: money(data.trailing_eps, cur), tip: "eps" },
    {
      label: "Profit margin",
      value: data.profit_margin == null ? "—" : `${(data.profit_margin * 100).toFixed(1)}%`,
      tip: "margin",
    },
    { label: `Revenue · ${quarterLabel(data.quarter)}`, value: money(data.quarter_revenue, fin), tip: "revenue", stale },
    { label: `Net income · ${quarterLabel(data.quarter)}`, value: money(data.quarter_net_income, fin), tip: "net_income", stale },
  ];
  const metrics = allMetrics.filter((m) => !(inPage && m.skipInPage));

  // Price and target on one bar, padded so neither marker sits on an edge.
  const lo = price != null && target != null ? Math.min(price, target) * 0.9 : 0;
  const hi = price != null && target != null ? Math.max(price, target) * 1.1 : 1;
  const at = (v: number) => `${((v - lo) / (hi - lo)) * 100}%`;
  const consensus = data.analyst_recommendation;

  return (
    <section className="data-card" aria-label={`${data.company_name ?? data.ticker} fundamentals`}>
      <header className="data-card__head">
        <span className="data-card__icon">
          <ChartIcon size={16} />
        </span>
        <div>
          <div className="data-card__title">{inPage ? "Fundamentals" : (data.company_name ?? data.ticker)}</div>
          <div className="data-card__sub">
            {inPage
              ? "Valuation, profits and what analysts expect"
              : `${data.ticker.replace(/\.NS$/, " · NSE")}${data.sector ? ` · ${data.sector}` : ""}`}
          </div>
        </div>
        {price != null && !inPage && <span className="data-card__price">{money(price, cur)}</span>}
      </header>

      <dl className="metric-grid">
        {metrics.map(({ label, value, tip, stale: old }) => (
          <div className={`metric${old ? " metric--stale" : ""}`} key={label}>
            <dt>
              {label} <InfoTip id={tip} onAsk={onAsk} />
              {old && <span className="stale-tag">outdated</span>}
            </dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>

      {price != null && target != null && upside != null && (
        <div className="target-bar">
          <div className="target-bar__label">
            <span>
              Analyst target <InfoTip id="target" onAsk={onAsk} />
            </span>
            <span className={upside >= 0 ? "tone-up" : "tone-down"}>
              {money(target, cur)} · {upside >= 0 ? "+" : ""}
              {upside.toFixed(1)}%
            </span>
          </div>
          <div className="target-bar__track">
            <span
              className={`target-bar__fill ${upside >= 0 ? "tone-up-bg" : "tone-down-bg"}`}
              style={{ left: at(Math.min(price, target)), right: `calc(100% - ${at(Math.max(price, target))})` }}
            />
            <span className="target-bar__mark target-bar__mark--price" style={{ left: at(price) }} title="Price now" />
            <span className="target-bar__mark target-bar__mark--target" style={{ left: at(target) }} title="Target" />
          </div>
          <div className="target-bar__legend">
            <span>
              <i className="dot dot--price" /> Price now
            </span>
            <span>
              <i className="dot dot--target" /> Mean target
            </span>
          </div>
        </div>
      )}

      {stale && (
        <p className="data-card__foot data-card__foot--warn">
          Quarterly figures are from {quarterLabel(data.quarter).replace(" qtr", "")}: newer results aren't in the data
          source yet, so treat them as history, not the latest quarter.
        </p>
      )}

      {consensus && (
        <footer className="data-card__foot">
          Analyst consensus{" "}
          <span className={`consensus consensus--${CONSENSUS_TONE[consensus] ?? "neutral"}`}>
            {consensus.replace(/_/g, " ")}
          </span>
          · not a recommendation from Market Copilot
        </footer>
      )}
    </section>
  );
}
