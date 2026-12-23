# agents.py
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
import yfinance as yf
from dotenv import load_dotenv
from tavily import TavilyClient
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate

from config import BENCHMARKS, TICKER_NAMES, WATCHLIST_TARGETS
from state import AgentState, Directive, DispatchPlan

load_dotenv()

MODEL_NAME = os.getenv("GEMINI_MODEL") or "gemini-helium"
llm = ChatGoogleGenerativeAI(model=MODEL_NAME, temperature=0.2)
tavily = TavilyClient(api_key=os.getenv("TAVILY_API_KEY"))


def extract_text(content) -> str:
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts)
    return str(content)


def invoke_with_retry(chain, payload: dict, node_name: str, max_attempts: int = 5):
    """รัน LLM พร้อม exponential backoff กัน 503 UNAVAILABLE / 429 rate limit"""
    for attempt in range(1, max_attempts + 1):
        try:
            return chain.invoke(payload)
        except Exception as e:
            err_msg = str(e).lower()
            is_transient = any(
                k in err_msg
                for k in (
                    "503",
                    "429",
                    "unavailable",
                    "resource_exhausted",
                    "high demand",
                    "overloaded",
                    "timeout",
                )
            )
            if not is_transient or attempt == max_attempts:
                raise
            wait_sec = 5 * (2 ** (attempt - 1))
            print(
                f"[{node_name}] Transient LLM error (attempt {attempt}/{max_attempts}): "
                f"{e} -> retrying in {wait_sec}s..."
            )
            time.sleep(wait_sec)


BENCHMARK_PROXIES = {
    "^GSPC": "SPY",
    "^NDX": "QQQ",
    "^SOX": "SOXX",
}


def fetch_benchmark_data(symbol: str, label: str) -> str:
    """ดึงราคาปิดและ % Change ของดัชนีอ้างอิง พร้อมแยก try/except, retry, fast_info และ fallback proxy"""
    def _read_close_pair(sym: str):
        for attempt in range(2):
            try:
                ticker_obj = yf.Ticker(sym)
                for period in ("10d", "1mo"):
                    hist = ticker_obj.history(period=period, auto_adjust=True)
                    if hist is None or hist.empty or "Close" not in hist:
                        continue
                    closes = hist["Close"].dropna()
                    if len(closes) >= 2:
                        latest = float(closes.iloc[-1])
                        prev = float(closes.iloc[-2])
                        if prev != 0 and not math.isnan(latest) and not math.isnan(prev):
                            pct_1d = ((latest - prev) / prev) * 100
                            last_date = closes.index[-1].strftime("%Y-%m-%d")
                            return latest, pct_1d, last_date

                fi = ticker_obj.fast_info
                last_p = getattr(fi, "last_price", None)
                prev_p = getattr(fi, "previous_close", None)
                if last_p and prev_p and prev_p != 0:
                    last_p = float(last_p)
                    prev_p = float(prev_p)
                    if not math.isnan(last_p) and not math.isnan(prev_p):
                        pct_1d = ((last_p - prev_p) / prev_p) * 100
                        return last_p, pct_1d, "latest"
            except Exception as e:
                print(f"[BENCHMARK] {sym} attempt {attempt + 1} failed: {e}")

            if attempt == 0:
                time.sleep(1.5)
        return None

    primary = _read_close_pair(symbol)
    if primary:
        latest, pct_1d, last_date = primary
        return f"- {label}: {latest:,.2f} ({pct_1d:+.2f}%) [as of {last_date}]"

    proxy = BENCHMARK_PROXIES.get(symbol)
    if proxy:
        fallback = _read_close_pair(proxy)
        if fallback:
            latest, pct_1d, last_date = fallback
            return f"- {label} ({proxy} proxy): {latest:,.2f} ({pct_1d:+.2f}%) [as of {last_date}]"

    return f"- {label} ({symbol}): Unavailable"


