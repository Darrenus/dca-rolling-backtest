"""Download the adjusted closes and the T-bill yield used by portfolio/ into data/portfolio_prices_adj.csv (data/ is not committed).
Usage: python portfolio/fetch_prices.py"""
import os, hashlib, yfinance as yf
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out = os.path.join(ROOT, "data", "portfolio_prices_adj.csv")
os.makedirs(os.path.dirname(out), exist_ok=True)
df = yf.download(["QQQ", "TLT", "GLD", "IEF"], start="2004-01-01", end="2026-12-22", auto_adjust=True, progress=False)["Close"]
df = df[["QQQ", "TLT", "GLD", "IEF"]].loc["2004-11-18":].dropna()
df.to_csv(out)
print(out, len(df), "rows, sha256", hashlib.sha256(open(out, "rb").read()).hexdigest())
rf = yf.download("^IRX", start="2004-01-01", end="2026-12-22", progress=False, auto_adjust=False)["Close"]
rf.columns = ["IRX"]; rf = rf.loc["2004-11-01":].dropna()
out2 = os.path.join(ROOT, "data", "tbill_irx.csv"); rf.to_csv(out2)
print(out2, len(rf), "rows, sha256", hashlib.sha256(open(out2, "rb").read()).hexdigest())
