# Market Copilot — Project Objective

## Context
Building a portfolio project for a resume ahead of an MSc in Advanced AI (UCD, starts Sept 2026),
aimed at closing 3 gaps in the current resume: no vector-DB/RAG project, no real model
fine-tuning/training (past work is all prompting/orchestrating other people's models), and no
multimodal/real-time systems work. A voice interface was also wanted (Jarvis-style), but scoped as
one interface into a larger purposeful system rather than the whole project.

## The idea
An AI research & risk co-pilot for retail investors/traders — not another broker chatbot.

**The gap this targets**: existing trading-app assistants (Zerodha, Groww, INDmoney, etc.) only
answer from a fixed FAQ/help-doc scope and won't handle questions beyond it. They also don't do
personalized risk analysis — e.g. "how risky would it be for me to add to this position right now,
given today's Fed announcement / sector correlation / current volatility."

**What makes this one different:**
1. **Scope-aware agent routing** — answers from an internal knowledge base first; when a question
   is outside that scope, it escalates to a live web search instead of refusing or hallucinating.
2. **Real risk scoring, not vibes** — a trained model (not just an LLM guessing) computes a risk
   score/tier from engineered features (volatility, beta vs. index, sector correlation, macro
   indicators). The LLM's job is to explain that model's output and pull in supporting context —
   numeric model computes, LLM narrates.
3. **Voice as a hands-free interface** — natural for a trader who wants a quick answer without
   breaking focus on charts.
4. **Plain-English stock research** — for any stock a user is considering, pull real fundamentals
   (last quarter's earnings vs. estimate, revenue, P/E, P/B, margins, debt/equity, dividend yield,
   analyst ratings) and have the LLM explain what they mean in plain language, not just dump
   numbers. Built for a non-finance person deciding whether a stock is worth it — e.g. not "P/E:
   45" but "investors are paying $45 for every $1 the company earns right now — that's high versus
   its industry average, meaning the market is pricing in strong future growth."

## Why it closes the 3 resume gaps
- **RAG / vector DB**: internal KB (FAQs, filings, scheme docs) embedded in Chroma; agent decides
  KB vs. web-search fallback.
- **Real fine-tuning/training**: the risk-scoring model is actually trained on historical market
  data (not prompted) — engineered features → risk tier/score.
- **Multimodal / real-time**: live streaming market data (Firstock); vision model reads uploaded
  chart screenshots / filing PDFs (reusing Docling experience) into the pipeline.

## Personal tie-in (be careful here)
Builder previously worked with live market data (Firstock API), backtesting strategies, and
prediction at a prior role (SEnergy) — an internal product SEnergy was developing, not
client-delivered work. This project rebuilds similar *concepts* independently against
public/personal data — **no code or proprietary logic from that employer's codebase is reused.**
Only the domain familiarity carries over.

**Hard boundary**: the SEnergy codebase lives locally at `C:\SEnergy`. That path is off-limits for
this project — never read, reference, or copy from it, even incidentally (e.g. while searching the
filesystem for unrelated things).

## High-level architecture
- **Backend**: FastAPI
- **Agent orchestration**: LangGraph (routing between KB-RAG, web search, risk model, stock
  research, market data)
- **Vector DB**: Chroma (local)
- **LLM providers**: Claude / Gemini / Groq (configurable)
- **Risk model**: trained separately on historical data (features: volatility, beta, sector
  correlation, macro indicators) — not an LLM call
- **Market data**: Firstock API (live quote/order-book style data)
- **Stock research**: yfinance (quarterly earnings, fundamentals, analyst ratings) — LLM
  translates raw numbers into plain-English explanation
- **Web search fallback**: SerpApi
- **Frontend**: React
- **Voice layer** (added later): STT (Groq Whisper) → agent → TTS (ElevenLabs), added once the
  core agent + risk model work over text
- **Vision** (added later): read chart screenshots / filing PDFs

## Data sources
- Live/streaming: Firstock API (`.env` — see `.env.example`)
- Historical (for training the risk model): public sources (Yahoo Finance / Alpha Vantage / NSE
  data) — TBD when we get to that stage
- Fundamentals/earnings (for the stock research route): yfinance — no API key needed
- RAG corpus: FAQs/help docs + company filings + scheme/advisory docs, assembled manually

## Timeline
Masters (UCD MSc Advanced AI) starts September 2026 — target is to build the full system,
all legs included, in the ~4 weeks before then. No scope-cutting; sequencing below is about
build order (what unblocks what), not about deferring anything past the deadline.

## Roadmap (4 weeks)

**Week 1 — Data & model foundations**
- [x] Repo scaffolded (`backend/`, `frontend/`, `data/`, `docs/`), git initialized, `.env` created
      from `.env.example` (gitignored)
- [x] Firstock `.env` credentials filled in and connection verified — login + userDetails both
      confirmed working end-to-end via the SDK wrapper (`backend/app/services/firstock_client.py`).
      Hit and resolved a real SEBI-mandated (effective 2026-04-01) IP whitelisting requirement
      along the way — worth knowing this account is on a dynamic residential IP, so the Firstock
      dashboard whitelist entry will need updating again whenever the ISP rotates it.
- [x] Backend skeleton (FastAPI + LangGraph agent shell) — `/health` and `/chat` routes
      wired to a LangGraph router that stubs out to kb_search/web_search/risk_model/market_data
- [x] Historical market data + feature engineering: `backend/ml/` (`universe.py`, `data.py`,
      `features.py`) — 50-stock NSE universe hand-mapped to 11 sectors (finer-grained than
      yfinance's generic sector field, e.g. splits BANKING from FINANCIAL_SERVICES), OHLCV cached
      as parquet in `data/historical/` (gitignored), features: volatility (21d/63d), momentum
      (21d/63d), rolling beta vs. Nifty 50 (126d), sector correlation excl. self (63d, falls back
      to benchmark correlation for single-member sectors), India VIX level + 5d change; target =
      forward 21-trading-day realized volatility.
      Note: an earlier, independently-built duplicate of this same pipeline existed at
      `backend/app/ml/` — discovered only while staging the first commit. Migrated onto this one
      instead since it turned out better designed in several respects (per-symbol fetch resilience,
      the sector taxonomy above, vectorized sector-correlation math), then deleted the duplicate.
      Also found and fixed a real bug in it while migrating: `_clean_price_matrix` did a blanket
      `dropna(how="any")` across all 50 tickers, so two late-IPO stocks (HDFCLIFE, SBILIFE, listed
      Oct/Nov 2017) were silently cutting ~2.9 years of training history for every *other* ticker
      too. Fixing it recovered training rows from 87,950 to 120,722 and the model's RMSE
      improvement over baseline from 0.7% back to a real 9.9%.
- [x] Risk-scoring model trained (`backend/app/ml/train.py`, on `backend/ml/features.py`) —
      HistGradientBoostingRegressor, time-based split (train < 2025-07-08, test >= that date, never
      a random shuffle), backtested against a naive persistence baseline (predicted fwd vol =
      current trailing vol): **9.9% RMSE improvement over baseline** (0.103 vs 0.114). Tier
      thresholds (Low/Medium/High) are terciles of the train-set target only, so test data never
      leaks into the tier boundaries. Model + metrics saved to `backend/app/ml/artifacts/`.
- [x] RAG corpus assembled (`data/kb/*.md` — general investing FAQ, ratios glossary, a KB doc
      explaining our own risk model, charges/taxes overview, one illustrative scheme-doc summary)
      + indexed into Chroma (`backend/app/rag/ingest.py`, chunked per `## ` section, local MiniLM
      embeddings via Chroma's default embedding function — no API key needed). Retrieval confidence
      gate calibrated empirically: in-scope queries scored 0.62-0.97 L2 distance, out-of-scope
      1.4-1.9, threshold set at 1.1. `kb_search` wired for real — grounded LLM answer (Claude Haiku)
      over retrieved chunks only, refuses to answer outside the KB rather than improvising, ready to
      hand off to `web_search` once that node exists (Week 2).
- [x] `research` route wired for real — ticker extraction, yfinance fundamentals pull (with NSE
      `.NS` suffix fallback for Indian tickers), LLM (Claude Haiku) explains every figure in plain
      English for a non-finance user. Verified against AAPL, TSLA, TCS.

**Week 2 — Agent wiring & live data**
- [x] KB-RAG retrieval node wired for real (see above, pulled forward into Week 1). Still open: a
      proper retrieval eval set (precision/groundedness) rather than the current empirical
      eyeball-the-distances calibration
- [ ] Web-search fallback wired for real (SerpApi) with a scope-confidence trigger for escalation
      (the `kb_search` node already flags out-of-scope queries — just needs the handoff wired)
- [x] Risk-model node wired for real (replace `risk_model` stub) — resolves ticker against the
      NIFTY 50 universe, runs the trained model on live features, LLM (Claude Haiku) narrates the
      tier and its drivers (beta, sector correlation, VIX) without giving explicit buy/sell advice.
      Verified against RELIANCE, TATASTEEL, HDFCBANK.
- [x] Firstock live market-data node wired for real (`app.services.firstock_client.get_quote`,
      NSE cash-equity symbol conversion `RELIANCE.NS -> RELIANCE-EQ`, session auto-refresh on
      expired/invalid token). LLM (Claude Haiku) narrates whatever fields the quote payload
      actually contains rather than assuming a fixed schema. Code path verified correct via direct
      inspection of the failure mode (401 -> auto re-login -> same 403 IP_NOT_WHITELISTED, confirmed
      by checking `login()` directly) — live success pending a stable whitelisted IP, deferred
      until VM deployment rather than chasing the rotating residential IP further right now.
- [x] Stock research node wired for real (see above, pulled forward from Week 2 into Week 1)
- [ ] Router upgraded from keyword heuristic to a real intent classifier

**Week 3 — Frontend & voice**
- [x] React frontend scaffolded (Vite + React + TypeScript, `frontend/`) — chat UI (`ChatPage`)
      wired to `/chat`, route badge shown per response (kb/risk/market/research/web). Backend gained
      a CORS allowlist (`http://localhost:5173`) and typed request/response models.
      Verified: TS type-check clean, production build (`npm run build`) clean, CORS preflight
      confirmed via curl, `/chat` and `/kb/docs` responses confirmed reachable from the dev server.
      **Not yet verified**: actual visual rendering / interactivity in a real browser — no browser
      tool available in this environment, only HTTP-level checks. Worth an actual look before
      calling this fully done.
- [x] "Learn" / docs section (`LearnPage` + `LearnDocPage`) — lists and renders `data/kb/*.md` via
      the new `/kb/docs` and `/kb/docs/{slug}` backend endpoints (path-traversal-guarded), rendered
      with `react-markdown`. Single source of truth with the RAG corpus, no duplicated content.
- [ ] Risk visualization (chart/gauge for the risk tier) — not yet built, chat responses are
      currently text-only
- [ ] Voice layer: STT (Groq Whisper) → agent → TTS (ElevenLabs)

**Week 4 — Vision & polish**
- [ ] Vision: chart screenshot / filing PDF ingestion into the pipeline (reusing Docling
      experience)
- [ ] End-to-end testing across all routes (KB, web, risk, market), error handling, docs/README
- [ ] Hosted deployment (not local-only — needs to be reachable for demoing to recruiters/interviewers).
      Backend host TBD (Google Cloud Always Free e2-micro planned, gives a static IP for the
      Firstock whitelist too); frontend likely Vercel/Netlify free tier

## Reference
See `.env.example` at the project root for the full list of required environment variables.
