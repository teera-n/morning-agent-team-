from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import requests

DEFAULT_SEEN_PATH = Path(__file__).resolve().parent / "data" / "seen_items.json"

TECH_KEYWORDS = (
    "ai", "llm", "agent", "agents", "rag", "eval", "benchmark", "inference",
    "quant", "gpu", "cuda", "vllm", "rust", "python", "compiler", "wasm",
    "open-source", "open source", "model", "reasoning", "tool", "mcp",
)


@dataclass
class RadarItem:
    id: str
    source: str       # "hn" | "hf" | "arxiv"
    category: str     # "tech" | "paper"
    title: str
    url: str
    summary: str
    score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_seen_ids(seen_path: Path = DEFAULT_SEEN_PATH) -> set[str]:
    if not seen_path.exists():
        return set()
    try:
        raw = json.loads(seen_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return {str(x) for x in raw}
        if isinstance(raw, dict) and isinstance(raw.get("ids"), list):
            return {str(x) for x in raw["ids"]}
    except Exception:
        pass
    return set()


def save_seen_ids(ids: set[str], seen_path: Path = DEFAULT_SEEN_PATH, max_keep: int = 2000) -> None:
    seen_path.parent.mkdir(parents=True, exist_ok=True)
    ordered = list(dict.fromkeys(ids))[-max_keep:]
    seen_path.write_text(
        json.dumps({"ids": ordered}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _fetch_hn_top(limit: int = 25, timeout: int = 12) -> list[RadarItem]:
    items: list[RadarItem] = []
    try:
        ids_resp = requests.get(
            "https://hacker-news.firebaseio.com/v0/topstories.json",
            timeout=timeout,
        )
        ids_resp.raise_for_status()
        story_ids = ids_resp.json()[:limit]
    except Exception:
        return items

    for sid in story_ids:
        try:
            r = requests.get(
                f"https://hacker-news.firebaseio.com/v0/item/{sid}.json",
                timeout=timeout,
            )
            r.raise_for_status()
            obj = r.json() or {}
            title = str(obj.get("title") or "").strip()
            url = str(obj.get("url") or f"https://news.ycombinator.com/item?id={sid}").strip()
            if not title:
                continue
            low = title.lower()
            if not any(k in low for k in TECH_KEYWORDS):
                continue
            items.append(
                RadarItem(
                    id=f"hn:{sid}",
                    source="hn",
                    category="tech",
                    title=title,
                    url=url,
                    summary=f"HN points: {obj.get('score', 0)}, comments: {obj.get('descendants', 0)}",
                    score=float(obj.get("score") or 0),
                )
            )
        except Exception:
            continue
    return items


def _fetch_hf_daily_papers(limit: int = 15, timeout: int = 12) -> list[RadarItem]:
    items: list[RadarItem] = []
    try:
        r = requests.get(
            "https://huggingface.co/api/daily_papers",
            timeout=timeout,
        )
        r.raise_for_status()
        rows = r.json() or []
    except Exception:
        return items

    for row in rows[:limit]:
        paper = row.get("paper") or {}
        pid = str(paper.get("id") or row.get("id") or "").strip()
        title = str(paper.get("title") or row.get("title") or "").strip()
        if not pid or not title:
            continue
        summary = str(paper.get("summary") or row.get("summary") or "").strip().replace("\n", " ")
        upvotes = float(paper.get("upvotes") or row.get("numUpvotes") or 0)
        items.append(
            RadarItem(
                id=f"hf:{pid}",
                source="hf",
                category="paper",
                title=title,
                url=f"https://huggingface.co/papers/{pid}",
                summary=summary[:450],
                score=upvotes,
            )
        )
    return items


def _fetch_arxiv_ai(max_results: int = 12, timeout: int = 15) -> list[RadarItem]:
    items: list[RadarItem] = []
    query = "cat:cs.AI+OR+cat:cs.CL"
    url = (
        "https://export.arxiv.org/api/query"
        f"?search_query={query}&start=0&max_results={max_results}&sortBy=submittedDate&sortOrder=descending"
    )
    try:
        r = requests.get(url, timeout=timeout)
        r.raise_for_status()
        root = ET.fromstring(r.text)
    except Exception:
        return items

    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("atom:entry", ns):
        entry_id = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
        title = " ".join((entry.findtext("atom:title", default="", namespaces=ns) or "").split())
        summary = " ".join((entry.findtext("atom:summary", default="", namespaces=ns) or "").split())
        if not entry_id or not title:
            continue
        short_id = entry_id.rstrip("/").split("/")[-1]
        items.append(
            RadarItem(
                id=f"arxiv:{short_id}",
                source="arxiv",
                category="paper",
                title=title,
                url=entry_id,
                summary=summary[:450],
                score=1.0,
            )
        )
    return items


def harvest_radar_items(
    seen_path: Path = DEFAULT_SEEN_PATH,
    max_candidates: int = 30,
) -> dict[str, Any]:
    seen_ids = load_seen_ids(seen_path)

    raw_items: list[RadarItem] = []
    raw_items.extend(_fetch_hf_daily_papers())
    raw_items.extend(_fetch_hn_top())
    raw_items.extend(_fetch_arxiv_ai())

    total_scanned = len(raw_items)
    fresh_items: list[RadarItem] = []
    batch_seen: set[str] = set()

    for it in raw_items:
        if it.id in seen_ids or it.id in batch_seen:
            continue
        batch_seen.add(it.id)
        fresh_items.append(it)

    fresh_items.sort(key=lambda x: x.score, reverse=True)
    candidates = fresh_items[:max_candidates]

    return {
        "total_scanned": total_scanned,
        "fresh_count": len(fresh_items),
        "candidates": [c.to_dict() for c in candidates],
        "candidate_ids": [c.id for c in candidates],
        "existing_seen_ids": seen_ids,
    }
