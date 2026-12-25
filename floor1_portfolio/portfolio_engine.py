from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

ICT = ZoneInfo("Asia/Bangkok")
NY_TZ = ZoneInfo("America/New_York")

ROOT = Path(__file__).resolve().parent.parent  # ไม่ขึ้นกับโฟลเดอร์ที่สั่งรัน
DEFAULT_TX_PATH = ROOT / "floor1_portfolio/transactions.json"
DEFAULT_BACKUP_DIR = ROOT / "floor1_portfolio/backups"
DEFAULT_SUMMARY_PATH = ROOT / "docs/portfolio_summary.json"
_LEDGER_LOCK = threading.RLock()

BENCHMARKS = {
    "^GSPC": "S&P 500",
    "^NDX": "Nasdaq-100",
}

OVERSELL_TOLERANCE = Decimal("0.00001")  # 1e-5 เพื่อรองรับเศษปัดทศนิยมของแอป Dime!
ZERO_EPS = Decimal("1e-9")


def _d(val: Any) -> Decimal:
    return Decimal(str(val))


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _f2(val: Decimal) -> float:
    return float(_q2(val))


def _sort_key(tx: Dict[str, Any]) -> Tuple[str, str, int, str]:
    action_rank = 0 if str(tx.get("action", "")).upper() == "BUY" else 1
    return (
        str(tx.get("date", "")),
        str(tx.get("time", "") or "") or ("00:00:00" if action_rank == 0 else "23:59:59"),
        action_rank,
        str(tx.get("id", "") or ""),
    )


def validate_transaction(tx: Dict[str, Any]) -> Dict[str, Any]:
    date_str = str(tx.get("date", "")).strip()
    try:
        parsed = datetime.strptime(date_str, "%Y-%m-%d")
        date_str = parsed.strftime("%Y-%m-%d")  # 2026-6-2 -> 2026-06-02
    except ValueError as exc:
        raise ValueError(f"รูปแบบวันที่ไม่ถูกต้อง (ต้องเป็น YYYY-MM-DD): {date_str!r}") from exc

    if parsed.date() > (datetime.now(ICT) + timedelta(days=1)).date():
        raise ValueError(f"วันที่อยู่ในอนาคต: {date_str}")

    time_str = str(tx.get("time", "") or "").strip()
    if time_str:
        try:
            time_str = datetime.strptime(time_str, "%H:%M:%S").strftime("%H:%M:%S")
        except ValueError as exc:
            raise ValueError(f"รูปแบบเวลาไม่ถูกต้อง (ต้องเป็น HH:MM:SS): {time_str!r}") from exc

    ticker = str(tx.get("ticker", "")).strip().upper()
    if not ticker:
        raise ValueError("ไม่พบชื่อหุ้น (ticker)")

    action = str(tx.get("action", "")).strip().upper()
    if action not in ("BUY", "SELL"):
        raise ValueError(f"action ต้องเป็น BUY หรือ SELL เท่านั้น: {action!r}")

    shares = _d(tx.get("shares", 0))
    price = _d(tx.get("price", 0))
    if not (shares.is_finite() and price.is_finite()) or shares <= 0 or price <= 0:
        raise ValueError(f"จำนวนหุ้นและราคาต้องมากกว่า 0: {ticker} shares={shares} price={price}")

    out = dict(tx)
    out["date"] = date_str
    out["time"] = time_str
    out["ticker"] = ticker
    out["action"] = action
    out["shares"] = float(shares)
    out["price"] = float(price)
    out["currency"] = str(tx.get("currency", "USD") or "USD").upper()
    out["note"] = str(tx.get("note", "") or "")
    return out


def validate_ledger_integrity(txs: List[Dict[str, Any]]) -> None:
    """ตรวจลำดับรายการทั้งหมดว่าไม่มีการขายเกินจำนวนหุ้นที่ถืออยู่"""
    cleaned = [validate_transaction(t) for t in txs]
    cleaned.sort(key=_sort_key)
    holdings: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))

    for tx in cleaned:
        ticker = tx["ticker"]
        qty = _d(tx["shares"])
        if tx["action"] == "BUY":
            holdings[ticker] += qty
        else:
            held = holdings[ticker]
            if qty > held + OVERSELL_TOLERANCE:
                raise ValueError(
                    f"ขายเกินจำนวนที่ถือ: {tx['date']} {ticker} "
                    f"(ขาย {qty:.7f} แต่มีอยู่ {held:.7f})"
                )
            left = held - qty
            holdings[ticker] = left if left > OVERSELL_TOLERANCE else Decimal("0")


def load_transactions(tx_path: Path | str = DEFAULT_TX_PATH) -> List[Dict[str, Any]]:
    p = Path(tx_path)
    if not p.exists():
        return []
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{p} ต้องเป็น JSON list")
    cleaned = [validate_transaction(t) for t in raw]
    cleaned.sort(key=_sort_key)
    return cleaned


def _prune_old_backups(backup_dir: Path, keep: int = 30) -> None:
    files = sorted(backup_dir.glob("transactions_*.json"))
    if len(files) > keep:
        for old in files[: len(files) - keep]:
            try:
                old.unlink()
            except OSError:
                pass


