# main.py
import os
import sys
from datetime import datetime, timezone, timedelta
from langgraph.graph import StateGraph, START, END

from config import PORTFOLIO_STOCKS, WATCHLIST_STOCKS
from state import AgentState
from agents import (
    director_node,
    orchestrator_node,
    market_intel_node,
    core_ops_node,
    synthesizer_node,
)
from notifier import send_to_discord
from status_writer import StatusTracker


def route_to_worker(state: AgentState):
    return state["dispatch_plan"]["assigned_worker"]


def build_app(tracker: StatusTracker):
    workflow = StateGraph(AgentState)

    workflow.add_node("director", tracker.wrap_node("carl", director_node))
    workflow.add_node(
        "orchestrator",
        tracker.wrap_node(
            "shirone",
            orchestrator_node,
            summary_fn=lambda res: f"Routed task to worker: {res.get('dispatch_plan', {}).get('assigned_worker', 'market_intel')}",
        ),
    )
    workflow.add_node(
        "market_intel",
        tracker.wrap_node(
            "angie",
            market_intel_node,
            summary_fn=lambda _: f"Fetched prices, benchmarks & 24h news for {len(PORTFOLIO_STOCKS) + len(WATCHLIST_STOCKS)} tickers",
        ),
    )
    workflow.add_node("core_ops", tracker.wrap_node("angie", core_ops_node))
    workflow.add_node(
        "synthesizer",
        tracker.wrap_node(
            "karin",
            synthesizer_node,
            summary_fn=lambda res: f"Compiled & audited briefing ({len(res.get('final_report', '')):,} chars)",
        ),
    )

    workflow.add_edge(START, "director")
    workflow.add_edge("director", "orchestrator")

    workflow.add_conditional_edges(
        "orchestrator",
        route_to_worker,
        {
            "market_intel": "market_intel",
            "core_ops": "core_ops",
        },
    )

    workflow.add_edge("market_intel", "synthesizer")
    workflow.add_edge("core_ops", "synthesizer")
    workflow.add_edge("synthesizer", END)

    return workflow.compile()


if __name__ == "__main__":
    th_tz = timezone(timedelta(hours=7))
    today = datetime.now(th_tz).strftime("%Y-%m-%d")

    default_cmd = "Summarize key 24h market-moving news and verified price movements for my core portfolio and watchlist."
    is_auto = "--auto" in sys.argv or os.getenv("GITHUB_ACTIONS") == "true"

    if is_auto:
        user_cmd = default_cmd
        print(f"[SYSTEM] Auto mode active | Date (TH): {today}")
    else:
        user_cmd = input("Command (press Enter for Morning Stock Briefing): ").strip() or default_cmd

    all_tickers = PORTFOLIO_STOCKS + WATCHLIST_STOCKS
    tracker = StatusTracker(tickers=all_tickers)
    app = build_app(tracker)

    initial_state = {
        "current_date": today,
        "user_input": user_cmd,
        "portfolio_stocks": PORTFOLIO_STOCKS,
        "watchlist_stocks": WATCHLIST_STOCKS,
    }

    try:
        output = app.invoke(initial_state)

        print("\n" + "=" * 60)
        print(output["final_report"])
        print("=" * 60)

        tracker.run_step("gewon", send_to_discord, output["final_report"])
    finally:
        tracker.write()
