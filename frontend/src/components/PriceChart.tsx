import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AreaSeries,
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createChart,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type MouseEventParams,
  type SeriesType,
  type UTCTimestamp,
} from "lightweight-charts";
import { getChart, type Candle, type ChartRange } from "../api";
import { pct, price, signed, volume } from "../format";
import { usePoll } from "../hooks/usePoll";
import { bollinger, ema, macd, rsi, sma, vwap, type Series } from "../indicators";
import {
  AreaChartIcon,
  CameraIcon,
  CandlesIcon,
  CheckIcon,
  CloseIcon,
  CursorIcon,
  ExpandIcon,
  FunctionIcon,
  HLineIcon,
  RulerIcon,
  ShrinkIcon,
  TrashIcon,
  TrendLineIcon,
  UndoIcon,
} from "./Icons";

const RANGES: ChartRange[] = ["1D", "1W", "1M", "6M", "1Y", "5Y"];
const RANGE_LABEL: Record<ChartRange, string> = {
  "1D": "Today",
  "1W": "Past week",
  "1M": "Past month",
  "6M": "Past 6 months",
  "1Y": "Past year",
  "5Y": "Past 5 years",
};
const INTRADAY = new Set<ChartRange>(["1D", "1W", "1M"]);
// Intraday ranges keep moving; the long ones barely change within a session.
const POLL_MS: Record<ChartRange, number> = { "1D": 10_000, "1W": 60_000, "1M": 60_000, "6M": 600_000, "1Y": 600_000, "5Y": 600_000 };
// The chart library draws times in UTC; shift by IST so axes read like NSE's clock.
const IST_OFFSET_S = 5.5 * 3600;

type ChartType = "area" | "candles";
type Tool = "cursor" | "hline" | "trend" | "measure";
type IndicatorId = "sma20" | "sma50" | "ema20" | "bb" | "vwap" | "rsi" | "macd";

const INDICATORS: { id: IndicatorId; label: string; hint: string; color: string; pane?: boolean }[] = [
  { id: "sma20", label: "SMA 20", hint: "Average of the last 20 bars", color: "#f5a524" },
  { id: "sma50", label: "SMA 50", hint: "Average of the last 50 bars", color: "#4cc9f0" },
  { id: "ema20", label: "EMA 20", hint: "20-bar average weighted to recent bars", color: "#c77dff" },
  { id: "bb", label: "Bollinger Bands", hint: "20-bar average ± 2 standard deviations", color: "#8b93a7" },
  { id: "vwap", label: "VWAP", hint: "Volume-weighted average price, resets daily", color: "#ff7ab6" },
  { id: "rsi", label: "RSI 14", hint: "Momentum, 0–100: above 70 stretched, below 30 washed out", color: "#7b8cff", pane: true },
  { id: "macd", label: "MACD", hint: "Trend momentum: 12/26 EMA gap vs its 9-bar signal", color: "#4cc9f0", pane: true },
];
const INDICATOR_KEY = "mmb.chart.indicators";
const TYPE_KEY = "mmb.chart.type";

interface Point {
  t: number; // chart time (IST-shifted seconds)
  p: number;
}
interface Drawings {
  hlines: number[];
  trends: { range: ChartRange; a: Point; b: Point }[];
  /** Kinds in the order they were added, for undo. */
  order?: ("h" | "t")[];
}
const drawingsKey = (symbol: string) => `mmb.chart.drawings.${symbol}`;

function loadJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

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
      : INTRADAY.has(range)
        ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }
        : { day: "numeric", month: "short", year: "numeric" };
  return d.toLocaleString("en-IN", { ...opts, timeZone: "Asia/Kolkata" });
}

function duration(seconds: number): string {
  const days = seconds / 86400;
  if (days >= 60) return `${Math.round(days / 30)} months`;
  if (days >= 2) return `${Math.round(days)} days`;
  const hours = seconds / 3600;
  return hours >= 1 ? `${hours.toFixed(1)} h` : `${Math.round(seconds / 60)} min`;
}

