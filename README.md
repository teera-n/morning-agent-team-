<div align="center">
  <img src="assets/nowork-readme.png" alt="NOWORK Logo" width="120" />
  <h1>NOWORK PARK</h1>
  <p><strong>Multi-Agent Briefing System &amp; 3D Telemetry Campus</strong></p>
  <p>
    An automated multi-agent AI platform built with <strong>Python</strong> and <strong>LangGraph</strong>
    that runs scheduled US market briefings (<code>1F</code>, Tue–Sat ICT) and autonomous AI R&amp;D lab cycles
    (<code>3F</code>, Mon/Wed/Sat ICT), delivers verified digests to Discord, and visualizes every run on an
    interactive <strong>3D Agent Campus</strong> via GitHub Pages.
  </p>
  <p>
    <a href="https://github.com/teera-n/stock-briefing-agents/actions/workflows/morning_briefing.yml"><img src="https://github.com/teera-n/stock-briefing-agents/actions/workflows/morning_briefing.yml/badge.svg" alt="Morning Stock Briefing" /></a>
    <a href="https://github.com/teera-n/stock-briefing-agents/actions/workflows/floor3_rnd.yml"><img src="https://github.com/teera-n/stock-briefing-agents/actions/workflows/floor3_rnd.yml/badge.svg" alt="Floor 3 AI R&D Lab" /></a>
    <a href="https://teera-n.github.io/stock-briefing-agents/"><img src="https://img.shields.io/badge/Interactive%203D%20Dashboard-NOWORK%20PARK-0071e3?style=flat" alt="Interactive 3D Dashboard" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-green?style=flat" alt="License" /></a>
  </p>
  <p>
    <a href="https://teera-n.github.io/stock-briefing-agents/"><strong>Interactive 3D Dashboard</strong></a>
    ·
    <a href="#architecture">Architecture</a>
    ·
    <a href="#agent-roster--campus-roadmap">Agent Roster</a>
    ·
    <a href="#getting-started">Getting Started</a>
    ·
    <a href="#key-engineering-takeaways">Engineering Takeaways</a>
  </p>
</div>

---

## Visual Showcase

### 1. NOWORK PARK — Interactive 3D Telemetry Dashboard
Each workflow run serializes agent timings, summaries, and status metadata into `docs/status.json` (`status_writer.py` for `1F` and `shared/status_writer.py` for `3F`), powering a zero-backend 3D replay dashboard hosted on GitHub Pages.

| Campus View (`HQ`) | Latest Run Replay (`1F — Market Briefing Wing`) |
| :---: | :---: |
| ![NOWORK PARK HQ](assets/dashboard-hq.png) | ![NOWORK PARK 1F Replay](assets/dashboard-1f.png) |

#### Latest Run Replay (`3F — AI R&D Lab`)
![NOWORK PARK 3F Replay](assets/dashboard-3f.png)

### 2. Automated Discord Delivery (`#1f-stock-news` & `#3f-ai-rnd-lab`)

| `1F` Morning Stock Briefing (`#1f-stock-news`) | `3F` AI R&D Lab Digest (`#3f-ai-rnd-lab`) |
| :---: | :---: |
| ![Morning Stock Briefing Sample](assets/briefing-sample.png) | ![Floor 3 AI R&D Lab Sample](assets/briefing-3f-sample.png) |

---

## Architecture

### `1F` — Market Briefing Wing (`morning_briefing.yml`)
```mermaid
flowchart LR
    GHA["GitHub Actions<br/>(07:10 ICT · Tue–Sat)"] --> DIR["01. Director<br/>(Carl · Scout)"]
    DIR --> ORC["02. Orchestrator<br/>(Shirone · Quant)"]
    ORC --> MKT["03. Market Intel<br/>(Angie · Analyst)<br/>Parallel yfinance + Tavily"]
    MKT --> SYN["04. Synthesizer<br/>(Karin · Auditor)"]
    SYN --> NOT["05. Delivery<br/>(Gewon · Secretary)"]
    NOT --> DC["Discord #1f-stock-news<br/>(Smart Markdown Split)"]
    GHA --> WR["status_writer.py"]
    WR --> JSON["docs/status.json"]
    JSON --> GHP["GitHub Pages<br/>(NOWORK PARK 3D Replay)"]
```

