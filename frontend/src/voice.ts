import { speechStreamUrl } from "./api";

// Voice-activity thresholds, tuned for a laptop mic with the browser's own
// noise suppression on. RMS of the raw time-domain signal.
const SPEECH_RMS = 0.025;
const SILENCE_AFTER_SPEECH_MS = 1300;
const NO_SPEECH_TIMEOUT_MS = 7000;
const MAX_UTTERANCE_MS = 45000;

export interface Utterance {
  audio: Blob;
  heardSpeech: boolean;
}

export interface RecordOptions {
  // Stop on its own once the speaker pauses (hands-free / tap-once mode).
  autoStop: boolean;
  onLevel?: (level: number) => void;
}

export class Recorder {
  private stream?: MediaStream;
  private recorder?: MediaRecorder;
  private ctx?: AudioContext;
  private frame = 0;
  private heardSpeech = false;

  get active(): boolean {
    return this.recorder?.state === "recording";
  }

  async record(options: RecordOptions): Promise<Utterance> {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const mimeType = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"].find((m) =>
      MediaRecorder.isTypeSupported(m),
    );
    const recorder = new MediaRecorder(this.stream, mimeType ? { mimeType } : undefined);
    this.recorder = recorder;
    this.heardSpeech = false;

    const chunks: Blob[] = [];
    recorder.ondataavailable = (e) => {
      if (e.data.size) chunks.push(e.data);
    };
    const done = new Promise<Utterance>((resolve) => {
      recorder.onstop = () => {
        this.release();
        resolve({ audio: new Blob(chunks, { type: recorder.mimeType }), heardSpeech: this.heardSpeech });
      };
    });

    recorder.start(250);
    this.monitor(options);
    return done;
  }

  stop() {
    if (this.recorder?.state === "recording") this.recorder.stop();
  }

  private monitor({ autoStop, onLevel }: RecordOptions) {
    const ctx = new AudioContext();
    this.ctx = ctx;
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    ctx.createMediaStreamSource(this.stream!).connect(analyser);

    const samples = new Float32Array(analyser.fftSize);
    const startedAt = performance.now();
    let lastLoudAt = startedAt;

    const tick = () => {
      analyser.getFloatTimeDomainData(samples);
      let sumSquares = 0;
      for (const s of samples) sumSquares += s * s;
      const rms = Math.sqrt(sumSquares / samples.length);
      onLevel?.(Math.min(1, rms * 10));

      const now = performance.now();
      if (rms > SPEECH_RMS) {
        this.heardSpeech = true;
        lastLoudAt = now;
      }
      const pausedAfterSpeech = this.heardSpeech && now - lastLoudAt > SILENCE_AFTER_SPEECH_MS;
      const nothingSaid = !this.heardSpeech && now - startedAt > NO_SPEECH_TIMEOUT_MS;
      if ((autoStop && (pausedAfterSpeech || nothingSaid)) || now - startedAt > MAX_UTTERANCE_MS) {
        this.stop();
        return;
      }
      this.frame = requestAnimationFrame(tick);
    };
    tick();
  }

  private release() {
    cancelAnimationFrame(this.frame);
    void this.ctx?.close();
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx = undefined;
    this.stream = undefined;
  }
}

