from __future__ import annotations

import asyncio
import io
import json
import os
import uuid
from pathlib import Path
from typing import List

import discord
from discord.ext import commands
from dotenv import load_dotenv
from google import genai

from floor1_portfolio.chart_builder import generate_html_dashboard, render_discord_chart
from floor1_portfolio.portfolio_engine import (
    DEFAULT_SUMMARY_PATH,
    DEFAULT_TX_PATH,
    ROOT,
    append_transactions,
    build_portfolio_data,
    load_transactions,
    slice_timeframe_metrics,
    undo_last_transactions,
)
from floor1_portfolio.vision_parser import parse_transactions_from_image, parse_transactions_from_text

load_dotenv()

OWNER_ID = int(os.getenv("OWNER_ID", "0") or "0")
CHANNEL_1F_ID = int(os.getenv("CHANNEL_1F_ID", "0") or "0")
CHANNEL_3F_ID = int(os.getenv("CHANNEL_3F_ID", "0") or "0")
DASHBOARD_PATH = ROOT / "docs/portfolio_dashboard.html"

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)


@bot.check
async def only_owner(ctx: commands.Context) -> bool:
    if OWNER_ID == 0:
        await ctx.send(
            f"⚠️ ยังไม่ได้ตั้งค่า `OWNER_ID` ใน `.env` เพื่อความปลอดภัย\n"
            f"กรุณาเพิ่มบรรทัดนี้ใน `.env` แล้วรีสตาร์ทบอท:\n`OWNER_ID={ctx.author.id}`"
        )
        return False
    if ctx.author.id != OWNER_ID:
        return False
    return True


def _format_tx_table(txs: List[dict]) -> str:
    lines = ["```", "Date       Time     Act  Ticker    Shares        Price(USD)", "-" * 60]
    for t in txs:
        tm = (t.get("time") or "--:--:--")[:8]
        lines.append(
            f"{t['date']} {tm:<8} {t['action']:<4} {t['ticker']:<7} "
            f"{float(t['shares']):>10.6f}  ${float(t['price']):>10.4f}"
        )
    lines.append("```")
    return "\n".join(lines)


def _fit(header: str, txs: List[dict], footer: str = "") -> tuple[str, list]:
    """ถ้าเกินลิมิต Discord ให้แนบตารางเต็มเป็นไฟล์ (ห้ามซ่อนรายการก่อนยืนยัน)"""
    table = _format_tx_table(txs)
    full = f"{header}\n{table}\n{footer}"
    if len(full) <= 1900:
        return full, []
    data = io.BytesIO(table.strip("`\n").encode("utf-8"))
    short = f"{header[:1600]}\n📎 ดูรายการทั้งหมดในไฟล์แนบก่อนยืนยัน\n{footer}"
    return short, [discord.File(data, filename="transactions.txt")]


class ConfirmTxView(discord.ui.View):
    def __init__(self, author_id: int, parsed_txs: List[dict]):
        super().__init__(timeout=180)
        self.author_id = author_id
        self.parsed_txs = parsed_txs
        self._handled = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id or (OWNER_ID and interaction.user.id != OWNER_ID):
            await interaction.response.send_message("เฉพาะเจ้าของคำสั่งเท่านั้นที่กดยืนยันได้ครับ", ephemeral=True)
            return False
        return True

    def _disable_all(self) -> None:
        for child in self.children:
            child.disabled = True
        self.stop()

    @discord.ui.button(label="Confirm & Save", style=discord.ButtonStyle.success)
    async def confirm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self._handled:
            return
        self._handled = True
        self._disable_all()
        await interaction.response.edit_message(content="⏳ กำลังตรวจสอบ บันทึก และคำนวณพอร์ตใหม่...", view=self)

        batch_id = f"batch_{uuid.uuid4().hex[:8]}"
        try:
            added, skipped = await asyncio.to_thread(
                append_transactions, self.parsed_txs, DEFAULT_TX_PATH, batch_id
            )
        except Exception as e:
            await interaction.edit_original_response(content=f"❌ บันทึกไม่สำเร็จ (ข้อมูลเดิมไม่ถูกแก้ไข): `{str(e)[:1500]}`", view=self)
            return
        if not added:
            await interaction.edit_original_response(content=f"ℹ️ พบรายการซ้ำทั้งหมด {len(skipped)} รายการ ไม่ได้บันทึกเพิ่ม", view=self)
            return
        done = f"✅ บันทึกแล้ว **{len(added)} รายการ** (ข้ามซ้ำ {len(skipped)}) · ย้อนกลับด้วย `!undo`"
        try:
            payload = await asyncio.to_thread(build_portfolio_data)
            await asyncio.to_thread(generate_html_dashboard, payload, DASHBOARD_PATH)
            s = payload["summary"]
            done += f"\nมูลค่า **${s['current_value']:,.2f}** | TWR (ALL) **{s['twr_all_pct']:+.2f}%**"
        except Exception as e:
            done += f"\n⚠️ ข้อมูลถูกบันทึกแล้ว แต่คำนวณพอร์ตไม่สำเร็จ: `{str(e)[:500]}`"
        await interaction.edit_original_response(content=done, view=self)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self._handled:
            return
        self._handled = True
        self._disable_all()
        await interaction.response.edit_message(content="❌ ยกเลิกการบันทึกแล้ว", view=self)


