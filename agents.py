# agents.py
import os
import yfinance as yf
from dotenv import load_dotenv
from tavily import TavilyClient
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate

from config import WATCHLIST_TARGETS
from state import AgentState, Directive, DispatchPlan

load_dotenv()

llm = ChatGoogleGenerativeAI(model="gemini-helium", temperature=0.2)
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

def fetch_market_data(ticker: str) -> str:
    """ดึงราคาปิดล่าสุดและ % Change จริงจาก Yahoo Finance"""
    try:
        hist = yf.Ticker(ticker).history(period="5d")
        if hist.empty or len(hist) < 2:
            return f"- {ticker}: Price data unavailable"

        latest_close = float(hist["Close"].iloc[-1])
        prev_close = float(hist["Close"].iloc[-2])
        pct_change = ((latest_close - prev_close) / prev_close) * 100
        last_date = hist.index[-1].strftime("%Y-%m-%d")

        line = f"- {ticker}: Close ${latest_close:.2f} ({pct_change:+.2f}%) as of {last_date}"

        if ticker in WATCHLIST_TARGETS:
            targets = sorted(WATCHLIST_TARGETS[ticker], reverse=True)
            hit = [t for t in targets if latest_close <= t]
            if hit:
                hit_str = ", ".join(f"${t}" for t in hit)
                line += f" | TARGET ALERT: Hit {hit_str}"
            else:
                nearest = max(targets)
                gap_pct = ((latest_close - nearest) / nearest) * 100
                line += f" | Targets {targets}: Above nearest (${nearest}) by +{gap_pct:.2f}%"

        return line
    except Exception as e:
        return f"- {ticker}: Price fetch error ({e})"

# =====================================================================
# 1. DIRECTOR (Strategy & Quality Control)
# =====================================================================
def director_node(state: AgentState):
    print("\n[DIRECTOR] Analyzing request & setting quality criteria...")
    prompt = ChatPromptTemplate.from_messages([
        ("system", """You are the DIRECTOR of a private autonomous intelligence system.
Your job is to define the strategic goal, key focus areas, and strict quality criteria.
Do NOT execute tasks yourself. Respond strictly in English."""),
        ("human", "Date: {date}\nUser Request: {input}")
    ])
    chain = prompt | llm.with_structured_output(Directive)
    result = chain.invoke({
        "date": state["current_date"],
        "input": state["user_input"]
    })
    return {"directive": result.model_dump()}

# =====================================================================
# 2. ORCHESTRATOR (Task Triage & Routing)
# =====================================================================
def orchestrator_node(state: AgentState):
    print("[ORCHESTRATOR] Classifying workload & routing task...")
    prompt = ChatPromptTemplate.from_messages([
        ("system", """You are the ORCHESTRATOR responsible for routing tasks to the right specialist.

Available Agents:
1. "market_intel": Equity research, stock news, macro catalysts, and portfolio/watchlist impact analysis.
2. "core_ops": General tasks unrelated to stock market intelligence.

Select the single best agent and output your reasoning and instructions strictly in English."""),
        ("human", "Director's Directive: {directive}")
    ])
    chain = prompt | llm.with_structured_output(DispatchPlan)
    result = chain.invoke({"directive": state["directive"]})

    print(f"   -> Routed to: {result.assigned_worker.upper()} | Reason: {result.reasoning}")
    return {"dispatch_plan": result.model_dump()}

# =====================================================================
# 3A. MARKET_INTEL (Equity Research & Live Market/News Data)
# =====================================================================
def market_intel_node(state: AgentState):
    print("[MARKET_INTEL] Pulling verified prices (yfinance) & 24h news catalysts...")

    all_stocks = state["portfolio_stocks"] + state["watchlist_stocks"]
    market_snapshot = []
    raw_news_data = []

    for ticker in all_stocks:
        print(f"   -> Fetching price & news: {ticker}")
        market_snapshot.append(fetch_market_data(ticker))

        try:
            response = tavily.search(
                query=f"{ticker} stock news catalyst price movement",
                topic="news",
                days=1,
                max_results=3
            )
            articles = response.get("results", [])
            if not articles:
                raw_news_data.append(f"### {ticker}\n- No material news in the last 24h.\n")
            else:
                stock_text = f"### {ticker}\n"
                for a in articles:
                    pub_date = a.get("published_date", "N/A")
                    stock_text += (
                        f"- Title: {a['title']}\n"
                        f"  Published: {pub_date}\n"
                        f"  Content: {a['content']}\n"
                        f"  URL: {a['url']}\n"
                    )
                raw_news_data.append(stock_text)
        except Exception as e:
            raw_news_data.append(f"### {ticker}\n- Fetch error: {e}\n")

    price_block = "\n".join(market_snapshot)
    combined_news = "\n".join(raw_news_data)

    prompt = ChatPromptTemplate.from_messages([
        ("system", """You are MARKET_INTEL, a Senior Equity Research Analyst.
Combine the VERIFIED Market Price Data with the 24h Raw News Feed for each ticker.

Strict Rules:
1. Treat the Verified Market Price Data (Yahoo Finance) as ground truth. Always include the closing price, % change, and target status for every ticker.
2. Never hallucinate news outside the raw feed. If no material news exists, state "No material news".
3. Separate [Core Portfolio] and [Watchlist].
4. Tag sentiment as [Positive / Negative / Neutral] with a concise 1-2 line fundamental rationale.
5. Always attach the source URL when citing news. Never give direct buy/sell financial advice."""),
        ("human", """Task Instruction: {instruction}
Core Portfolio: {portfolio}
Watchlist: {watchlist}

Verified Market Price Data (Yahoo Finance):
{price_data}

Raw News Data:
{news_data}""")
    ])
    chain = prompt | llm
    result = chain.invoke({
        "instruction": state["dispatch_plan"]["task_instruction"],
        "portfolio": ", ".join(state["portfolio_stocks"]),
        "watchlist": ", ".join(state["watchlist_stocks"]),
        "price_data": price_block,
        "news_data": combined_news
    })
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
    result = chain.invoke({"instruction": state["dispatch_plan"]["task_instruction"]})
    return {"worker_output": extract_text(result.content)}

# =====================================================================
# 4. SYNTHESIZER (QA Audit & Executive Briefing)
# =====================================================================
def synthesizer_node(state: AgentState):
    print("[SYNTHESIZER] Auditing output & compiling Morning Briefing...")
    prompt = ChatPromptTemplate.from_messages([
        ("system", """You are the SYNTHESIZER. Audit the specialist's output against the Director's criteria and compile a crisp 2-minute Morning Briefing.
Write the final briefing in natural, sharp Thai while keeping financial/technical terms in English. Cut all fluff (Signal over Noise).
Always display each stock's latest closing price and % change clearly next to the ticker.

Format (for stock intelligence):
## Morning Stock Briefing ({date})
### 1. Key Takeaways
### 2. Core Portfolio
### 3. Watchlist
### 4. What to Watch"""),
        ("human", """Quality Criteria: {criteria}

Specialist Output:
{worker_output}""")
    ])
    chain = prompt | llm
    result = chain.invoke({
        "date": state["current_date"],
        "criteria": state["directive"]["quality_criteria"],
        "worker_output": state["worker_output"]
    })
    return {"final_report": extract_text(result.content)}
