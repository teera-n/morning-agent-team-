from __future__ import annotations

import json
import os
import re
import time
from zoneinfo import ZoneInfo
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
    s = text.strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.IGNORECASE | re.DOTALL).strip()
    # ตัดคอมเมนต์แบบ // ทั้งบรรทัด และ /* ... */
    s = re.sub(r"(?m)^\s*//.*$", "", s)
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.DOTALL)
    # ตัด trailing commas ก่อน } หรือ ]
    s = re.sub(r",\s*([}\]])", r"\1", s)
    # ครอบ key ที่ไม่มี quotes ด้วย double quotes
    s = re.sub(r'([\{,]\s*)([A-Za-z_][A-Za-z0-9_-]*)(\s*:)', r'\1"\2"\3', s)
    return s


def _extract_json(raw: Any) -> dict[str, Any]:
    import ast

    text = _content_to_text(raw).strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()

    start = text.find("{")
    end = text.rfind("}")
    candidate = text[start : end + 1] if (start != -1 and end != -1 and end > start) else text
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", candidate)
    repaired = _repair_json_text(cleaned)

    last_err: Exception | None = None
    for payload in (candidate, cleaned, repaired):
        for kwargs in ({}, {"strict": False}):
            try:
                parsed = json.loads(payload, **kwargs)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError as exc:
                last_err = exc
        try:
            idx = payload.find("{")
            if idx != -1:
                parsed, _ = json.JSONDecoder(strict=False).raw_decode(payload, idx)
                if isinstance(parsed, dict):
                    return parsed
        except json.JSONDecodeError as exc:
            last_err = exc

    # Fallback สำหรับกรณีโมเดลตอบเป็น Python dict (single quotes / True / False / None)
    try:
        py_like = re.sub(r"\btrue\b", "True", repaired)
        py_like = re.sub(r"\bfalse\b", "False", py_like)
        py_like = re.sub(r"\bnull\b", "None", py_like)
        parsed = ast.literal_eval(py_like)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    snippet = ""
    if isinstance(last_err, json.JSONDecodeError):
        lo = max(0, last_err.pos - 120)
        hi = min(len(repaired), last_err.pos + 120)
        snippet = f" | near pos {last_err.pos}: {repaired[lo:hi]!r}"
    raise ValueError(f"Invalid JSON from LLM: {last_err}{snippet}")


def _invoke_llm_with_retry(llm: ChatGoogleGenerativeAI, messages: list[Any], label: str, max_attempts: int = 5):
    retryable = ("503", "429", "unavailable", "resource_exhausted", "overloaded", "timeout", "timed out", "deadline", "connection")
    for attempt in range(1, max_attempts + 1):
        try:
            return llm.invoke(messages)
        except Exception as exc:
            msg = str(exc).lower()
            if attempt < max_attempts and any(k in msg for k in retryable):
                wait_sec = min(2 ** attempt, 30)
                print(f"[3F] {label} transient LLM error (attempt {attempt}/{max_attempts}): {exc} -> retrying in {wait_sec}s...")
                time.sleep(wait_sec)
                continue
            raise


def _invoke_json(llm: ChatGoogleGenerativeAI, messages: list[Any], label: str, max_attempts: int = 2) -> dict[str, Any]:
    convo = list(messages)
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        resp = _invoke_llm_with_retry(llm, convo, label)
        raw_text = _content_to_text(resp.content)
        try:
            return _extract_json(raw_text)
        except Exception as exc:
            last_exc = exc
            print(f"[3F] {label} JSON parse failed (attempt {attempt}/{max_attempts}): {exc}")
            if attempt < max_attempts:
                convo = list(messages) + [
                    HumanMessage(
                        content=(
                            "Your previous output could not be parsed as strict JSON.\n"
                            f"Error: {exc}\n"
                            "Return ONLY a single valid RFC 8259 JSON object using double quotes. "
                            "No markdown code fences, no comments, no trailing commas.\n"
                            f"Broken output to fix:\n{raw_text[:4000]}"
                        )
                    )
                ]
    raise RuntimeError(f"{label} failed to return valid JSON after {max_attempts} attempts: {last_exc}")


