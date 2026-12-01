import { useEffect, useMemo, useRef, useState } from "react";
import {
  AreaSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type MouseEventParams,
  type UTCTimestamp,
} from "lightweight-charts";
import { getChart, type Candle, type ChartRange } from "../api";
import { pct, price, signed } from "../format";
import { usePoll } from "../hooks/usePoll";

const RANGES: ChartRange[] = ["1D", "1W", "1M", "6M", "1Y", "5Y"];
const RANGE_LABEL: Record<ChartRange, string> = {
  "1D": "Today",
  "1W": "Past week",
  "1M": "Past month",
  "6M": "Past 6 months",
  "1Y": "Past year",
  "5Y": "Past 5 years",
};
// Intraday ranges keep moving; the long ones barely change within a session.
const POLL_MS: Record<ChartRange, number> = { "1D": 10_000, "1W": 60_000, "1M": 60_000, "6M": 600_000, "1Y": 600_000, "5Y": 600_000 };
// The chart library draws times in UTC; shift by IST so axes read like NSE's clock.
const IST_OFFSET_S = 5.5 * 3600;

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// Theme tokens are #rrggbb; the chart library wants plain rgba() strings.
function withAlpha(hex: string, alpha: number): string {
  const n = parseInt(hex.replace("#", ""), 16);
  if (Number.isNaN(n)) return hex;
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

function formatTime(t: number, range: ChartRange): string {
  const d = new Date((t - IST_OFFSET_S) * 1000);
  const opts: Intl.DateTimeFormatOptions =
    range === "1D"
      ? { hour: "2-digit", minute: "2-digit" }
      : range === "1W" || range === "1M"
        ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }
        : { day: "numeric", month: "short", year: "numeric" };
  return d.toLocaleString("en-IN", { ...opts, timeZone: "Asia/Kolkata" });
}

interface Props {
  symbol: string;
  /** Previous session close: the 1D baseline and colour reference. */
  prevClose?: number;
  /** India VIX: a fall is the "good" (calm) direction. */
  invertTone?: boolean;
}

