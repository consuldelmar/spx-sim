"""Conjunto intradía del IBEX (velas de 5 min): patrones + mercados cruzados + contexto previo a la apertura."""
import sys, time
import numpy as np
import pandas as pd

from bot import patterns as PT
from research.ibex.load import dk, MAD
from research.ibex.daily import FEATS as DFEATS

D = "/tmp/ibex/"
CROSS = ["dax_r1", "dax_r3", "dax_r6", "dax_r12", "ibex_vs_dax_dia", "ibex_vs_dax_6",
         "us_r1", "us_r3", "us_r6", "us_r12", "us_abierto", "us_desde_1530"]


def build(daily_pkl, K=1.5, H=12):
    PT.ROUND_STEP = 100
    esp = dk(D + "dk/espidxeur_m5.csv").tz_convert(MAD)
    deu = dk(D + "dk/deuidxeur_m5.csv").tz_convert(MAD)["close"]
    usa = dk(D + "dk/usa500idxusd_m5.csv").tz_convert(MAD)["close"]
    dd = pd.read_pickle(daily_pkl)
    t = esp.index.strftime("%H:%M")
    sess = esp[(t >= "09:00") & (t <= "17:25")]
    bars_all = [{"t": int(ts.timestamp()), "o": r.open, "h": r.high, "l": r.low, "c": r.close, "v": r.volume}
                for ts, r in zip(sess.index, sess.itertuples())]
    dates = np.array([ts.date() for ts in sess.index])
    deu_a = deu.reindex(sess.index).ffill().values
    usa_a = usa.reindex(sess.index).ffill().values
    # serie completa (con fuera de sesión) para retornos de EE. UU. que dependen de horas previas
    days = sorted(set(dates))
    first = {d: i for i, d in reversed(list(enumerate(dates)))}
    X, Y, M, kept = [], [], [], []
    daily_bars = []
    for di, d in enumerate(days):
        idx = np.where(dates == d)[0]
        day = [bars_all[i] for i in idx]
        if d in dd.index and len(day) >= 95 and idx[0] >= PT.CONTEXT and len(daily_bars) >= 21:
            open_t = int(pd.Timestamp(f"{d} 09:00", tz=MAD).timestamp())
            close_t = int(pd.Timestamp(f"{d} 17:30", tz=MAD).timestamp())
            feats = PT.day_features(bars_all[idx[0] - PT.CONTEXT:idx[0]], day, daily_bars, open_t, close_t)
            drow = np.nan_to_num(dd.loc[d, DFEATS].values.astype(float))
            us_1530 = None
            for j, (x, atr) in enumerate(feats):
                i = idx[j]
                b = day[j]
                c = b["c"]
                def rr(arr, k):
                    a0 = arr[i - k]
                    return (arr[i] / a0 - 1) if a0 and a0 == a0 else 0.0
                ap = atr / c  # ATR en % del precio
                hm = pd.Timestamp(b["t"] + 300, unit="s", tz=MAD).strftime("%H:%M")
                if hm == "15:30":
                    us_1530 = usa_a[i]
                cx = [np.tanh(rr(deu_a, 1) / ap), np.tanh(rr(deu_a, 3) / ap / 1.7), np.tanh(rr(deu_a, 6) / ap / 2.4),
                      np.tanh(rr(deu_a, 12) / ap / 3.5),
                      np.tanh(((c / day[0]["o"] - 1) - (deu_a[i] / deu_a[idx[0]] - 1)) / ap / 3),
                      np.tanh(((c / bars_all[i - 6]["c"] - 1) - rr(deu_a, 6)) / ap / 2),
                      np.tanh(rr(usa_a, 1) / ap), np.tanh(rr(usa_a, 3) / ap / 1.7), np.tanh(rr(usa_a, 6) / ap / 2.4),
                      np.tanh(rr(usa_a, 12) / ap / 3.5), 1.0 if hm >= "15:35" else 0.0,
                      np.tanh((usa_a[i] / us_1530 - 1) / ap / 3) if us_1530 else 0.0]
                up, dn = c + K * atr, c - K * atr
                y = -1
                for k in range(j + 1, min(j + 1 + H, len(day))):
                    hu, hd = day[k]["h"] >= up, day[k]["l"] <= dn
                    if hu and hd:
                        y = -2; break
                    if hu:
                        y = 1; break
                    if hd:
                        y = 0; break
                if y == -1:
                    k = min(j + H, len(day) - 1)
                    if k > j:
                        r = day[k]["c"] / c - 1
                        y = (1 if r > 0 else 0) if abs(r) >= 0.0002 else -1
                X.append(list(x) + cx + list(drow))
                Y.append(y)
                M.append([len(kept), b["t"], b["o"], b["h"], b["l"], c, atr, close_t, open_t])
            kept.append(str(d))
        daily_bars.append({"date": str(d), "o": day[0]["o"], "h": max(z["h"] for z in day),
                           "l": min(z["l"] for z in day), "c": day[-1]["c"]})
    return np.array(X, np.float32), np.array(Y, np.int8), np.array(M), np.array(kept)


NAMES = PT.NAMES + CROSS + DFEATS

if __name__ == "__main__":
    t0 = time.time()
    K = float(sys.argv[2]); H = int(sys.argv[3])
    X, Y, M, dates = build("/tmp/ibex/daily_0900.pkl", K, H)
    np.savez_compressed(sys.argv[1], X=X, Y=Y, M=M, dates=dates)
    print(sys.argv[1], X.shape, "etiquetadas", int((Y >= 0).sum()), "seg", round(time.time() - t0))
