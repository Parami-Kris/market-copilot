import { useEffect, useRef, useState } from "react";
import { price } from "../format";

/** A number that flashes green/red for a moment whenever it ticks. */
export function LivePrice({ value, digits = 2, className = "" }: { value: number; digits?: number; className?: string }) {
  const prev = useRef(value);
  const [flash, setFlash] = useState<"up" | "down" | null>(null);
  useEffect(() => {
    if (value === prev.current) return;
    setFlash(value > prev.current ? "up" : "down");
    prev.current = value;
    const id = setTimeout(() => setFlash(null), 900);
    return () => clearTimeout(id);
  }, [value]);
  return <span className={`live-price ${flash ? `flash-${flash}` : ""} ${className}`}>{price(value, digits)}</span>;
}

export function Sparkline({
  series,
  tone,
  width = 96,
  height = 32,
  baseline,
}: {
  series: number[];
  tone: "up" | "down" | "flat";
  width?: number;
  height?: number;
  baseline?: number;
}) {
  if (series.length < 2) return <svg width={width} height={height} aria-hidden="true" />;
  const values = baseline != null ? [...series, baseline] : series;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const y = (v: number) => height - 2 - ((v - min) / span) * (height - 4);
  const pts = series.map((v, i) => [(i / (series.length - 1)) * width, y(v)]);
  const line = pts.map(([px, py], i) => `${i ? "L" : "M"}${px.toFixed(1)} ${py.toFixed(1)}`).join(" ");
  return (
    <svg className={`spark tone-${tone}`} viewBox={`0 0 ${width} ${height}`} width={width} height={height} aria-hidden="true">
      {baseline != null && <line x1="0" x2={width} y1={y(baseline)} y2={y(baseline)} className="spark__base" />}
      <path d={`${line} L${width} ${height} L0 ${height} Z`} className="spark__area" />
      <path d={line} className="spark__line" />
    </svg>
  );
}

/** Low ──●── High bar (day range, 52-week range). */
export function RangeBar({ label, low, high, value }: { label: string; low?: number | null; high?: number | null; value: number }) {
  if (low == null || high == null || high <= low) return null;
  const at = Math.min(100, Math.max(0, ((value - low) / (high - low)) * 100));
  return (
    <div className="range-bar">
      <div className="range-bar__label">{label}</div>
      <div className="range-bar__track">
        <span className="range-bar__fill" style={{ width: `${at}%` }} />
        <span className="range-bar__mark" style={{ left: `${at}%` }} />
      </div>
      <div className="range-bar__ends">
        <span>{price(low)}</span>
        <span>{price(high)}</span>
      </div>
    </div>
  );
}

export function StatusPill({ open }: { open: boolean | undefined }) {
  if (open === undefined) return null;
  return (
    <span className={`status-pill ${open ? "status-pill--open" : ""}`}>
      <i aria-hidden="true" />
      {open ? "Market open · live" : "Market closed"}
    </span>
  );
}

/** Open/closed pill from the NSE session clock (IST). */
export function MarketStatus() {
  const [open, setOpen] = useState<boolean | undefined>(undefined);
  useEffect(() => {
    const check = () => {
      // NSE regular session in IST, matching the server's status check.
      const ist = new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Kolkata" }));
      const mins = ist.getHours() * 60 + ist.getMinutes();
      setOpen(ist.getDay() > 0 && ist.getDay() < 6 && mins >= 9 * 60 + 15 && mins <= 15 * 60 + 30);
    };
    check();
    const id = setInterval(check, 30000);
    return () => clearInterval(id);
  }, []);
  return <StatusPill open={open} />;
}
