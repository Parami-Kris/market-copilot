import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import { Link, useSearchParams } from "react-router-dom";
import { getVoiceConfig, streamChat, transcribe } from "../api";
import type { Attachment, HistoryTurn, Source, VoiceConfig } from "../api";
import FundamentalsCard from "./FundamentalsCard";
import type { FundamentalsData } from "./FundamentalsCard";
import {
  ArrowRightIcon,
  BookIcon,
  ChartIcon,
  CheckIcon,
  CloseIcon,
  CopyIcon,
  GlobeIcon,
  HeadsetIcon,
  ImageIcon,
  PaperclipIcon,
  PlusIcon,
  PulseIcon,
  SendIcon,
  ShieldIcon,
  SparkIcon,
  VolumeIcon,
} from "./Icons";
import QuoteCard from "./QuoteCard";
import type { QuoteData } from "./QuoteCard";
import RiskCard from "./RiskCard";
import type { RiskData } from "./RiskCard";
import VoiceOrb from "./VoiceOrb";
import { Recorder, SpeechQueue } from "../voice";

interface Message {
  role: "user" | "assistant";
  text: string;
  route?: string;
  understoodAs?: string | null;
  data?: Record<string, unknown> | null;
  sources?: Source[];
  attachmentName?: string;
  spoken?: boolean;
}

type Status = "idle" | "listening" | "transcribing" | "thinking" | "answering" | "speaking";

const ROUTES: Record<string, { label: string; Icon: typeof ShieldIcon }> = {
  kb: { label: "Knowledge base", Icon: BookIcon },
  web: { label: "Live web search", Icon: GlobeIcon },
  risk: { label: "Risk model", Icon: ShieldIcon },
  market: { label: "Live quote", Icon: PulseIcon },
  research: { label: "Fundamentals", Icon: ChartIcon },
  document: { label: "Read your attachment", Icon: ImageIcon },
  chat: { label: "Assistant", Icon: SparkIcon },
};

const STATUS_TEXT: Record<Status, string> = {
  idle: "",
  listening: "Listening — just talk, I'll stop when you pause",
  transcribing: "Got it, transcribing…",
  thinking: "Thinking…",
  answering: "Writing…",
  speaking: "Speaking — tap the orb to interrupt",
};

const CAPABILITIES = [
  {
    Icon: ShieldIcon,
    title: "Risk check",
    text: "A trained model rates any NIFTY 50 stock Low, Medium or High risk for the next month.",
    prompt: "How risky is Reliance right now?",
  },
  {
    Icon: ChartIcon,
    title: "Fundamentals, decoded",
    text: "Valuation, profits and analyst views, with every term explained in plain words.",
    prompt: "Tell me about Infosys fundamentals",
  },
  {
    Icon: BookIcon,
    title: "Learn the basics",
    text: "SIPs, P/E, mutual fund taxes: curated answers, with live search when it's not covered.",
    prompt: "What is a SIP and how does it work?",
  },
  {
    Icon: ImageIcon,
    title: "Read a chart or report",
    text: "Drop in a chart screenshot or a results PDF and ask what it shows.",
    prompt: null,
  },
];

const ACCEPTED_FILES = "image/png,image/jpeg,image/webp,image/gif,application/pdf";
const ACCEPTED = new Set(ACCEPTED_FILES.split(","));
const MAX_FILE_BYTES = 15 * 1024 * 1024;
const HISTORY_TURNS = 6;
const STORAGE_KEY = "market-copilot.chat.v1";
const STORED_MESSAGES = 40;

export interface Focus {
  symbol: string;
  name: string;
}

const storageKey = (focus?: Focus) => (focus ? `${STORAGE_KEY}:${focus.symbol}` : STORAGE_KEY);

function loadMessages(key: string): Message[] {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as Message[]) : [];
  } catch {
    return [];
  }
}

function saveMessages(key: string, messages: Message[]) {
  try {
    localStorage.setItem(key, JSON.stringify(messages.slice(-STORED_MESSAGES)));
  } catch {
    // Storage full or blocked: the chat still works, it just won't survive a reload.
  }
}

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