def save_transactions_atomic(
    txs: List[Dict[str, Any]],
    tx_path: Path | str = DEFAULT_TX_PATH,
    make_backup: bool = True,
    backup_dir: Path | str = DEFAULT_BACKUP_DIR,
) -> Path:
    p = Path(tx_path)
    p.parent.mkdir(parents=True, exist_ok=True)

    cleaned = [validate_transaction(t) for t in txs]
    cleaned.sort(key=_sort_key)
    splits = _fetch_splits_map(sorted({t["ticker"] for t in cleaned}))
    today = datetime.now(ICT).strftime("%Y-%m-%d")
    validate_ledger_integrity(apply_stock_splits(cleaned, splits, today))

    if make_backup and p.exists():
        bdir = Path(backup_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(ICT).strftime("%Y%m%d_%H%M%S_%f")
        shutil.copy2(p, bdir / f"transactions_{stamp}.json")
        _prune_old_backups(bdir, keep=30)

    payload = json.dumps(cleaned, indent=2, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(prefix=".tx_tmp_", suffix=".json", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, p)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return p


def _is_same_trade(old: Dict[str, Any], new: Dict[str, Any]) -> bool:
    if (old["ticker"], old["action"]) != (new["ticker"], new["action"]):
        return False
    if abs(old["shares"] - new["shares"]) > 1e-6 or abs(old["price"] - new["price"]) > 1e-4:
        return False
    if old["time"] and new["time"]:
        return (old["date"], old["time"]) == (new["date"], new["time"])
    gap = (datetime.strptime(old["date"], "%Y-%m-%d") - datetime.strptime(new["date"], "%Y-%m-%d")).days
    # รายการเก่าไม่มีเวลา อาจบันทึกเป็นวันที่ไทย (ช้ากว่าวันสหรัฐฯ 1 วัน)
    return gap == 0 or (gap == 1 and not old["time"])


def append_transactions(
    new_txs: List[Dict[str, Any]],
    tx_path: Path | str = DEFAULT_TX_PATH,
    batch_id: Optional[str] = None,
    backup_dir: Path | str = DEFAULT_BACKUP_DIR,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """เพิ่มรายการใหม่พร้อมกันซ้ำ + ตรวจขายเกิน + บันทึกแบบ Atomic"""
    with _LEDGER_LOCK:
        existing = load_transactions(tx_path)
        unmatched = list(existing)  # รายการเดิม 1 แถว จับคู่ซ้ำได้ครั้งเดียว
        added: List[Dict[str, Any]] = []
        skipped: List[Dict[str, Any]] = []
        stamp = datetime.now(ICT).isoformat()

        for raw in new_txs:
            item = validate_transaction(raw)
            match = next((o for o in unmatched if _is_same_trade(o, item)), None)
            if match is not None:
                unmatched.remove(match)
                skipped.append(item)
                continue
            item["added_at"] = stamp
            if batch_id:
                item["batch_id"] = batch_id
            added.append(item)

        if added:
            save_transactions_atomic(existing + added, tx_path=tx_path, backup_dir=backup_dir)
        return added, skipped


def undo_last_transactions(
    count: Optional[int] = None,
    tx_path: Path | str = DEFAULT_TX_PATH,
    backup_dir: Path | str = DEFAULT_BACKUP_DIR,
) -> List[Dict[str, Any]]:
    """ลบตามลำดับที่ 'เพิ่มเข้ามา' ไม่ใช่วันที่เทรด"""
    if count is not None and count <= 0:
        raise ValueError("จำนวนที่ต้องการลบต้องมากกว่า 0")
    with _LEDGER_LOCK:
        existing = load_transactions(tx_path)
        if not existing:
            return []
        recorded = sorted((t for t in existing if t.get("added_at")), key=lambda t: t["added_at"])
        if not recorded:
            raise ValueError("รายการเหล่านี้ไม่มีประวัติลำดับการเพิ่ม กรุณากู้จาก backups/")
        if count is not None:
            removed = recorded[-count:]
        else:
            last = recorded[-1]
            batch = last.get("batch_id")
            removed = [t for t in recorded if t.get("batch_id") == batch] if batch else [last]
        ids = {id(t) for t in removed}
        remaining = [t for t in existing if id(t) not in ids]
        save_transactions_atomic(remaining, tx_path=tx_path, backup_dir=backup_dir)
        return removed


def _extract_close_frame(raw: pd.DataFrame, tickers: List[str]) -> pd.DataFrame:
    if raw is None or raw.empty:
        return pd.DataFrame()
    if isinstance(raw.columns, pd.MultiIndex):
        lvl0 = raw.columns.get_level_values(0)
        if "Close" in lvl0:
            df = raw["Close"].copy()
        elif "Adj Close" in lvl0:
            df = raw["Adj Close"].copy()
        else:
            return pd.DataFrame()
    else:
        col = "Close" if "Close" in raw.columns else ("Adj Close" if "Adj Close" in raw.columns else None)
        if col is None:
            return pd.DataFrame()
        df = pd.DataFrame({tickers[0]: raw[col]})

    if isinstance(df, pd.Series):
        df = df.to_frame(name=tickers[0])
    df.index = pd.to_datetime(df.index)
    if df.index.tz is not None:
        df.index = df.index.tz_convert(NY_TZ).tz_localize(None)
    return df


def _fetch_daily_closes(
    tickers: List[str],
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    if not tickers:
        return pd.DataFrame()
    # ดึงเผื่อก่อน start_date 10 วัน เพื่อให้มีราคาปิดก่อนวันเริ่ม (pre-inception base)
    start_dt = (datetime.strptime(start_date, "%Y-%m-%d") - timedelta(days=10)).strftime("%Y-%m-%d")
    end_dt = (datetime.strptime(end_date, "%Y-%m-%d") + timedelta(days=2)).strftime("%Y-%m-%d")
    raw = yf.download(
        tickers=tickers,
        start=start_dt,
        end=end_dt,
        interval="1d",
        auto_adjust=False,
        progress=False,
        threads=True,
    )
    df = _extract_close_frame(raw, tickers)
    if df.empty:
        return df
    df.index = pd.to_datetime(df.index.date)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def _fetch_splits_map(tickers: List[str], strict: bool = False) -> Dict[str, List[Tuple[str, Decimal]]]:
    splits_map: Dict[str, List[Tuple[str, Decimal]]] = {}
    for t in tickers:
        try:
            s = yf.Ticker(t).splits
            if s is not None and not s.empty:
                entries: List[Tuple[str, Decimal]] = []
                for idx, ratio in s.items():
                    r = _d(ratio)
                    if r > 0 and r != Decimal("1"):
                        dt_idx = pd.Timestamp(idx)
                        if dt_idx.tzinfo is not None:
                            dt_idx = dt_idx.tz_convert(NY_TZ)
                        entries.append((dt_idx.strftime("%Y-%m-%d"), r))
                if entries:
                    splits_map[t] = entries
        except Exception as exc:
            if strict:
                raise RuntimeError(f"ดึงข้อมูล split ของ {t} ไม่สำเร็จ: {exc}") from exc
    return splits_map


def apply_stock_splits(
    txs: List[Dict[str, Any]],
    splits_map: Dict[str, List[Tuple[str, Decimal]]],
    as_of_date: str,
) -> List[Dict[str, Any]]:
    """ปรับจำนวนหุ้นและราคาของรายการที่เกิดก่อนวัน Stock Split ให้สอดคล้องกับราคา Close ของ yfinance"""
    adjusted: List[Dict[str, Any]] = []
    for tx in txs:
        item = dict(tx)
        ticker = item["ticker"]
        tx_date = item["date"]
        factor = Decimal("1")
        for split_date, ratio in splits_map.get(ticker, []):
            if tx_date < split_date <= as_of_date:
                factor *= ratio
        if factor != Decimal("1"):
            item["shares"] = float(_d(item["shares"]) * factor)
            item["price"] = float(_d(item["price"]) / factor)
            item["split_factor"] = float(factor)
        adjusted.append(item)
    return adjusted


def _fetch_intraday_1d(
    held_tickers: List[str],
    txs: List[Dict[str, Any]],
    daily_closes: pd.DataFrame,
    benchmark_tickers: List[str],
) -> Dict[str, Any]:
    """สร้างเส้น Intraday 1D โดยอิงราคาปิดวันก่อนหน้า (รวม overnight gap) + ออเดอร์ในวันนั้น"""
    if not held_tickers:
        return {"available": False, "error": "ไม่มีหุ้นคงเหลือในพอร์ต"}

    all_symbols = sorted(set(held_tickers + benchmark_tickers))
    try:
        raw = yf.download(
            tickers=all_symbols,
            period="5d",
            interval="5m",
            auto_adjust=False,
            progress=False,
            threads=True,
        )
    except Exception as exc:
        return {"available": False, "error": f"ดึงข้อมูล Intraday 1D ไม่สำเร็จ: {exc}"}

    if raw is None or raw.empty:
        return {"available": False, "error": "ไม่มีข้อมูล Intraday 1D จาก yfinance"}

    if isinstance(raw.columns, pd.MultiIndex):
        lvl0 = raw.columns.get_level_values(0)
        df = raw["Close"].copy() if "Close" in lvl0 else pd.DataFrame()
    else:
        df = pd.DataFrame({all_symbols[0]: raw["Close"]}) if "Close" in raw.columns else pd.DataFrame()

    if df.empty:
        return {"available": False, "error": "ไม่มีราคาปิดระดับ 5 นาทีสำหรับ 1D"}

    idx = pd.to_datetime(df.index)
    if idx.tz is None:
        idx = idx.tz_localize("UTC").tz_convert(NY_TZ)
    else:
        idx = idx.tz_convert(NY_TZ)
    df.index = idx
    df = df.sort_index().ffill()

    unique_dates = sorted({ts.strftime("%Y-%m-%d") for ts in df.index})
    if not unique_dates:
        return {"available": False, "error": "ไม่พบวันซื้อขายในข้อมูล 1D"}

    intraday_date = unique_dates[-1]
    prev_dates = [d for d in unique_dates if d < intraday_date]
    prev_day_slice = df[df.index.strftime("%Y-%m-%d") == prev_dates[-1]] if prev_dates else pd.DataFrame()
    today_slice = df[df.index.strftime("%Y-%m-%d") == intraday_date]

    if today_slice.empty:
        return {"available": False, "error": f"ไม่มีแท่งราคาระหว่างวันสำหรับ {intraday_date}"}

    # คำนวณจำนวนหุ้น ณ สิ้นวันก่อนหน้า + ออเดอร์ในวัน intraday_date
    holdings_prev: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    holdings_today: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    buys_today = Decimal("0")
    sells_today = Decimal("0")

    for tx in sorted(txs, key=_sort_key):
        qty = _d(tx["shares"])
        px = _d(tx["price"])
        t = tx["ticker"]
        if tx["date"] < intraday_date:
            if tx["action"] == "BUY":
                holdings_prev[t] += qty
            else:
                holdings_prev[t] = max(Decimal("0"), holdings_prev[t] - qty)
        elif tx["date"] == intraday_date:
            if tx["action"] == "BUY":
                holdings_today[t] += qty
                buys_today += qty * px
            else:
                holdings_today[t] -= qty
                sells_today += qty * px

    # หาราคาปิดวันก่อนหน้า (ใช้ daily_closes ก่อน intraday_date เป็นหลัก ถ้าไม่มีใช้แท่งสุดท้ายของวันก่อน)
    prev_close: Dict[str, float] = {}
    for sym in all_symbols:
        val = None
        if not daily_closes.empty and sym in daily_closes.columns:
            prior = daily_closes.loc[daily_closes.index < pd.Timestamp(intraday_date), sym].dropna()
            if not prior.empty:
                val = float(prior.iloc[-1])
        if val is None and not prev_day_slice.empty and sym in prev_day_slice.columns:
            s = prev_day_slice[sym].dropna()
            if not s.empty:
                val = float(s.iloc[-1])
        if val is not None and val > 0:
            prev_close[sym] = val

    # ตรวจว่าหุ้นที่ถือมีราคาปิดวันก่อนครบไหม
    active_end: Dict[str, Decimal] = {}
    for t in set(list(holdings_prev.keys()) + list(holdings_today.keys())):
        q = holdings_prev[t] + holdings_today[t]
        if q > ZERO_EPS:
            active_end[t] = q

    needed = set(active_end) | {t for t, q in holdings_prev.items() if q > ZERO_EPS}
    missing_prev = sorted(t for t in needed if t not in prev_close)
    if missing_prev:
        return {
            "available": False,
            "error": f"ไม่พบราคาปิดวันก่อนหน้าสำหรับ {', '.join(missing_prev)}",
        }

    prev_val = sum((holdings_prev[t] * _d(prev_close[t]) for t in holdings_prev if holdings_prev[t] > ZERO_EPS and t in prev_close), Decimal("0"))
    base_val = prev_val + buys_today
    if base_val <= ZERO_EPS:
        return {"available": False, "error": "ไม่มีฐานมูลค่าพอร์ตสำหรับคำนวณ 1D"}

    points: List[Dict[str, Any]] = []
    # ใส่จุดเปิดฐาน 0% (Prior Close) เพื่อแสดง overnight gap ชัดเจน
    day_txs = [tx for tx in txs if tx["date"] == intraday_date]
    for i, (ts, row) in enumerate(today_slice.iterrows()):
        # ใช้เฉพาะรายการที่เกิดแล้ว ณ แท่งนั้น (แท่งสุดท้ายรวมทั้งหมด)
        bar = ts.strftime("%H:%M:%S")
        is_last = i == len(today_slice) - 1
        held = defaultdict(lambda: Decimal("0"), holdings_prev)
        bought = sold = Decimal("0")
        for tx in day_txs:
            tm = tx.get("time", "")
            if not (is_last or not tm or tm >= "20:00:00" or tm <= bar):
                continue
            qty, cash = _d(tx["shares"]), _d(tx["shares"]) * _d(tx["price"])
            if tx["action"] == "BUY":
                held[tx["ticker"]] += qty
                bought += cash
            else:
                held[tx["ticker"]] -= qty
                sold += cash
        cur_val = Decimal("0")
        valid = True
        for t, q in list(held.items()):
            if q <= OVERSELL_TOLERANCE:
                continue
            px = row.get(t)
            if pd.isna(px):
                px = prev_close.get(t)
            if px is None or pd.isna(px):
                valid = False
                break
            cur_val += q * _d(float(px))
        if not valid:
            continue

        bar_base = prev_val + bought
        ret_pct = float(((cur_val + sold) / bar_base - 1) * 100) if bar_base > ZERO_EPS else 0.0
        b_ret: Dict[str, float] = {}
        for b in benchmark_tickers:
            b_px = row.get(b)
            b_base = prev_close.get(b)
            if b_base and b_px is not None and not pd.isna(b_px):
                b_ret[b] = round((float(b_px) / b_base - 1.0) * 100.0, 4)

        t_ret: Dict[str, float] = {}
        for t in active_end:
            px = row.get(t)
            if px is not None and not pd.isna(px) and t in prev_close:
                t_ret[t] = round((float(px) / prev_close[t] - 1.0) * 100.0, 4)

        ts_ict = ts.tz_convert(ICT)
        points.append(
            {
                "timestamp": ts_ict.strftime("%H:%M"),
                "datetime_ict": ts_ict.strftime("%Y-%m-%d %H:%M ICT"),
                "value": _f2(cur_val),
                "ret_pct": round(ret_pct, 4),
                "benchmarks": b_ret,
                "tickers": t_ret,
            }
        )

    if not points:
        return {"available": False, "error": f"ไม่สามารถสร้างจุดกราฟ 1D สำหรับ {intraday_date} ได้"}

    return {
        "available": True,
        "date": intraday_date,
        "prev_close_value": _f2(prev_val),
        "buys_today": _f2(buys_today),
        "sells_today": _f2(sells_today),
        "points": points,
    }


def compute_portfolio_from_data(
    txs_raw: List[Dict[str, Any]],
    daily_closes: pd.DataFrame,
    splits_map: Optional[Dict[str, List[Tuple[str, Decimal]]]] = None,
    intraday_data: Optional[Dict[str, Any]] = None,
    as_of_date: Optional[str] = None,
    updated_at_ict: Optional[str] = None,
) -> Dict[str, Any]:
    """Core pure calculation engine (เรียกจาก unit tests โดยไม่แตะ network ได้)"""
    if not txs_raw:
        raise ValueError("ยังไม่มีรายการซื้อขายใน transactions.json")

    validated = [validate_transaction(t) for t in txs_raw]
    validated.sort(key=_sort_key)

    inception_date = validated[0]["date"]
    if as_of_date is None:
        today_ict = datetime.now(ICT).strftime("%Y-%m-%d")
        latest_tx_date = validated[-1]["date"]
        as_of_date = max(today_ict, latest_tx_date)

    # ปรับ stock split ก่อน validate ledger และคำนวณ
    txs = apply_stock_splits(validated, splits_map or {}, as_of_date)
    txs.sort(key=_sort_key)
    validate_ledger_integrity(txs)

    warnings: List[str] = []
    all_tickers = sorted({t["ticker"] for t in txs})
    bench_tickers = list(BENCHMARKS.keys())

    # เตรียมตารางราคาปิดรายวันแบบ forward-fill (ไม่แทน NaN ด้วย 0)
    date_range = pd.date_range(start=inception_date, end=as_of_date, freq="D")
    pre_inception_benchmarks: Dict[str, Optional[float]] = {}
    pre_inception_tickers: Dict[str, Optional[float]] = {}

    price_table = pd.DataFrame(index=date_range)
    if daily_closes is not None and not daily_closes.empty:
        dc = daily_closes.copy()
        dc.index = pd.to_datetime(dc.index.date)
        dc = dc[~dc.index.duplicated(keep="last")].sort_index()

        inc_ts = pd.Timestamp(inception_date)
        for b in bench_tickers:
            if b in dc.columns:
                prior = dc.loc[dc.index < inc_ts, b].dropna()
                if not prior.empty:
                    pre_inception_benchmarks[b] = float(prior.iloc[-1])
                else:
                    on_or_after = dc.loc[dc.index >= inc_ts, b].dropna()
                    pre_inception_benchmarks[b] = float(on_or_after.iloc[0]) if not on_or_after.empty else None
            else:
                pre_inception_benchmarks[b] = None

        for t in all_tickers:
            if t in dc.columns:
                prior = dc.loc[dc.index < inc_ts, t].dropna()
                if not prior.empty:
                    pre_inception_tickers[t] = float(prior.iloc[-1])
                else:
                    on_or_after = dc.loc[dc.index >= inc_ts, t].dropna()
                    pre_inception_tickers[t] = float(on_or_after.iloc[0]) if not on_or_after.empty else None

        combined_idx = dc.index.union(date_range).sort_values()
        dc_ffill = dc.reindex(combined_idx).ffill().reindex(date_range)
        price_table = dc_ffill
    else:
        for b in bench_tickers:
            pre_inception_benchmarks[b] = None

    # จัดกลุ่มรายการตามวัน
    tx_by_date: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for tx in txs:
        tx_by_date[tx["date"]].append(tx)

    holdings: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    cost_basis: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    last_tx_price: Dict[str, Decimal] = {}
    realized_pnl_total = Decimal("0")
    total_buy_cash = Decimal("0")
    total_sell_cash = Decimal("0")
    missing_price_tickers: set[str] = set()

    nav = Decimal("1")
    peak_nav = Decimal("1")
    prev_val = Decimal("0")

    daily_records: List[Dict[str, Any]] = []

    for dt_ts in date_range:
        d_str = dt_ts.strftime("%Y-%m-%d")
        buys_today = Decimal("0")
        sells_today = Decimal("0")

        for tx in tx_by_date.get(d_str, []):
            t = tx["ticker"]
            qty = _d(tx["shares"])
            px = _d(tx["price"])
            last_tx_price[t] = px

            if tx["action"] == "BUY":
                cash = qty * px
                holdings[t] += qty
                cost_basis[t] += cash
                buys_today += cash
                total_buy_cash += cash
            else:
                held = holdings[t]
                if qty > held + OVERSELL_TOLERANCE:
                    raise ValueError(f"ขายเกินจำนวนที่ถือ: {d_str} {t}")
                sell_qty = min(qty, held)
                avg_cost = (cost_basis[t] / held) if held > ZERO_EPS else Decimal("0")
                cost_sold = avg_cost * sell_qty
                proceeds = sell_qty * px
                realized_pnl_total += proceeds - cost_sold

                holdings[t] = max(Decimal("0"), held - sell_qty)
                if holdings[t] <= OVERSELL_TOLERANCE:
                    holdings[t] = Decimal("0")
                    cost_basis[t] = Decimal("0")
                else:
                    cost_basis[t] = max(Decimal("0"), cost_basis[t] - cost_sold)

                sells_today += proceeds
                total_sell_cash += proceeds

        # ประเมินมูลค่าตลาดสิ้นวัน
        market_val = Decimal("0")
        ticker_prices_today: Dict[str, float] = {}
        for t, q in holdings.items():
            if q <= ZERO_EPS:
                continue
            px_dec: Optional[Decimal] = None
            if t in price_table.columns:
                val = price_table.at[dt_ts, t]
                if pd.notna(val) and float(val) > 0:
                    px_dec = _d(float(val))
            if px_dec is None:
                # แจ้งเตือนชัดเจน ไม่ซ่อนไว้เงียบ ๆ
                missing_price_tickers.add(t)
                px_dec = last_tx_price.get(t, Decimal("0"))
            market_val += q * px_dec
            ticker_prices_today[t] = float(px_dec)

        # สูตร TWR รายวัน (แยก buys / sells รองรับซื้อขายจบในวันและวันแรก)
        base = prev_val + buys_today
        if base > ZERO_EPS:
            daily_ret = (market_val + sells_today) / base - Decimal("1")
        else:
            daily_ret = Decimal("0")

        nav = nav * (Decimal("1") + daily_ret)
        if nav > peak_nav:
            peak_nav = nav
        dd_pct = ((nav / peak_nav) - Decimal("1")) * Decimal("100") if peak_nav > ZERO_EPS else Decimal("0")

        active_cost = sum(cost_basis.values(), Decimal("0"))
        unrealized_today = market_val - active_cost
        total_pnl_today = _q2(unrealized_today) + _q2(realized_pnl_total)

        bench_prices_today: Dict[str, Optional[float]] = {}
        for b in bench_tickers:
            if b in price_table.columns:
                bv = price_table.at[dt_ts, b]
                bench_prices_today[b] = float(bv) if pd.notna(bv) else None
            else:
                bench_prices_today[b] = None

        daily_records.append(
            {
                "date": d_str,
                "value": _f2(market_val),
                "cost_basis": _f2(active_cost),
                "buys": _f2(buys_today),
                "sells": _f2(sells_today),
                "net_cash_flow": _f2(buys_today - sells_today),
                "unrealized_pnl": _f2(unrealized_today),
                "realized_pnl": _f2(realized_pnl_total),
                "total_pnl": float(total_pnl_today),
                "nav": float(nav),
                "drawdown_pct": round(float(dd_pct), 4),
                "benchmarks": bench_prices_today,
                "tickers": ticker_prices_today,
            }
        )
        prev_val = market_val

    for t in sorted(missing_price_tickers):
        warnings.append(f"ไม่พบราคาตลาดจาก yfinance สำหรับ {t} ในบางวัน (ใช้ราคาซื้อขายล่าสุดแทน)")

    for b, label in BENCHMARKS.items():
        if not pre_inception_benchmarks.get(b) or daily_records[-1]["benchmarks"].get(b) is None:
            warnings.append(f"ไม่มีข้อมูล {label}: ตัวเลขเทียบดัชนีใช้ไม่ได้")
    if daily_closes is not None and not daily_closes.empty:
        for t, q in holdings.items():
            if q > ZERO_EPS and t in daily_closes.columns:
                seen = daily_closes[t].dropna()
                if not seen.empty and (pd.Timestamp(as_of_date) - seen.index.max()).days > 5:
                    warnings.append(f"ราคา {t} ค้างอยู่ที่ {seen.index.max():%Y-%m-%d}")

    # สรุปรายตัวปัจจุบัน
    last_rec = daily_records[-1]
    final_val = _d(last_rec["value"])
    positions: List[Dict[str, Any]] = []
    sum_unrealized = Decimal("0")
    sum_cost = Decimal("0")
    sum_val = Decimal("0")

    for t, q in holdings.items():
        if q <= ZERO_EPS:
            continue
        cb = cost_basis[t]
        px_f = last_rec["tickers"].get(t, float(last_tx_price.get(t, Decimal("0"))))
        px_d = _d(px_f)
        mv = q * px_d
        avg_c = cb / q if q > ZERO_EPS else Decimal("0")
        pnl = mv - cb
        pnl_pct = (pnl / cb * Decimal("100")) if cb > ZERO_EPS else Decimal("0")
        weight = (mv / final_val * Decimal("100")) if final_val > ZERO_EPS else Decimal("0")

        sum_val += mv
        sum_cost += cb
        sum_unrealized += pnl

        positions.append(
            {
                "ticker": t,
                "shares": round(float(q), 6),
                "avg_cost": _f2(avg_c),
                "price": _f2(px_d),
                "market_value": _f2(mv),
                "cost_basis": _f2(cb),
                "pnl": _f2(pnl),
                "pnl_pct": _f2(pnl_pct),
                "weight_pct": _f2(weight),
            }
        )

    positions.sort(key=lambda x: x["market_value"], reverse=True)

    unrealized_q2 = _q2(sum_unrealized)
    realized_q2 = _q2(realized_pnl_total)
    total_pnl_q2 = unrealized_q2 + realized_q2
    unrealized_pct = (sum_unrealized / sum_cost * Decimal("100")) if sum_cost > ZERO_EPS else Decimal("0")

    twr_all_pct = (nav - Decimal("1")) * Decimal("100")
    sp500_base = pre_inception_benchmarks.get("^GSPC")
    sp500_end = last_rec["benchmarks"].get("^GSPC")
    if sp500_base and sp500_end:
        sp500_all_pct = (sp500_end / sp500_base - 1.0) * 100.0
    else:
        sp500_all_pct = 0.0
    excess_sp500 = float(twr_all_pct) - sp500_all_pct

    max_dd_all = min((r["drawdown_pct"] for r in daily_records), default=0.0)
    cur_dd = last_rec["drawdown_pct"]

    summary = {
        "updated_at_ict": updated_at_ict or datetime.now(ICT).strftime("%Y-%m-%d %H:%M ICT"),
        "inception_date": inception_date,
        "as_of_date": as_of_date,
        "intraday_date": intraday_data.get("date") if intraday_data and intraday_data.get("available") else None,
        "current_value": _f2(sum_val),
        "active_cost_basis": _f2(sum_cost),
        "net_cash_invested": _f2(total_buy_cash - total_sell_cash),
        "total_buy_cash": _f2(total_buy_cash),
        "total_sell_cash": _f2(total_sell_cash),
        "unrealized_pnl": float(unrealized_q2),
        "unrealized_pnl_pct": _f2(unrealized_pct),
        "realized_pnl": float(realized_q2),
        "total_pnl": float(total_pnl_q2),
        "twr_all_pct": round(float(twr_all_pct), 2),
        "sp500_all_pct": round(sp500_all_pct, 2),
        "excess_return_sp500_all_pct": round(excess_sp500, 2),
        "max_drawdown_all_pct": round(max_dd_all, 2),
        "current_drawdown_pct": round(cur_dd, 2),
        "warnings": warnings,
        "positions": positions,
    }

    return {
        "summary": summary,
        "benchmarks_meta": BENCHMARKS,
        "pre_inception_benchmarks": pre_inception_benchmarks,
        "pre_inception_tickers": pre_inception_tickers,
        "daily": daily_records,
        "intraday": intraday_data or {"available": False, "error": "ไม่ได้ดึงข้อมูล Intraday"},
        "warnings": warnings,
    }


def slice_timeframe_metrics(payload: Dict[str, Any], tf: str = "ALL") -> Dict[str, Any]:
    """ตัดข้อมูลตาม Timeframe โดยใช้ฐาน NAV/Benchmark ของวันก่อนหน้าช่วงนั้นเสมอ"""
    tf_norm = tf.strip().upper()
    if tf_norm not in ("1D", "7D", "YTD", "1Y", "5Y", "ALL"):
        raise ValueError(f"ไม่รองรับช่วงเวลา '{tf}' (ใช้ได้: 1D, 7D, YTD, 1Y, 5Y, ALL)")

    if tf_norm == "1D":
        intra = payload.get("intraday") or {}
        if not intra.get("available"):
            raise ValueError(intra.get("error") or "ไม่มีข้อมูล Intraday 1D ในขณะนี้")
        pts = intra["points"]
        last_pt = pts[-1]
        twr_pct = last_pt["ret_pct"]
        sp_pct = last_pt["benchmarks"].get("^GSPC", 0.0)
        ndx_pct = last_pt["benchmarks"].get("^NDX", 0.0)
        peak = 0.0
        max_dd = 0.0
        dd_series = []
        for p in pts:
            nav_i = 1.0 + p["ret_pct"] / 100.0
            peak = max(peak, nav_i) if peak > 0 else max(1.0, nav_i)
            dd = (nav_i / peak - 1.0) * 100.0
            max_dd = min(max_dd, dd)
            dd_series.append(round(dd, 4))
        return {
            "tf": "1D",
            "is_intraday": True,
            "since_inception": False,
            "period_note": f"รอบซื้อขาย {intra['date']} (เทียบราคาปิดวันก่อนหน้า)",
            "start_date": intra["date"],
            "end_date": intra["date"],
            "twr_pct": round(twr_pct, 2),
            "sp500_pct": round(sp_pct, 2),
            "ndx_pct": round(ndx_pct, 2),
            "excess_return_sp500_pct": round(twr_pct - sp_pct, 2),
            "max_drawdown_pct": round(max_dd, 2),
            "current_drawdown_pct": round(dd_series[-1], 2),
            "buys_in_period": intra.get("buys_today", 0.0),
            "sells_in_period": intra.get("sells_today", 0.0),
            "net_cash_flow_in_period": round(intra.get("buys_today", 0.0) - intra.get("sells_today", 0.0), 2),
            "labels": [p["timestamp"] for p in pts],
            "values": [p["value"] for p in pts],
            "cost_basis": [payload["summary"]["active_cost_basis"] for _ in pts],
            "twr_series": [p["ret_pct"] for p in pts],
            "sp500_series": [p["benchmarks"].get("^GSPC") for p in pts],
            "ndx_series": [p["benchmarks"].get("^NDX") for p in pts],
            "dd_series": dd_series,
        }

    daily = payload["daily"]
    inception_str = payload["summary"]["inception_date"]
    last_dt = datetime.strptime(daily[-1]["date"], "%Y-%m-%d")

    if tf_norm == "7D":
        cutoff_str = (last_dt - timedelta(days=6)).strftime("%Y-%m-%d")
    elif tf_norm == "YTD":
        cutoff_str = f"{last_dt.year}-01-01"
    elif tf_norm == "1Y":
        cutoff_str = (last_dt - timedelta(days=364)).strftime("%Y-%m-%d")
    elif tf_norm == "5Y":
        cutoff_str = (last_dt - timedelta(days=5 * 365)).strftime("%Y-%m-%d")
    else:
        cutoff_str = None

    since_inception = cutoff_str is None or cutoff_str <= inception_str
    if since_inception:
        before = []
        rows = daily
        base_nav = 1.0
        base_sp = payload.get("pre_inception_benchmarks", {}).get("^GSPC")
        base_ndx = payload.get("pre_inception_benchmarks", {}).get("^NDX")
    else:
        before = [r for r in daily if r["date"] < cutoff_str]
        rows = [r for r in daily if r["date"] >= cutoff_str]
        if not rows:
            rows = [daily[-1]]
        base_nav = before[-1]["nav"] if before else 1.0
        base_sp = before[-1]["benchmarks"].get("^GSPC") if before else payload.get("pre_inception_benchmarks", {}).get("^GSPC")
        base_ndx = before[-1]["benchmarks"].get("^NDX") if before else payload.get("pre_inception_benchmarks", {}).get("^NDX")

    twr_series: List[float] = []
    sp_series: List[Optional[float]] = []
    ndx_series: List[Optional[float]] = []
    dd_series: List[float] = []

    peak_nav = base_nav
    for r in rows:
        twr_r = (r["nav"] / base_nav - 1.0) * 100.0 if base_nav > 0 else 0.0
        twr_series.append(round(twr_r, 4))

        sp_v = r["benchmarks"].get("^GSPC")
        sp_series.append(round((sp_v / base_sp - 1.0) * 100.0, 4) if (base_sp and sp_v) else None)

        ndx_v = r["benchmarks"].get("^NDX")
        ndx_series.append(round((ndx_v / base_ndx - 1.0) * 100.0, 4) if (base_ndx and ndx_v) else None)

        peak_nav = max(peak_nav, r["nav"])
        dd_r = (r["nav"] / peak_nav - 1.0) * 100.0 if peak_nav > 0 else 0.0
        dd_series.append(round(dd_r, 4))

    twr_end = twr_series[-1]
    sp_end = next((x for x in reversed(sp_series) if x is not None), 0.0)
    ndx_end = next((x for x in reversed(ndx_series) if x is not None), 0.0)

    buys_p = round(sum(r["buys"] for r in rows), 2)
    sells_p = round(sum(r["sells"] for r in rows), 2)

    period_note = ""
    if since_inception and tf_norm in ("YTD", "1Y", "5Y"):
        period_note = f"ตั้งแต่เริ่มลงทุน ({inception_str})"

    return {
        "tf": tf_norm,
        "is_intraday": False,
        "since_inception": since_inception,
        "period_note": period_note,
        "start_date": rows[0]["date"],
        "end_date": rows[-1]["date"],
        "twr_pct": round(twr_end, 2),
        "sp500_pct": round(sp_end, 2),
        "ndx_pct": round(ndx_end, 2),
        "excess_return_sp500_pct": round(twr_end - sp_end, 2),
        "max_drawdown_pct": round(min(dd_series), 2),
        "current_drawdown_pct": round(dd_series[-1], 2),
        "buys_in_period": buys_p,
        "sells_in_period": sells_p,
        "net_cash_flow_in_period": round(buys_p - sells_p, 2),
        "labels": [r["date"] for r in rows],
        "values": [r["value"] for r in rows],
        "cost_basis": [r["cost_basis"] for r in rows],
        "twr_series": twr_series,
        "sp500_series": sp_series,
        "ndx_series": ndx_series,
        "dd_series": dd_series,
    }


def build_portfolio_data(
    tx_path: Path | str = DEFAULT_TX_PATH,
    summary_out: Path | str = DEFAULT_SUMMARY_PATH,
) -> Dict[str, Any]:
    txs = load_transactions(tx_path)
    if not txs:
        raise ValueError("ยังไม่มีรายการซื้อขายใน transactions.json")

    inception_date = txs[0]["date"]
    today_ict = datetime.now(ICT).strftime("%Y-%m-%d")
    as_of_date = max(today_ict, txs[-1]["date"])

    all_tickers = sorted({t["ticker"] for t in txs})
    bench_tickers = list(BENCHMARKS.keys())
    fetch_list = sorted(set(all_tickers + bench_tickers))

    daily_closes = _fetch_daily_closes(fetch_list, inception_date, as_of_date)
    try:
        splits_map = _fetch_splits_map(all_tickers, strict=True)
    except Exception as exc:
        splits_map = _fetch_splits_map(all_tickers, strict=False)
        print(f"[WARN] split strict fetch failed, fallback to best-effort: {exc}")

    # หาหุ้นที่ถืออยู่หลังปรับ split เพื่อนำไปดึง intraday 1D
    txs_split = apply_stock_splits(txs, splits_map, as_of_date)
    holdings_tmp: Dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for tx in sorted(txs_split, key=_sort_key):
        if tx["action"] == "BUY":
            holdings_tmp[tx["ticker"]] += _d(tx["shares"])
        else:
            holdings_tmp[tx["ticker"]] = max(Decimal("0"), holdings_tmp[tx["ticker"]] - _d(tx["shares"]))
    held_tickers = sorted(t for t, q in holdings_tmp.items() if q > ZERO_EPS)

    intraday_data = _fetch_intraday_1d(all_tickers, txs_split, daily_closes, bench_tickers)

    payload = compute_portfolio_from_data(
        txs_raw=txs,
        daily_closes=daily_closes,
        splits_map=splits_map,
        intraday_data=intraday_data,
        as_of_date=as_of_date,
    )

    out_p = Path(summary_out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(payload["summary"], indent=2, ensure_ascii=False), encoding="utf-8")
    return payload
