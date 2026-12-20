# config.py

PORTFOLIO_STOCKS = ["NVDA", "GOOGL", "TSM", "AMZN", "META"]
WATCHLIST_STOCKS = ["AAPL"]

WATCHLIST_TARGETS = {
    "AAPL": [312, 302, 292],
}

# ดัชนีอ้างอิงสำหรับเทียบ Alpha vs Beta ของพอร์ต Tech/AI
BENCHMARKS = {
    "^GSPC": "S&P 500",
    "^NDX": "Nasdaq 100",
    "^SOX": "SOX (Semis)",
}

# ชื่อเต็มช่วยให้ Tavily ค้นข่าวแม่นขึ้น ไม่สับสน Ticker
TICKER_NAMES = {
    "NVDA": "Nvidia NVDA",
    "GOOGL": "Alphabet Google GOOGL",
    "TSM": "TSMC Taiwan Semiconductor TSM",
    "AMZN": "Amazon AMZN",
    "META": "Meta Platforms META",
    "AAPL": "Apple AAPL",
}