def fetch_stock_data(ticker: str) -> str:
    """ดึงราคาปิดจริง, 1D%, 5D%, Relative Volume และเทียบ Watchlist Targets"""
    last_err = None
    for attempt in range(2):
        try:
            hist = yf.Ticker(ticker).history(period="1mo")
            if hist is not None and not hist.empty and "Close" in hist.columns:
                hist = hist.dropna(subset=["Close"])
            if hist is None or hist.empty or len(hist) < 2:
                if attempt == 0:
                    time.sleep(1.5)
                    continue
                return f"- {ticker}: Price data unavailable"

            latest_close = float(hist["Close"].iloc[-1])
            prev_close = float(hist["Close"].iloc[-2])
            pct_1d = ((latest_close - prev_close) / prev_close) * 100
            last_date = hist.index[-1].strftime("%Y-%m-%d")

            # 5-day trend
            pct_5d_str = ""
            if len(hist) >= 6:
                close_5d = float(hist["Close"].iloc[-6])
                pct_5d = ((latest_close - close_5d) / close_5d) * 100
                pct_5d_str = f" | 5D: {pct_5d:+.2f}%"

            # Relative volume vs 20D average
            vol_str = ""
            if "Volume" in hist.columns and len(hist) >= 5:
                latest_vol = float(hist["Volume"].iloc[-1])
                avg_vol = float(hist["Volume"].iloc[:-1].tail(20).mean())
                if avg_vol > 0 and latest_vol > 0:
                    rel_vol = latest_vol / avg_vol
                    vol_str = f" | Vol: {rel_vol:.2f}x avg"

            line = (
                f"- {ticker}: Close ${latest_close:.2f} ({pct_1d:+.2f}%)"
                f"{pct_5d_str}{vol_str} [as of {last_date}]"
            )

            if ticker in WATCHLIST_TARGETS:
                targets = sorted(WATCHLIST_TARGETS[ticker], reverse=True)
                hit = [t for t in targets if latest_close <= t]
                if hit:
                    hit_str = ", ".join(f"${t}" for t in hit)
                    line += f" | TARGET ALERT: HIT {hit_str}"
                else:
                    nearest = max(targets)
                    gap_pct = ((latest_close - nearest) / nearest) * 100
                    line += f" | Targets {targets}: +{gap_pct:.2f}% above nearest (${nearest})"

            return line
        except Exception as e:
            last_err = e
            if attempt == 0:
                time.sleep(1.5)

    return f"- {ticker}: Price fetch error ({last_err})"


def fetch_ticker_news(ticker: str) -> str:
    """ดึงข่าวล่าสุด 24 ชม. ของหุ้นรายตัว"""
    search_name = TICKER_NAMES.get(ticker, ticker)
    try:
        response = tavily.search(
            query=f"{search_name} stock news earnings analyst catalyst",
            topic="news",
            days=1,
            max_results=3,
        )
        articles = response.get("results", [])
        if not articles:
            return f"### {ticker}\n- No material news in the last 24h.\n"

        lines = [f"### {ticker}"]
        for a in articles:
            pub_date = a.get("published_date", "N/A")
            lines.append(
                f"- Title: {a['title']}\n"
                f"  Published: {pub_date}\n"
                f"  Content: {a['content']}\n"
                f"  URL: {a['url']}"
            )
        return "\n".join(lines) + "\n"
    except Exception as e:
        return f"### {ticker}\n- News fetch error: {e}\n"


