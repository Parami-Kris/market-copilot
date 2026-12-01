// Indian-style number formatting shared by the market screens.

export const price = (v: number | null | undefined, digits = 2) =>
  v == null ? "—" : v.toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const signed = (v: number, digits = 2) => `${v >= 0 ? "+" : "−"}${price(Math.abs(v), digits)}`;

export const pct = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(2)}%`;

/** ₹ amounts in crore / lakh crore, the way Indian apps show market caps. */
export function crore(v: number | null | undefined): string {
  if (v == null) return "—";
  if (Math.abs(v) >= 1e12) return `₹${(v / 1e12).toFixed(2)} L Cr`;
  if (Math.abs(v) >= 1e7) return `₹${(v / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 0 })} Cr`;
  return `₹${price(v)}`;
}

/** Share volumes: 1.2 Cr, 34.5 L, 12,300. */
export function volume(v: number | null | undefined): string {
  if (v == null) return "—";
  if (v >= 1e7) return `${(v / 1e7).toFixed(2)} Cr`;
  if (v >= 1e5) return `${(v / 1e5).toFixed(2)} L`;
  return v.toLocaleString("en-IN");
}

/** India VIX falling is the calm direction; colour by meaning, not sign. */
export function toneOf(symbol: string, change: number): "up" | "down" | "flat" {
  if (change === 0) return "flat";
  const good = change > 0 !== symbol.includes("VIX");
  return good ? "up" : "down";
}

export function ago(ts: number | null, now: number): string {
  if (!ts) return "";
  const s = Math.max(0, Math.round((now - ts) / 1000));
  return s < 5 ? "just now" : s < 60 ? `${s}s ago` : `${Math.round(s / 60)}m ago`;
}

/** /i/<symbol> route for an index (^NSEI) or stock (RELIANCE.NS). */
export const instrumentPath = (symbol: string) => `/i/${encodeURIComponent(symbol)}`;