### `3F` — AI R&D Lab (`floor3_rnd.yml`)
```mermaid
flowchart LR
    GHA3["GitHub Actions<br/>(06:47 ICT · Mon/Wed/Sat)"] --> RAD["01. Radar<br/>(Kyle · HN / HF / arXiv)"]
    RAD --> CUR["02. Curator<br/>(Nami · PROMPT/TECH + JSON Retry)"]
    CUR --> BLD["03. Builder<br/>(Leo · Prototype & Tests)"]
    BLD --> VER["04. Verifier<br/>(Som · AST Guard + python -I Sandbox)"]
    VER -- "Up to 3 attempts total" --> BLD
    VER --> ARC["05. Archivist<br/>(Nayeon · Notes & Webhook)"]
    ARC --> DC3["Discord #3f-ai-rnd-lab"]
    ARC --> NOTES["research-notes/&lt;date&gt;-&lt;slug&gt;/brief.md"]
    GHA3 --> WR3["shared/status_writer.py"]
    WR3 --> JSON3["docs/status.json"]
    JSON3 --> GHP3["GitHub Pages<br/>(NOWORK PARK 3D Replay)"]
```

---

## Key Features

- **Dual-Wing Multi-Agent Architecture:** Runs `1F` US market briefings via a **LangGraph** pipeline (`Director` → `Orchestrator` → `Market Intel` → `Synthesizer` → `Delivery`) alongside `3F` autonomous AI R&D lab cycles via a dedicated **Python + `langchain-google-genai`** pipeline (`Radar` → `Curator` → `Builder` ↔ `Verifier` → `Archivist`).
- **Parallel Data Ingestion & Proxy Fallbacks (`1F`):** Fetches benchmarks, stock history, and 24h Tavily news concurrently with `ThreadPoolExecutor`, backed by period retries and ETF proxy fallbacks (`^GSPC` → `SPY`, `^NDX` → `QQQ`, `^SOX` → `SOXX`) to prevent silent `N/A` benchmark gaps.
- **Benchmark, Alpha & Target Alerts (`1F`):** Computes daily (`1D%`), weekly (`5D%`), and relative volume (`20D avg`) against `S&P 500`, `Nasdaq 100`, and `SOX`, plus percentage distance from watchlist target entry levels.
- **Multi-Source R&D Radar (`3F`):** Scans Hacker News, Hugging Face Daily Papers, and arXiv AI feeds with persistent deduplication in `floor3_rnd/data/seen_items.json`.
- **Self-Verifying Code Sandbox (`3F`):** Prototypes generated by `03 Builder` pass an AST safety guard and run inside an isolated `python -I` temp directory with explicit `sys.path` injection and tail-error traceback reporting (up to 3 attempts total, max 2 retries).
- **Hardened LLM JSON Parsing (`3F`):** Combines deterministic text repair (`_repair_json_text`), `json.JSONDecoder(strict=False).raw_decode`, and `ast.literal_eval` fallbacks with a retry loop (`_invoke_json`, `max_attempts=2`) that feeds parse errors back to the model.
- **Interactive 3D Agent Campus (`NOWORK PARK`):** Visualizes agent handoffs, per-step latency, custom portraits, transparent chibi sprites, and run logs directly on GitHub Pages with campus (`HQ`) and floor (`1F`–`3F`) navigation.
- **Smart Discord Delivery:** Splits long Markdown reports under Discord's 2,000-character limit (`1F`), separates `[PROMPT]` / `[TECH]` lanes with reachability checks (`3F`), and suppresses noisy link embed previews.
- **Peak-Aware Cloud Automation:** Runs `1F` at `07:23 ICT` (`23 0 * * 2-6` UTC, Tue–Sat) and `3F` at `06:47 ICT` (`47 23 * * 0,2,5` UTC, Mon/Wed/Sat, `Asia/Bangkok` dates) under a shared `nowork-park-pipeline` concurrency group to avoid `00:00 UTC` spikes and `docs/status.json` conflicts.

---

## Agent Roster & Campus Roadmap

### `1F` — Market Briefing Wing (`#1f-stock-news`)
![NOWORK PARK 1F Agent Roster](assets/agent-roster.jpeg)