def _build_port_embed(payload: dict, tf: str = "ALL") -> discord.Embed:
    s = payload["summary"]
    sl = slice_timeframe_metrics(payload, tf)
    color = discord.Color.green() if sl["twr_pct"] >= 0 else discord.Color.red()

    note_str = f" · {sl['period_note']}" if sl["period_note"] else ""
    embed = discord.Embed(
        title=f"📈 Portfolio Report ({sl['tf']})",
        description=f"อัปเดตล่าสุด: `{s['updated_at_ict']}` · ตั้งแต่วันแรก `{s['inception_date']}`{note_str}",
        color=color,
    )

    embed.add_field(
        name="1) ยอดเงินและกำไร/ขาดทุน",
        value=(
            f"• มูลค่าพอร์ต: **${s['current_value']:,.2f}**\n"
            f"• ต้นทุนหุ้นที่ถือ: **${s['active_cost_basis']:,.2f}**\n"
            f"• Unrealized P/L: **${s['unrealized_pnl']:+,.2f} ({s['unrealized_pnl_pct']:+.2f}%)**\n"
            f"• Realized P/L (ปิดจบแล้ว): **${s['realized_pnl']:+,.2f}**\n"
            f"• Total P/L สุทธิ: **${s['total_pnl']:+,.2f}**\n"
            f"• ช่วง `{sl['tf']}`: ซื้อ `${sl['buys_in_period']:,.2f}` | ขาย `${sl['sells_in_period']:,.2f}`"
        ),
        inline=False,
    )

    embed.add_field(
        name="2) ผลตอบแทนเทียบดัชนี (Performance & Risk)",
        value=(
            f"• Portfolio TWR ({sl['tf']}): **{sl['twr_pct']:+.2f}%**\n"
            f"• S&P 500 ({sl['tf']}): **{sl['sp500_pct']:+.2f}%**\n"
            f"• Excess Return vs S&P 500: **{sl['excess_return_sp500_pct']:+.2f}%**\n"
            f"• Max Drawdown ({sl['tf']}): **{sl['max_drawdown_pct']:.2f}%** (ปัจจุบัน `{sl['current_drawdown_pct']:.2f}%`)"
        ),
        inline=False,
    )

    pos_lines = [
        f"`{p['ticker']:<5}` ${p['market_value']:,.2f} ({p['weight_pct']:.1f}%) · {p['pnl_pct']:+.2f}%"
        for p in s["positions"]
    ]
    embed.add_field(name="3) สัดส่วนหุ้นในพอร์ต", value="\n".join(pos_lines) or "-", inline=False)

    if s.get("warnings"):
        embed.add_field(name="⚠️ คำเตือนข้อมูล", value="\n".join(s["warnings"][:3]), inline=False)

    embed.set_image(url="attachment://portfolio_chart.png")
    return embed


