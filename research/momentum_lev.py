import sys, json
sys.path.insert(0, ".")
from bot import momentum as MO
from research.momentum_multi import load_us, stats
from research.ibex.load import yahoo_daily
vx = yahoo_daily("/tmp/ibex/daily_VIX.csv")["Close"]
vix = {str(k)[:10]: float(v) for k, v in vx.items()}
days = load_us("/tmp/rdata/bars6y.json.gz")
for L in map(float, sys.argv[1:]):
    MO.LEV = L
    summ, trades, *_ = MO.replay(days, vix, capital=1000.0)
    st = stats(summ, trades)
    S = [s for s in summ if s["date"] >= "2021-01"]
    st["peor_dia"] = round(min(s["ret_pct"] for s in S), 1)
    st["liquidaciones"] = sum(1 for t in trades if t["date"] >= "2021" and "margen" in str(t.get("reason", "")))
    print(L, json.dumps(st, ensure_ascii=False), flush=True)