const toLine = (times: UTCTimestamp[], values: Series) =>
  values.flatMap((v, i) => (v == null ? [] : [{ time: times[i], value: v }]));

interface Props {
  symbol: string;
  /** Previous session close: the 1D baseline and colour reference. */
  prevClose?: number;
  /** India VIX: a fall is the "good" (calm) direction. */
  invertTone?: boolean;
}

export default function PriceChart({ symbol, prevClose, invertTone = false }: Props) {
  const [range, setRange] = useState<ChartRange>("1D");
  const [chartType, setChartType] = useState<ChartType>(() => loadJson<ChartType>(TYPE_KEY, "area"));
  const [active, setActive] = useState<IndicatorId[]>(() => loadJson<IndicatorId[]>(INDICATOR_KEY, []));
  const [menuOpen, setMenuOpen] = useState(false);
  const [menuPos, setMenuPos] = useState({ top: 0, left: 0 });
  const menuBtn = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLUListElement>(null);
  const [tool, setTool] = useState<Tool>("cursor");
  const [drawings, setDrawings] = useState<Drawings>(() => loadJson(drawingsKey(symbol), { hlines: [], trends: [] }));
  const [pending, setPending] = useState<Point | null>(null);
  const [measure, setMeasure] = useState<{ a: Point; b: Point } | null>(null);
  const [hover, setHover] = useState<Candle | null>(null);
  const [fullscreen, setFullscreen] = useState(false);

  const key = `${symbol}:${range}`;
  // Each response is tagged with the range it was fetched for: right after a
  // range switch the poll still holds the previous range's candles, and the
  // chart must not draw (or fit to) those as if they were the new range.
  const poll = usePoll(() => getChart(symbol, range).then((c) => ({ key, candles: c })), POLL_MS[range], key);
  const candles = poll.data?.key === key ? poll.data.candles : null;
  const error = poll.error;

  const wrap = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const areaRef = useRef<ISeriesApi<"Area"> | null>(null);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const indicatorSeries = useRef<ISeriesApi<SeriesType>[]>([]);
  const drawingSeries = useRef<ISeriesApi<"Line">[]>([]);
  const priceLines = useRef<IPriceLine[]>([]);
  const previewRef = useRef<ISeriesApi<"Line"> | null>(null);
  const previewTag = useRef("");
  const byTime = useRef(new Map<number, Candle>());
  const timesRef = useRef<number[]>([]);
  const fittedFor = useRef<string>("");
  // Latest tool state for the chart's click/move handlers (subscribed once).
  const toolState = useRef({ tool, pending, range });
  toolState.current = { tool, pending, range };

  const base = range === "1D" && prevClose ? prevClose : candles?.[0]?.o ?? candles?.[0]?.c;
  const last = candles?.length ? candles[candles.length - 1].c : undefined;
  const change = last != null && base ? last - base : 0;
  const rising = invertTone ? change <= 0 : change >= 0;
  const hasVolume = useMemo(() => Boolean(candles?.some((c) => c.v > 0)), [candles]);
  const vwapAvailable = INTRADAY.has(range) && hasVolume;
  const panes = active.filter((id) => INDICATORS.find((i) => i.id === id)?.pane).length;

  // Bar time under the pointer; clicks past either end snap to the nearest bar.
  const timeAt = (param: MouseEventParams): number | null => {
    if (param.time) return param.time as number;
    const ts = timesRef.current;
    const logical = param.point && chartRef.current?.timeScale().coordinateToLogical(param.point.x);
    if (logical == null || !ts.length) return null;
    return ts[Math.max(0, Math.min(ts.length - 1, Math.round(logical)))];
  };
  const timeAtRef = useRef(timeAt);
  timeAtRef.current = timeAt;

  const mainSeries = useCallback(
    () => (chartType === "candles" ? candleRef.current : areaRef.current) as ISeriesApi<SeriesType> | null,
    [chartType],
  );

  // Per-symbol drawings, reloaded on symbol change and saved on every edit.
  useEffect(() => setDrawings(loadJson(drawingsKey(symbol), { hlines: [], trends: [] })), [symbol]);
  useEffect(() => localStorage.setItem(drawingsKey(symbol), JSON.stringify(drawings)), [symbol, drawings]);
  useEffect(() => localStorage.setItem(INDICATOR_KEY, JSON.stringify(active)), [active]);
  useEffect(() => localStorage.setItem(TYPE_KEY, JSON.stringify(chartType)), [chartType]);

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
        panes: { separatorColor: cssVar("--border"), separatorHoverColor: withAlpha(cssVar("--accent"), 0.3) },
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
    candleRef.current = chart.addSeries(CandlestickSeries, {
      upColor: cssVar("--up"),
      downColor: cssVar("--down"),
      wickUpColor: cssVar("--up"),
      wickDownColor: cssVar("--down"),
      borderVisible: false,
      priceLineVisible: false,
      visible: false,
    });
    volRef.current = chart.addSeries(HistogramSeries, {
      priceScaleId: "volume",
      priceFormat: { type: "volume" },
      lastValueVisible: false,
      priceLineVisible: false,
    });
    chart.priceScale("volume").applyOptions({ scaleMargins: { top: 0.84, bottom: 0 }, visible: false });
    // Preview of a trend line or measurement while the second point is chosen.
    previewRef.current = chart.addSeries(LineSeries, {
      color: cssVar("--accent"),
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
      autoscaleInfoProvider: () => null,
    });

    const onMove = (param: MouseEventParams) => {
      setHover(param.time ? byTime.current.get(param.time as number) ?? null : null);
      const { tool: t, pending: start } = toolState.current;
      const series = areaRef.current?.options().visible ? areaRef.current : candleRef.current;
      const snapped = timeAtRef.current(param);
      if (start && (t === "trend" || t === "measure") && snapped != null && param.point && series) {
        const p = series.coordinateToPrice(param.point.y);
        const time = snapped;
        // setData re-fires the crosshair event, so only redraw when the end
        // point actually moved (otherwise this loops forever).
        const tag = `${time}:${p == null ? "" : p.toFixed(2)}`;
        if (p != null && time !== start.t && tag !== previewTag.current) {
          previewTag.current = tag;
          const pts = [start, { t: time, p }].sort((x, y) => x.t - y.t);
          previewRef.current?.setData(pts.map((q) => ({ time: q.t as UTCTimestamp, value: q.p })));
        }
      }
    };
    chart.subscribeCrosshairMove(onMove);
    chartRef.current = chart;
    return () => {
      chart.unsubscribeCrosshairMove(onMove);
      chart.remove();
      chartRef.current = null;
      indicatorSeries.current = [];
      drawingSeries.current = [];
      priceLines.current = [];
    };
  }, []);

  // Clicks place drawings according to the selected tool.
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const onClick = (param: MouseEventParams) => {
      const { tool: t, pending: start, range: r } = toolState.current;
      if (t === "cursor" || !param.point || (param.paneIndex ?? 0) !== 0) return;
      const series = mainSeries();
      const p = series?.coordinateToPrice(param.point.y);
      if (p == null) return;
      if (t === "hline") {
        setDrawings((d) => ({ ...d, hlines: [...d.hlines, Math.round(p * 100) / 100], order: [...(d.order ?? []), "h"] }));
        setTool("cursor");
        return;
      }
      const time = timeAtRef.current(param);
      if (time == null) return;
      const point = { t: time, p: Math.round(p * 100) / 100 };
      if (!start) {
        setPending(point);
        setMeasure(null);
        return;
      }
      if (point.t === start.t) return;
      const [a, b] = [start, point].sort((x, y) => x.t - y.t);
      if (t === "trend") setDrawings((d) => ({ ...d, trends: [...d.trends, { range: r, a, b }], order: [...(d.order ?? []), "t"] }));
      else setMeasure({ a: start, b: point });
      setPending(null);
      previewRef.current?.setData([]);
      if (t === "trend") setTool("cursor");
    };
    chart.subscribeClick(onClick);
    return () => chart.unsubscribeClick(onClick);
  }, [mainSeries]);

  // Esc cancels the current tool.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setTool("cursor");
      setPending(null);
      setMeasure(null);
      setMenuOpen(false);
      previewRef.current?.setData([]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // The toolbar scrolls sideways on small screens, so the menu is fixed-
  // positioned under its button rather than clipped inside the toolbar.
  useEffect(() => {
    if (!menuOpen) return;
    const r = menuBtn.current?.getBoundingClientRect();
    if (r) setMenuPos({ top: r.bottom, left: Math.max(8, Math.min(r.left, window.innerWidth - 308)) });
    const close = (e: Event) => {
      const target = e.target as Node;
      if (!menuRef.current?.contains(target) && !menuBtn.current?.contains(target)) setMenuOpen(false);
    };
    const shut = () => setMenuOpen(false);
    document.addEventListener("pointerdown", close);
    window.addEventListener("resize", shut);
    window.addEventListener("scroll", shut, true);
    return () => {
      document.removeEventListener("pointerdown", close);
      window.removeEventListener("resize", shut);
      window.removeEventListener("scroll", shut, true);
    };
  }, [menuOpen]);

  useEffect(() => {
    const onChange = () => setFullscreen(document.fullscreenElement === wrap.current);
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  const times = useMemo(() => (candles ?? []).map((c) => (c.t + IST_OFFSET_S) as UTCTimestamp), [candles]);

  // Price data (and colours, which follow the period's direction).
  useEffect(() => {
    const chart = chartRef.current;
    const area = areaRef.current;
    const bars = candleRef.current;
    const vol = volRef.current;
    if (!chart || !area || !bars || !vol || !candles) return;
    byTime.current = new Map(candles.map((c, i) => [times[i] as number, c]));
    timesRef.current = times as number[];
    const color = cssVar(rising ? "--up" : "--down");
    area.applyOptions({
      visible: chartType === "area",
      lineColor: color,
      topColor: withAlpha(color, 0.28),
      bottomColor: withAlpha(color, 0.01),
      crosshairMarkerBorderColor: cssVar("--surface"),
      crosshairMarkerBackgroundColor: color,
    });
    bars.applyOptions({ visible: chartType === "candles" });
    area.setData(candles.map((c, i) => ({ time: times[i], value: c.c })));
    bars.setData(candles.map((c, i) => ({ time: times[i], open: c.o, high: c.h, low: c.l, close: c.c })));
    vol.setData(
      hasVolume
        ? candles.map((c, i) => ({ time: times[i], value: c.v, color: withAlpha(cssVar(c.c >= c.o ? "--up" : "--down"), 0.35) }))
        : [],
    );
    chart.applyOptions({ timeScale: { timeVisible: INTRADAY.has(range), secondsVisible: false } });

    // Fit once per range so a poll doesn't undo the user's zoom.
    if (fittedFor.current !== key) {
      chart.timeScale().fitContent();
      fittedFor.current = key;
    }
  }, [candles, times, rising, hasVolume, range, key, chartType]);

  // Indicators: rebuilt whenever the data or the selection changes.
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    indicatorSeries.current.forEach((s) => chart.removeSeries(s));
    indicatorSeries.current = [];
    while (chart.panes().length > 1) chart.removePane(chart.panes().length - 1);
    if (!candles?.length) return;

    const closes = candles.map((c) => c.c);
    const line = (values: Series, color: string, pane = 0, extra: object = {}) => {
      const s = chart.addSeries(
        LineSeries,
        { color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, ...extra },
        pane,
      );
      s.setData(toLine(times, values));
      indicatorSeries.current.push(s);
      return s;
    };
    const color = (id: IndicatorId) => INDICATORS.find((i) => i.id === id)!.color;
    let pane = 0;
    for (const id of active) {
      if (id === "sma20") line(sma(closes, 20), color(id));
      if (id === "sma50") line(sma(closes, 50), color(id));
      if (id === "ema20") line(ema(closes, 20), color(id));
      if (id === "vwap" && vwapAvailable) line(vwap(candles), color(id), 0, { lineStyle: LineStyle.Dashed });
      if (id === "bb") {
        const b = bollinger(closes);
        const c = withAlpha(color(id), 0.9);
        line(b.upper, c, 0, { lineWidth: 1 });
        line(b.mid, withAlpha(color(id), 0.6), 0, { lineWidth: 1, lineStyle: LineStyle.Dotted });
        line(b.lower, c, 0, { lineWidth: 1 });
      }
      if (id === "rsi") {
        pane += 1;
        const s = line(rsi(closes), color(id), pane, { lastValueVisible: true });
        for (const level of [70, 30])
          s.createPriceLine({ price: level, color: cssVar("--text-3"), lineStyle: LineStyle.Dotted, lineWidth: 1, axisLabelVisible: true, title: "" });
      }
      if (id === "macd") {
        pane += 1;
        const m = macd(closes);
        const hist = chart.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, pane);
        hist.setData(
          m.hist.flatMap((v, i) =>
            v == null ? [] : [{ time: times[i], value: v, color: withAlpha(cssVar(v >= 0 ? "--up" : "--down"), 0.5) }],
          ),
        );
        indicatorSeries.current.push(hist);
        line(m.macd, color(id), pane, { lineWidth: 1, lastValueVisible: true });
        line(m.signal, "#f5a524", pane, { lineWidth: 1 });
      }
    }
    // Price pane keeps most of the height; each indicator pane gets a strip.
    chart.panes().forEach((p, i) => p.setStretchFactor(i === 0 ? 3 : 1));
  }, [candles, times, active, vwapAvailable]);

  // Drawings and the previous-close line, attached to the visible price series.
  useEffect(() => {
    const chart = chartRef.current;
    const series = mainSeries();
    if (!chart || !series || !candles) return;
    for (const s of [areaRef.current, candleRef.current]) priceLines.current.forEach((l) => s?.removePriceLine(l));
    priceLines.current = [];
    drawingSeries.current.forEach((s) => chart.removeSeries(s));
    drawingSeries.current = [];

    const accent = cssVar("--accent");
    if (range === "1D" && prevClose)
      priceLines.current.push(
        series.createPriceLine({ price: prevClose, color: cssVar("--text-3"), lineStyle: LineStyle.Dotted, lineWidth: 1, axisLabelVisible: false, title: "Prev close" }),
      );
    for (const p of drawings.hlines)
      priceLines.current.push(series.createPriceLine({ price: p, color: accent, lineWidth: 1, lineStyle: LineStyle.Solid, axisLabelVisible: true, title: "" }));

    // Trend lines live in the range they were drawn in (bar times differ per range).
    const inRange = new Set(times as number[]);
    for (const tr of drawings.trends) {
      if (tr.range !== range || !inRange.has(tr.a.t) || !inRange.has(tr.b.t)) continue;
      const s = chart.addSeries(LineSeries, {
        color: accent,
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
        autoscaleInfoProvider: () => null,
      });
      s.setData([tr.a, tr.b].map((q) => ({ time: q.t as UTCTimestamp, value: q.p })));
      drawingSeries.current.push(s);
    }
  }, [drawings, candles, times, range, prevClose, mainSeries]);

  // Tool changes reset any half-finished drawing.
  useEffect(() => {
    setPending(null);
    previewRef.current?.setData([]);
    chartRef.current?.applyOptions({ crosshair: { mode: tool === "cursor" ? CrosshairMode.Magnet : CrosshairMode.Normal } });
  }, [tool, range]);

  const toggleIndicator = (id: IndicatorId) =>
    setActive((a) => (a.includes(id) ? a.filter((x) => x !== id) : [...a, id]));

  const undo = () =>
    setDrawings((d) => {
      const order = d.order ?? [];
      const lastKind = order[order.length - 1] ?? (d.trends.length ? "t" : "h");
      const rest = order.slice(0, -1);
      return lastKind === "t" ? { ...d, trends: d.trends.slice(0, -1), order: rest } : { ...d, hlines: d.hlines.slice(0, -1), order: rest };
    });

  const screenshot = () => {
    const canvas = chartRef.current?.takeScreenshot();
    if (!canvas) return;
    const a = document.createElement("a");
    a.href = canvas.toDataURL("image/png");
    a.download = `${symbol.replace("^", "")}-${range}.png`;
    a.click();
  };

  const toggleFullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void wrap.current?.requestFullscreen();
  };

  const drawingCount = drawings.hlines.length + drawings.trends.length;
  const toolHint =
    tool === "hline"
      ? "Click the chart to place a horizontal line"
      : tool === "trend"
        ? pending
          ? "Click the second point"
          : "Click the first point of the trend line"
        : tool === "measure"
          ? pending
            ? "Click the second point"
            : "Click two points to measure the move"
          : null;

  const hoverChange = hover && base ? hover.c - base : null;
  const measureResult = measure && (() => {
    const [a, b] = [measure.a, measure.b].sort((x, y) => x.t - y.t);
    const idx = (t: number) => (times as number[]).indexOf(t);
    return { diff: b.p - a.p, pctChange: ((b.p - a.p) / a.p) * 100, bars: Math.abs(idx(b.t) - idx(a.t)), span: b.t - a.t };
  })();

  return (
    <div className={`price-chart${fullscreen ? " is-fullscreen" : ""}`} ref={wrap}>
      <div className="chart-toolbar" role="toolbar" aria-label="Chart tools">
        <div className="chart-toolbar__group" role="radiogroup" aria-label="Chart type">
          <button type="button" className={chartType === "area" ? "is-active" : ""} onClick={() => setChartType("area")} title="Area chart" aria-label="Area chart">
            <AreaChartIcon size={16} />
          </button>
          <button type="button" className={chartType === "candles" ? "is-active" : ""} onClick={() => setChartType("candles")} title="Candlesticks" aria-label="Candlesticks">
            <CandlesIcon size={16} />
          </button>
        </div>

        <div className="chart-toolbar__menu">
          <button ref={menuBtn} type="button" className={`chart-toolbar__text${menuOpen ? " is-active" : ""}`} onClick={() => setMenuOpen((o) => !o)} aria-expanded={menuOpen}>
            <FunctionIcon size={16} /> Indicators{active.length > 0 && <span className="chart-toolbar__count">{active.length}</span>}
          </button>
          {menuOpen && (
            <ul ref={menuRef} className="indicator-menu" role="menu" style={menuPos}>
              {INDICATORS.map((ind) => {
                const disabled = ind.id === "vwap" && !vwapAvailable;
                const on = active.includes(ind.id);
                return (
                  <li key={ind.id}>
                    <button type="button" role="menuitemcheckbox" aria-checked={on} disabled={disabled} onClick={() => toggleIndicator(ind.id)}>
                      <span className="indicator-menu__swatch" style={{ background: ind.color }} />
                      <span className="indicator-menu__text">
                        <strong>{ind.label}</strong>
                        <span>{disabled ? "Intraday ranges with volume only" : ind.hint}</span>
                      </span>
                      {on && <CheckIcon size={15} />}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <span className="chart-toolbar__sep" />

        <div className="chart-toolbar__group" role="radiogroup" aria-label="Drawing tool">
          {(
            [
              ["cursor", CursorIcon, "Crosshair"],
              ["hline", HLineIcon, "Horizontal line"],
              ["trend", TrendLineIcon, "Trend line"],
              ["measure", RulerIcon, "Measure"],
            ] as const
          ).map(([id, Ico, label]) => (
            <button key={id} type="button" className={tool === id ? "is-active" : ""} onClick={() => setTool(id)} title={label} aria-label={label}>
              <Ico size={16} />
            </button>
          ))}
          <button type="button" onClick={undo} disabled={!drawingCount} title="Undo last drawing" aria-label="Undo last drawing">
            <UndoIcon size={16} />
          </button>
          <button type="button" onClick={() => setDrawings({ hlines: [], trends: [] })} disabled={!drawingCount} title="Clear drawings" aria-label="Clear drawings">
            <TrashIcon size={16} />
          </button>
        </div>

        <div className="chart-toolbar__group chart-toolbar__end">
          <button type="button" onClick={screenshot} title="Save as image" aria-label="Save chart as image">
            <CameraIcon size={16} />
          </button>
          <button type="button" onClick={toggleFullscreen} title={fullscreen ? "Exit full screen" : "Full screen"} aria-label="Toggle full screen">
            {fullscreen ? <ShrinkIcon size={16} /> : <ExpandIcon size={16} />}
          </button>
        </div>
      </div>

      <div className="price-chart__legend">
        {hover ? (
          <span className="ohlc">
            <span>O <b>{price(hover.o)}</b></span>
            <span>H <b>{price(hover.h)}</b></span>
            <span>L <b>{price(hover.l)}</b></span>
            <span>C <b>{price(hover.c)}</b></span>
            {hasVolume && <span>Vol <b>{volume(hover.v)}</b></span>}
            {hoverChange != null && (
              <span className={`tone-${(invertTone ? hoverChange <= 0 : hoverChange >= 0) ? "up" : "down"}`}>
                {pct((hoverChange / base!) * 100)}
              </span>
            )}
            <span className="price-chart__when">{formatTime(hover.t + IST_OFFSET_S, range)}</span>
          </span>
        ) : last != null && base ? (
          <>
            <span className={`price-chart__chg tone-${rising ? "up" : "down"}`}>
              {signed(change)} ({pct((change / base) * 100)})
            </span>
            <span className="price-chart__when">{RANGE_LABEL[range]}</span>
          </>
        ) : (
          <span className="price-chart__when">{error ? "Chart unavailable right now" : "Loading chart…"}</span>
        )}
      </div>

      {(active.length > 0 || toolHint || measureResult) && (
        <div className="chart-chips">
          {active.map((id) => {
            const ind = INDICATORS.find((i) => i.id === id)!;
            if (id === "vwap" && !vwapAvailable) return null;
            return (
              <button key={id} type="button" className="chart-chip" onClick={() => toggleIndicator(id)} title={`Remove ${ind.label}`}>
                <span className="indicator-menu__swatch" style={{ background: ind.color }} />
                {ind.label}
                <CloseIcon size={12} />
              </button>
            );
          })}
          {toolHint && <span className="chart-hint">{toolHint} · Esc to cancel</span>}
          {measureResult && (
            <span className={`chart-measure tone-${measureResult.diff >= 0 ? "up" : "down"}`}>
              {signed(measureResult.diff)} ({pct(measureResult.pctChange)}) · {measureResult.bars} bars · {duration(measureResult.span)}
              <button type="button" onClick={() => setMeasure(null)} aria-label="Clear measurement">
                <CloseIcon size={12} />
              </button>
            </span>
          )}
        </div>
      )}

      <div
        className={`price-chart__canvas${panes ? ` has-panes-${Math.min(panes, 2)}` : ""}${tool !== "cursor" ? " is-drawing" : ""}`}
        ref={box}
      >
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
              setMeasure(null);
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
