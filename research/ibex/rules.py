"""Reglas clásicas sobre el IBEX (una operación al día): ruptura del rango de apertura, cierre del gap,
reacción a la apertura de EE. UU. Spread 5 puntos, 1.000 €/día."""
import sys
import numpy as np
import pandas as pd
from research.ibex.load import dk, MAD
from research.ibex.wf import stats_daily

HALF = 2.5


def run(lev=3):
    esp = dk("/tmp/ibex/dk/espidxeur_m5.csv").tz_convert(MAD)
    usa = dk("/tmp/ibex/dk/usa500idxusd_m5.csv").tz_convert(MAD)["close"]
    dd = pd.read_pickle("/tmp/ibex/daily_0900.pkl")
    t = esp.index.strftime("%H:%M")
    sess = esp[(t >= "09:00") & (t <= "17:25")]
    out = {k: {} for k in ("orb30", "orb30_mitad", "gap_cierre", "gap_sigue", "eeuu_1545", "eeuu_1545_contra")}

    def trade(bars, side, entry_i, stop=None, target=None):
        e = bars["close"].iloc[entry_i] + side * HALF
        for j in range(entry_i + 1, len(bars)):
            h, l = bars["high"].iloc[j], bars["low"].iloc[j]
            if stop is not None and ((l <= stop) if side > 0 else (h >= stop)):
                return side * (stop - side * HALF - e) / e
            if target is not None and ((h >= target) if side > 0 else (l <= target)):
                return side * (target - side * HALF - e) / e
        x = bars["close"].iloc[-1]
        return side * (x - side * HALF - e) / e

    for d, g in sess.groupby(sess.index.date):
        if d not in dd.index or len(g) < 95:
            continue
        hm = g.index.strftime("%H:%M")
        orh, orl = g["high"].iloc[:6].max(), g["low"].iloc[:6].min()
        r1 = r2 = 0.0
        for j in range(6, len(g) - 3):
            c = g["close"].iloc[j]
            if c > orh or c < orl:
                s = 1 if c > orh else -1
                r1 = trade(g, s, j, stop=orl if s > 0 else orh)
                r2 = trade(g, s, j, stop=(orh + orl) / 2)
                break
        out["orb30"][d] = r1; out["orb30_mitad"][d] = r2
        pc = dd.loc[d, "pc"]; gap = dd.loc[d, "gap"]
        if abs(gap) >= 0.3:
            s = -1 if gap > 0 else 1
            o = g["close"].iloc[0]
            out["gap_cierre"][d] = trade(g, s, 0, stop=o - s * abs(o - pc), target=pc)
            out["gap_sigue"][d] = trade(g, -s, 0, stop=o + s * abs(o - pc) * 0.5)
        else:
            out["gap_cierre"][d] = 0.0; out["gap_sigue"][d] = 0.0
        i1545 = np.where(hm == "15:40")[0]
        if len(i1545):
            j = i1545[0]
            u0 = usa.asof(g.index[j] - pd.Timedelta(minutes=10)); u1 = usa.asof(g.index[j] + pd.Timedelta(minutes=5))
            s = 1 if u1 > u0 else -1
            out["eeuu_1545"][d] = trade(g, s, j)
            out["eeuu_1545_contra"][d] = trade(g, -s, j)
    for k, v in out.items():
        ser = pd.Series(v)
        for lab, a, b in (("desarrollo", "2019-01-01", "2024-01-01"), ("prueba", "2024-01-01", "2099-01-01")):
            s = ser[(ser.index >= pd.Timestamp(a).date()) & (ser.index < pd.Timestamp(b).date())]
            act = s[s != 0]
            st = stats_daily(1000 * lev * s.values)
            print(f"{k:18} {lab:10} {st['total']:>8}€ sharpe {st['sharpe']:>5} ops {len(act):4} gan {100 * (act > 0).mean():.1f}%")


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 3)