### `3F` — AI R&D Lab (`#3f-ai-rnd-lab`)
![NOWORK PARK 3F Agent Roster](assets/3f-noworkgroup.jpeg)

| Floor | Wing | Status | Agents / Scope |
| :--- | :--- | :--- | :--- |
| **`1F`** | **Market Briefing Wing** | **Active (5/5)** | `01 Carl` (Scout), `02 Shirone` (Quant), `03 Angie` (Analyst), `04 Karin` (Auditor), `05 Gewon` (Secretary) |
| **`2F`** | **Quant & Portfolio Wing** | Planned | Portfolio risk metrics, allocation tracking, and quantitative screening |
| **`3F`** | **AI R&D Lab** | **Active (5/5)** | `01 Kyle` (Radar), `02 Nami` (Curator), `03 Leo` (Builder), `04 Som` (Verifier), `05 Nayeon` (Archivist) |

---

## Tech Stack

- **Orchestration:** LangGraph (`1F`), Python multi-agent pipeline (`3F`), `ThreadPoolExecutor`, Pydantic structured outputs
- **LLM:** Google Gemini API (`langchain-google-genai`)
- **Data & Research Sources:** `yfinance`, Tavily Search API (`1F`); Hacker News API, Hugging Face Daily Papers API, arXiv API (`3F`)
- **Verification Sandbox:** Python `ast` guard + isolated subprocess execution (`python -I`)
- **3D Dashboard & Hosting:** Three.js via CDN (import maps, Safari 16.4+), Vanilla JS (`docs/index.html`) with a text fallback if WebGL/CDN is unavailable, GitHub Pages
- **Notification:** Discord Webhooks
- **Automation & CI/CD:** GitHub Actions (Python 3.11 for `3F`, Python 3.12 for `1F`)

---

## Project Structure

```text
stock-briefing-agents/
├── .github/workflows/
│   ├── morning_briefing.yml   # 1F scheduled briefing (07:23 ICT Tue–Sat)
│   └── floor3_rnd.yml         # 3F AI R&D Lab workflow (06:47 ICT Mon/Wed/Sat)
├── assets/
│   ├── 3f-noworkgroup.jpeg    # 3F 5-agent team banner (Kyle to Nayeon)
│   ├── agent-roster.jpeg      # 1F 5-agent team banner (Carl to Gewon)
│   ├── briefing-sample.png    # Sample 1F Discord briefing screenshot
│   ├── briefing-3f-sample.png # Sample 3F verified Discord digest screenshot
│   ├── dashboard-hq.png       # NOWORK PARK 3D campus screenshot
│   ├── dashboard-1f.png       # 1F latest run replay & inspector screenshot
│   ├── dashboard-3f.png       # 3F latest run replay & inspector screenshot
│   └── nowork-readme.png      # Cropped logo for README header
├── docs/
│   ├── assets/
│   │   ├── nowork.png         # Company logo
│   │   ├── portraits/         # Agent inspector portraits (1F & 3F)
│   │   └── sprites/           # Transparent 3D chibi sprites (1F & 3F)
│   ├── index.html             # NOWORK PARK 3D dashboard (GitHub Pages)
│   └── status.json            # Auto-updated telemetry from latest CI runs
├── floor3_rnd/
│   ├── data/seen_items.json   # Deduplication state for HN/HF/arXiv radar
│   ├── main.py                # 3F pipeline, JSON repair & retry loop
│   ├── prompts.py             # System & step prompts for 3F agents
│   ├── sandbox.py             # AST guard & isolated python -I test runner
│   └── sources.py             # Hacker News, Hugging Face & arXiv fetchers
├── shared/
│   └── status_writer.py       # Shared multi-floor status writer for docs/status.json
├── research-notes/            # Auto-archived 3F briefs (<date>-<slug>/brief.md)
├── agents.py                  # 1F LangGraph nodes, parallel fetchers & proxy fallbacks
├── config.py                  # Portfolio tickers, watchlist & target prices
├── main.py                    # 1F graph definition & entry point
├── notifier.py                # Smart Markdown splitter & Discord webhook sender
├── state.py                   # Shared graph state & structured output schemas
├── status_writer.py           # 1F telemetry serializer for docs/status.json
├── requirements.txt           # Python dependencies
├── .env.example               # Required environment variables template
└── LICENSE                    # Project license
```