def fetch_macro_news() -> str:
    """ดึงข่าวภาพรวมตลาดสหรัฐฯ / AI / Semiconductor"""
    try:
        response = tavily.search(
            query="US stock market S&P 500 Nasdaq AI semiconductor macro Fed news",
            topic="news",
            days=1,
            max_results=3,
        )
        articles = response.get("results", [])
        if not articles:
            return "- No major macro headlines."
        lines = []
        for a in articles:
            pub_date = a.get("published_date", "N/A")
            lines.append(
                f"- Title: {a['title']} ({pub_date})\n"
                f"  Content: {a['content']}\n"
                f"  URL: {a['url']}"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"- Macro fetch error: {e}"


# =====================================================================
# 1. DIRECTOR (Strategy & Focused Quality Control)
# =====================================================================
def director_node(state: AgentState):
    print("\n[DIRECTOR] Setting focused intelligence brief...")
    prompt = ChatPromptTemplate.from_messages([
        ("system", """You are the DIRECTOR of a private morning equity briefing system.
Data Scope (STRICT): The system exclusively uses Yahoo Finance EOD data (S&P 500, Nasdaq 100, SOX, stock close, 1D%, 5D%, relative volume, watchlist targets) and Tavily 24h news.

Your job: Define a crisp goal and quality criteria strictly within this data scope.
NEVER ask for options, FX, crypto, extended-hours quotes, portfolio weights, or SEC filings.
Respond strictly in English."""),
        ("human", "Date: {date}\nUser Request: {input}")
    ])
    chain = prompt | llm.with_structured_output(Directive)
    result = invoke_with_retry(
        chain,
        {"date": state["current_date"], "input": state["user_input"]},
        "DIRECTOR",
    )
    return {"directive": result.model_dump()}


# =====================================================================
# 2. ORCHESTRATOR (Task Triage & Routing)
# =====================================================================
def orchestrator_node(state: AgentState):
    print("[ORCHESTRATOR] Routing task...")
    prompt = ChatPromptTemplate.from_messages([
        ("system", """You are the ORCHESTRATOR responsible for routing tasks.
Available Agents:
1. "market_intel": Equity research, stock news, macro catalysts, and portfolio/watchlist analysis.
2. "core_ops": General tasks unrelated to stock market intelligence.

Select the single best agent and output reasoning/instructions strictly in English."""),
        ("human", "Director's Directive: {directive}")
    ])
    chain = prompt | llm.with_structured_output(DispatchPlan)
    result = invoke_with_retry(chain, {"directive": state["directive"]}, "ORCHESTRATOR")

    print(f"   -> Routed to: {result.assigned_worker.upper()}")
    return {"dispatch_plan": result.model_dump()}


# =====================================================================
# 3A. MARKET_INTEL (Parallel Data Gathering + Senior Equity Analysis)
# =====================================================================
def market_intel_node(state: AgentState):
    print("[MARKET_INTEL] Pulling benchmarks, stock prices & 24h news in parallel...")

    all_stocks = state["portfolio_stocks"] + state["watchlist_stocks"]

    with ThreadPoolExecutor(max_workers=4) as executor:
        bench_futures = [
            executor.submit(fetch_benchmark_data, sym, name)
            for sym, name in BENCHMARKS.items()
        ]
        price_futures = [executor.submit(fetch_stock_data, t) for t in all_stocks]
        news_futures = [executor.submit(fetch_ticker_news, t) for t in all_stocks]
        macro_future = executor.submit(fetch_macro_news)

        benchmark_block = "\n".join(f.result() for f in bench_futures)
        price_block = "\n".join(f.result() for f in price_futures)
        news_block = "\n".join(f.result() for f in news_futures)
        macro_block = macro_future.result()

    print("   -> Benchmarks collected:\n" + benchmark_block)
    print("   -> All market & news feeds collected. Analyzing...")

    prompt = ChatPromptTemplate.from_messages([
        ("system", """You are MARKET_INTEL, a Senior Tech & AI Equity Analyst.
Analyze the verified Yahoo Finance data and 24h news feed.

Strict Rules:
1. Yahoo Finance numbers (close, 1D%, 5D%, relative volume, benchmarks, targets) are absolute ground truth. Ignore any conflicting or stale prices mentioned inside news articles.
2. Measure relative strength (Alpha vs Beta): compare the portfolio against S&P 500, Nasdaq 100, and SOX.
3. Highlight unusual volume (e.g., >1.3x or <0.7x avg) only when meaningful.
4. Separate [Core Portfolio] (sorted by materiality/impact) and [Watchlist].
5. Tag each ticker: [Bullish / Bearish / Neutral] with 1-2 tight sentences of Fact + Fundamental Impact.
6. If a ticker has no material news in 24h, state "No major 24h catalyst" and briefly comment on its price/volume action vs benchmarks.
7. Include exact URLs from the feed for cited news. Never give direct buy/sell advice.
8. Do NOT write a "Data Gaps" or "Limitations" section."""),
        ("human", """Task Instruction: {instruction}
Core Portfolio: {portfolio}
Watchlist: {watchlist}

Verified Market Benchmarks (Yahoo Finance):
{benchmarks}

Verified Stock Data (Yahoo Finance):
{price_data}

24h Macro & Tech Headlines:
{macro_news}

24h Stock News Feed:
{news_data}""")
    ])
    chain = prompt | llm
    result = invoke_with_retry(
        chain,
        {
            "instruction": state["dispatch_plan"]["task_instruction"],
            "portfolio": ", ".join(state["portfolio_stocks"]),
            "watchlist": ", ".join(state["watchlist_stocks"]),
            "benchmarks": benchmark_block,
            "price_data": price_block,
            "macro_news": macro_block,
            "news_data": news_block,
        },
        "MARKET_INTEL",
    )
    return {"worker_output": extract_text(result.content)}


# =====================================================================
# 3B. CORE_OPS (General Execution Specialist)
# =====================================================================
def core_ops_node(state: AgentState):
    print("[CORE_OPS] Executing general task...")
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are CORE_OPS, a general execution specialist. Fulfill the task concisely and accurately."),
        ("human", "{instruction}")
    ])
    chain = prompt | llm
    result = invoke_with_retry(
        chain,
        {"instruction": state["dispatch_plan"]["task_instruction"]},
        "CORE_OPS",
    )
    return {"worker_output": extract_text(result.content)}


