import tempfile
import unittest
from unittest import mock
from decimal import Decimal
from pathlib import Path

import pandas as pd

from floor1_portfolio.portfolio_engine import (
    append_transactions,
    compute_portfolio_from_data,
    load_transactions,
    slice_timeframe_metrics,
    undo_last_transactions,
)
from floor1_portfolio.vision_parser import convert_ict_to_us_trading_date


def _make_closes(rows: dict) -> pd.DataFrame:
    df = pd.DataFrame.from_dict(rows, orient="index")
    df.index = pd.to_datetime(df.index)
    return df.sort_index()


class TestPortfolioEngine(unittest.TestCase):
    def setUp(self):
        # เทสต์ต้องไม่ต่อเน็ต
        patcher = mock.patch("floor1_portfolio.portfolio_engine._fetch_splits_map", return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_buy_more_and_twr(self):
        closes = _make_closes({
            "2026-06-01": {"AAA": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-02": {"AAA": 110.0, "^GSPC": 5050.0, "^NDX": 18180.0},
            "2026-06-03": {"AAA": 121.0, "^GSPC": 5100.0, "^NDX": 18360.0},
        })
        txs = [
            {"id": "1", "date": "2026-06-02", "ticker": "AAA", "action": "BUY", "shares": 1.0, "price": 100.0},
            {"id": "2", "date": "2026-06-03", "ticker": "AAA", "action": "BUY", "shares": 1.0, "price": 110.0},
        ]
        # Day 1 (06-02): buy 100 -> close 110 => +10%
        # Day 2 (06-03): prev_val=110, buy=110 -> base=220, end_val=242 => +10%
        # Cumulative TWR = 1.1 * 1.1 - 1 = +21%
        p = compute_portfolio_from_data(txs, closes, as_of_date="2026-06-03")
        self.assertAlmostEqual(p["summary"]["twr_all_pct"], 21.0, places=2)
        self.assertAlmostEqual(p["summary"]["current_value"], 242.0, places=2)
        self.assertAlmostEqual(p["summary"]["active_cost_basis"], 210.0, places=2)
        self.assertAlmostEqual(p["summary"]["unrealized_pnl"], 32.0, places=2)

    def test_partial_sell_and_decimal_sum(self):
        closes = _make_closes({
            "2026-06-01": {"AAA": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-02": {"AAA": 120.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-03": {"AAA": 130.0, "^GSPC": 5000.0, "^NDX": 18000.0},
        })
        txs = [
            {"id": "1", "date": "2026-06-02", "ticker": "AAA", "action": "BUY", "shares": 2.0, "price": 100.0},
            {"id": "2", "date": "2026-06-03", "ticker": "AAA", "action": "SELL", "shares": 1.0, "price": 125.0},
        ]
        p = compute_portfolio_from_data(txs, closes, as_of_date="2026-06-03")
        s = p["summary"]
        self.assertAlmostEqual(s["realized_pnl"], 25.0, places=2)
        self.assertAlmostEqual(s["unrealized_pnl"], 30.0, places=2)
        self.assertAlmostEqual(s["total_pnl"], s["unrealized_pnl"] + s["realized_pnl"], places=2)

    def test_same_day_buy_and_sell_ordering_and_profit(self):
        closes = _make_closes({
            "2026-06-01": {"AAA": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-02": {"AAA": 105.0, "^GSPC": 5000.0, "^NDX": 18000.0},
        })
        # ตั้งใจวาง SELL มาก่อน BUY และให้ id สุ่ม เพื่อเช็กว่า BUY ถูกประมวลผลก่อนเสมอ
        txs = [
            {"id": "000_sell", "date": "2026-06-02", "ticker": "AAA", "action": "SELL", "shares": 1.0, "price": 105.0},
            {"id": "zzz_buy",  "date": "2026-06-02", "ticker": "AAA", "action": "BUY",  "shares": 1.0, "price": 100.0},
        ]
        p = compute_portfolio_from_data(txs, closes, as_of_date="2026-06-02")
        self.assertAlmostEqual(p["summary"]["realized_pnl"], 5.0, places=2)
        self.assertAlmostEqual(p["summary"]["twr_all_pct"], 5.0, places=2)

    def test_full_sell_then_rebuy_nav_flat(self):
        closes = _make_closes({
            "2026-06-01": {"AAA": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-02": {"AAA": 110.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-03": {"AAA": 120.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-04": {"AAA": 120.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-05": {"AAA": 132.0, "^GSPC": 5000.0, "^NDX": 18000.0},
        })
        txs = [
            {"id": "1", "date": "2026-06-02", "ticker": "AAA", "action": "BUY",  "shares": 1.0, "price": 100.0},
            {"id": "2", "date": "2026-06-03", "ticker": "AAA", "action": "SELL", "shares": 1.0, "price": 110.0},
            {"id": "3", "date": "2026-06-05", "ticker": "AAA", "action": "BUY",  "shares": 1.0, "price": 120.0},
        ]
        p = compute_portfolio_from_data(txs, closes, as_of_date="2026-06-05")
        # 06-02: +10% (1.10), 06-03: sell at 110 vs prev 110 -> 0% (1.10), 06-04: empty -> 0%, 06-05: buy 120 close 132 -> +10% (1.21)
        self.assertAlmostEqual(p["summary"]["twr_all_pct"], 21.0, places=2)

    def test_oversell_raises_and_dust_clamps(self):
        closes = _make_closes({
            "2026-06-01": {"AAA": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-02": {"AAA": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0},
        })
        bad_txs = [
            {"id": "1", "date": "2026-06-01", "ticker": "AAA", "action": "BUY",  "shares": 1.0, "price": 100.0},
            {"id": "2", "date": "2026-06-02", "ticker": "AAA", "action": "SELL", "shares": 1.01, "price": 100.0},
        ]
        with self.assertRaises(ValueError):
            compute_portfolio_from_data(bad_txs, closes, as_of_date="2026-06-02")

        dust_txs = [
            {"id": "1", "date": "2026-06-01", "ticker": "AAA", "action": "BUY",  "shares": 1.0000000, "price": 100.0},
            {"id": "2", "date": "2026-06-02", "ticker": "AAA", "action": "SELL", "shares": 1.0000006, "price": 100.0},
        ]
        p = compute_portfolio_from_data(dust_txs, closes, as_of_date="2026-06-02")
        self.assertEqual(p["summary"]["positions"], [])

    def test_stock_split_adjustment(self):
        # 2-for-1 split on 2026-06-03: Yahoo Close is split-adjusted (pre-split 200 -> 100)
        closes = _make_closes({
            "2026-06-01": {"SPL": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-02": {"SPL": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-03": {"SPL": 110.0, "^GSPC": 5000.0, "^NDX": 18000.0},
        })
        txs = [
            {"id": "1", "date": "2026-06-02", "ticker": "SPL", "action": "BUY", "shares": 1.0, "price": 200.0},
        ]
        splits = {"SPL": [("2026-06-03", Decimal("2"))]}
        p = compute_portfolio_from_data(txs, closes, splits_map=splits, as_of_date="2026-06-03")
        self.assertAlmostEqual(p["summary"]["current_value"], 220.0, places=2)
        self.assertAlmostEqual(p["summary"]["twr_all_pct"], 10.0, places=2)

    def test_ytd_1y_5y_equal_all_when_since_inception(self):
        closes = _make_closes({
            "2026-06-14": {"AAA": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0},
            "2026-06-15": {"AAA": 108.0, "^GSPC": 5100.0, "^NDX": 18360.0},
            "2026-06-16": {"AAA": 115.0, "^GSPC": 5150.0, "^NDX": 18500.0},
        })
        txs = [{"id": "1", "date": "2026-06-15", "ticker": "AAA", "action": "BUY", "shares": 1.0, "price": 100.0}]
        p = compute_portfolio_from_data(txs, closes, as_of_date="2026-06-16")
        all_m = slice_timeframe_metrics(p, "ALL")
        for tf in ("YTD", "1Y", "5Y"):
            m = slice_timeframe_metrics(p, tf)
            self.assertEqual(m["twr_pct"], all_m["twr_pct"])
            self.assertEqual(m["sp500_pct"], all_m["sp500_pct"])
            self.assertEqual(m["excess_return_sp500_pct"], all_m["excess_return_sp500_pct"])
            self.assertIn("ตั้งแต่เริ่มลงทุน", m["period_note"])

    def test_1d_unavailable_raises_instead_of_faking_all(self):
        closes = _make_closes({"2026-06-15": {"AAA": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0}})
        txs = [{"id": "1", "date": "2026-06-15", "ticker": "AAA", "action": "BUY", "shares": 1.0, "price": 100.0}]
        p = compute_portfolio_from_data(txs, closes, intraday_data={"available": False, "error": "no data"}, as_of_date="2026-06-15")
        with self.assertRaises(ValueError):
            slice_timeframe_metrics(p, "1D")

    def test_ict_to_ny_trading_date(self):
        # 16 Jun 2026 00:14:27 ICT (EDT is UTC-4, ICT is UTC+7 => -11 hrs => 15 Jun 13:14:27)
        d, t = convert_ict_to_us_trading_date("2026-06-16 00:14:27")
        self.assertEqual(d, "2026-06-15")
        self.assertEqual(t, "13:14:27")

    def test_atomic_dedup_and_undo(self):
        with tempfile.TemporaryDirectory() as td:
            tx_file = Path(td) / "tx.json"
            bdir = Path(td) / "backups"
            tx1 = [{"id": "a", "date": "2026-06-15", "ticker": "NVDA", "action": "BUY", "shares": 1.0, "price": 100.0}]
            added1, skipped1 = append_transactions(tx1, tx_file, batch_id="b1", backup_dir=bdir)
            self.assertEqual(len(added1), 1)
            self.assertEqual(len(skipped1), 0)

            # ส่งซ้ำต้องถูกข้าม
            added2, skipped2 = append_transactions(tx1, tx_file, batch_id="b2", backup_dir=bdir)
            self.assertEqual(len(added2), 0)
            self.assertEqual(len(skipped2), 1)

            # Undo batch ล่าสุด
            removed = undo_last_transactions(None, tx_file, backup_dir=bdir)
            self.assertEqual(len(removed), 1)
            self.assertEqual(load_transactions(tx_file), [])

    def test_undo_removes_latest_added_not_latest_date(self):
        with tempfile.TemporaryDirectory() as td:
            f, b = Path(td) / "tx.json", Path(td) / "bk"
            base = {"ticker": "AAA", "action": "BUY", "shares": 1.0, "price": 100.0}
            append_transactions([{**base, "id": "new", "date": "2026-06-20"}], f, "b1", b)
            append_transactions([{**base, "id": "old", "date": "2026-06-15"}], f, "b2", b)
            self.assertEqual(undo_last_transactions(None, f, b)[0]["id"], "old")

    def test_reimport_old_record_without_time_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            f, b = Path(td) / "tx.json", Path(td) / "bk"
            base = {"ticker": "AAA", "action": "BUY", "shares": 1.0, "price": 100.0}
            append_transactions([{**base, "id": "1", "date": "2026-06-16"}], f, "b1", b)
            added, _ = append_transactions(
                [{**base, "id": "2", "date": "2026-06-15", "time": "13:14:27"}], f, "b2", b)
            self.assertEqual(added, [])

    def test_unpadded_date_is_not_dropped(self):
        closes = _make_closes({"2026-06-02": {"AAA": 100.0, "^GSPC": 5000.0, "^NDX": 18000.0}})
        txs = [{"id": "1", "date": "2026-6-2", "ticker": "AAA", "action": "BUY", "shares": 1.0, "price": 100.0}]
        p = compute_portfolio_from_data(txs, closes, as_of_date="2026-06-02")
        self.assertEqual(p["summary"]["current_value"], 100.0)

    def test_sell_after_split_can_be_saved(self):
        with tempfile.TemporaryDirectory() as td, mock.patch(
            "floor1_portfolio.portfolio_engine._fetch_splits_map",
            return_value={"AAA": [("2026-06-03", Decimal("2"))]},
        ):
            f, b = Path(td) / "tx.json", Path(td) / "bk"
            base = {"ticker": "AAA"}
            append_transactions([{**base, "id": "1", "date": "2026-06-01", "action": "BUY", "shares": 1.0, "price": 200.0}], f, "b1", b)
            added, _ = append_transactions([{**base, "id": "2", "date": "2026-06-05", "action": "SELL", "shares": 2.0, "price": 110.0}], f, "b2", b)
            self.assertEqual(len(added), 1)


if __name__ == "__main__":
    unittest.main()