async def _fetch_channel_context(channel_id: int, limit: int = 8) -> str:
    if not channel_id:
        return "(ไม่ได้ตั้งค่า Channel ID)"
    ch = bot.get_channel(channel_id)
    if ch is None:
        try:
            ch = await bot.fetch_channel(channel_id)
        except Exception:
            return f"(ไม่สามารถเข้าถึงห้อง {channel_id})"

    blocks: List[str] = []
    async for m in ch.history(limit=limit):
        parts: List[str] = []
        if m.content:
            parts.append(m.content[:600])
        for emb in m.embeds:
            if emb.title:
                parts.append(f"[{emb.title}]")
            if emb.description:
                parts.append(emb.description[:600])
            for f in emb.fields:
                parts.append(f"- {f.name}: {f.value[:400]}")
        if parts:
            ts = m.created_at.strftime("%Y-%m-%d")
            blocks.append(f"({ts}) " + "\n".join(parts))
    return "\n---\n".join(blocks) if blocks else "(ไม่มีข้อความล่าสุด)"


def _format_verified_fact_header(s: dict) -> str:
    pos_str = " | ".join(
        f"{p['ticker']} {p['weight_pct']:.1f}% ({p['pnl_pct']:+.2f}%)"
        for p in s["positions"]
    )
    return (
        f"📊 **ข้อมูลพอร์ตยืนยัน ณ {s['updated_at_ict']}**\n"
        f"• มูลค่าพอร์ต: **${s['current_value']:,.2f}** (ต้นทุนหุ้นที่ถือ `${s['active_cost_basis']:,.2f}`)\n"
        f"• Unrealized P/L: **${s['unrealized_pnl']:+,.2f} ({s['unrealized_pnl_pct']:+.2f}%)** | "
        f"Realized P/L: **${s['realized_pnl']:+,.2f}** | Total P/L: **${s['total_pnl']:+,.2f}**\n"
        f"• TWR (ALL): **{s['twr_all_pct']:+.2f}%** vs S&P 500 **{s['sp500_all_pct']:+.2f}%** "
        f"(Excess **{s['excess_return_sp500_all_pct']:+.2f}%**) | Max DD **{s['max_drawdown_all_pct']:.2f}%**\n"
        f"• สัดส่วน: {pos_str}\n"
        f"────────────────────────"
    )


@bot.event
async def on_ready():
    print(f"[BOT] Logged in as {bot.user} (ID: {bot.user.id})")
    if OWNER_ID == 0:
        print("[WARN] OWNER_ID ยังเป็น 0 — กรุณาตั้งค่า OWNER_ID ใน .env เพื่อเปิดใช้งานคำสั่ง")


@bot.command(name="port")
async def cmd_port(ctx: commands.Context, tf: str = "ALL"):
    msg = await ctx.send(f"⏳ กำลังดึงราคาและคำนวณพอร์ต ({tf.upper()})...")
    try:
        payload = await asyncio.to_thread(build_portfolio_data)
        await asyncio.to_thread(generate_html_dashboard, payload, DASHBOARD_PATH)
        png_buf = await asyncio.to_thread(render_discord_chart, payload, tf)
        embed = _build_port_embed(payload, tf)
        await msg.delete()
        await ctx.send(embed=embed, file=discord.File(png_buf, filename="portfolio_chart.png"))
    except Exception as e:
        await msg.edit(content=f"⚠️ คำนวณพอร์ตไม่สำเร็จ: `{e}`")


@bot.command(name="chart")
async def cmd_chart(ctx: commands.Context, tf: str = "ALL"):
    await cmd_port(ctx, tf)


@bot.command(name="html")
async def cmd_html(ctx: commands.Context):
    msg = await ctx.send("⏳ กำลังอัปเดต Interactive Dashboard...")
    try:
        payload = await asyncio.to_thread(build_portfolio_data)
        out = await asyncio.to_thread(generate_html_dashboard, payload, DASHBOARD_PATH)
        await msg.delete()
        await ctx.send(content="📂 ไฟล์ Interactive Dashboard ล่าสุด:", file=discord.File(out))
    except Exception as e:
        await msg.edit(content=f"⚠️ สร้าง HTML ไม่สำเร็จ: `{e}`")


@bot.command(name="tx")
async def cmd_tx(ctx: commands.Context, count: int = 10):
    txs = await asyncio.to_thread(load_transactions, DEFAULT_TX_PATH)
    if not txs:
        await ctx.send("ยังไม่มีรายการใน transactions.json ครับ")
        return
    n = max(1, min(count, 25))
    await ctx.send(f"📜 รายการล่าสุด {n} จากทั้งหมด {len(txs)} รายการ:\n" + _format_tx_table(txs[-n:]))


