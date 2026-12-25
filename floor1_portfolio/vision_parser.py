from __future__ import annotations

import os
import re
import uuid
from datetime import datetime
from typing import List, Literal, Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field, field_validator

load_dotenv()

ICT = ZoneInfo("Asia/Bangkok")
NY_TZ = ZoneInfo("America/New_York")


class ParsedTransaction(BaseModel):
    date: str = Field(..., description="วันที่ซื้อขายรูปแบบ YYYY-MM-DD (ค.ศ.)")
    time: str = Field(default="", description="เวลาซื้อขายรูปแบบ HH:MM:SS (ถ้ามี)")
    ict_datetime: str = Field(
        default="",
        description="วันเวลาตามที่ปรากฏในแอป Dime! (เวลาไทย ICT) รูปแบบ YYYY-MM-DD HH:MM:SS ถ้ามี",
    )
    ticker: str = Field(..., description="สัญลักษณ์หุ้นตามที่ปรากฏบนหน้าจอ เช่น NVDA, GOOGL, AMZN, META, TSM")
    action: Literal["BUY", "SELL"]
    shares: float = Field(..., gt=0)
    price: float = Field(..., gt=0, description="Executed Price ในสกุล USD")
    currency: str = Field(default="USD")
    total_amount_usd: Optional[float] = Field(
        default=None,
        description="ยอดเงินรวม USD ถ้าระบุบนหน้าจอ (ถ้าเป็น THB ให้เว้น null)",
    )
    note: str = Field(default="")

    @field_validator("date")
    @classmethod
    def _validate_date(cls, v: str) -> str:
        s = v.strip()
        datetime.strptime(s, "%Y-%m-%d")
        return s

    @field_validator("time")
    @classmethod
    def _validate_time(cls, v: str) -> str:
        s = (v or "").strip()
        if not s:
            return ""
        datetime.strptime(s, "%H:%M:%S")
        return s

    @field_validator("ticker")
    @classmethod
    def _validate_ticker(cls, v: str) -> str:
        s = v.strip().upper()
        if not re.match(r"^[A-Z0-9.\-]{1,12}$", s):
            raise ValueError(f"รูปแบบ Ticker ไม่ถูกต้อง: {v!r}")
        return s


class TransactionBatch(BaseModel):
    is_portfolio_summary_screen: bool = Field(
        default=False,
        description="True ถ้าภาพนี้คือหน้าสรุปพอร์ต (My Ports / Assets / Avg Cost) ไม่ใช่หน้าประวัติซื้อขาย (Activity)",
    )
    transactions: List[ParsedTransaction] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


def convert_ict_to_us_trading_date(ict_datetime_str: str) -> tuple[str, str]:
    """แปลงเวลาไทย (ICT) จากแอป Dime! เป็นวันที่และเวลาของตลาดสหรัฐฯ (America/New_York)"""
    dt_ict = datetime.strptime(ict_datetime_str.strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=ICT)
    dt_ny = dt_ict.astimezone(NY_TZ)
    return dt_ny.strftime("%Y-%m-%d"), dt_ny.strftime("%H:%M:%S")


def _get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("ไม่พบ GEMINI_API_KEY ใน .env")
    return genai.Client(api_key=api_key)


def _model_name() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


def _postprocess_batch(batch: TransactionBatch) -> tuple[List[dict], List[str]]:
    warnings = list(batch.warnings)

    if batch.is_portfolio_summary_screen:
        warnings.append(
            "ภาพนี้เป็นหน้าสรุปพอร์ต (My Ports / Avg Cost) ไม่ใช่หน้า Activity/ประวัติซื้อขาย "
            "ระบบข้ามรายการเพื่อป้องกันการนับหุ้นซ้ำ กรุณาแคปจากหน้า Activity -> US Stock"
        )
        return [], warnings

    results: List[dict] = []
    for tx in batch.transactions:
        trade_date = tx.date
        trade_time = tx.time

        # ถ้าแอปแสดงเวลาไทย (ICT) ให้แปลงเป็นวันซื้อขายตลาดสหรัฐฯ (America/New_York)
        if not tx.ict_datetime:
            warnings.append(f"{tx.ticker} ({trade_date}): ไม่มีเวลาไทยในรูป ยังไม่ได้แปลงเป็นวันสหรัฐฯ กรุณาตรวจวันที่")
        if tx.ict_datetime:
            try:
                trade_date, trade_time = convert_ict_to_us_trading_date(tx.ict_datetime)
            except ValueError:
                warnings.append(f"แปลงเวลา ICT ไม่ได้ ({tx.ict_datetime}) ใช้เวลาเดิมของ {tx.ticker}")

        # ตรวจความสอดคล้องของ shares * price กับ total_amount_usd (ถ้ามี)
        if tx.total_amount_usd is not None and tx.total_amount_usd > 0:
            calc = tx.shares * tx.price
            diff_ratio = abs(calc - tx.total_amount_usd) / tx.total_amount_usd
            if diff_ratio > 0.05:
                warnings.append(
                    f"⚠️ {tx.ticker} ({trade_date}): shares×price (${calc:.2f}) "
                    f"ต่างจากยอดที่ระบุ (${tx.total_amount_usd:.2f}) เกิน 5% กรุณาตรวจสอบก่อนยืนยัน"
                )

        results.append(
            {
                "id": f"tx_{uuid.uuid4().hex[:8]}",
                "date": trade_date,
                "time": trade_time,
                "ticker": tx.ticker,
                "action": tx.action,
                "shares": round(float(tx.shares), 7),
                "price": round(float(tx.price), 4),
                "currency": "USD",
                "note": tx.note or "Dime! Import",
            }
        )

    return results, warnings