# =====================================================================
# 4. SYNTHESIZER (Executive Discord Briefing)
# =====================================================================
def synthesizer_node(state: AgentState):
    print("[SYNTHESIZER] Compiling ultra-clean Discord Morning Briefing...")
    prompt = ChatPromptTemplate.from_messages([
        ("system", """You are the SYNTHESIZER compiling a sharp, high-signal 2-minute Morning Briefing for Discord.

Style & Formatting Rules (STRICT):
1. Write in natural, executive Thai; keep financial/technical terms in English.
2. Signal over Noise: Cut ALL filler, disclaimers, "Data Audit & Gaps", and complaints about missing data or secondary sources. Never complain about missing portfolio weights, SEC filings, or extended-hours data.
3. Discord Link Hygiene: Format every news citation as a masked link with angle brackets so Discord hides ugly preview boxes, e.g. [Reuters](<https://...>).
4. Keep the entire briefing crisp and scannable (target ~2,200–3,200 characters total).
5. Always show a clean 1-line Benchmark bar right under the title.
6. For each stock, show: **`TICKER` $Price (1D% | 5D% | Vol)** — `[Bullish/Bearish/Neutral]` followed by 1–2 crisp bullet lines max.

Exact Structure:
## Morning Stock Briefing ({date})
*Market Close: YYYY-MM-DD | S&P 500: X% | Nasdaq 100: X% | SOX: X%*

### 1. Key Takeaways
(Max 3 sharp bullets: Macro pulse, Portfolio Alpha vs Benchmarks, Biggest single-stock mover/catalyst)

### 2. Core Portfolio
(Sorted by materiality — highest impact first)

### 3. Watchlist
(`AAPL` price, exact distance/alert vs targets $312 / $302 / $292, and key catalyst if any)

### 4. What to Watch
(Max 3 concrete catalysts or levels to monitor next session)"""),
        ("human", """Quality Criteria: {criteria}

Analyst Output:
{worker_output}""")
    ])
    chain = prompt | llm
    result = invoke_with_retry(
        chain,
        {
            "date": state["current_date"],
            "criteria": state["directive"]["quality_criteria"],
            "worker_output": state["worker_output"],
        },
        "SYNTHESIZER",
    )
    return {"final_report": extract_text(result.content)}
