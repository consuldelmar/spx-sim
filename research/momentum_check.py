"""Comprueba que bot/momentum.py reproduce research/noise_meta.py con los mismos datos."""
import gzip, json, sys, time
import numpy as np, pandas as pd
sys.path.insert(0, ".")
from bot import momentum as MO
from bot.data import et_date, rth
from research.ibex.load import yahoo_daily

raw = json.load(gzip.open("/tmp/rdata/bars6y.json.gz", "rt"))
bars = [{"t": b[0], "o": b[1], "h": b[2], "l": b[3], "c": b[4], "v": b[5]} for b in raw["bars"]]
by = {}
for b in bars:
    by.setdefault(et_date(b["t"]), []).append(b)
days = [(d, by[d]) for d in sorted(by)]
vx = yahoo_daily("/tmp/ibex/daily_VIX.csv")["Close"]
vix = {str(k): float(v) for k, v in vx.items()}
t0 = time.time()
summ, trades, rows, prof, final = MO.replay(days, vix, capital=1000.0)
print("seg", round(time.time() - t0), "rupturas", len(rows), "ganadoras base", round(100 * np.mean([r[1] > 0 for r in rows]), 1), "%")
S = pd.DataFrame(summ); S["date"] = pd.to_datetime(S["date"])
print("tomadas", len(trades), "capital final", round(S.end_eur.iloc[-1]), "€")
for a, b in (("2021-01-01", "2024-01-01"), ("2024-01-01", "2099-01-01")):
    s = S[(S.date >= a) & (S.date < b)]
    tr = [t for t in trades if a <= t["date"] < b]
    # sin interés compuesto, 3x y 1.000 €: suma de rendimientos de las operaciones tomadas
    nc = sum(t["ret_pct"] for t in tr) / 100 / MO.LEV * 3 * 1000
    print(f"{a[:4]}–{b[:4]}: ops {len(tr)} gan {100*np.mean([t['pnl_eur']>0 for t in tr]):.1f}%  sin compuesto 3x {nc:.1f} €   compuesto 5x: {s.start_eur.iloc[0]:.0f} → {s.end_eur.iloc[-1]:.0f} €")
print("por año (compuesto 5x, fin de año):", S.groupby(S.date.dt.year).end_eur.last().round().to_dict())
