# notifier.py
import os
import time
import requests
from dotenv import load_dotenv

load_dotenv()

def split_message(text: str, max_length: int = 1900) -> list[str]:
    """หั่นข้อความตามบรรทัดไม่ให้เกินลิมิต 2,000 ตัวอักษรของ Discord"""
    chunks = []
    current_chunk = ""

    for line in text.split("\n"):
        if len(line) > max_length:
            if current_chunk:
                chunks.append(current_chunk.strip())
                current_chunk = ""
            for i in range(0, len(line), max_length):
                chunks.append(line[i:i + max_length])
            continue

        if len(current_chunk) + len(line) + 1 > max_length:
            chunks.append(current_chunk.strip())
            current_chunk = line + "\n"
        else:
            current_chunk += line + "\n"

    if current_chunk.strip():
        chunks.append(current_chunk.strip())

    return chunks

def send_to_discord(message: str, username: str = "SYNTHESIZER"):
    webhook_url = os.getenv("DISCORD_WEBHOOK_URL")
    if not webhook_url:
        print("[NOTIFIER] Skipped: DISCORD_WEBHOOK_URL not found in .env")
        return

    print("[NOTIFIER] Dispatching briefing to Discord...")
    chunks = split_message(message)

    for idx, chunk in enumerate(chunks, start=1):
        payload = {
            "username": username,
            "content": chunk,
            "flags": 4,  # ปิดการ์ดพรีวิวลิงก์รกๆ ให้เหลือแค่ลิงก์คลีนๆ
        }
        response = requests.post(webhook_url, json=payload, timeout=15)
        if response.status_code not in (200, 204):
            print(f"[NOTIFIER] Failed on chunk {idx}/{len(chunks)}: {response.status_code} {response.text}")
            return
        if idx < len(chunks):
            time.sleep(0.5)

    print(f"[NOTIFIER] Dispatched successfully ({len(chunks)} message(s)).")
