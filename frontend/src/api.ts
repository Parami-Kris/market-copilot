const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

export interface ChatResponse {
  route: string;
  response: string;
}

export async function sendChat(query: string): Promise<ChatResponse> {
  const res = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query }),
  });
  if (!res.ok) throw new Error(`chat request failed: ${res.status}`);
  return res.json();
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
