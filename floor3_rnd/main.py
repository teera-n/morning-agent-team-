from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from floor3_rnd.prompts import (
    BUILDER_SYSTEM_PROMPT,
    CURATOR_SYSTEM_PROMPT,
    JUDGE_SYSTEM_PROMPT,
)
from floor3_rnd.sandbox import (
    check_urls_reachable,
    run_python_prototype_sandbox,
    verify_prompt_json_output,
)
from floor3_rnd.sources import (
    DEFAULT_SEEN_PATH,
    harvest_radar_items,
    save_seen_ids,
)
from shared.status_writer import update_floor_status

ROOT_DIR = Path(__file__).resolve().parent.parent
RESEARCH_DIR = ROOT_DIR / "research-notes"
MAX_VERIFY_ATTEMPTS = 3
DISPATCH_CHANNEL = "#3f-ai-rnd-lab"

FLOOR3_AGENTS_TEMPLATE = [
    {"step": "01", "id": "f3-radar", "name": "Kyle", "role": "RADAR", "portrait": "./assets/portraits/kyle.png", "sprite": "./assets/sprites/kyle-chibi.png"},
    {"step": "02", "id": "f3-curator", "name": "Nami", "role": "CURATOR", "portrait": "./assets/portraits/nami.png", "sprite": "./assets/sprites/nami-chibi.png"},
    {"step": "03", "id": "f3-builder", "name": "Leo", "role": "BUILDER", "portrait": "./assets/portraits/leo.png", "sprite": "./assets/sprites/leo-chibi.png"},
    {"step": "04", "id": "f3-verifier", "name": "Som", "role": "VERIFIER", "portrait": "./assets/portraits/som.png", "sprite": "./assets/sprites/som-chibi.png"},
    {"step": "05", "id": "f3-archivist", "name": "Nayeon", "role": "ARCHIVIST", "portrait": "./assets/portraits/nayeon.png", "sprite": "./assets/sprites/nayeon-chibi.png"},
]


def _content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if block.get("type") == "text" and isinstance(block.get("text"), str):
                    parts.append(block["text"])
                elif isinstance(block.get("content"), str):
                    parts.append(block["content"])
        return "\n".join(parts)
    return str(content or "")



def _repair_json_text(text: str) -> str:
    import re
    s = text.strip()
    # ตัด markdown fence ถ้าหลุดมา
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.IGNORECASE | re.DOTALL).strip()
    # ตัด trailing commas ก่อน } หรือ ]
    s = re.sub(r",\s*([}\]])", r"\1", s)
    # ครอบ key ที่ไม่มี quotes ด้วย double quotes (เฉพาะระดับ property)
    s = re.sub(r'([\{,]\s*)([A-Za-z_][A-Za-z0-9_-]*)(\s*:)', r'\1"\2"\3', s)
    return s


def _extract_json(raw: Any) -> dict[str, Any]:
    text = _content_to_text(raw).strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()

    start = text.find("{")
    end = text.rfind("}")
    candidate = text[start : end + 1] if (start != -1 and end != -1 and end > start) else text
    candidate = re.sub(r",\s*([}\]])", r"\1", candidate)

    for kwargs in ({}, {"strict": False}):
        try:
            parsed = json.loads(candidate, **kwargs)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue

    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", candidate)
    try:
        parsed = json.loads(cleaned, strict=False)
    except Exception:
        parsed = json.loads(_repair_json_text(cleaned), strict=False)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object")
    return parsed


def _build_llm() -> ChatGoogleGenerativeAI:
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    return ChatGoogleGenerativeAI(model=model_name)



def _classify_rnd_lane(item: dict[str, Any]) -> str:
    raw_lane = str(item.get("lane") or "").strip().upper()
    if raw_lane in {"PROMPT", "TECH"}:
        return raw_lane
    hay = " ".join([
        str(item.get("tag") or ""),
        str(item.get("title") or ""),
        str(item.get("why_it_matters") or ""),
    ]).lower()
    prompt_terms = (
        "prompt", "system prompt", "few-shot", "context engineering",
        "agent", "agentic", "mcp", "tool use", "tool-calling",
        "eval", "evaluation", "rubric", "guardrail", "workflow",
    )
    return "PROMPT" if any(t in hay for t in prompt_terms) else "TECH"


def _post_discord_webhook(webhook_url: str, content: str) -> tuple[bool, str]:
    if not webhook_url:
        return False, "missing webhook"
    try:
        resp = requests.post(webhook_url, json={"content": content[:1950]}, timeout=12)
        if resp.status_code < 300:
            return True, f"http {resp.status_code}"
        return False, f"http {resp.status_code}: {resp.text[:200]}"
    except Exception as exc:
        return False, f"exception: {exc}"


