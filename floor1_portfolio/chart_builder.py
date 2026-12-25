from __future__ import annotations

import io
import json
import threading
from pathlib import Path
from typing import Any, Dict

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import pandas as pd

from floor1_portfolio.portfolio_engine import slice_timeframe_metrics

_PLOT_LOCK = threading.Lock()


def render_discord_chart(payload: Dict[str, Any], tf: str = "ALL") -> io.BytesIO:
    """เรนเดอร์กราฟ PNG 3 พาเนลแบบ Thread-safe (OO Figure + Lock)"""
    sliced = slice_timeframe_metrics(payload, tf)
    is_intraday = sliced["is_intraday"]
    labels = sliced["labels"]

    with _PLOT_LOCK:
        fig = Figure(figsize=(10.5, 9.2), dpi=140, facecolor="#0f141c")
        canvas = FigureCanvasAgg(fig)
        axes = fig.subplots(3, 1, sharex=True, gridspec_kw={"height_ratios": [1.15, 1.15, 0.75]})

        for ax in axes:
            ax.set_facecolor("#151c27")
            ax.grid(True, color="#263143", linestyle="--", linewidth=0.6, alpha=0.7)
            ax.tick_params(colors="#cbd5e1", labelsize=8.5)
            for spine in ax.spines.values():
                spine.set_color("#2b3648")

        if is_intraday:
            x = list(range(len(labels)))
        else:
            x = pd.to_datetime(labels)

        # Panel 1: Portfolio Value vs Active Cost Basis
        ax1 = axes[0]
        ax1.plot(x, sliced["values"], color="#38bdf8", linewidth=2.0, label="Portfolio Value ($)")
        ax1.plot(x, sliced["cost_basis"], color="#94a3b8", linewidth=1.4, linestyle="--", label="Active Cost Basis ($)")
        ax1.fill_between(x, sliced["values"], sliced["cost_basis"], color="#38bdf8", alpha=0.08)
        ax1.set_ylabel("USD ($)", color="#cbd5e1", fontsize=9)
        ax1.legend(loc="upper left", frameon=False, labelcolor="#e2e8f0", fontsize=8.5)

        if is_intraday:
            title_note = f" · {sliced['start_date']} vs Prior Close"
        elif sliced["since_inception"] and sliced["tf"] in ("YTD", "1Y", "5Y"):
            title_note = f" · Since {sliced['start_date']}"
        else:
            title_note = ""
        cur_val = payload["summary"]["current_value"]
        ax1.set_title(
            f"NOWORK Portfolio ({sliced['tf']}{title_note}) | Value: ${cur_val:,.2f} | "
            f"TWR: {sliced['twr_pct']:+.2f}% | Excess vs SPX: {sliced['excess_return_sp500_pct']:+.2f}%",
            color="#f8fafc",
            fontsize=10.5,
            fontweight="bold",
            pad=10,
        )

        # Panel 2: TWR vs Benchmarks
        ax2 = axes[1]
        ax2.axhline(0, color="#64748b", linewidth=0.9, linestyle=":")
        ax2.plot(x, sliced["twr_series"], color="#38bdf8", linewidth=2.0, label=f"Portfolio TWR ({sliced['twr_pct']:+.2f}%)")
        if any(v is not None for v in sliced["sp500_series"]):
            ax2.plot(x, sliced["sp500_series"], color="#f59e0b", linewidth=1.4, label=f"S&P 500 ({sliced['sp500_pct']:+.2f}%)")
        if any(v is not None for v in sliced["ndx_series"]):
            ax2.plot(x, sliced["ndx_series"], color="#a855f7", linewidth=1.3, label=f"Nasdaq-100 ({sliced['ndx_pct']:+.2f}%)")
        ax2.set_ylabel("Return (%)", color="#cbd5e1", fontsize=9)
        ax2.legend(loc="upper left", frameon=False, labelcolor="#e2e8f0", fontsize=8.5)

        # Panel 3: Drawdown from TWR NAV
        ax3 = axes[2]
        dd = sliced["dd_series"]
        ax3.plot(x, dd, color="#f43f5e", linewidth=1.6, label=f"Max Drawdown: {sliced['max_drawdown_pct']:.2f}%")
        ax3.fill_between(x, dd, 0, color="#f43f5e", alpha=0.22)
        ax3.set_ylabel("DD (%)", color="#cbd5e1", fontsize=9)
        ax3.legend(loc="lower left", frameon=False, labelcolor="#fecdd3", fontsize=8.5)

        if is_intraday:
            step = max(1, len(labels) // 8)
            ticks = list(range(0, len(labels), step))
            ax3.set_xticks(ticks)
            ax3.set_xticklabels([labels[i] for i in ticks], rotation=20, ha="right")
        else:
            ax3.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
            fig.autofmt_xdate(rotation=20)

        fig.tight_layout(pad=1.4)
        buf = io.BytesIO()
        canvas.print_png(buf)
        buf.seek(0)
        return buf


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>NOWORK Portfolio Dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js"></script>
<style>
  :root { --bg:#0b1017; --card:#131b26; --border:#243044; --text:#e2e8f0; --muted:#94a3b8; --blue:#38bdf8; --green:#22c55e; --red:#f43f5e; --amber:#f59e0b; }
  * { box-sizing: border-box; }
  body { margin:0; padding:20px; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,'SF Pro Text',sans-serif; }
  .wrap { max-width:1200px; margin:0 auto; }
  .header { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; margin-bottom:16px; }
  .title { font-size:22px; font-weight:700; }
  .sub { color:var(--muted); font-size:13px; margin-top:4px; }
  .warn { background:rgba(245,158,11,.12); border:1px solid rgba(245,158,11,.45); color:#fde68a; padding:10px 14px; border-radius:10px; margin-bottom:14px; font-size:13px; display:none; }
  .controls { display:flex; flex-wrap:wrap; justify-content:space-between; gap:10px; margin-bottom:16px; }
  .btn-group { display:flex; flex-wrap:wrap; gap:6px; }
  button { background:var(--card); color:var(--text); border:1px solid var(--border); padding:7px 13px; border-radius:8px; cursor:pointer; font-size:13px; font-weight:600; }
  button.active { background:var(--blue); color:#071019; border-color:var(--blue); }
  .grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(185px, 1fr)); gap:12px; margin-bottom:16px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px; }
  .k { color:var(--muted); font-size:12px; margin-bottom:6px; }
  .v { font-size:20px; font-weight:700; }
  .s { color:var(--muted); font-size:12px; margin-top:4px; }
  .pos { color:var(--green); } .neg { color:var(--red); }
  .chart-box { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; margin-bottom:14px; }
  .chips { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:10px; }
  .chip { font-size:12px; padding:5px 10px; border-radius:999px; border:1px solid var(--border); background:#0f1621; color:var(--muted); cursor:pointer; }
  .chip.on { color:#fff; border-color:var(--blue); background:rgba(56,189,248,.16); }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th, td { text-align:right; padding:9px 8px; border-bottom:1px solid var(--border); }
  th:first-child, td:first-child { text-align:left; }
  th { color:var(--muted); font-weight:600; }
  .badge { display:inline-block; font-size:11px; padding:2px 8px; border-radius:999px; background:rgba(56,189,248,.15); color:var(--blue); margin-left:8px; }
</style>
</head>
<body>
<div class="wrap">
  <div class="header">
    <div>
      <div class="title">NOWORK Portfolio Dashboard <span id="periodBadge" class="badge"></span></div>
      <div class="sub" id="metaLine"></div>
    </div>
    <div class="btn-group" id="modeBtns">
      <button data-mode="twr" class="active">กำไรเทียบดัชนี (TWR %)</button>
      <button data-mode="value">ยอดเงิน (Value vs Cost)</button>
    </div>
  </div>

  <div id="warnBox" class="warn"></div>

  <div class="controls">
    <div class="btn-group" id="tfBtns">
      <button data-tf="1D">1D</button>
      <button data-tf="7D">7D</button>
      <button data-tf="YTD">YTD</button>
      <button data-tf="1Y">1Y</button>
      <button data-tf="5Y">5Y</button>
      <button data-tf="ALL" class="active">ALL</button>
    </div>
  </div>

  <div class="grid" id="kpiGrid"></div>

  <div class="chart-box">
    <div id="chipsBar" class="chips"></div>
    <div id="chartMsg" style="display:none; padding:40px 10px; text-align:center; color:#fde68a;"></div>
    <canvas id="mainChart" height="105"></canvas>
  </div>

  <div class="chart-box">
    <div class="k" style="margin-bottom:8px;">Drawdown จาก TWR NAV (%)</div>
    <canvas id="ddChart" height="55"></canvas>
  </div>

  <div class="chart-box">
    <div class="k" style="margin-bottom:10px;">สัดส่วนหุ้นในพอร์ตปัจจุบัน</div>
    <table>
      <thead>
        <tr><th>Ticker</th><th>Shares</th><th>Avg Cost</th><th>Price</th><th>Market Value</th><th>Cost Basis</th><th>Weight</th><th>Unrealized P/L</th></tr>
      </thead>
      <tbody id="posBody"></tbody>
    </table>
  </div>
</div>

<script>
const PAYLOAD = __PAYLOAD_JSON__;
let currentTF = "ALL";
let currentMode = "twr";
let mainChart = null;
let ddChart = null;

const activeSeries = new Set(["^GSPC", "^NDX"]);
const PALETTE = {
  "^GSPC": "#f59e0b",
  "^NDX": "#a855f7",
  "META": "#3b82f6",
  "AMZN": "#fb923c",
  "GOOGL": "#22c55e",
  "TSM": "#ef4444",
  "NVDA": "#84cc16"
};

function fmtUsd(v) { return (v < 0 ? "-$" : "$") + Math.abs(v).toLocaleString("en-US", {minimumFractionDigits:2, maximumFractionDigits:2}); }
function fmtPct(v) { return (v >= 0 ? "+" : "") + v.toFixed(2) + "%"; }
function cls(v) { return v >= 0 ? "pos" : "neg"; }

function getSlice(tf) {
  if (tf === "1D") {
    const intra = PAYLOAD.intraday || {};
    if (!intra.available) return { error: intra.error || "ไม่มีข้อมูล Intraday 1D" };
    const pts = intra.points;
    let peak = 1.0;
    const dd = pts.map(p => {
      const nav = 1.0 + p.ret_pct / 100.0;
      peak = Math.max(peak, nav);
      return +((nav / peak - 1.0) * 100.0).toFixed(4);
    });
    const last = pts[pts.length - 1];
    return {
      isIntraday: true,
      note: "รอบซื้อขาย " + intra.date + " (เทียบราคาปิดวันก่อนหน้า)",
      labels: pts.map(p => p.timestamp),
      values: pts.map(p => p.value),
      costs: pts.map(() => PAYLOAD.summary.active_cost_basis),
      twr: pts.map(p => p.ret_pct),
      dd,
      twrEnd: last.ret_pct,
      spEnd: last.benchmarks["^GSPC"] ?? 0,
      maxDD: Math.min(...dd),
      curDD: dd[dd.length - 1],
      netCF: +(intra.buys_today - intra.sells_today).toFixed(2),
      getSeries: (sym) => pts.map(p => (sym.startsWith("^") ? p.benchmarks[sym] : p.tickers[sym]) ?? null)
    };
  }

  const daily = PAYLOAD.daily;
  const inc = PAYLOAD.summary.inception_date;
  const lastDate = new Date(daily[daily.length - 1].date + "T00:00:00Z");
  let cutoff = null;
  if (tf === "7D") { const d = new Date(lastDate); d.setUTCDate(d.getUTCDate() - 6); cutoff = d.toISOString().slice(0,10); }
  else if (tf === "YTD") { cutoff = lastDate.getUTCFullYear() + "-01-01"; }
  else if (tf === "1Y") { const d = new Date(lastDate); d.setUTCDate(d.getUTCDate() - 364); cutoff = d.toISOString().slice(0,10); }
  else if (tf === "5Y") { const d = new Date(lastDate); d.setUTCDate(d.getUTCDate() - 1825); cutoff = d.toISOString().slice(0,10); }

  const sinceInception = !cutoff || cutoff <= inc;
  const before = sinceInception ? [] : daily.filter(r => r.date < cutoff);
  const rows = sinceInception ? daily : daily.filter(r => r.date >= cutoff);
  const useRows = rows.length ? rows : [daily[daily.length - 1]];
  const baseNav = sinceInception ? 1.0 : (before.length ? before[before.length - 1].nav : 1.0);

  let peak = baseNav;
  const twr = [];
  const dd = [];
  for (const r of useRows) {
    twr.push(+((r.nav / baseNav - 1.0) * 100.0).toFixed(4));
    peak = Math.max(peak, r.nav);
    dd.push(+((r.nav / peak - 1.0) * 100.0).toFixed(4));
  }

  function seriesRet(sym) {
    const isBench = sym.startsWith("^");
    let basePx = null;
    if (sinceInception) {
      basePx = isBench ? PAYLOAD.pre_inception_benchmarks[sym] : PAYLOAD.pre_inception_tickers[sym];
    } else if (before.length) {
      const bRec = before[before.length - 1];
      basePx = isBench ? bRec.benchmarks[sym] : bRec.tickers[sym];
    }
    if (!basePx) {
      for (const r of useRows) {
        const px = isBench ? r.benchmarks[sym] : r.tickers[sym];
        if (px) { basePx = px; break; }
      }
    }
    return useRows.map(r => {
      const px = isBench ? r.benchmarks[sym] : r.tickers[sym];
      return (basePx && px) ? +((px / basePx - 1.0) * 100.0).toFixed(4) : null;
    });
  }

  const spArr = seriesRet("^GSPC");
  const spEnd = [...spArr].reverse().find(x => x !== null) ?? 0;
  const netCF = +useRows.reduce((acc, r) => acc + r.net_cash_flow, 0).toFixed(2);
  const note = (sinceInception && ["YTD","1Y","5Y"].includes(tf)) ? ("ตั้งแต่เริ่มลงทุน (" + inc + ")") : "";

  return {
    isIntraday: false,
    note,
    labels: useRows.map(r => r.date),
    values: useRows.map(r => r.value),
    costs: useRows.map(r => r.cost_basis),
    twr,
    dd,
    twrEnd: twr[twr.length - 1],
    spEnd,
    maxDD: Math.min(...dd),
    curDD: dd[dd.length - 1],
    netCF,
    getSeries: seriesRet
  };
}

function renderStatic() {
  const s = PAYLOAD.summary;
  document.getElementById("metaLine").textContent =
    `อัปเดตล่าสุด: ${s.updated_at_ict} · ตั้งแต่วันแรก ${s.inception_date}`;

  if (PAYLOAD.warnings && PAYLOAD.warnings.length) {
    const wb = document.getElementById("warnBox");
    wb.style.display = "block";
    wb.innerHTML = "⚠️ " + PAYLOAD.warnings.join("<br>⚠️ ");
  }

  const tbody = document.getElementById("posBody");
  tbody.innerHTML = s.positions.map(p => `
    <tr>
      <td><strong>${p.ticker}</strong></td>
      <td>${p.shares.toFixed(6)}</td>
      <td>${fmtUsd(p.avg_cost)}</td>
      <td>${fmtUsd(p.price)}</td>
      <td>${fmtUsd(p.market_value)}</td>
      <td>${fmtUsd(p.cost_basis)}</td>
      <td>${p.weight_pct.toFixed(2)}%</td>
      <td class="${cls(p.pnl)}">${fmtUsd(p.pnl)} (${fmtPct(p.pnl_pct)})</td>
    </tr>
  `).join("");

  const chips = document.getElementById("chipsBar");
  const list = [
    ["^GSPC", "S&P 500"],
    ["^NDX", "Nasdaq-100"],
    ...s.positions.map(p => [p.ticker, p.ticker])
  ];
  chips.innerHTML = list.map(([k, label]) =>
    `<span class="chip ${activeSeries.has(k) ? "on" : ""}" data-sym="${k}">${label}</span>`
  ).join("");
  chips.querySelectorAll(".chip").forEach(el => {
    el.onclick = () => {
      const sym = el.dataset.sym;
      if (activeSeries.has(sym)) activeSeries.delete(sym); else activeSeries.add(sym);
      el.classList.toggle("on");
      renderCharts();
    };
  });
}

function renderCharts() {
  const s = PAYLOAD.summary;
  const sl = getSlice(currentTF);
  const badge = document.getElementById("periodBadge");
  badge.textContent = sl.note || currentTF;

  const msg = document.getElementById("chartMsg");
  const mainCanvas = document.getElementById("mainChart");
  if (sl.error) {
    msg.style.display = "block";
    msg.textContent = "⚠️ " + sl.error;
    mainCanvas.style.display = "none";
    if (mainChart) mainChart.destroy();
    if (ddChart) ddChart.destroy();
    return;
  }
  msg.style.display = "none";
  mainCanvas.style.display = "block";

  const excess = +(sl.twrEnd - sl.spEnd).toFixed(2);
  document.getElementById("kpiGrid").innerHTML = `
    <div class="card"><div class="k">มูลค่าพอร์ตปัจจุบัน</div><div class="v">${fmtUsd(s.current_value)}</div><div class="s">ต้นทุนหุ้นที่ถือ: ${fmtUsd(s.active_cost_basis)}</div></div>
    <div class="card"><div class="k">Unrealized P/L</div><div class="v ${cls(s.unrealized_pnl)}">${fmtUsd(s.unrealized_pnl)}</div><div class="s ${cls(s.unrealized_pnl_pct)}">${fmtPct(s.unrealized_pnl_pct)} (เฉพาะที่ถืออยู่)</div></div>
    <div class="card"><div class="k">Realized / Total P/L</div><div class="v ${cls(s.total_pnl)}">${fmtUsd(s.total_pnl)}</div><div class="s">Realized ปิดจบแล้ว: ${fmtUsd(s.realized_pnl)}</div></div>
    <div class="card"><div class="k">Portfolio TWR (${currentTF})</div><div class="v ${cls(sl.twrEnd)}">${fmtPct(sl.twrEnd)}</div><div class="s">S&P 500: ${fmtPct(sl.spEnd)}</div></div>
    <div class="card"><div class="k">Excess Return vs S&P 500</div><div class="v ${cls(excess)}">${fmtPct(excess)}</div><div class="s">Net Cash Flow ช่วงนี้: ${fmtUsd(sl.netCF)}</div></div>
    <div class="card"><div class="k">Max Drawdown (${currentTF})</div><div class="v neg">${sl.maxDD.toFixed(2)}%</div><div class="s">ปัจจุบัน: ${sl.curDD.toFixed(2)}%</div></div>
  `;

  document.getElementById("chipsBar").style.display = currentMode === "twr" ? "flex" : "none";

  const datasets = currentMode === "value"
    ? [
        { label: "Portfolio Value ($)", data: sl.values, borderColor: "#38bdf8", backgroundColor: "rgba(56,189,248,0.1)", fill: true, borderWidth: 2, pointRadius: 0 },
        { label: "Active Cost Basis ($)", data: sl.costs, borderColor: "#94a3b8", borderDash: [5,5], borderWidth: 1.5, pointRadius: 0 }
      ]
    : [
        { label: "Portfolio TWR (%)", data: sl.twr, borderColor: "#38bdf8", borderWidth: 2.3, pointRadius: 0 },
        ...[...activeSeries].map(sym => ({
          label: PAYLOAD.benchmarks_meta[sym] || sym,
          data: sl.getSeries(sym),
          borderColor: PALETTE[sym] || "#94a3b8",
          borderWidth: sym.startsWith("^") ? 1.6 : 1.3,
          borderDash: sym.startsWith("^") ? [] : [4,3],
          pointRadius: 0,
          spanGaps: true
        }))
      ];

  if (mainChart) mainChart.destroy();
  mainChart = new Chart(mainCanvas, {
    type: "line",
    data: { labels: sl.labels, datasets },
    options: {
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { labels: { color: "#e2e8f0" } } },
      scales: {
        x: { ticks: { color: "#94a3b8", maxTicksLimit: 8 }, grid: { color: "#1e293b" } },
        y: { ticks: { color: "#94a3b8", callback: v => currentMode === "value" ? "$" + v : v + "%" }, grid: { color: "#1e293b" } }
      }
    }
  });

  if (ddChart) ddChart.destroy();
  ddChart = new Chart(document.getElementById("ddChart"), {
    type: "line",
    data: {
      labels: sl.labels,
      datasets: [{ label: "Drawdown (%)", data: sl.dd, borderColor: "#f43f5e", backgroundColor: "rgba(244,63,94,0.2)", fill: true, borderWidth: 1.6, pointRadius: 0 }]
    },
    options: {
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: "#94a3b8", maxTicksLimit: 8 }, grid: { color: "#1e293b" } },
        y: { ticks: { color: "#94a3b8", callback: v => v + "%" }, grid: { color: "#1e293b" } }
      }
    }
  });
}

document.querySelectorAll("#tfBtns button").forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll("#tfBtns button").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    currentTF = btn.dataset.tf;
    renderCharts();
  };
});

document.querySelectorAll("#modeBtns button").forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll("#modeBtns button").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    currentMode = btn.dataset.mode;
    renderCharts();
  };
});

renderStatic();
renderCharts();
</script>
</body>
</html>
"""


def generate_html_dashboard(
    payload: Dict[str, Any],
    output_path: Path | str = "docs/portfolio_dashboard.html",
) -> Path:
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    html = _HTML_TEMPLATE.replace("__PAYLOAD_JSON__", json.dumps(payload, ensure_ascii=False))
    out.write_text(html, encoding="utf-8")
    return out
