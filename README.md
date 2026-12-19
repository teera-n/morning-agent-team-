# Morning Stock Briefing — Multi-Agent AI System

An automated multi-agent AI workflow built with **LangGraph** and **Python** that gathers overnight US market data, benchmarks portfolio performance, fetches relevant financial news, and delivers a concise daily briefing to Discord via **GitHub Actions**.

## Sample Output

![Morning Stock Briefing Sample](assets/briefing-sample.png)

## Key Features

- **Multi-Agent Architecture:** Coordinates task planning, data collection, and synthesis across specialized LangGraph nodes (`Director` → `Orchestrator` → `Market Intel Worker` → `Synthesizer`).
- **Benchmark & Alpha Comparison:** Tracks daily (`1D%`), weekly (`5D%`), and unusual volume spikes against major indices (`S&P 500`, `Nasdaq 100`, `SOX`).
- **Watchlist Target Alerts:** Automatically calculates percentage distance from user-defined support/entry price levels.
- **Smart Discord Delivery:** Splits long Markdown reports cleanly at paragraph/line boundaries to avoid breaking formatting under Discord's 2,000-character limit.
- **Fully Automated Cloud Execution:** Runs on a scheduled GitHub Actions workflow (Tuesday–Saturday mornings, ICT) with zero local machine dependency.

## Tech Stack

- **Orchestration:** LangGraph, Python
- **LLM:** Google Gemini API
- **Market Data & News:** `yfinance`, Tavily Search API
- **Notification:** Discord Webhooks
- **Automation:** GitHub Actions

## Project Structure

```text
morning_agent_team/
├── .github/workflows/
│   └── morning_briefing.yml   # Scheduled GitHub Actions workflow
├── assets/
│   └── briefing-sample.png    # Sample Discord output
├── agents.py                  # LangGraph agent nodes & prompts
├── config.py                  # Portfolio tickers, watchlist & target prices
├── main.py                    # Graph definition & entry point
├── notifier.py                # Smart Markdown splitter & Discord webhook sender
├── state.py                   # Shared graph state schema
├── requirements.txt           # Python dependencies
└── .env.example               # Required environment variables template
```

## Getting Started

### 1. Clone the repository
```bash
git clone [https://github.com/teera-n/morning-agent-team-.git](https://github.com/teera-n/morning-agent-team-.git)
cd morning-agent-team-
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
Edit `config.py` to set your core holdings, watchlist tickers, and target price alerts.

### 5. Run locally
```bash
python main.py --auto
```

## Automated Deployment (GitHub Actions)

1. Go to your repository on GitHub → **Settings** → **Secrets and variables** → **Actions**.
2. Add the following repository secrets:
   - `GOOGLE_API_KEY`
   - `TAVILY_API_KEY`
   - `DISCORD_WEBHOOK_URL`
3. The workflow in `.github/workflows/morning_briefing.yml` runs automatically on schedule, or can be triggered manually via **Actions → Run workflow**.