@bot.command(name="undo")
async def cmd_undo(ctx: commands.Context, count: int | None = None):
    try:
        removed = await asyncio.to_thread(undo_last_transactions, count, DEFAULT_TX_PATH)
    except Exception as e:
        await ctx.send(f"⚠️ ย้อนกลับไม่สำเร็จ: `{str(e)[:1500]}`")
        return
    if not removed:
        await ctx.send("ไม่มีรายการให้ย้อนกลับครับ")
        return
    content, files = _fit(f"↩️ ลบแล้ว **{len(removed)} รายการ**", removed)
    await ctx.send(content, files=files)
    try:
        payload = await asyncio.to_thread(build_portfolio_data)
        await asyncio.to_thread(generate_html_dashboard, payload, DASHBOARD_PATH)
    except Exception as e:
        await ctx.send(f"⚠️ ลบแล้ว แต่อัปเดต Dashboard ไม่สำเร็จ: `{str(e)[:500]}`")


@bot.command(name="import")
async def cmd_import(ctx: commands.Context, *, hint: str = ""):
    atts = [
        a for a in ctx.message.attachments
        if (a.content_type and a.content_type.startswith("image/"))
        or Path(a.filename).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    ]
    if not atts:
        await ctx.send("กรุณาแนบรูปหน้า Activity จากแอป Dime! (แนบได้หลายรูปพร้อมกัน) แล้วพิมพ์ `!import` ครับ")
        return

    msg = await ctx.send(f"🔍 กำลังอ่านรายการซื้อขายจาก {len(atts)} รูป...")
    all_txs: List[dict] = []
    all_warnings: List[str] = []
    seen: dict = {}  # จำนวนครั้งที่เก็บไว้แล้วของแต่ละรายการ

    for idx, att in enumerate(atts, start=1):
        if len(atts) > 1:
            await msg.edit(content=f"🔍 กำลังอ่านรูปที่ {idx}/{len(atts)} (`{att.filename}`)...")
        try:
            img_bytes = await att.read()
            mime = att.content_type or "image/png"
            txs, warnings = await asyncio.to_thread(parse_transactions_from_image, img_bytes, mime, hint)
            for w in warnings:
                all_warnings.append(f"[รูป {idx}] {w}")
            in_image: dict = {}
            for t in txs:
                fp = (
                    t["date"],
                    t.get("time", ""),
                    t["ticker"],
                    t["action"],
                    f"{float(t['shares']):.6f}",
                    f"{float(t['price']):.4f}",
                )
                in_image[fp] = in_image.get(fp, 0) + 1
                if in_image[fp] <= seen.get(fp, 0):
                    all_warnings.append(f"[รูป {idx}] ข้ามรายการซ้ำในชุด: {t['date']} {t['ticker']} {t['action']}")
                    continue
                seen[fp] = in_image[fp]
                all_txs.append(t)
        except Exception as e:
            all_warnings.append(f"[รูป {idx}] อ่านไม่สำเร็จ: {e}")

    warn_text = ("\n" + "\n".join(f"⚠️ {w}" for w in all_warnings[:10])) if all_warnings else ""
    if not all_txs:
        await msg.edit(content=f"ไม่พบรายการซื้อขายที่นำเข้าได้จาก {len(atts)} รูป{warn_text}")
        return

    all_txs.sort(key=lambda x: (x["date"], x.get("time", ""), 0 if x["action"] == "BUY" else 1, x["id"]))
    view = ConfirmTxView(ctx.author.id, all_txs)
    header = f"ตรวจพบ **{len(all_txs)} รายการ** จาก **{len(atts)} รูป** (แปลงเป็นวันซื้อขายตลาดสหรัฐฯ แล้ว){warn_text}"
    content, files = _fit(header, all_txs, "กด **Confirm & Save** เพื่อบันทึก")
    await msg.edit(content=content, view=view, attachments=files)


