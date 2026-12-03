const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

export interface HistoryTurn {
  role: "user" | "assistant";
  text: string;
}

export interface Attachment {
  media_type: string;
  data: string; // base64, no data: prefix
  name: string;
}

export interface Source {
  title: string;
  url?: string | null;
  slug?: string | null;
}

export interface ChatResponse {
  route: string;
  response: string;
  understood_as?: string | null;
  data?: Record<string, unknown> | null;
  sources: Source[];
}

export interface ChatRequest {
  query: string;
  history?: HistoryTurn[];
  voice?: boolean;
  attachment?: Attachment | null;
  focus?: { symbol: string; name: string } | null;
}

async function errorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") return body.detail;
  } catch {
    // non-JSON error body
  }
  return `${fallback} (${res.status})`;
}

export async function sendChat(request: ChatRequest): Promise<ChatResponse> {
  const res = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
  if (!res.ok) throw new Error(await errorDetail(res, "chat request failed"));
  return res.json();
}

export interface StreamMeta {
  route: string;
  understood_as?: string | null;
  data?: Record<string, unknown> | null;
  sources: Source[];
  prepared_ms: number;
}

export interface StreamHandlers {
  onMeta: (meta: StreamMeta) => void;
  onDelta: (text: string) => void;
  signal?: AbortSignal;
}

// /chat/stream speaks server-sent events over a POST, which EventSource
// can't do — so read the body stream and split events by hand.
export async function streamChat(request: ChatRequest, handlers: StreamHandlers): Promise<void> {
  const res = await fetch(`${API_BASE}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
    signal: handlers.signal,
  });
  if (!res.ok || !res.body) throw new Error(await errorDetail(res, "chat request failed"));

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let boundary: number;
    while ((boundary = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      const payload = data ? JSON.parse(data) : {};
      if (event === "meta") handlers.onMeta(payload);
      else if (event === "delta") handlers.onDelta(payload.text);
      else if (event === "error") throw new Error(payload.detail ?? "chat request failed");
    }
  }
}

export function speechStreamUrl(text: string): string {
  return `${API_BASE}/voice/tts/stream?text=${encodeURIComponent(text)}`;
}

export interface VoiceConfig {
  stt: boolean;
  tts: "server" | "browser";
}

export async function getVoiceConfig(): Promise<VoiceConfig> {
  const res = await fetch(`${API_BASE}/voice/config`);
  if (!res.ok) throw new Error(await errorDetail(res, "voice config failed"));
  return res.json();
}

export async function transcribe(audio: Blob): Promise<string> {
  const ext = audio.type.includes("mp4") ? "m4a" : audio.type.includes("ogg") ? "ogg" : "webm";
  const form = new FormData();
  form.append("audio", audio, `speech.${ext}`);
  const res = await fetch(`${API_BASE}/voice/stt`, { method: "POST", body: form });
  if (!res.ok) throw new Error(await errorDetail(res, "transcription failed"));
  return (await res.json()).text;
}

export interface KbDocSummary {
  slug: string;
  title: string;
}

export interface KbDoc extends KbDocSummary {
  content: string;
}

export async function listKbDocs(): Promise<KbDocSummary[]> {
  const res = await fetch(`${API_BASE}/kb/docs`);
  if (!res.ok) throw new Error(`kb docs list failed: ${res.status}`);
  return res.json();
}

export async function getKbDoc(slug: string): Promise<KbDoc> {
  const res = await fetch(`${API_BASE}/kb/docs/${encodeURIComponent(slug)}`);
  if (!res.ok) throw new Error(`kb doc fetch failed: ${res.status}`);
  return res.json();
}

export interface MarketStatus {
  open: boolean;
  now: string;
}

export interface Quote {
  symbol: string;
  name: string;
  last: number;
  prev_close: number;
  change: number;
  change_pct: number;
  updated: string;
  series: number[];
  source?: "firstock" | "yahoo";
}

export interface Mover {
  symbol: string;
  ticker: string;
  name: string;
  sector: string;
  last: number;
  change: number;
  change_pct: number;
  change_5d_pct: number;
}

export interface Candle {
  t: number;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

export type ChartRange = "1D" | "1W" | "1M" | "6M" | "1Y" | "5Y";

export interface Instrument extends Quote {
  kind: "index" | "stock";
  ticker: string;
  exchange: string | null;
  open?: number;
  high?: number;
  low?: number;
  volume?: number;
  long_name?: string | null;
  sector?: string | null;
  industry?: string | null;
  currency?: string | null;
  market_cap?: number | null;
  trailing_pe?: number | null;
  dividend_yield?: number | null;
  week52_high?: number | null;
  week52_low?: number | null;
  in_risk_universe: boolean;
  universe_sector?: string | null;
  status: MarketStatus;
}

export interface UniverseItem {
  symbol: string;
  ticker: string;
  name: string;
  kind: "index" | "stock";
  sector: string | null;
}

async function getJson<T>(path: string, what: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`);
  if (!res.ok) throw new Error(await errorDetail(res, `Couldn't load ${what}`));
  return res.json() as Promise<T>;
}

const q = encodeURIComponent;

export const getIndices = () => getJson<Quote[]>("/market/indices", "indices");
export const getQuotes = (symbols: string[]) => getJson<Quote[]>(`/market/quotes?symbols=${q(symbols.join(","))}`, "quotes");
export const getMovers = () => getJson<Mover[]>("/market/movers", "market movers");
export const getUniverse = () => getJson<UniverseItem[]>("/market/universe", "symbols");
export const getChart = (symbol: string, range: ChartRange) =>
  getJson<Candle[]>(`/market/chart?symbol=${q(symbol)}&range=${range}`, "chart");
export const getInstrument = (symbol: string) => getJson<Instrument>(`/market/instrument?symbol=${q(symbol)}`, "quote");
export const getStockRisk = (ticker: string) => getJson<Record<string, unknown>>(`/stocks/risk?ticker=${q(ticker)}`, "risk");
export const getStockFundamentals = (symbol: string) =>
  getJson<Record<string, unknown>>(`/stocks/fundamentals?symbol=${q(symbol)}`, "fundamentals");
