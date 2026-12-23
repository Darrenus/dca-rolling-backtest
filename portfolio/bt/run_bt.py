"""Engine layer: fixed code. Reads strategy.yaml, runs bt, writes metrics. Usage: python run_bt.py [outdir]"""
import sys, os, yaml, numpy as np, pandas as pd, bt
HERE = os.path.dirname(os.path.abspath(__file__))
cfg = yaml.safe_load(open(os.path.join(HERE, "strategy.yaml")))
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
OUT = ARGS[0] if ARGS else os.path.join(HERE, "output")
COSTS = None if "--no-costs" in sys.argv else cfg.get("costs")
WHT = float(next((a.split("=")[1] for a in sys.argv[1:] if a.startswith("--wht=")), cfg.get("withholding", {}).get("rate", 0.0)))
# Tickers whose distributions are treated as exempt (e.g. 100% qualified interest income): --exempt=IEF
EXEMPT = [t for a in sys.argv[1:] if a.startswith("--exempt=") for t in a.split("=")[1].split(",") if t]

def commission(q, p):
    """IBKR-style fixed pricing per order + slippage, applied to every buy and sell (incl. monthly DCA buys)."""
    v = abs(q) * p
    if v == 0 or COSTS is None: return 0.0
    c = min(max(COSTS["min_per_order"], COSTS["per_share"] * abs(q)), COSTS["max_pct_of_value"] * v)
    return c + COSTS["slippage_pct"] * v
os.makedirs(OUT, exist_ok=True)
px = pd.read_csv(os.path.join(HERE, cfg["data"]), index_col=0, parse_dates=True).dropna()
AMT = float(cfg["contribution"])

# Dividend withholding: adjusted closes assume 100% of each dividend is reinvested. With withholding rate WHT,
# only (1-WHT) of it is, so on each ex-date the daily return is cut by WHT * dividend / previous raw close.
DIVY = None
if WHT > 0:
    w = cfg["withholding"]
    raw = pd.read_csv(os.path.join(HERE, w["close_raw"]), index_col=0, parse_dates=True)
    div = pd.read_csv(os.path.join(HERE, w["dividends"]), index_col=0, parse_dates=True)
    DIVY = (div / raw.shift(1)).reindex(px.index).fillna(0.0)[px.columns]
    for t in EXEMPT: DIVY[t] = 0.0
    r = px.pct_change().fillna(0.0) - WHT * DIVY
    px = px.iloc[0] * (1 + r).cumprod()

class Target:
    """Current target weights. Fixed weights from the config, or inverse volatility
    (risk parity) over the trailing `lookback` trading days, recomputed at each yearly rebalance."""
    def __init__(self, s):
        self.tickers = list(s["weights"]) if isinstance(s["weights"], dict) else list(s["tickers"])
        self.mode = s["weights"] if isinstance(s["weights"], str) else "fixed"
        self.fixed = s["weights"] if isinstance(s["weights"], dict) else None
        self.lookback = int(s.get("lookback", 252)); self.min_obs = int(s.get("min_obs", 60))
        self.w = None; self.log = []
        self.n_rebal = 0; self.sold = 0.0
    def refresh(self, now):
        if self.mode == "fixed": self.w = dict(self.fixed); return
        hist = px.loc[:now, self.tickers].iloc[:-1].tail(self.lookback)   # strictly before today
        rets = hist.pct_change().dropna()
        if self.mode == "equal" or len(rets) < self.min_obs:
            self.w = {k: 1 / len(self.tickers) for k in self.tickers}
        elif self.mode == "inv_vol":
            iv = 1 / rets.std(); iv = iv / iv.sum(); self.w = {k: float(iv[k]) for k in self.tickers}
        else: raise ValueError(self.mode)
        self.log.append((now, dict(self.w)))

