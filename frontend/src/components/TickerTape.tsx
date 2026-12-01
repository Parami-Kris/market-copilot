import { Link } from "react-router-dom";
import { getIndices } from "../api";
import { instrumentPath, pct, signed, toneOf } from "../format";
import { usePoll } from "../hooks/usePoll";
import { LivePrice, Sparkline } from "./Market";

const POLL_MS = 5000;

/** Live index tiles under the header; each opens that index's page. */
export default function TickerTape() {
  const { data: quotes } = usePoll(getIndices, POLL_MS);

  return (
    <div className="ticker-tape" role="list" aria-label="Indices">
      {(quotes ?? Array.from({ length: 4 }, () => null)).map((q, i) =>
        q ? (
          <Link key={q.symbol} to={instrumentPath(q.symbol)} className="ticker" role="listitem">
            <span className="ticker__name">{q.name}</span>
            <LivePrice value={q.last} className="ticker__last" />
            <span className={`ticker__chg tone-${toneOf(q.symbol, q.change)}`}>
              {signed(q.change)} ({pct(q.change_pct)})
            </span>
            <span className="ticker__spark">
              <Sparkline series={q.series} tone={toneOf(q.symbol, q.change)} baseline={q.prev_close} width={84} height={30} />
            </span>
          </Link>
        ) : (
          <span key={i} className="ticker ticker--loading" role="listitem" aria-hidden="true" />
        ),
      )}
    </div>
  );
}
