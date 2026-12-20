# status_writer.py
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

TH_TZ = timezone(timedelta(hours=7))
STATUS_PATH = Path(__file__).resolve().parent / "docs" / "status.json"

DEFAULT_AGENTS = [
    {
        "step": "01",
        "floor": 1,
        "id": "carl",
        "name": "Carl",
        "role": "SCOUT",
        "portrait": "./assets/portraits/carl.png",
        "sprite": "./assets/sprites/carl-chibi.png",
        "default_summary": "Analyzed briefing objective & set execution plan",
    },
    {
        "step": "02",
        "floor": 1,
        "id": "shirone",
        "name": "Shirone",
        "role": "QUANT",
        "portrait": "./assets/portraits/shirone.png",
        "sprite": "./assets/sprites/shirone-chibi.png",
        "default_summary": "Orchestrated worker routing & market parameters",
    },
    {
        "step": "03",
        "floor": 1,
        "id": "angie",
        "name": "Angie",
        "role": "ANALYST",
        "portrait": "./assets/portraits/angie.png",
        "sprite": "./assets/sprites/angie-chibi.png",
        "default_summary": "Gathered verified prices, benchmarks & 24h market news",
    },
    {
        "step": "04",
        "floor": 1,
        "id": "karin",
        "name": "Karin",
        "role": "AUDITOR",
        "portrait": "./assets/portraits/karin.png",
        "sprite": "./assets/sprites/karin-chibi.png",
        "default_summary": "Synthesized & audited final executive stock briefing",
    },
    {
        "step": "05",
        "floor": 1,
        "id": "gewon",
        "name": "Gewon",
        "role": "SECRETARY",
        "portrait": "./assets/portraits/gewon.png",
        "sprite": "./assets/sprites/gewon-chibi.png",
        "default_summary": "Dispatched formatted briefing to #stock-news",
        "dispatch_target": "#stock-news",
    },
]


def _build_run_url() -> str:
    server = os.getenv("GITHUB_SERVER_URL")
    repo = os.getenv("GITHUB_REPOSITORY")
    run_id = os.getenv("GITHUB_RUN_ID")
    if server and repo and run_id:
        return f"{server}/{repo}/actions/runs/{run_id}"
    if server and repo:
        return f"{server}/{repo}/actions"
    return ""


class StatusTracker:
    def __init__(self, tickers: list[str], system_name: str = "stock-briefing-agents"):
        self.system_name = system_name
        self.tickers = list(tickers)
        self.run_start = time.perf_counter()
        self.has_error = False
        self.agents: dict[str, dict[str, Any]] = {}

        for cfg in DEFAULT_AGENTS:
            entry = {
                "step": cfg["step"],
                "floor": cfg["floor"],
                "id": cfg["id"],
                "name": cfg["name"],
                "role": cfg["role"],
                "portrait": cfg["portrait"],
                "sprite": cfg["sprite"],
                "status": "skipped",
                "duration_sec": 0.0,
                "summary": "Waiting for previous step",
            }
            if "dispatch_target" in cfg:
                entry["dispatch_target"] = cfg["dispatch_target"]
            self.agents[cfg["id"]] = entry

        self._default_summaries = {c["id"]: c["default_summary"] for c in DEFAULT_AGENTS}

    def wrap_node(
        self,
        agent_id: str,
        node_fn: Callable[[Any], Any],
        summary_fn: Callable[[Any], str] | None = None,
    ) -> Callable[[Any], Any]:
        """Wrap a LangGraph node to automatically time and record its status."""

        def wrapped(state: Any) -> Any:
            t0 = time.perf_counter()
            try:
                result = node_fn(state)
                dur = round(time.perf_counter() - t0, 2)
                summary = self._default_summaries.get(agent_id, "Completed")
                if summary_fn:
                    try:
                        custom = summary_fn(result)
                        if custom:
                            summary = custom
                    except Exception:
                        pass
                self._mark(agent_id, "done", dur, summary)
                return result
            except Exception as exc:
                dur = round(time.perf_counter() - t0, 2)
                self.has_error = True
                self._mark(agent_id, "error", dur, f"Error: {type(exc).__name__}: {str(exc)[:140]}")
                raise

        return wrapped

    def run_step(
        self,
        agent_id: str,
        fn: Callable[..., Any],
        *args: Any,
        summary: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """Run a standalone step (e.g., Discord dispatch) with timing & error tracking."""
        t0 = time.perf_counter()
        try:
            result = fn(*args, **kwargs)
            dur = round(time.perf_counter() - t0, 2)
            self._mark(agent_id, "done", dur, summary or self._default_summaries.get(agent_id, "Completed"))
            return result
        except Exception as exc:
            dur = round(time.perf_counter() - t0, 2)
            self.has_error = True
            self._mark(agent_id, "error", dur, f"Error: {type(exc).__name__}: {str(exc)[:140]}")
            raise

    def _mark(self, agent_id: str, status: str, duration_sec: float, summary: str) -> None:
        if agent_id in self.agents:
            self.agents[agent_id]["status"] = status
            self.agents[agent_id]["duration_sec"] = duration_sec
            self.agents[agent_id]["summary"] = summary

    def write(self) -> None:
        """Merge floor 1 status into docs/status.json safely. Never raises."""
        try:
            total_dur = round(time.perf_counter() - self.run_start, 2)
            run_url = _build_run_url() or None

            try:
                from shared.status_writer import update_floor_status

                merged = update_floor_status(
                    floor_num=1,
                    floor_agents=list(self.agents.values()),
                    dispatch_target="#stock-news",
                    run_url=run_url,
                    status_path=STATUS_PATH,
                    system_name=self.system_name,
                    tickers=self.tickers,
                    floor_duration_sec=total_dur,
                )
                merged["version"] = merged.get("version") or "1.0.0"
                merged["last_run"] = datetime.now(TH_TZ).isoformat(timespec="seconds")
                STATUS_PATH.write_text(
                    json.dumps(merged, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                overall = merged.get("overall_status", "operational")
                print(f"[STATUS] Merged floor 1 into {STATUS_PATH} ({overall} · {total_dur}s)")
                return
            except Exception as merge_exc:
                print(f"[STATUS] Fallback to direct write ({merge_exc})")

            payload = {
                "system_name": self.system_name,
                "version": "1.0.0",
                "last_run": datetime.now(TH_TZ).isoformat(timespec="seconds"),
                "overall_status": "failed" if self.has_error else "operational",
                "total_duration_sec": total_dur,
                "dispatch_target": "#stock-news",
                "floor_dispatch_targets": {"1": "#stock-news"},
                "floor_durations_sec": {"1": total_dur},
                "tickers": self.tickers,
                "run_url": run_url or "",
                "agents": list(self.agents.values()),
            }
            STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
            STATUS_PATH.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            print(f"[STATUS] Wrote {STATUS_PATH} ({payload['overall_status']} · {total_dur}s)")
        except Exception as exc:
            print(f"[STATUS] Warning: failed to write status.json: {exc}")