// Next questions worth one tap, from what was just answered.
function followUps(m: Message): string[] {
  const d = m.data ?? {};
  if (m.route === "risk" && typeof d.ticker === "string") {
    return [`Tell me about ${d.ticker} fundamentals`, "What does beta mean, simply?", "How is the risk tier decided?"];
  }
  if (m.route === "research" && typeof d.ticker === "string") {
    const name = (d.company_name as string | undefined)?.replace(/\s+(Limited|Ltd\.?|Inc\.?)$/i, "") ?? d.ticker;
    const pe = typeof d.trailing_pe === "number" ? d.trailing_pe.toFixed(0) : null;
    return [
      `How risky is ${name} right now?`,
      pe ? `Is a P/E of ${pe} expensive?` : "What is a good P/E ratio?",
      `What could go wrong for ${name}?`,
    ];
  }
  if (m.route === "market" && typeof d.name === "string") {
    const stock = typeof d.symbol === "string" && d.symbol.endsWith(".NS");
    return [`Why is ${d.name} moving today?`, stock ? `How risky is ${d.name} right now?` : "What is India VIX telling us?"];
  }
  if (m.route === "kb" || m.route === "web") {
    return ["Explain that with a real example", "What should a beginner watch out for here?"];
  }
  return [];
}

function nextQuestions(m: Message, asked?: Message): string[] {
  const said = asked?.text.trim().toLowerCase();
  return followUps(m).filter((q) => q.toLowerCase() !== said);
}

function DataView({ m, onAsk, focus }: { m: Message; onAsk: (q: string) => void; focus?: Focus }) {
  const data = m.data;
  if (!data) return null;
  if (m.route === "market" && "last" in data) {
    const quote = data as unknown as QuoteData;
    return quote.symbol === focus?.symbol ? null : <QuoteCard data={quote} />;
  }
  // The instrument page already shows its own risk and fundamentals cards.
  const own = (t: unknown) => typeof t === "string" && focus != null && t.replace(/\.NS$/, "") === focus.symbol.replace(/\.NS$/, "");
  if (own(data.ticker) && (m.route === "risk" || m.route === "research")) return null;
  if (m.route === "risk" && "risk_tier" in data) return <RiskCard data={data as unknown as RiskData} onAsk={onAsk} />;
  if (m.route === "research" && "ticker" in data)
    return <FundamentalsCard data={data as unknown as FundamentalsData} onAsk={onAsk} />;
  return null;
}

function Sources({ sources }: { sources?: Source[] }) {
  if (!sources?.length) return null;
  return (
    <div className="msg-sources">
      <span className="msg-sources__label">Sources</span>
      {sources.map((s, i) =>
        s.slug ? (
          <Link key={i} to={`/learn/${s.slug}`} className="source-chip">
            <BookIcon size={12} /> {s.title}
          </Link>
        ) : (
          <a key={i} href={s.url ?? "#"} target="_blank" rel="noreferrer" className="source-chip">
            <GlobeIcon size={12} /> {s.title}
          </a>
        ),
      )}
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className="msg-action"
      onClick={() =>
        void navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        })
      }
    >
      {copied ? <CheckIcon size={14} /> : <CopyIcon size={14} />} {copied ? "Copied" : "Copy"}
    </button>
  );
}

function Equalizer() {
  return (
    <span className="equalizer" aria-hidden="true">
      <i />
      <i />
      <i />
      <i />
    </span>
  );
}

interface Props {
  /** "page": the full /ask screen. "embedded": under an instrument's chart. */
  variant?: "page" | "embedded";
  /** The instrument whose page this sits on: unnamed questions are about it. */
  focus?: Focus;
  suggestions?: string[];
}