class MonthlyContribution(bt.Algo):
    """bt allocates by weights, not cash flows: inject AMT as an external flow (adjust(flow=True)
    keeps the time-weighted price index clean), then buy each ETF with its share of the new cash."""
    def __init__(self, tg, cashflow=False): super().__init__(); self.tg = tg; self.month = None; self.cashflow = cashflow
    def __call__(self, t):
        m = (t.now.year, t.now.month)
        if m == self.month: return True
        self.month = m
        if self.tg.w is None: self.tg.refresh(t.now)
        if self.cashflow:   # never sell: send new cash to the assets furthest below target
            cur = {k: (t.children[k].value if k in t.children else 0.0) for k in self.tg.w}
            V = sum(cur.values()) + AMT
            gap = {k: max(self.tg.w[k] * V - cur[k], 0.0) for k in self.tg.w}; S = sum(gap.values())
            buy = {k: AMT * gap[k] / S for k in gap} if S >= AMT else {k: gap[k] + (AMT - S) * self.tg.w[k] for k in gap}
        else:
            buy = {k: AMT * f for k, f in self.tg.w.items()}
        t.adjust(AMT, flow=True)
        for k, a in buy.items():
            if a > 0: t.allocate(a, child=k)
        return True

def do_rebalance(t, tg):
    V = t.value
    tg.sold += sum(max(t.children[k].value - f * V, 0.0) for k, f in tg.w.items() if k in t.children)
    tg.n_rebal += 1
    for k, f in tg.w.items(): t.rebalance(f, child=k)

class ThresholdRebalance(bt.Algo):
    """Checked on the first trading day of each month, before new cash: rebalance all to target
    if any asset is more than `band` (e.g. 0.05 = 5 percentage points) away from its target."""
    def __init__(self, tg, band): super().__init__(); self.tg = tg; self.band = band; self.month = None
    def __call__(self, t):
        m = (t.now.year, t.now.month)
        if m == self.month: return True
        self.month = m
        if self.tg.w is None or t.value <= 0: return True
        if max(abs(t.children[k].value / t.value - f) for k, f in self.tg.w.items() if k in t.children) > self.band:
            do_rebalance(t, self.tg)
        return True

class YearlyRebalance(bt.Algo):
    """First trading day of each new year (not the first year): refresh targets, reset holdings to them."""
    def __init__(self, tg): super().__init__(); self.tg = tg; self.year = None
    def __call__(self, t):
        y = t.now.year
        if self.year is not None and y != self.year and t.value > 0:
            self.tg.refresh(t.now)
            do_rebalance(t, self.tg)
        self.year = y
        return True

TARGETS = {}
def run(p):
    tests = []
    for s in cfg["strategies"]:
        tg = Target(s); TARGETS[s["name"]] = tg
        rb = s["rebalance"]
        if rb == "yearly": algos = [YearlyRebalance(tg), MonthlyContribution(tg)]
        elif rb == "threshold": algos = [ThresholdRebalance(tg, float(s["band"])), MonthlyContribution(tg)]
        elif rb == "cashflow": algos = [MonthlyContribution(tg, cashflow=True)]
        elif rb == "none": algos = [MonthlyContribution(tg)]
        else: raise ValueError(rb)
        tests.append(bt.Backtest(bt.Strategy(s["name"], algos), p[tg.tickers].copy(),
                                 initial_capital=0.0, integer_positions=False, commissions=commission))
    res = bt.run(*tests)
    out = {}
    for s in cfg["strategies"]:
        st = res.backtests[s["name"]].strategy
        TARGETS[s["name"]] = st.stack.algos[-1].tg   # bt deep-copies strategies; keep the copy that ran
        val = st.values; nav = st.prices
        months = pd.Series(val.index, index=val.index).groupby([val.index.year, val.index.month]).first()
        flows = pd.Series(AMT, index=pd.DatetimeIndex(months.values))
        drift = np.nan
        if tg_mode(s) == "fixed":
            W = res.get_security_weights(s["name"])[list(s["weights"])]
            W = W[W.sum(axis=1) > 0.99]
            drift = (W - pd.Series(s["weights"])).abs().max(axis=1).mean()
        tg = TARGETS[s["name"]]
        wht_usd = 0.0
        if DIVY is not None:
            for k in st.children:
                v = st.children[k].values.reindex(val.index).fillna(0.0)   # holding value; tax = prior value x WHT x div yield
                wht_usd += float((v.shift(1).fillna(0.0) * WHT * DIVY[k].reindex(val.index).fillna(0.0)).sum())
        out[s["name"]] = (val, nav, flows, {"rebalances": tg.n_rebal, "sold_usd": tg.sold, "avg_max_drift": drift,
                                            "fees_usd": float(st.fees.sum()), "withholding_usd": wht_usd})
    return out

