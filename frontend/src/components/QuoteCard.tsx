import { Link } from "react-router-dom";
import { instrumentPath, pct, price, signed, toneOf } from "../format";
import { PulseIcon } from "./Icons";
import { RangeBar, Sparkline } from "./Market";

export interface QuoteData {
  symbol: string;
  name: string;
  last: number;
  prev_close: number;
  change: number;
  change_pct: number;
  series?: number[];
  open?: number;
  high?: number;
  low?: number;
  status?: { open: boolean };
}

/** The live quote behind a "how is X doing" answer, with a way into its chart. */
export default function QuoteCard({ data, showLink = true }: { data: QuoteData; showLink?: boolean }) {
  const tone = toneOf(data.symbol, data.change);
  return (
    <section className="data-card quote-card" aria-label={`${data.name} quote`}>
      <header className="data-card__head">
        <span className="data-card__icon">
          <PulseIcon size={16} />
        </span>
        <div>
          <div className="data-card__title">{data.name}</div>
          <div className="data-card__sub">{data.symbol.replace("^", "").replace(".NS", " · NSE")}</div>
        </div>
      </header>
      <div className="quote-card__body">
        <div>
          <div className="quote-card__price">{price(data.last)}</div>
          <div className={`quote-card__chg tone-${tone}`}>
            {signed(data.change)} ({pct(data.change_pct)}){" "}
            <span className="muted">{data.status?.open === false ? "at last close" : "today"}</span>
          </div>
        </div>
        {data.series && data.series.length > 1 && (
          <Sparkline series={data.series} tone={tone} baseline={data.prev_close} width={220} height={64} />
        )}
      </div>
      <RangeBar label="Day range" low={data.low} high={data.high} value={data.last} />
      {showLink && (
        <Link to={instrumentPath(data.symbol)} className="data-card__link">
          Open full chart & stats →
        </Link>
      )}
    </section>
  );
}
