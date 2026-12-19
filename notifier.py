# notifier.py
import os
import time
import requests
from dotenv import load_dotenv

load_dotenv()


def split_markdown_smart(text: str, limit: int = 1900) -> list[str]:
    """แบ่งข้อความตามย่อหน้าและบรรทัด ไม่ให้ขาดกลางประโยคหรือพัง Markdown"""
    paragraphs = text.split("\n\n")
    chunks = []
    current = ""

    for para in paragraphs:
        candidate = f"{current}\n\n{para}" if current else para
        if len(candidate) <= limit:
            current = candidate
        else:
            if current:
                chunks.append(current)
            if len(para) <= limit:
                current = para
            else:
                # Fallback: แบ่งระดับบรรทัดถ้าย่อหน้าเดียวยาวเกิน limit
                lines = para.split("\n")
                current = ""
                for line in lines:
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


def send_to_discord(report: str, username: str = "SYNTHESIZER"):
    webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook_url:
        print("[NOTIFIER] Skipped: DISCORD_WEBHOOK_URL is not set.")
        return

    chunks = split_markdown_smart(report)
    print(f"[NOTIFIER] Sending {len(chunks)} message(s) to Discord...")

    for i, chunk in enumerate(chunks, start=1):
        payload = {
            "username": username,
            "content": chunk,
        }
        try:
            res = requests.post(webhook_url, json=payload, timeout=15)
            res.raise_for_status()
            print(f"[NOTIFIER] Dispatched part {i}/{len(chunks)} successfully.")
            if i < len(chunks):
                time.sleep(0.5)
        except requests.RequestException as e:
            print(f"[NOTIFIER] Failed on part {i}/{len(chunks)}: {e}")
