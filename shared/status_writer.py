from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_STATUS_PATH = ROOT_DIR / "docs" / "status.json"


def _compute_overall_status(agents: list[dict[str, Any]]) -> str:
    if any(str(a.get("status", "")).lower() == "error" for a in agents):
        return "failed"
    if any(str(a.get("status", "")).lower() == "running" for a in agents):
        return "running"
    return "operational"


def update_floor_status(
    floor_num: int,
    floor_agents: list[dict[str, Any]],
    dispatch_target: str,
    run_url: str | None = None,
    status_path: Path = DEFAULT_STATUS_PATH,
    system_name: str | None = None,
    tickers: list[str] | None = None,
    floor_duration_sec: float | None = None,
) -> dict[str, Any]:
    """
    Merge agents for a single floor (1, 2, or 3) into docs/status.json
    without wiping other floors' agent telemetry.
    """
    status_path.parent.mkdir(parents=True, exist_ok=True)

    if status_path.exists():
        try:
            data = json.loads(status_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}
    else:
        data = {}

    existing_agents = data.get("agents")
    if not isinstance(existing_agents, list):
        existing_agents = []

    # Keep agents from other floors intact
    other_floor_agents = [
        a for a in existing_agents if int(a.get("floor", 1)) != int(floor_num)
    ]

    normalized_floor_agents: list[dict[str, Any]] = []
    for idx, ag in enumerate(floor_agents, start=1):
        item = dict(ag)
        item["floor"] = int(floor_num)
        item.setdefault("step", f"{idx:02d}")
        normalized_floor_agents.append(item)

    merged_agents = other_floor_agents + normalized_floor_agents
    merged_agents.sort(
        key=lambda a: (int(a.get("floor", 1)), str(a.get("step", "99")))
    )

    floor_targets = data.get("floor_dispatch_targets")
    if not isinstance(floor_targets, dict):
        floor_targets = {}
    floor_targets[str(floor_num)] = dispatch_target

    floor_durations = data.get("floor_durations_sec")
    if not isinstance(floor_durations, dict):
        floor_durations = {}
    if floor_duration_sec is not None:
        floor_durations[str(floor_num)] = round(float(floor_duration_sec), 2)

    now_iso = datetime.now(timezone.utc).isoformat()

    data["system_name"] = system_name or data.get("system_name") or "morning_agent_team"
    data["last_run"] = now_iso
    data["overall_status"] = _compute_overall_status(merged_agents)
    data["floor_dispatch_targets"] = floor_targets
    data["floor_durations_sec"] = floor_durations
    data["agents"] = merged_agents

    if tickers is not None:
        data["tickers"] = tickers
    elif "tickers" not in data:
        data["tickers"] = []

    if int(floor_num) == 1:
        data["dispatch_target"] = dispatch_target

    if run_url:
        data["run_url"] = run_url

    total_dur = 0.0
    for val in floor_durations.values():
        if isinstance(val, (int, float)):
            total_dur += float(val)
    if floor_durations:
        data["total_duration_sec"] = round(total_dur, 2)

    status_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return data
