import { useState } from "react";
import { sendChat } from "../api";

interface Message {
  role: "user" | "assistant";
  text: string;
  route?: string;
}

const ROUTE_LABELS: Record<string, string> = {
  kb: "Knowledge base",
  web: "Web search",
  risk: "Risk model",
  market: "Live quote",
  research: "Stock research",
};

export default function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const query = input.trim();
    if (!query || loading) return;

    setMessages((prev) => [...prev, { role: "user", text: query }]);
    setInput("");
    setLoading(true);
    setError(null);

    try {
      const result = await sendChat(query);
      setMessages((prev) => [...prev, { role: "assistant", text: result.response, route: result.route }]);
    } catch {
      setError("Couldn't reach the backend — is it running on port 8000?");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="chat-page">
      <div className="chat-log">
        {messages.length === 0 && (
          <p className="chat-empty">
            Ask about a stock's risk, fundamentals, live price, or general investing questions.
          </p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`chat-bubble chat-bubble--${m.role}`}>
            {m.role === "assistant" && m.route && (
              <span className="chat-route-badge">{ROUTE_LABELS[m.route] ?? m.route}</span>
            )}
            <p>{m.text}</p>
          </div>
        ))}
        {loading && <div className="chat-bubble chat-bubble--assistant chat-bubble--loading">thinking…</div>}
      </div>

      {error && <p className="chat-error">{error}</p>}

      <form className="chat-input-row" onSubmit={handleSubmit}>
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="e.g. how risky is RELIANCE right now?"
          disabled={loading}
        />
        <button type="submit" disabled={loading || !input.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}