// Answers can still carry markdown (e.g. from the document route); a TTS
// voice would read the asterisks out loud.
export function toSpeakable(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/[*_#>`|]+/g, "")
    .replace(/^\s*[-•]\s+/gm, "")
    .replace(/₹\s?/g, "rupees ")
    .replace(/\s+/g, " ")
    .trim();
}

function pickBrowserVoice(): SpeechSynthesisVoice | undefined {
  const voices = speechSynthesis.getVoices();
  return (
    voices.find((v) => v.lang === "en-IN") ??
    voices.find((v) => v.lang.startsWith("en") && /natural|neural|google/i.test(v.name)) ??
    voices.find((v) => v.lang.startsWith("en"))
  );
}

// Sentence end: terminal punctuation followed by whitespace, so "1.5" or
// "Rs." mid-number don't split.
const SENTENCE_END = /[.!?:;](?=\s)/g;
// The first segment goes out as soon as it's a full sentence — that's what
// the listener is waiting on. Later ones are batched a little to cut the
// number of TTS requests without delaying anything audible.
const MIN_FIRST_SEGMENT = 20;
const MIN_SEGMENT = 80;
// ElevenLabs caps concurrent requests per account; the segment playing plus
// one prefetched is enough to hide the gap between sentences.
const PREFETCH = 1;

interface Segment {
  text: string;
  audio?: HTMLAudioElement;
}

/**
 * Speaks an answer while it is still streaming in: push() text deltas,
 * end() when the stream closes, await finished. Each segment is fetched as
 * streamed MP3 (server mode) and plays as soon as its first bytes arrive,
 * while the next segment is already downloading.
 */
export class SpeechQueue {
  readonly finished: Promise<void>;
  private resolveFinished!: () => void;
  private buffer = "";
  private segments: Segment[] = [];
  private index = 0;
  private playing = false;
  private ended = false;
  private stopped = false;
  private mode: "server" | "browser";
  private onStart?: () => void;

  constructor(mode: "server" | "browser", onStart?: () => void) {
    this.mode = mode;
    this.onStart = onStart;
    this.finished = new Promise((resolve) => (this.resolveFinished = resolve));
  }

  push(delta: string) {
    if (this.stopped) return;
    this.buffer += delta;
    for (;;) {
      const min = this.segments.length === 0 ? MIN_FIRST_SEGMENT : MIN_SEGMENT;
      let cut = -1;
      for (const match of this.buffer.matchAll(SENTENCE_END)) {
        if (match.index + 1 >= min) {
          cut = match.index + 1;
          break;
        }
      }
      if (cut === -1) break;
      this.enqueue(this.buffer.slice(0, cut));
      this.buffer = this.buffer.slice(cut);
    }
  }

  end() {
    if (this.stopped) return;
    this.enqueue(this.buffer);
    this.buffer = "";
    this.ended = true;
    this.pump();
  }

  stop() {
    this.stopped = true;
    for (const s of this.segments) {
      s.audio?.pause();
      s.audio?.removeAttribute("src");
    }
    if (typeof speechSynthesis !== "undefined") speechSynthesis.cancel();
    this.resolveFinished();
  }

  private enqueue(text: string) {
    const speakable = toSpeakable(text);
    if (!speakable) return;
    this.segments.push({ text: speakable });
    this.pump();
  }

  private pump() {
    if (this.stopped) return;
    if (this.mode === "browser") {
      this.pumpBrowser();
      return;
    }
    // Start downloads for the current segment and the prefetch window.
    for (let i = this.index; i < Math.min(this.segments.length, this.index + 1 + PREFETCH); i++) {
      const seg = this.segments[i];
      if (!seg.audio) {
        seg.audio = new Audio(speechStreamUrl(seg.text));
        seg.audio.preload = "auto";
      }
    }
    if (this.playing) return;
    const current = this.segments[this.index];
    if (!current) {
      if (this.ended) this.resolveFinished();
      return;
    }
    this.playing = true;
    const audio = current.audio!;
    const advance = () => {
      this.playing = false;
      this.index++;
      this.pump();
    };
    audio.onended = advance;
    audio.onerror = () => {
      // Provider error/quota: say the rest with the browser voice rather
      // than going silent mid-answer.
      this.mode = "browser";
      this.playing = false;
      this.pump();
    };
    if (this.index === 0) this.onStart?.();
    audio.play().catch(() => audio.onerror?.(new Event("error")));
  }

  private pumpBrowser() {
    if (typeof speechSynthesis === "undefined") {
      this.resolveFinished();
      return;
    }
    // speechSynthesis has its own queue: hand every segment over as soon as
    // it exists, and resolve when the last one finishes after end().
    const voice = pickBrowserVoice();
    while (this.index < this.segments.length) {
      const isFirst = this.index === 0;
      const u = new SpeechSynthesisUtterance(this.segments[this.index].text);
      if (voice) u.voice = voice;
      u.rate = 1.03;
      if (isFirst) u.onstart = () => this.onStart?.();
      const position = ++this.index;
      u.onend = () => {
        if (this.ended && position === this.segments.length) this.resolveFinished();
      };
      speechSynthesis.speak(u);
    }
    if (this.ended && this.index === this.segments.length && !speechSynthesis.speaking && !speechSynthesis.pending) {
      this.resolveFinished();
    }
  }
}
