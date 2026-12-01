import { useEffect, useState } from "react";
import { ShieldIcon } from "./Icons";
import type { GlossaryId } from "./glossary";
import InfoTip from "./InfoTip";

export interface RiskData {
  ticker: string;
  as_of: string;
  sector?: string;
  predicted_fwd_vol_21d: number;
  risk_tier: "Low" | "Medium" | "High";
  current_vol_21d?: number;
  current_vol_63d?: number;
  beta_126d?: number;
  sector_corr_63d?: number;
  india_vix?: number;
  tier_thresholds: { low_max: number; medium_max: number };
}

const STALE_AFTER_DAYS = 5;

const pct = (v?: number) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);
const num = (v?: number, digits = 2) => (v == null ? "—" : v.toFixed(digits));

// Point on the gauge arc for a 0..1 fraction (0 = left end, 1 = right end).
function arcPoint(fraction: number, radius: number): [number, number] {
  const angle = Math.PI * (1 - fraction);
  return [100 + radius * Math.cos(angle), 100 - radius * Math.sin(angle)];
}

function arcPath(from: number, to: number, radius: number): string {
  const [x1, y1] = arcPoint(from, radius);
  const [x2, y2] = arcPoint(to, radius);
  return `M ${x1} ${y1} A ${radius} ${radius} 0 0 1 ${x2} ${y2}`;
}

const SECTOR_NAMES: Record<string, string> = {
  IT: "IT services",
  BANKING: "Banking",
  ENERGY: "Energy",
  AUTO: "Auto",
  FMCG: "Consumer goods",
  PHARMA: "Pharma & healthcare",
  METALS: "Metals",
  CEMENT_CONSTRUCTION: "Cement & construction",
  FINANCIAL_SERVICES: "Financial services",
  UTILITIES_TELECOM: "Utilities & telecom",
  CONSUMER_INDUSTRIAL: "Consumer & industrial",
};

interface Props {
  data: RiskData;
  onAsk?: (question: string) => void;
  /** On an instrument page the name is in the header and India VIX in the
   * ticker tape, so the card doesn't repeat them. */
  inPage?: boolean;
}

export default function RiskCard({ data, onAsk, inPage = false }: Props) {
  const { low_max, medium_max } = data.tier_thresholds;
  // Scale so the high band has visible room, and the needle never pins.
  const scaleMax = Math.max(medium_max * 1.6, data.predicted_fwd_vol_21d * 1.1);
  const f = (v: number) => Math.min(1, Math.max(0, v / scaleMax));
  const target = f(data.predicted_fwd_vol_21d);

  // Sweep the needle in from the left on first render.
  const [sweep, setSweep] = useState(0);
  useEffect(() => {
    const id = requestAnimationFrame(() => setSweep(target));
    return () => cancelAnimationFrame(id);
  }, [target]);

  const ageDays = Math.floor((Date.now() - new Date(data.as_of).getTime()) / 86_400_000);
  const stale = ageDays > STALE_AFTER_DAYS;
  const tier = data.risk_tier.toLowerCase();

  const metrics: [string, string, GlossaryId][] = [
    ["Volatility · 1 month", pct(data.current_vol_21d), "vol_21d"],
    ["Volatility · 3 months", pct(data.current_vol_63d), "vol_21d"],
    ["Beta vs Nifty", num(data.beta_126d), "beta"],
    ["Sector correlation", num(data.sector_corr_63d), "sector_corr"],
    ["India VIX", num(data.india_vix, 1), "vix"],
  ].filter(([, , tip]) => !(inPage && tip === "vix")) as [string, string, GlossaryId][];

  return (
    <section className={`data-card risk-card risk-card--${tier}`} aria-label={`${data.ticker} risk`}>
      <header className="data-card__head">
        <span className="data-card__icon">
          <ShieldIcon size={16} />
        </span>
        <div>
          <div className="data-card__title">{inPage ? "Risk outlook" : data.ticker}</div>
          <div className="data-card__sub">
            {inPage ? "Next ~1 month, vs other NIFTY 50 stocks" : "Risk model"}
            {data.sector ? ` · ${SECTOR_NAMES[data.sector] ?? data.sector}` : ""}
          </div>
        </div>
        <span className={`tier-pill tier-pill--${tier}`}>{data.risk_tier} risk</span>
      </header>

      <div className="risk-body">
        <div className="risk-gauge">
          <svg viewBox="0 0 200 116" role="img" aria-label={`Risk tier ${data.risk_tier}`}>
            <path d={arcPath(0, 1, 80)} className="risk-track" />
            <path d={arcPath(0, f(low_max) - 0.006, 80)} className="risk-band risk-band--low" />
            <path d={arcPath(f(low_max) + 0.006, f(medium_max) - 0.006, 80)} className="risk-band risk-band--medium" />
            <path d={arcPath(f(medium_max) + 0.006, 1, 80)} className="risk-band risk-band--high" />
            <g className="risk-needle" style={{ transform: `rotate(${sweep * 180 - 90}deg)` }}>
              <line x1="100" y1="100" x2="100" y2="34" />
            </g>
            <circle cx="100" cy="100" r="6" className="risk-needle-hub" />
            <text x="18" y="114" className="risk-scale">
              calm
            </text>
            <text x="182" y="114" className="risk-scale" textAnchor="end">
              volatile
            </text>
          </svg>
          <div className="risk-readout">
            <span className="risk-readout__value">{pct(data.predicted_fwd_vol_21d)}</span>
            <span className="risk-readout__label">
              predicted volatility, next 21 trading days <InfoTip id="predicted_vol" onAsk={onAsk} />
            </span>
          </div>
        </div>

        <dl className="metric-grid">
          {metrics.map(([label, value, tip]) => (
            <div className="metric" key={label}>
              <dt>
                {label} <InfoTip id={tip} onAsk={onAsk} />
              </dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </div>

      <footer className={`data-card__foot${stale ? " data-card__foot--warn" : ""}`}>
        Prices as of {data.as_of}
        {stale && ` · ${ageDays} days old`} · Tier is relative to the NIFTY 50 universe
      </footer>
    </section>
  );
}
