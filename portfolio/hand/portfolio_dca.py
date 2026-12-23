"""Monthly DCA: 100% QQQ vs QQQ/TLT/GLD 60/30/10 (no rebalance) vs 60/30/10 with annual rebalance.
1000 USD on the first trading day of each month, adjusted closes (yfinance), fractional shares, no fees/taxes."""
import os, sys, numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = HERE
px = pd.read_csv(os.path.join(HERE, "../../data/portfolio_prices_adj.csv"), index_col=0, parse_dates=True)[["QQQ","TLT","GLD"]].dropna()
AMT = 1000.0
STRATS = {"100% QQQ": ({"QQQ":1.0}, False),
          "60/30/10 不再平衡": ({"QQQ":.6,"TLT":.3,"GLD":.1}, False),
          "60/30/10 每年再平衡": ({"QQQ":.6,"TLT":.3,"GLD":.1}, True)}

def run(p, w, rebal):
    days = p.index
    buy = set(pd.Series(days, index=days).groupby([days.year, days.month]).first())
    sh = {k:0.0 for k in p.columns}; inv = 0.0; nav = 1.0; units = 0.0
    rows = []; last_year = None; prev_val = 0.0
    for d in days:
        row = p.loc[d]
        val = sum(sh[k]*row[k] for k in sh)
        # time-weighted NAV: return on holdings before today's flow
        if prev_val > 0: nav *= val/prev_val
        flow = 0.0
        if rebal and last_year is not None and d.year != last_year and val > 0:
            for k in sh: sh[k] = val*w.get(k,0)/row[k]
        last_year = d.year
        if d in buy:
            for k,f in w.items(): sh[k] += AMT*f/row[k]
            inv += AMT; flow = AMT
        val = sum(sh[k]*row[k] for k in sh)
        prev_val = val
        rows.append((d, val, inv, nav, flow))
    return pd.DataFrame(rows, columns=["date","value","invested","nav","flow"]).set_index("date")

def irr(df):
    cf = df["flow"][df["flow"]>0]; t_end = df.index[-1]
    yrs = np.array([(t_end-d).days/365.25 for d in cf.index]); fv = df["value"].iloc[-1]
    lo, hi = -0.99, 1.0
    for _ in range(200):
        r = (lo+hi)/2; s = (cf.values*(1+r)**yrs).sum()
        lo, hi = (r, hi) if s < fv else (lo, r)
    return r

def dd(s): return (s/s.cummax()-1).min()
def win_dd(df, a, b):
    s = df["nav"]; pk = s[:b].cummax(); x = (s[a:b]/pk[a:b]-1).min(); return x
def acct_dd(df, a, b):
    v = df["value"]; return (v[a:b]/v[:b].cummax()[a:b]-1).min()

def summarize(p, label):
    out = {}
    for name,(w,rb) in STRATS.items():
        df = run(p, w, rb)
        yr = df["nav"].resample("YE").last(); yr = yr.pct_change().fillna(yr.iloc[0]/1-1)
        r = {"期末市值": df["value"].iloc[-1], "投入": df["invested"].iloc[-1],
             "倍数": df["value"].iloc[-1]/df["invested"].iloc[-1], "IRR": irr(df),
             "最大回撤(净值)": dd(df["nav"]), "最大回撤(账户)": dd(df["value"]),
             "最差年份": f"{yr.idxmin().year} {yr.min():.1%}"}
        if p.index[0] <= pd.Timestamp("2008-01-01") <= p.index[-1]:
            r["2008危机回撤(净值)"] = win_dd(df,"2007-10-01","2009-06-30"); r["2008危机回撤(账户)"] = acct_dd(df,"2007-10-01","2009-06-30")
        if p.index[-1] >= pd.Timestamp("2022-12-31") and p.index[0] <= pd.Timestamp("2021-12-31"):
            r["2022回撤(净值)"] = win_dd(df,"2021-11-01","2022-12-31"); r["2022回撤(账户)"] = acct_dd(df,"2021-11-01","2022-12-31")
        out[name] = (r, df)
    return out

if __name__ == "__main__":
    full = summarize(px, "full")
    tab = pd.DataFrame({k:v[0] for k,v in full.items()})
    print(f"Window {px.index[0].date()} .. {px.index[-1].date()}"); print(tab.to_string())
    tab.to_csv(f"{BASE}/output/summary_full.csv")
    segs = [("2005-01-01","2012-12-31"),("2013-01-01","2020-12-31"),("2021-01-01","2026-12-31")]
    seg_rows = []
    for a,b in segs:
        s = summarize(px[a:b], f"{a}")
        for k,(r,_) in s.items():
            seg_rows.append({"段": f"{a[:4]}-{b[:4]}", "策略": k, "倍数": r["倍数"], "IRR": r["IRR"],
                             "最大回撤(净值)": r["最大回撤(净值)"], "最大回撤(账户)": r["最大回撤(账户)"], "最差年份": r["最差年份"]})
    seg = pd.DataFrame(seg_rows); print(seg.to_string()); seg.to_csv(f"{BASE}/output/summary_segments.csv", index=False)

    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC","WenQuanYi Zen Hei","DejaVu Sans"]
    fig,(a1,a2) = plt.subplots(2,1,figsize=(11,8),sharex=True,gridspec_kw={"height_ratios":[2,1]})
    colors = {"100% QQQ":"#2a6fdb","60/30/10 不再平衡":"#e07b39","60/30/10 每年再平衡":"#2e9e5b"}
    for k,(r,df) in full.items():
        a1.plot(df.index, df["value"]/1000, label={"100% QQQ":"100% QQQ","60/30/10 不再平衡":"60/30/10 no rebalance","60/30/10 每年再平衡":"60/30/10 annual rebalance"}[k], color=colors[k], lw=1.4)
        a2.plot(df.index, (df["nav"]/df["nav"].cummax()-1)*100, color=colors[k], lw=1.1)
    a1.plot(df.index, df["invested"]/1000, label="Invested", color="gray", ls="--", lw=1)
    a1.set_ylabel("Value (k USD)"); a1.legend(); a1.grid(alpha=.3)
    a1.set_title("Monthly DCA 1000 USD: QQQ vs QQQ/TLT/GLD 60/30/10")
    a2.set_ylabel("Drawdown % (time-weighted)"); a2.grid(alpha=.3)
    plt.tight_layout(); plt.savefig(f"{BASE}/output/portfolio_dca.png", dpi=130)
