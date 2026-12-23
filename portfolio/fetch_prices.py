"""Download the adjusted closes used by portfolio/ into data/portfolio_prices_adj.csv (data/ is not committed).
Usage: python portfolio/fetch_prices.py"""
import os, hashlib, yfinance as yf
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out = os.path.join(ROOT, "data", "portfolio_prices_adj.csv")
os.makedirs(os.path.dirname(out), exist_ok=True)
df = yf.download(["QQQ", "TLT", "GLD", "IEF"], start="2004-01-01", end="2026-12-22", auto_adjust=True, progress=False)["Close"]
df = df[["QQQ", "TLT", "GLD", "IEF"]].loc["2004-11-18":].dropna()
df.to_csv(out)
print(out, len(df), "rows, sha256", hashlib.sha256(open(out, "rb").read()).hexdigest())