@bot.command(name="add")
async def cmd_add(ctx: commands.Context, *, text: str = ""):
    if not text.strip():
        await ctx.send("ตัวอย่าง: `!add ซื้อ NVDA 500 ดอลลาร์ ที่ราคา 145`")
        return
    msg = await ctx.send("🔍 กำลังแปลงข้อความเป็นรายการซื้อขาย...")
    try:
        txs, warnings = await asyncio.to_thread(parse_transactions_from_text, text)
        warn_text = ("\n" + "\n".join(f"⚠️ {w}" for w in warnings)) if warnings else ""
        if not txs:
            await msg.edit(content=f"ไม่พบรายการซื้อขายจากข้อความนี้{warn_text}")
            return
        view = ConfirmTxView(ctx.author.id, txs)
        content, files = _fit(f"ตรวจพบ **{len(txs)} รายการ**{warn_text}", txs, "กด **Confirm & Save** เพื่อบันทึก")
        await msg.edit(content=content, view=view, attachments=files)
    except Exception as e:
        await msg.edit(content=f"⚠️ แปลงข้อความไม่สำเร็จ: `{e}`")


@bot.command(name="ai")
async def cmd_ai(ctx: commands.Context, *, question: str = ""):
    if not question.strip():
        await ctx.send("พิมพ์คำถามต่อท้าย `!ai` ได้เลยครับ เช่น `!ai วิเคราะห์พอร์ตเทียบข่าว 1F ล่าสุด`")
        return

    msg = await ctx.send("🧠 กำลังดึงข้อมูลพอร์ต + ข่าว 1F + งานวิจัย 3F...")
    try:
        if DEFAULT_SUMMARY_PATH.exists():
            summary = json.loads(DEFAULT_SUMMARY_PATH.read_text(encoding="utf-8"))
        else:
            summary = (await asyncio.to_thread(build_portfolio_data))["summary"]
    except Exception as e:
        await msg.edit(content=f"⚠️ โหลดข้อมูลพอร์ตไม่สำเร็จ: `{str(e)[:500]}`")
        return

    fact_header = _format_verified_fact_header(summary)
    ctx_1f = await _fetch_channel_context(CHANNEL_1F_ID, limit=6)
    ctx_3f = await _fetch_channel_context(CHANNEL_3F_ID, limit=5)

    prompt = (
        "คุณคือนักวิเคราะห์พอร์ตการลงทุนของระบบ NOWORK\n"
        "หมายเหตุสำคัญ: ระบบได้แสดงบล็อกตัวเลขสรุปพอร์ตจริงไว้ด้านบนของข้อความให้ผู้ใช้แล้ว\n"
        "- ห้ามคำนวณตัวเลขสรุปพอร์ตใหม่หรือปน Unrealized P/L กับ Total P/L\n"
        "- ให้เขียนเฉพาะ 'บทวิเคราะห์และความเชื่อมโยง' ที่กระชับ ตรงประเด็น อ้างอิงข่าว 1F และงานวิจัย 3F ที่ให้ไว้\n\n"
        f"=== ข้อมูลพอร์ตจริง (JSON) ===\n{json.dumps(summary, ensure_ascii=False)}\n\n"
        f"=== บริบทข่าวตลาด 1F ล่าสุด ===\n{ctx_1f}\n\n"
        f"=== บริบทงานวิจัย AI 3F ล่าสุด ===\n{ctx_3f}\n\n"
        f"=== คำถามของผู้ใช้ ===\n{question}"
    )

    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    client = genai.Client(api_key=api_key)

    try:
        resp = await asyncio.to_thread(
            lambda: client.models.generate_content(model=model, contents=prompt)
        )
        analysis = (resp.text or "ไม่ได้รับคำตอบจากโมเดล").strip()
    except Exception as e:
        await msg.edit(content=f"⚠️ เรียก Gemini ไม่สำเร็จ: `{e}`")
        return

    full_reply = f"{fact_header}\n{analysis}"
    if len(full_reply) <= 1900:
        await msg.edit(content=full_reply)
    else:
        await msg.edit(content=full_reply[:1900])
        for i in range(1900, len(full_reply), 1900):
            await ctx.send(full_reply[i : i + 1900])


if __name__ == "__main__":
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("กรุณาตั้งค่า DISCORD_TOKEN ใน .env")
    bot.run(token)
