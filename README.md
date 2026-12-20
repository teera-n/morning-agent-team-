<div align="center">
  <img src="assets/nowork-readme.png" alt="NOWORK Logo" width="120" />
  <h1>NOWORK PARK</h1>
  <p><strong>Multi-Agent Stock Briefing System &amp; 3D Telemetry Campus</strong></p>
  <p>
    An automated multi-agent AI pipeline built with <strong>LangGraph</strong> and <strong>Python</strong>
    that collects US market data, benchmarks portfolio alpha, delivers executive briefings to Discord,
    and visualizes every run on an interactive <strong>3D Agent Campus</strong> via GitHub Pages.
  </p>
  <p>
    <a href="https://github.com/teera-n/stock-briefing-agents/actions/workflows/morning_briefing.yml"><img src="https://github.com/teera-n/stock-briefing-agents/actions/workflows/morning_briefing.yml/badge.svg" alt="Morning Stock Briefing" /></a>
    <a href="https://teera-n.github.io/stock-briefing-agents/"><img src="https://img.shields.io/badge/Interactive%203D%20Dashboard-NOWORK%20PARK-0071e3?style=flat" alt="Interactive 3D Dashboard" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-green?style=flat" alt="License" /></a>
  </p>
  <p>
    <a href="https://teera-n.github.io/stock-briefing-agents/"><strong>Interactive 3D Dashboard</strong></a>
    ·
    <a href="#architecture">Architecture</a>
    ·
    <a href="#getting-started">Getting Started</a>
    ·
    <a href="#key-engineering-takeaways">Engineering Takeaways</a>
  </p>
</div>

---

## Visual Showcase

### 1. NOWORK PARK — Interactive 3D Telemetry Dashboard
Each workflow run serializes agent timings, summaries, and status metadata into `docs/status.json` via `status_writer.py`, powering a zero-backend 3D replay dashboard hosted on GitHub Pages.

| Campus View (`HQ`) | Latest Run Replay (`1F — Market Briefing Wing`) |
| :---: | :---: |
| ![NOWORK PARK HQ](assets/dashboard-hq.png) | ![NOWORK PARK 1F Replay](assets/dashboard-1f.png) |

### 2. Automated Discord Morning Briefing (`#stock-news`)
![Morning Stock Briefing Sample](assets/briefing-sample.png)

---

## Architecture

```mermaid
flowchart LR
    GHA["GitHub Actions<br/>(morning_briefing.yml)"] --> DIR["01. Director<br/>(Carl · Scout)"]
    DIR --> ORC["02. Orchestrator<br/>(Shirone · Quant)"]
    ORC --> MKT["03. Market Intel<br/>(Angie · Analyst)<br/>Parallel yfinance + Tavily"]
    MKT --> SYN["04. Synthesizer<br/>(Karin · Auditor)"]
    SYN --> NOT["05. Delivery<br/>(Gewon · Secretary)"]
    NOT --> DC["Discord #stock-news<br/>(Smart Markdown Split)"]
    GHA --> WR["status_writer.py"]
    WR --> JSON["docs/status.json"]
    JSON --> GHP["GitHub Pages<br/>(NOWORK PARK 3D Replay)"]
```

---

## Key Features

- **Multi-Agent LangGraph Pipeline:** Coordinates directive setting, Pydantic-structured task routing, parallel research, and executive synthesis (`Director` → `Orchestrator` → `Market Intel` → `Synthesizer`).
- **Parallel Data Ingestion & Proxy Fallbacks:** Fetches benchmarks, stock history, and 24h Tavily news concurrently with `ThreadPoolExecutor`, backed by period retries and ETF proxy fallbacks (`^GSPC` → `SPY`, `^NDX` → `QQQ`, `^SOX` → `SOXX`) to prevent silent `N/A` benchmark gaps.
- **Benchmark & Alpha Comparison:** Computes daily (`1D%`), weekly (`5D%`), and relative volume (`20D avg`) against `S&P 500`, `Nasdaq 100`, and `SOX`.
- **Watchlist Target Alerts:** Automatically calculates percentage distance from user-defined support/entry price levels and flags target hits.
- **Interactive 3D Agent Campus (`NOWORK PARK`):** Visualizes agent handoffs, per-step latency, active tickers, and run logs directly on GitHub Pages with campus (`HQ`) and floor (`1F`–`3F`) navigation.
- **Smart Discord Delivery:** Splits long Markdown reports cleanly at paragraph/line boundaries under Discord's 2,000-character limit and masks news links (`<https://...>`) to suppress embed clutter.
- **Fully Automated Cloud Execution:** Runs on a scheduled GitHub Actions workflow (Tuesday–Saturday mornings, ICT) with zero local machine dependency.

---

## Agent Roster & Campus Roadmap

![NOWORK PARK Agent Roster](assets/agent-roster.jpeg)

Each LangGraph pipeline node (`Director`, `Orchestrator`, `Market Intel`, `Synthesizer`, `Delivery`) is represented by an in-campus persona on `1F`.