def run_floor3_pipeline() -> None:
    load_dotenv(ROOT_DIR / ".env")
    floor_start = time.perf_counter()
    llm = _build_llm()
    webhook = os.getenv("DISCORD_WEBHOOK_RND", "").strip()
    notify_on_empty = os.getenv("FLOOR3_NOTIFY_ON_EMPTY", "").strip().lower() in {"1", "true", "yes"}

    statuses = {a["step"]: {"status": "skipped", "duration_sec": 0.0, "summary": "Not run."} for a in FLOOR3_AGENTS_TEMPLATE}

    # 01 RADAR
    t0 = time.perf_counter()
    radar_data = harvest_radar_items(DEFAULT_SEEN_PATH, max_candidates=25)
    statuses["01"] = {
        "status": "done",
        "duration_sec": round(time.perf_counter() - t0, 2),
        "summary": f"Scanned {radar_data['total_scanned']} items -> {radar_data['fresh_count']} fresh candidates",
    }
    print(f"[3F] 01 RADAR: {statuses['01']['summary']}")

    candidates = radar_data["candidates"]
    if not candidates:
        msg = "No new HN/HF/arXiv items since last run."
        statuses["02"]["summary"] = msg
        if notify_on_empty and webhook:
            date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            ok, detail = _post_discord_webhook(webhook, f"**[3F // AI R&D LAB — {date_str}]** {msg}")
            print(f"[3F] Discord empty-run notify: ok={ok} ({detail})")
        else:
            print(f"[3F] Skip Discord: {msg}")
        _flush_status(statuses, floor_start)
        return

    # 02 CURATOR
    t0 = time.perf_counter()
    cur_resp = llm.invoke([
        SystemMessage(content=CURATOR_SYSTEM_PROMPT),
        HumanMessage(content=json.dumps(candidates[:18], ensure_ascii=False)),
    ])
    curated = _extract_json(cur_resp.content)
    radar_items = curated.get("radar") or []
    lab_pick = curated.get("lab_pick") or {}
    mode = "prompt" if str(lab_pick.get("mode", "code")).lower() == "prompt" else "code"
    slug = re.sub(r"[^a-z0-9-]+", "-", str(lab_pick.get("slug") or "lab-pick").lower()).strip("-") or "lab-pick"
    req_keys = lab_pick.get("required_json_keys") or ["summary", "verdict"]
    statuses["02"] = {
        "status": "done",
        "duration_sec": round(time.perf_counter() - t0, 2),
        "summary": f"Curated {len(radar_items)} radar items + 1 Lab Pick ({mode}): {lab_pick.get('title', '')[:60]}",
    }

    # 03 BUILDER + 04 VERIFIER (Self-Verifying Loop)
    t_build = 0.0
    t_verify = 0.0
    feedback = ""
    artifact: dict[str, Any] = {}
    verified = False
    verify_note = ""
    attempts_used = 0

    radar_urls = [str(r.get("url") or "") for r in radar_items if r.get("url")]
    reachability = check_urls_reachable(radar_urls)
    reachable_count = sum(1 for ok in reachability.values() if ok)

    for attempt in range(1, MAX_VERIFY_ATTEMPTS + 1):
        attempts_used = attempt
        tb = time.perf_counter()
        payload = {
            "radar": radar_items,
            "lab_pick": lab_pick,
            "attempt": attempt,
            "verifier_feedback": feedback,
        }
        b_resp = llm.invoke([
            SystemMessage(content=BUILDER_SYSTEM_PROMPT),
            HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
        ])
        artifact = _extract_json(b_resp.content)
        t_build += time.perf_counter() - tb

        tv = time.perf_counter()
        if mode == "code":
            sb = run_python_prototype_sandbox(
                prototype_code=str(artifact.get("prototype_code") or ""),
                test_code=str(artifact.get("test_code") or ""),
                timeout_sec=10,
            )
            det_ok = sb.passed
            det_detail = f"[{sb.stage}] {sb.summary} | {sb.stderr or sb.stdout}"
        else:
            tmpl = str(artifact.get("prompt_template") or "")
            sample_in = str(artifact.get("prompt_test_input") or "{}")
            p_resp = llm.invoke([
                SystemMessage(content=tmpl),
                HumanMessage(content=sample_in),
            ])
            sb = verify_prompt_json_output(_content_to_text(p_resp.content), [str(k) for k in req_keys])
            det_ok = sb.passed
            det_detail = f"[{sb.stage}] {sb.summary}"

        if not det_ok:
            feedback = det_detail[:900]
            verify_note = f"Failed attempt {attempt}/{MAX_VERIFY_ATTEMPTS}: {det_detail[:140]}"
            t_verify += time.perf_counter() - tv
            continue

        judge_resp = llm.invoke([
            SystemMessage(content=JUDGE_SYSTEM_PROMPT),
            HumanMessage(content=json.dumps({
                "lab_pick": lab_pick,
                "mode": mode,
                "artifact_preview": str(artifact)[:2500],
            }, ensure_ascii=False)),
        ])
        judge = _extract_json(judge_resp.content)
        t_verify += time.perf_counter() - tv

        if bool(judge.get("passed")):
            verified = True
            verify_note = f"Verified on attempt {attempt}/{MAX_VERIFY_ATTEMPTS} · {reachable_count}/{len(radar_urls)} links OK"
            break
        feedback = f"Judge rejected: {judge.get('reason', 'mismatch')}"
        verify_note = f"Judge rejected attempt {attempt}/{MAX_VERIFY_ATTEMPTS}"

    statuses["03"] = {
        "status": "done",
        "duration_sec": round(t_build, 2),
        "summary": f"Built {mode} artifact ({attempts_used} pass{'es' if attempts_used > 1 else ''}): {slug}",
    }
    statuses["04"] = {
        "status": "done" if verified else "error",
        "duration_sec": round(t_verify, 2),
        "summary": verify_note if verified else f"Unverified ({attempts_used}/{MAX_VERIFY_ATTEMPTS}): {feedback[:110]}",
    }

    # 05 ARCHIVIST
    ta = time.perf_counter()
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out_dir = RESEARCH_DIR / f"{date_str}-{slug}"
    out_dir.mkdir(parents=True, exist_ok=True)

    badge = "VERIFIED" if verified else f"UNVERIFIED ({attempts_used}/{MAX_VERIFY_ATTEMPTS})"
    md_lines = [
        f"# 3F AI R&D Lab — {date_str}",
        f"- **Status:** {badge}",
        f"- **Lab Pick:** {lab_pick.get('title', '')} ({lab_pick.get('url', '')})",
        f"- **Core Mechanism:** {lab_pick.get('core_mechanism', '')}",
        f"- **Verification:** {verify_note or feedback}",
        "",
        "## Tech & AI Radar",
    ]
    for r in radar_items:
        ok_mark = "OK" if reachability.get(str(r.get("url") or ""), False) else "CHECK"
        md_lines.append(f"- **[{r.get('tag', 'Tech')}]** {r.get('title', '')} — {r.get('why_it_matters', '')} ({r.get('url', '')}) `[{ok_mark}]`")
    if artifact.get("brief_markdown"):
        md_lines.extend(["", "## Builder Notes", str(artifact["brief_markdown"])])
    (out_dir / "brief.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    if verified and mode == "code" and artifact.get("prototype_code"):
        (out_dir / "prototype.py").write_text(str(artifact["prototype_code"]) + "\n", encoding="utf-8")
    elif verified and mode == "prompt" and artifact.get("prompt_template"):
        (out_dir / "prompt.md").write_text(str(artifact["prompt_template"]) + "\n", encoding="utf-8")

    prompt_items = [r for r in radar_items[:8] if _classify_rnd_lane(r) == "PROMPT"]
    tech_items = [r for r in radar_items[:8] if _classify_rnd_lane(r) != "PROMPT"]

    discord_lines = [f"[3F — AI R&D LAB — {date_str}] `{badge}`", "", "[PROMPT]"]
    if prompt_items:
        for r in prompt_items[:4]:
            src_tag = str(r.get("tag") or "Prompt").strip()
            url = str(r.get("url") or "").strip()
            discord_lines.append(f"• {r.get('title', '')} (`{src_tag}`) — <{url}>" if url else f"• {r.get('title', '')} (`{src_tag}`)")
    else:
        discord_lines.append("• — ไม่มีรายการใหม่")

    discord_lines.extend(["", "[TECH]"])
    if tech_items:
        for r in tech_items[:4]:
            src_tag = str(r.get("tag") or "Tech").strip()
            url = str(r.get("url") or "").strip()
            discord_lines.append(f"• {r.get('title', '')} (`{src_tag}`) — <{url}>" if url else f"• {r.get('title', '')} (`{src_tag}`)")
    else:
        discord_lines.append("• — ไม่มีรายการใหม่")

    discord_lines.append(f"Lab Pick: {lab_pick.get('title', '')} ({mode}) · {verify_note or 'fallback'}")
    sent, discord_detail = _post_discord_webhook(webhook, "\n".join(discord_lines))
    print(f"[3F] Discord: sent={sent} ({discord_detail})")

    updated_seen = set(radar_data["existing_seen_ids"]) | set(radar_data["candidate_ids"])
    save_seen_ids(updated_seen, DEFAULT_SEEN_PATH)

    statuses["05"] = {
        "status": "done",
        "duration_sec": round(time.perf_counter() - ta, 2),
        "summary": f"Saved research-notes/{date_str}-{slug} · Discord: {discord_detail}",
    }
    _flush_status(statuses, floor_start)


def _flush_status(statuses: dict[str, dict[str, Any]], floor_start: float) -> None:
    agents_payload = []
    for tpl in FLOOR3_AGENTS_TEMPLATE:
        st = statuses[tpl["step"]]
        agents_payload.append({
            **tpl,
            "floor": 3,
            "status": st["status"],
            "duration_sec": st["duration_sec"],
            "summary": st["summary"],
        })
    run_url = None
    repo = os.getenv("GITHUB_REPOSITORY", "")
    run_id = os.getenv("GITHUB_RUN_ID", "")
    if repo and run_id:
        run_url = f"[https://github.com/](https://github.com/){repo}/actions/runs/{run_id}"

    update_floor_status(
        floor_num=3,
        floor_agents=agents_payload,
        dispatch_target=DISPATCH_CHANNEL,
        run_url=run_url,
        floor_duration_sec=time.perf_counter() - floor_start,
    )


if __name__ == "__main__":
    run_floor3_pipeline()