export default function PriceChart({ symbol, prevClose, invertTone = false }: Props) {
  const [range, setRange] = useState<ChartRange>("1D");
  const [hover, setHover] = useState<{ value: number; time: number } | null>(null);
  const key = `${symbol}:${range}`;
  // Each response is tagged with the range it was fetched for: right after a
  // range switch the poll still holds the previous range's candles, and the
  // chart must not draw (or fit to) those as if they were the new range.
  const poll = usePoll(() => getChart(symbol, range).then((c) => ({ key, candles: c })), POLL_MS[range], key);
  const candles = poll.data?.key === key ? poll.data.candles : null;
  const error = poll.error;

  const box = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const areaRef = useRef<ISeriesApi<"Area"> | null>(null);
  const volRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const baseRef = useRef<IPriceLine | null>(null);
  const fittedFor = useRef<string>("");

  const base = range === "1D" && prevClose ? prevClose : candles?.[0]?.o ?? candles?.[0]?.c;
  const last = candles?.length ? candles[candles.length - 1].c : undefined;
  const change = last != null && base ? last - base : 0;
  const rising = invertTone ? change <= 0 : change >= 0;
  const hasVolume = useMemo(() => Boolean(candles?.some((c) => c.v > 0)), [candles]);

  // Create the chart once per mount.
  useEffect(() => {
    if (!box.current) return;
    const chart = createChart(box.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: cssVar("--text-3"),
        fontFamily: cssVar("--font"),
        attributionLogo: false,
      },
      grid: { vertLines: { visible: false }, horzLines: { color: withAlpha(cssVar("--border"), 0.6) } },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.12, bottom: 0.18 } },
      timeScale: { borderVisible: false, rightOffset: 2 },
      crosshair: {
        mode: CrosshairMode.Magnet,
        vertLine: { color: cssVar("--text-3"), style: LineStyle.Dashed, labelVisible: false },
        horzLine: { color: cssVar("--text-3"), style: LineStyle.Dashed },
      },
      handleScale: { axisPressedMouseMove: false },
    });
    areaRef.current = chart.addSeries(AreaSeries, { lineWidth: 2, priceLineVisible: false, lastValueVisible: true });
    volRef.current = chart.addSeries(HistogramSeries, {
      priceScaleId: "volume",
      priceFormat: { type: "volume" },
      lastValueVisible: false,
      priceLineVisible: false,
    });
    chart.priceScale("volume").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 }, visible: false });

    const onMove = (param: MouseEventParams) => {
      const point = areaRef.current && param.seriesData.get(areaRef.current);
      if (!param.time || !point || !("value" in point)) setHover(null);
      else setHover({ value: point.value, time: param.time as number });
    };
    chart.subscribeCrosshairMove(onMove);
    chartRef.current = chart;
    return () => {
      chart.unsubscribeCrosshairMove(onMove);
      chart.remove();
      chartRef.current = null;
      baseRef.current = null;
    };
  }, []);

  // Push data (and colours, which follow the period's direction).
  useEffect(() => {
    const chart = chartRef.current;
    const area = areaRef.current;
    const vol = volRef.current;
    if (!chart || !area || !vol || !candles) return;
    const color = cssVar(rising ? "--up" : "--down");
    area.applyOptions({
      lineColor: color,
      topColor: withAlpha(color, 0.28),
      bottomColor: withAlpha(color, 0.01),
      crosshairMarkerBorderColor: cssVar("--surface"),
      crosshairMarkerBackgroundColor: color,
    });
    const t = (c: Candle) => (c.t + IST_OFFSET_S) as UTCTimestamp;
    area.setData(candles.map((c) => ({ time: t(c), value: c.c })));
    vol.setData(
      hasVolume
        ? candles.map((c) => ({ time: t(c), value: c.v, color: withAlpha(cssVar(c.c >= c.o ? "--up" : "--down"), 0.35) }))
        : [],
    );
    chart.applyOptions({ timeScale: { timeVisible: range === "1D" || range === "1W" || range === "1M", secondsVisible: false } });

    if (baseRef.current) area.removePriceLine(baseRef.current);
    baseRef.current =
      range === "1D" && prevClose
        ? area.createPriceLine({
            price: prevClose,
            color: cssVar("--text-3"),
            lineStyle: LineStyle.Dotted,
            lineWidth: 1,
            axisLabelVisible: false,
            title: "Prev close",
          })
        : null;

    // Fit once per range so a poll doesn't undo the user's zoom.
    if (fittedFor.current !== key) {
      chart.timeScale().fitContent();
      fittedFor.current = key;
    }
  }, [candles, rising, hasVolume, range, prevClose, key]);

  const shown = hover?.value ?? last;
  const shownChange = shown != null && base ? shown - base : null;

  return (
    <div className="price-chart">
      <div className="price-chart__legend">
        {range === "1D" && !hover && candles ? (
          <span className="price-chart__when">Hover or drag across the chart to see any minute's price</span>
        ) : shown != null && shownChange != null ? (
          <>
            <span className={`price-chart__chg tone-${(invertTone ? shownChange <= 0 : shownChange >= 0) ? "up" : "down"}`}>
              {signed(shownChange)} ({pct((shownChange / base!) * 100)})
            </span>
            <span className="price-chart__when">
              {hover ? `${price(hover.value)} · ${formatTime(hover.time, range)}` : RANGE_LABEL[range]}
            </span>
          </>
        ) : (
          <span className="price-chart__when">{error ? "Chart unavailable right now" : "Loading chart…"}</span>
        )}
      </div>
      <div className="price-chart__canvas" ref={box}>
        {!candles && !error && <div className="price-chart__loading" />}
      </div>
      <div className="range-tabs" role="tablist" aria-label="Chart range">
        {RANGES.map((r) => (
          <button
            key={r}
            type="button"
            role="tab"
            aria-selected={r === range}
            className={r === range ? "is-active" : ""}
            onClick={() => {
              setHover(null);
              setRange(r);
            }}
          >
            {r}
          </button>
        ))}
      </div>
    </div>
  );
}