export default function Conversation({ variant = "page", focus, suggestions = [] }: Props) {
  const key = storageKey(focus);
  const embedded = variant === "embedded";
  const [messages, setMessages] = useState<Message[]>(() => loadMessages(key));
  const [input, setInput] = useState("");
  const [status, setStatus] = useState<Status>("idle");
  const [error, setError] = useState<string | null>(null);
  const [attachment, setAttachment] = useState<Attachment | null>(null);
  const [voiceConfig, setVoiceConfig] = useState<VoiceConfig | null>(null);
  const [handsFree, setHandsFree] = useState(false);
  const [level, setLevel] = useState(0);
  const [speakingIndex, setSpeakingIndex] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);
  const [searchParams, setSearchParams] = useSearchParams();

  const recorder = useRef(new Recorder());
  const speechRef = useRef<SpeechQueue | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const handsFreeRef = useRef(false);
  const messagesRef = useRef<Message[]>(messages);
  // Bumped on every new turn so a stale reply/playback can't restart the
  // hands-free loop after the user has already moved on.
  const turnRef = useRef(0);
  const handledAsk = useRef<string | null>(null);
  const logEnd = useRef<HTMLDivElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);

  const micSupported = typeof navigator !== "undefined" && Boolean(navigator.mediaDevices?.getUserMedia);
  const busy = status === "thinking" || status === "transcribing" || status === "answering";
  const voiceReady = Boolean(micSupported && voiceConfig?.stt);

  useEffect(() => {
    getVoiceConfig()
      .then(setVoiceConfig)
      .catch(() => setVoiceConfig({ stt: false, tts: "browser" }));
    const rec = recorder.current;
    return () => {
      rec.stop();
      speechRef.current?.stop();
      abortRef.current?.abort();
    };
  }, []);

  // messagesRef is the source of truth (stream deltas update it faster than
  // React re-renders); state only mirrors it for rendering. Never copy state
  // back into the ref — an older render's snapshot would drop newer deltas.
  useEffect(() => {
    // Embedded under a chart: don't yank the page down on load, only once a
    // conversation is under way.
    if (embedded && status === "idle") return;
    logEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, status, embedded]);

  useEffect(() => {
    if (status === "idle") saveMessages(key, messages);
  }, [messages, status, key]);

  // Questions handed over by the market strip or another page (?ask=...).
  useEffect(() => {
    const q = searchParams.get("ask");
    if (embedded || !q || handledAsk.current === q) return;
    handledAsk.current = q;
    setSearchParams({}, { replace: true });
    void ask(q, false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  // "/" jumps to the input, Esc stops whatever is talking or listening.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement).closest("input, textarea");
      if (e.key === "/" && !typing) {
        e.preventDefault();
        textarea.current?.focus();
      } else if (e.key === "Escape") {
        if (recorder.current.active) recorder.current.stop();
        else if (speechRef.current) stopSpeaking();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // Grow the textarea with its content, up to the CSS max-height.
  useEffect(() => {
    const el = textarea.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [input]);

  function appendMessage(m: Message) {
    messagesRef.current = [...messagesRef.current, m];
    setMessages(messagesRef.current);
  }

  function updateLastMessage(update: (m: Message) => Message) {
    const all = messagesRef.current;
    messagesRef.current = [...all.slice(0, -1), update(all[all.length - 1])];
    setMessages(messagesRef.current);
  }

  function stopSpeech() {
    speechRef.current?.stop();
    speechRef.current = null;
    setSpeakingIndex(null);
  }

  async function ask(query: string, spoken: boolean) {
    stopSpeech();
    abortRef.current?.abort();
    const abort = new AbortController();
    abortRef.current = abort;
    const turn = ++turnRef.current;
    const history: HistoryTurn[] = messagesRef.current
      .slice(-HISTORY_TURNS)
      .map(({ role, text }) => ({ role, text }));
    const sentAttachment = attachment;

    appendMessage({ role: "user", text: query, attachmentName: sentAttachment?.name, spoken });
    setAttachment(null);
    setStatus("thinking");
    setError(null);

    const speech = spoken ? new SpeechQueue(voiceConfig?.tts ?? "browser") : null;
    speechRef.current = speech;
    try {
      await streamChat(
        { query, history, voice: spoken, attachment: sentAttachment, focus },
        {
          signal: abort.signal,
          onMeta: (meta) => {
            if (turn !== turnRef.current) return;
            appendMessage({
              role: "assistant",
              text: "",
              route: meta.route,
              understoodAs: meta.understood_as,
              data: meta.data,
              sources: meta.sources,
            });
            if (spoken) setSpeakingIndex(messagesRef.current.length - 1);
            setStatus(spoken ? "speaking" : "answering");
          },
          onDelta: (text) => {
            if (turn !== turnRef.current) return;
            updateLastMessage((m) => ({ ...m, text: m.text + text }));
            speech?.push(text);
          },
        },
      );
      if (turn !== turnRef.current) return;
      if (speech) {
        speech.end();
        await speech.finished;
        if (turn !== turnRef.current) return;
        setSpeakingIndex(null);
        if (handsFreeRef.current) {
          void listen();
          return;
        }
      }
      setStatus("idle");
    } catch (err) {
      speech?.stop();
      if (turn !== turnRef.current || (err as Error).name === "AbortError") return;
      setError(err instanceof Error ? err.message : "Couldn't reach the backend — is it running on port 8000?");
      setSpeakingIndex(null);
      setStatus("idle");
      stopHandsFree();
    }
  }

  async function listen() {
    stopSpeech();
    abortRef.current?.abort();
    turnRef.current++;
    setError(null);
    setStatus("listening");
    let utterance;
    try {
      utterance = await recorder.current.record({ autoStop: true, onLevel: setLevel });
    } catch {
      setError("Microphone access was blocked — allow it in the browser's site settings.");
      setStatus("idle");
      stopHandsFree();
      return;
    } finally {
      setLevel(0);
    }

    if (!utterance.heardSpeech) {
      // Nothing said: end the hands-free loop instead of listening forever.
      setStatus("idle");
      stopHandsFree();
      return;
    }

    setStatus("transcribing");
    try {
      const text = await transcribe(utterance.audio);
      if (!text) {
        setError("Didn't catch that — try again.");
        setStatus("idle");
        stopHandsFree();
        return;
      }
      await ask(text, true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Transcription failed.");
      setStatus("idle");
      stopHandsFree();
    }
  }

  function stopHandsFree() {
    handsFreeRef.current = false;
    setHandsFree(false);
  }

  function handleOrb() {
    if (status === "listening") {
      recorder.current.stop();
      return;
    }
    if (status === "speaking" && !handsFreeRef.current) {
      stopSpeaking();
      return;
    }
    // Otherwise (idle, or talking in hands-free mode) start listening: a
    // barge-in when it was speaking.
    void listen();
  }

  function toggleHandsFree() {
    const next = !handsFree;
    handsFreeRef.current = next;
    setHandsFree(next);
    if (next && status === "idle") void listen();
    if (!next) {
      recorder.current.stop();
      stopSpeech();
    }
  }

  function stopSpeaking() {
    turnRef.current++;
    stopSpeech();
    stopHandsFree();
    setStatus("idle");
  }

  async function attachFile(file: File) {
    if (!ACCEPTED.has(file.type)) {
      setError("Attach a PNG, JPEG, WebP or GIF image, or a PDF.");
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      setError("That file is over 15 MB.");
      return;
    }
    setAttachment({ media_type: file.type, data: await readAsBase64(file), name: file.name });
    textarea.current?.focus();
  }

  function handleFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (file) void attachFile(file);
  }

  function submit() {
    const query = input.trim();
    if ((!query && !attachment) || busy) return;
    setInput("");
    void ask(query, false);
  }

  function replay(index: number) {
    stopSpeech();
    const turn = ++turnRef.current;
    const speech = new SpeechQueue(voiceConfig?.tts ?? "browser");
    speechRef.current = speech;
    setSpeakingIndex(index);
    setStatus("speaking");
    speech.push(messagesRef.current[index].text);
    speech.end();
    void speech.finished.then(() => {
      if (turn !== turnRef.current) return;
      setSpeakingIndex(null);
      setStatus("idle");
    });
  }

  function newChat() {
    turnRef.current++;
    abortRef.current?.abort();
    recorder.current.stop();
    stopSpeech();
    stopHandsFree();
    messagesRef.current = [];
    setMessages([]);
    setError(null);
    setStatus("idle");
    saveMessages(key, []);
  }

  const askNow = (q: string) => {
    if (!busy) void ask(q, false);
  };
  const lastAssistant = messages.length - 1;
  const streaming = status === "answering" || status === "speaking";
  const empty = messages.length === 0;

  return (
    <div
      className={`chat-page chat-page--${variant}${empty ? " chat-page--empty" : ""}`}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("Files")) {
          e.preventDefault();
          setDragging(true);
        }
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const file = e.dataTransfer.files[0];
        if (file) void attachFile(file);
      }}
    >
      {dragging && (
        <div className="drop-overlay">
          <ImageIcon size={28} />
          <span>Drop a chart screenshot or PDF to ask about it</span>
        </div>
      )}

      {embedded && empty ? (
        <section className="embed-intro">
          <div className="embed-intro__head">
            <VoiceOrb
              state={status}
              level={level}
              onClick={handleOrb}
              disabled={!voiceReady || busy}
              label={voiceReady ? `Ask about ${focus?.name ?? "this"} by voice` : "Voice input unavailable"}
            />
            <div>
              <h2>Ask about {focus?.name ?? "this"}</h2>
              <p>{status === "idle" ? "Type, or tap the orb and talk. Answers use the live numbers above." : STATUS_TEXT[status]}</p>
            </div>
          </div>
          {suggestions.length > 0 && (
            <div className="followups">
              {suggestions.map((q) => (
                <button key={q} type="button" className="followup" onClick={() => askNow(q)} disabled={busy}>
                  {q} <ArrowRightIcon size={13} />
                </button>
              ))}
            </div>
          )}
        </section>
      ) : empty ? (
        <section className="hero">
          <VoiceOrb
            state={status}
            level={level}
            size="lg"
            onClick={handleOrb}
            disabled={!voiceReady || busy}
            label={voiceReady ? "Tap and ask your question" : "Voice input unavailable"}
          />
          <h1 className="hero__title">
            {greeting()}. <span>What would you like to know about the markets?</span>
          </h1>
          <p className="hero__sub">
            {status === "idle"
              ? voiceReady
                ? "Tap the orb and ask, or type below. You get a plain-English answer, spoken back to you."
                : "Type a question below. Answers come back in plain English."
              : STATUS_TEXT[status]}
          </p>
          <div className="capabilities">
            {CAPABILITIES.map(({ Icon, title, text, prompt }) => (
              <button
                key={title}
                type="button"
                className="capability"
                onClick={() => (prompt ? askNow(prompt) : fileInput.current?.click())}
                disabled={busy}
              >
                <span className="capability__icon">
                  <Icon size={18} />
                </span>
                <span className="capability__title">{title}</span>
                <span className="capability__text">{text}</span>
                <span className="capability__try">
                  {prompt ? `“${prompt}”` : "Attach a file"} <ArrowRightIcon size={14} />
                </span>
              </button>
            ))}
          </div>
        </section>
      ) : (
        <div className="chat-log" aria-live="polite">
          <div className="chat-toolbar">
            {embedded && <span className="chat-toolbar__title">Your questions about {focus?.name}</span>}
            <button type="button" className="ghost-button" onClick={newChat}>
              <PlusIcon size={15} /> {embedded ? "Clear" : "New chat"}
            </button>
          </div>
          {messages.map((m, i) =>
            m.role === "user" ? (
              <div key={i} className="msg msg--user">
                {m.attachmentName && (
                  <span className="msg__attachment">
                    <PaperclipIcon size={13} /> {m.attachmentName}
                  </span>
                )}
                <p>
                  {m.spoken && <HeadsetIcon size={14} className="msg__spoken" aria-label="Spoken" />}
                  {m.text}
                </p>
              </div>
            ) : (
              <article key={i} className="msg msg--assistant">
                <div className="msg__avatar" aria-hidden="true" />
                <div className="msg__body">
                  <div className="msg__meta">
                    {m.route && ROUTES[m.route] && (
                      <span className="route-chip">
                        {(() => {
                          const { Icon } = ROUTES[m.route];
                          return <Icon size={13} />;
                        })()}
                        {ROUTES[m.route].label}
                      </span>
                    )}
                    {m.understoodAs && messages[i - 1]?.text !== m.understoodAs && (
                      <span className="msg__understood" title="How your question was understood">
                        “{m.understoodAs}”
                      </span>
                    )}
                    {speakingIndex === i && <Equalizer />}
                  </div>
                  <div className={`msg__text markdown-body${streaming && i === lastAssistant ? " is-streaming" : ""}`}>
                    {m.text ? <ReactMarkdown>{m.text}</ReactMarkdown> : <span className="shimmer-line" />}
                  </div>
                  <DataView m={m} onAsk={askNow} focus={focus} />
                  <Sources sources={m.sources} />
                  {m.text && !(streaming && i === lastAssistant) && (
                    <div className="msg__actions">
                      <button type="button" className="msg-action" onClick={() => replay(i)}>
                        <VolumeIcon size={14} /> Listen
                      </button>
                      <CopyButton text={m.text} />
                    </div>
                  )}
                  {i === lastAssistant && status === "idle" && nextQuestions(m, messages[i - 1]).length > 0 && (
                    <div className="followups">
                      {nextQuestions(m, messages[i - 1]).map((q) => (
                        <button key={q} type="button" className="followup" onClick={() => askNow(q)}>
                          {q} <ArrowRightIcon size={13} />
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </article>
            ),
          )}
          {(status === "transcribing" || status === "thinking") && (
            <div className="msg msg--assistant msg--pending">
              <div className="msg__avatar msg__avatar--busy" aria-hidden="true" />
              <div className="msg__body">
                <span className="shimmer-text">{status === "transcribing" ? "Transcribing" : "Thinking"}</span>
              </div>
            </div>
          )}
          <div ref={logEnd} />
        </div>
      )}

      <div className="composer-wrap">
        {error && (
          <div className="banner banner--error" role="alert">
            <span>{error}</span>
            <button type="button" onClick={() => setError(null)} aria-label="Dismiss">
              <CloseIcon size={14} />
            </button>
          </div>
        )}

        {!empty && status !== "idle" && (
          <div className="voice-status" aria-live="polite">
            {status === "listening" && (
              <span className="level-bars" style={{ ["--level" as string]: level.toFixed(3) }} aria-hidden="true">
                <i />
                <i />
                <i />
                <i />
                <i />
              </span>
            )}
            <span>{STATUS_TEXT[status]}</span>
            {status === "speaking" && (
              <button type="button" className="ghost-button ghost-button--sm" onClick={stopSpeaking}>
                Stop
              </button>
            )}
          </div>
        )}

        <form
          className={`composer${attachment ? " composer--with-file" : ""}`}
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          {attachment && (
            <div className="composer__file">
              <PaperclipIcon size={14} />
              <span>{attachment.name}</span>
              <button type="button" onClick={() => setAttachment(null)} aria-label="Remove attachment">
                <CloseIcon size={13} />
              </button>
            </div>
          )}
          <div className="composer__row">
            <button
              type="button"
              className="icon-button"
              onClick={() => fileInput.current?.click()}
              disabled={busy}
              title="Attach a chart screenshot or PDF"
              aria-label="Attach a file"
            >
              <PaperclipIcon />
            </button>
            <input ref={fileInput} type="file" accept={ACCEPTED_FILES} hidden onChange={handleFile} />
            <textarea
              ref={textarea}
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  submit();
                }
              }}
              placeholder={
                attachment
                  ? "Ask about the attachment…"
                  : focus
                    ? `Ask anything about ${focus.name}…`
                    : "Ask about a stock, a fund, or any money question…"
              }
              aria-label="Your question"
            />
            {input.trim() || attachment ? (
              <button type="submit" className="send-button" disabled={busy} aria-label="Send">
                <SendIcon />
              </button>
            ) : (
              !empty && (
                <VoiceOrb
                  state={status}
                  level={level}
                  onClick={handleOrb}
                  disabled={!voiceReady || busy}
                  label={
                    !voiceReady
                      ? "Voice input unavailable"
                      : status === "listening"
                        ? "Stop listening"
                        : status === "speaking"
                          ? "Interrupt"
                          : "Ask by voice"
                  }
                />
              )
            )}
          </div>
        </form>

        <div className="composer-foot">
          <label className={`switch${!voiceReady ? " switch--disabled" : ""}`} title="After each answer it listens again, so you can keep talking">
            <input type="checkbox" checked={handsFree} onChange={toggleHandsFree} disabled={!voiceReady} />
            <span className="switch__track" aria-hidden="true" />
            Hands-free conversation
          </label>
          <span className="composer-foot__hint">
            <kbd>/</kbd> to type · <kbd>Esc</kbd> to stop · Educational information, not investment advice
          </span>
        </div>
      </div>
    </div>
  );
}