def _build_llm() -> ChatGoogleGenerativeAI:
    model_name = (os.getenv("GEMINI_MODEL") or "").strip() or "gemini-3.5-flash-lite"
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


def _split_discord_chunks(content: str, limit: int = 1900) -> list[str]:
    text = content.strip()
    if len(text) <= limit:
        return [text] if text else []
    chunks: list[str] = []
    current = ""
    for block in text.split("\n\n"):
        candidate = f"{current}\n\n{block}" if current else block
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            chunks.append(current)
            current = ""
        if len(block) <= limit:
            current = block
        else:
            for line in block.splitlines():
                line_cand = f"{current}\n{line}" if current else line
                if len(line_cand) <= limit:
                    current = line_cand
                else:
                    if current:
                        chunks.append(current)
                    current = line[:limit]
    if current:
        chunks.append(current)
    return chunks


def _safe_md_link(title: str, url: str) -> str:
    clean_title = re.sub(r"\s+", " ", (title or "Untitled")).strip()
    clean_title = clean_title.replace("[", "(").replace("]", ")")
    clean_url = (url or "").strip()
    if clean_url.startswith(("http://", "https://")):
        return f"**[{clean_title}](<{clean_url}>)**"
    return f"**{clean_title}**"


def _format_lane_briefing(
    heading: str,
    date_str: str,
    tldr: str,
    items: list[dict[str, Any]],
    default_tag: str,
) -> str:
    tags = sorted({str(r.get("tag") or default_tag).strip() for r in items if r})
    summary_line = re.sub(r"\s+", " ", tldr).strip() or f"{len(items)} curated updates covering {', '.join(tags) or default_tag}."
    lines = [
        f"### {heading} ({date_str})",
        f"*TL;DR: {summary_line}*",
        "",
        "**1. Highlights**",
    ]
    for r in items[:5]:
        src_tag = str(r.get("tag") or default_tag).strip()
        title = str(r.get("title") or "").strip()
        url = str(r.get("url") or "").strip()
        why = re.sub(r"\s+", " ", str(r.get("why_it_matters") or "")).strip()
        lines.append(f"* {_safe_md_link(title, url)} — `[{src_tag}]`")
        if why:
            lines.append(f"  * {why}")
    return "\n".join(lines)


def _format_lab_report(
    date_str: str,
    badge: str,
    mode: str,
    lab_pick: dict[str, Any],
    verify_note: str,
    feedback: str,
    slug: str,
    prompt_count: int,
    tech_count: int,
    reachable_count: int,
    total_urls: int,
) -> str:
    title = str(lab_pick.get("title") or "Untitled Lab Pick").strip()
    url = str(lab_pick.get("url") or "").strip()
    mech = re.sub(r"\s+", " ", str(lab_pick.get("core_mechanism") or "")).strip()
    limit = re.sub(r"\s+", " ", str(lab_pick.get("limitation") or "")).strip()
    lines = [
        f"### 3F AI R&D Lab Report ({date_str})",
        f"*Status: {badge} | Mode: {mode} | Radar: {prompt_count} Prompt · {tech_count} Tech | Links: {reachable_count}/{total_urls} OK*",
        "",
        "**1. Lab Pick**",
        f"* {_safe_md_link(title, url)} — `[{mode}]`",
    ]
    if mech:
        lines.append(f"  * **Core Mechanism:** {mech}")
    if limit:
        lines.append(f"  * **Limitation:** {limit}")
    lines.extend([
        "",
        "**2. Verification & Archive**",
        f"* **Result:** {verify_note or feedback or 'fallback'}",
        f"* **Notes:** `research-notes/{date_str}-{slug}/brief.md`",
    ])
    return "\n".join(lines)