| Floor | Wing | Status | Agents / Scope |
| :--- | :--- | :--- | :--- |
| **`1F`** | **Market Briefing Wing** | **Active (5/5)** | `01 Carl` (Scout), `02 Shirone` (Quant), `03 Angie` (Analyst), `04 Karin` (Auditor), `05 Gewon` (Secretary) |
| **`2F`** | **Quant & Portfolio Wing** | Planned | Portfolio risk metrics, allocation tracking, and quantitative screening |
| **`3F`** | **AI Research & Systems** | Planned | Deep-dive research workflows and autonomous system monitoring |

---

## Tech Stack

- **Orchestration:** LangGraph, Python (`ThreadPoolExecutor`, Pydantic structured outputs)
- **LLM:** Google Gemini API (`langchain-google-genai`)
- **Market Data & News:** `yfinance`, Tavily Search API
- **3D Dashboard & Hosting:** Three.js via CDN (import maps, Safari 16.4+), Vanilla JS (`docs/index.html`) with a text fallback if WebGL/CDN is unavailable, GitHub Pages
- **Notification:** Discord Webhooks
- **Automation & CI/CD:** GitHub Actions

---

## Project Structure

```text
stock-briefing-agents/
├── .github/workflows/
│   └── morning_briefing.yml   # Scheduled briefing + telemetry commit workflow
├── assets/
│   ├── agent-roster.jpeg      # 5-agent team banner (Carl to Gewon)
│   ├── briefing-sample.png    # Sample Discord briefing screenshot
│   ├── dashboard-hq.png       # NOWORK PARK 3D campus screenshot
│   ├── dashboard-1f.png       # 1F latest run replay & inspector screenshot
│   └── nowork-readme.png      # Cropped logo for README header
├── docs/
│   ├── assets/
│   │   ├── nowork.png         # Company logo
│   │   ├── portraits/         # Agent inspector portraits
│   │   └── sprites/           # 3D campus character sprites
│   ├── index.html             # NOWORK PARK 3D dashboard (GitHub Pages)
│   └── status.json            # Auto-updated telemetry from latest CI run
├── agents.py                  # LangGraph nodes, parallel fetchers & proxy fallbacks
├── config.py                  # Portfolio tickers, watchlist & target prices
├── main.py                    # Graph definition & entry point
├── notifier.py                # Smart Markdown splitter & Discord webhook sender
├── state.py                   # Shared graph state & structured output schemas
├── status_writer.py           # Telemetry serializer for docs/status.json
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
DISCORD_WEBHOOK_URL=your_discord_webhook_url
```

### 4. Customize your portfolio
Edit `config.py` to configure core holdings, watchlist tickers, and target price alerts.

### 5. Run locally
```bash
python main.py --auto
```

---

## Automated Deployment (GitHub Actions & Pages)

1. Go to **Settings → Secrets and variables → Actions** and add:
   - `GOOGLE_API_KEY`
   - `TAVILY_API_KEY`
   - `DISCORD_WEBHOOK_URL`
2. Ensure **Actions** workflow permissions allow writing back telemetry (`contents: write` in `morning_briefing.yml` or **Settings → Actions → General → Read and write permissions**).
3. Enable **GitHub Pages** under **Settings → Pages** pointing to the `main` branch (`/docs` folder).
4. The workflow in `.github/workflows/morning_briefing.yml` runs automatically on schedule (or manually via **Actions → Run workflow**), sends the Discord briefing, and commits updated telemetry to `docs/status.json` to refresh the 3D dashboard.

---

## Key Engineering Takeaways

- **Deterministic Math, LLM for Synthesis:** All financial metrics (`1D%`, `5D%`, relative volume, benchmark comparisons, and target-price distances) are computed strictly in Python rather than delegated to the LLM. This eliminates numerical hallucinations while letting Gemini focus on news synthesis and concise reasoning.
- **Resilient Market Data Ingestion:** Unofficial endpoints like Yahoo Finance occasionally return empty or `NaN` frames for index symbols (`^GSPC`). Adding period retries, `dropna()` validation, and ETF proxy fallbacks (`SPY`, `QQQ`, `SOXX`) keeps daily benchmark reporting reliable without silently degrading to `N/A`.
- **Zero-Backend Observability:** Instead of maintaining a separate database or API server for the 3D dashboard, each GitHub Actions run serializes step durations and summaries into `docs/status.json` via `status_writer.py`, turning GitHub Pages into a lightweight, zero-cost observability frontend.
- **Market Hours & Timezone Alignment:** Delivering US market briefings from Thailand (ICT, UTC+7) requires aligning GitHub Actions UTC cron schedules with US market close—running Tuesday through Saturday mornings ICT to cover Monday–Friday sessions.
- **Secret Hygiene & Pre-Release Audit:** API keys and webhook URLs are isolated via `.gitignore`, documented in `.env.example`, and injected at runtime through GitHub Actions Secrets. Before making the repository public, git history was audited for exposed credentials, keys were rotated, and GitHub push protection was verified.
- **Known Limitations:** Market data relies on `yfinance`, which can still be affected by upstream schema changes or rate limits. LLM-generated summaries are intended as a fast morning digest and should be verified against linked primary sources.

---

## License & Disclaimer

Licensed under the [MIT License](LICENSE).

This project and the briefings it generates are for **educational and informational purposes only** and do not constitute financial or investment advice.