def tg_mode(s): return "fixed" if isinstance(s["weights"], dict) else s["weights"]

def irr(val, flows):
    t = val.index[-1]; yrs = np.array([(t - d).days / 365.25 for d in flows.index]); fv = val.iloc[-1]
    lo, hi = -0.99, 1.0
    for _ in range(200):
        r = (lo + hi) / 2; lo, hi = (r, hi) if (flows.values * (1 + r) ** yrs).sum() < fv else (lo, r)
    return r
dd = lambda s: (s / s.cummax() - 1).min()
RF = pd.read_csv(os.path.join(HERE, cfg["risk_free"]), index_col=0, parse_dates=True)["IRX"] / 100 / 252   # 13-week T-bill (^IRX), daily
def sharpe(nav):
    r = nav.pct_change().dropna(); ex = r - RF.reindex(r.index).ffill().bfill()
    return ex.mean() / ex.std() * np.sqrt(252)
win = lambda s, a, b: (s[a:b] / s[:b].cummax()[a:b] - 1).min()

def metrics(p):
    rows = {}
    for name, (val, nav, flows, extra) in run(p).items():
        yr = nav.resample("YE").last(); yr = pd.concat([pd.Series([nav.iloc[0]], index=[nav.index[0]]), yr]).pct_change().dropna()
        r = {"final": val.iloc[-1], "invested": flows.sum(), "multiple": val.iloc[-1] / flows.sum(), "irr": irr(val, flows),
             "sharpe": sharpe(nav), "maxdd_nav": dd(nav), "maxdd_acct": dd(val), "worst_year": f"{yr.idxmin().year} {yr.min():.4f}"}
        if p.index[0] < pd.Timestamp("2007-10-01"):
            r["dd2008_nav"] = win(nav, "2007-10-01", "2009-06-30")
        if p.index[0] < pd.Timestamp("2021-11-01") and p.index[-1] > pd.Timestamp("2022-12-31"):
            r["dd2022_nav"] = win(nav, "2021-11-01", "2022-12-31")
        r.update(extra); r["sold_pct_of_invested"] = extra["sold_usd"] / flows.sum()
        rows[name] = r
    return pd.DataFrame(rows)

p = px.loc[str(cfg["start"]):str(cfg["end"])]
full = metrics(p); full.to_csv(os.path.join(OUT, "bt_full.csv"), float_format="%.6f")
wl = [{"strategy": n, "date": d.date(), **w} for n, tg in TARGETS.items() if tg.mode != "fixed" for d, w in tg.log]
if wl: pd.DataFrame(wl).to_csv(os.path.join(OUT, "bt_weights.csv"), index=False, float_format="%.6f")
segs = []
for a, b in cfg["segments"]:
    m = metrics(px.loc[str(a):str(b)]).T; m.insert(0, "segment", f"{str(a)[:4]}-{str(b)[:4]}"); segs.append(m)
pd.concat(segs).to_csv(os.path.join(OUT, "bt_segments.csv"), float_format="%.6f")
print(full.to_string()); print(pd.concat(segs).to_string())
