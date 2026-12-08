"""Añade a docs/data/mom_backtest.json la simulación histórica con apalancamiento según volatilidad.

Uso: python3 -m research.mom_backtest_vol bars_iex.json.gz VIX.csv
Mismo motor y datos que el calentamiento en vivo (IEX desde 2020-07); solo cambia el apalancamiento del día.
"""
import json
import sys

from bot import momentum as MO
from research.momentum_factors import cboe
from research.momentum_multi import load_us

PATH = "docs/data/mom_backtest.json"
days = load_us(sys.argv[1])
vix = cboe(sys.argv[2])
MO.VOL_FROM = "2000-01-01"
summ, trades, *_ = MO.replay(days, vix, capital=MO.START_CAPITAL)
bt = json.load(open(PATH))
years = {}
for x in summ:
    y = x["date"][:4]
    years.setdefault(y, {"start": x["start_eur"], "days": 0, "ops": 0, "wins": 0})
    years[y]["end"] = x["end_eur"]; years[y]["days"] += 1
    years[y]["ops"] += x["n_trades"]; years[y]["wins"] += x["wins"]
bt["vol"] = {"days": [[x["date"], round(x["end_eur"], 2), round(x["lev"], 2)] for x in summ], "years": years,
             "vol_k": MO.VOL_K, "lev_max": MO.LEV}
json.dump(bt, open(PATH, "w"), ensure_ascii=False)
print("1.000 € →", round(summ[-1]["end_eur"]), "€ ·", summ[0]["date"], "a", summ[-1]["date"],
      "· fijo:", bt["days"][-1][1], "€")