---

## Getting Started

### 1. Clone the repository
```bash
git clone https://github.com/teera-n/stock-briefing-agents.git
cd stock-briefing-agents
```

### 2. Set up a virtual environment & install dependencies
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure environment variables
Copy `.env.example` to `.env` and fill in your API keys:
```bash
cp .env.example .env
```
```env
GOOGLE_API_KEY=your_google_api_key
TAVILY_API_KEY=your_tavily_api_key
DISCORD_WEBHOOK_URL=your_1f_discord_webhook_url
DISCORD_WEBHOOK_RND=your_3f_discord_webhook_url
# Optional overrides for Floor 3
GEMINI_API_KEY=
GEMINI_MODEL=
```

### 4. Customize your portfolio
Edit `config.py` to configure core holdings, watchlist tickers, and target price alerts.

### 5. Run locally
```bash
# Run 1F Market Briefing
python main.py --auto

# Run 3F AI R&D Lab
python -m floor3_rnd.main
```

---

## Automated Deployment (GitHub Actions & Pages)

1. Go to **Settings → Secrets and variables → Actions** and add:
   - `GOOGLE_API_KEY` (`1F` & `3F`)
   - `TAVILY_API_KEY` (`1F`)
   - `DISCORD_WEBHOOK_URL` (`1F`)
   - `DISCORD_WEBHOOK_RND` (`3F`)
   - Optional for `3F`: `GEMINI_API_KEY`, `GEMINI_MODEL`
2. Ensure **Actions** workflow permissions allow writing back telemetry (`contents: write` or **Settings → Actions → General → Read and write permissions**).
3. Enable **GitHub Pages** under **Settings → Pages** pointing to the `main` branch (`/docs` folder).
4. Both workflows commit updated state automatically (`1F` commits `docs/status.json`; `3F` commits `docs/status.json`, `floor3_rnd/data/seen_items.json`, and `research-notes/<date>-<slug>/brief.md`), refreshing the 3D dashboard on every run.

---

## Key Engineering Takeaways

- **Deterministic Math, LLM for Synthesis:** All financial metrics (`1D%`, `5D%`, relative volume, benchmark comparisons, and target-price distances) are computed strictly in Python rather than delegated to the LLM, avoiding LLM arithmetic hallucinations while letting Gemini focus on synthesis and concise reasoning.
- **Resilient Market Data Ingestion:** Unofficial endpoints like Yahoo Finance occasionally return empty or `NaN` frames for index symbols (`^GSPC`). Adding period retries, `dropna()` validation, and ETF proxy fallbacks (`SPY`, `QQQ`, `SOXX`) keeps benchmark reporting reliable without silently degrading to `N/A`.
- **Sandboxed Execution Under `python -I`:** Python's isolated mode excludes the script directory and CWD from `sys.path`, breaking sibling imports (`import prototype`). Explicitly prepending the temp directory inside the generated runner (after AST checks) and surfacing the final traceback line made `3F` self-verification reliable and debuggable.
- **Hardened JSON Recovery for Agent Pipelines:** Lightweight models occasionally wrap JSON in fences, comments, or trailing commas. Combining deterministic repair (`_repair_json_text`, `raw_decode`, `ast.literal_eval`) with a targeted retry loop (`_invoke_json`, `max_attempts=2`) significantly reduced brittle parsing crashes.
- **Cron Scheduling Off Global Peaks:** GitHub Actions queues spike heavily at `00:00 UTC`. Shifting `3F` to `47 23 * * 0,2,5` (`06:47 ICT`) keeps scheduled deliveries close to 07:00 ICT instead of slipping hours behind.
- **Zero-Backend Observability:** Serializing step durations, summaries, and asset references into `docs/status.json` turns GitHub Pages into a lightweight, zero-cost 3D telemetry frontend.
- **Secret Hygiene & Pre-Release Audit:** API keys and webhook URLs are isolated via `.gitignore`, documented in `.env.example`, and injected at runtime through GitHub Actions Secrets.

---

## License & Disclaimer

Licensed under the [MIT License](LICENSE).

This project and the briefings it generates are for **educational and informational purposes only** and do not constitute financial or investment advice.