def parse_transactions_from_image(image_bytes: bytes, mime_type: str = "image/png", hint: str = "") -> tuple[List[dict], List[str]]:
    client = _get_client()
    today_str = datetime.now(ICT).strftime("%Y-%m-%d")

    prompt = (
        f"วันนี้คือ {today_str} (เวลาไทย ICT)\n"
        "แกะรายการซื้อ/ขายหุ้นสหรัฐฯ จากภาพแคปหน้าจอแอป Dime! เป็น JSON ตาม schema:\n"
        "กฎเข้มงวด:\n"
        "1. รับเฉพาะหน้า Activity / Order History (รายการ Buy / Sell ที่สำเร็จแล้ว)\n"
        "   - ถ้าภาพนี้คือหน้าสรุปพอร์ต (My Ports / Assets / Outstanding Shares / Cost per Share) "
        "ให้ตั้ง is_portfolio_summary_screen = true และคืน transactions เป็นลิสต์ว่าง []\n"
        "2. คงชื่อ Ticker ตามภาพเป๊ะ ๆ ห้ามเปลี่ยนชื่อหุ้นเด็ดขาด (เช่น GOOGL ต้องคงเป็น GOOGL ห้ามเปลี่ยนเป็น GOOG)\n"
        "3. ข้ามรายการที่ไม่ใช่การซื้อขายหุ้น: Dividend, Dividend Withholding Tax, SEC Fee, TAF Fee, รายการที่ Cancelled/Rejected\n"
        "4. ราคา price ต้องใช้ Executed Price (USD) เสมอ ไม่ใช่ยอดเงินบาท (THB)\n"
        "5. ถ้าในภาพมีวันเวลาไทย เช่น '16 Jun 2026 - 12:14:27 AM' ให้แปลงเป็นรูปแบบ 24 ชม. "
        "ใส่ใน ict_datetime เช่น '2026-06-16 00:14:27' (แปลง พ.ศ. เป็น ค.ศ. เสมอ)\n"
        "6. ห้ามเดาตัวเลขที่ไม่ปรากฏในภาพ\n"
    )
    if hint:
        prompt += f"\nคำใบ้เพิ่มเติมจากผู้ใช้: {hint}\n"

    resp = client.models.generate_content(
        model=_model_name(),
        contents=[
            types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
            prompt,
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=TransactionBatch,
            temperature=0.0,
        ),
    )
    batch = TransactionBatch.model_validate_json(resp.text)
    return _postprocess_batch(batch)


def parse_transactions_from_text(user_text: str) -> tuple[List[dict], List[str]]:
    client = _get_client()
    today_ny = datetime.now(NY_TZ).strftime("%Y-%m-%d")
    today_ict = datetime.now(ICT).strftime("%Y-%m-%d")

    prompt = (
        f"วันนี้คือ {today_ict} (ICT) / {today_ny} (ตลาดสหรัฐฯ NY)\n"
        "แปลงข้อความรายการซื้อ/ขายหุ้นด้านล่างเป็น JSON ตาม schema:\n"
        "- รองรับหลายรายการในข้อความเดียว\n"
        "- คงชื่อ Ticker ตามที่ผู้ใช้พิมพ์เป๊ะ ๆ ห้ามแปลง GOOGL เป็น GOOG\n"
        "- ถ้าผู้ใช้บอก 'ซื้อ NVDA 500 ดอลลาร์ ที่ราคา 125' ให้คำนวณ shares = 500 / 125 = 4.0 และใส่ total_amount_usd = 500\n"
        "- ถ้าไม่ระบุวันที่ ให้ใช้วันซื้อขายตลาดสหรัฐฯ ปัจจุบัน (" + today_ny + ")\n"
        "- แปลง พ.ศ. เป็น ค.ศ. เสมอ\n\n"
        f"ข้อความผู้ใช้:\n{user_text}"
    )

    resp = client.models.generate_content(
        model=_model_name(),
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=TransactionBatch,
            temperature=0.0,
        ),
    )
    batch = TransactionBatch.model_validate_json(resp.text)
    return _postprocess_batch(batch)