def _post_discord_webhook(webhook_url: str, content: str) -> tuple[bool, str]:
    if not webhook_url:
        return False, "missing webhook"
    chunks = _split_discord_chunks(content)
    if not chunks:
        return False, "empty content"
    last_status = "ok"
    for idx, chunk in enumerate(chunks):
        try:
            resp = requests.post(webhook_url, json={"content": chunk}, timeout=12)
            if resp.status_code >= 300:
                return False, f"chunk {idx + 1}/{len(chunks)} http {resp.status_code}: {resp.text[:200]}"
            last_status = f"http {resp.status_code}"
            if idx + 1 < len(chunks):
                time.sleep(0.5)
        except Exception as exc:
            return False, f"chunk {idx + 1}/{len(chunks)} exception: {exc}"
    return True, f"{last_status} ({len(chunks)} msg)" if len(chunks) > 1 else last_status


def run_floor3_pipeline() -> None:
    load_dotenv(ROOT_DIR / ".env")
    floor_start = time.perf_counter()
    llm = _build_llm()
    webhook = os.getenv("DISCORD_WEBHOOK_RND", "").strip()
    webhook_prompts = os.getenv("DISCORD_WEBHOOK_RND_PROMPTS", "").strip()
    webhook_tech = os.getenv("DISCORD_WEBHOOK_RND_TECH", "").strip()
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
            date_str = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%Y-%m-%d")
            ok, detail = _post_discord_webhook(webhook, f"**[3F // AI R&D LAB — {date_str}]** {msg}")
            print(f"[3F] Discord empty-run notify: ok={ok} ({detail})")
        else:
            print(f"[3F] Skip Discord: {msg}")
        _flush_status(statuses, floor_start)
        return

    # 02 CURATOR
    t0 = time.perf_counter()
    curated = _invoke_json(
        llm,
        [
            SystemMessage(content=CURATOR_SYSTEM_PROMPT),
            HumanMessage(content=json.dumps(candidates[:18], ensure_ascii=False)),
        ],
        label="02 CURATOR",
    )
    radar_items = curated.get("radar") or []
    prompt_tldr = str(curated.get("prompt_tldr") or "").strip()
    tech_tldr = str(curated.get("tech_tldr") or "").strip()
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
    date_str = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%Y-%m-%d")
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

    dispatch_results: list[str] = []
    if prompt_items:
        target_prompts = webhook_prompts or webhook
        prompt_msg = _format_lane_briefing(
            heading="Prompts & Papers Briefing",
            date_str=date_str,
            tldr=prompt_tldr,
            items=prompt_items,
            default_tag="Prompt",
        )
        ok_p, detail_p = _post_discord_webhook(target_prompts, prompt_msg)
        tag_p = "prompts" if webhook_prompts else "prompts->rnd"
        print(f"[3F] Discord ({tag_p}): sent={ok_p} ({detail_p})")
        dispatch_results.append(f"{tag_p}:{detail_p}")
    else:
        print("[3F] Discord (prompts): skipped (0 items)")
        dispatch_results.append("prompts:skip(0)")

    if tech_items:
        target_tech = webhook_tech or webhook
        tech_msg = _format_lane_briefing(
            heading="Tech & Systems Briefing",
            date_str=date_str,
            tldr=tech_tldr,
            items=tech_items,
            default_tag="Tech",
        )
        ok_t, detail_t = _post_discord_webhook(target_tech, tech_msg)
        tag_t = "tech" if webhook_tech else "tech->rnd"
        print(f"[3F] Discord ({tag_t}): sent={ok_t} ({detail_t})")
        dispatch_results.append(f"{tag_t}:{detail_t}")
    else:
        print("[3F] Discord (tech): skipped (0 items)")
        dispatch_results.append("tech:skip(0)")

    lab_msg = _format_lab_report(
        date_str=date_str,
        badge=badge,
        mode=mode,
        lab_pick=lab_pick,
        verify_note=verify_note,
        feedback=feedback,
        slug=slug,
        prompt_count=len(prompt_items),
        tech_count=len(tech_items),
        reachable_count=reachable_count,
        total_urls=len(radar_urls),
    )
    ok_l, detail_l = _post_discord_webhook(webhook, lab_msg)
    print(f"[3F] Discord (lab): sent={ok_l} ({detail_l})")
    dispatch_results.append(f"lab:{detail_l}")
    discord_detail = " | ".join(dispatch_results)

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
