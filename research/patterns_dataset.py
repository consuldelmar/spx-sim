"""Construye el conjunto de datos del modo predictivo (variables de patrones + etiquetas por barreras).
Uso: python3 -m research.patterns_dataset bars.json.gz salida.npz
"""
import gzip, json, sys, time
import numpy as np
from bot import patterns as PT
from bot import config as C
from bot.data import aggregate_daily, et_date, default_close


def build(bars, close_map, K=C.BARRIER_K, H=C.BARRIER_H):
    daily = aggregate_daily(bars)
    by = {}
    for i, b in enumerate(bars):
        by.setdefault(et_date(b["t"]), []).append(i)
    dates = sorted(by)
    X, Y, M = [], [], []
    for di, d in enumerate(dates):
        ids = by[d]
        dl = [x for x in daily if x["date"] < d][-30:]
        if len(dl) < 20 or ids[0] < PT.CONTEXT:
            continue
        day = [bars[i] for i in ids]
        prev = bars[ids[0] - PT.CONTEXT:ids[0]]
        close_t = close_map.get(d) or default_close(day)
        feats = PT.day_features(prev, day, dl, day[0]["t"], close_t)
        for j, (x, atr) in enumerate(feats):
            b = day[j]
            up, dn = b["c"] + K * atr, b["c"] - K * atr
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
                    r = day[k]["c"] / b["c"] - 1
                    y = (1 if r > 0 else 0) if abs(r) >= C.MIN_MOVE else -1
            X.append(x)
            Y.append(y)
            M.append([di, b["t"], b["o"], b["h"], b["l"], b["c"], atr, close_t, day[0]["t"]])
    return np.array(X, dtype=np.float32), np.array(Y, dtype=np.int8), np.array(M, dtype=np.float64), dates


if __name__ == "__main__":
    t0 = time.time()
    raw = json.load(gzip.open(sys.argv[1], "rt"))
    bars = [{"t": b[0], "o": b[1], "h": b[2], "l": b[3], "c": b[4], "v": b[5]} for b in raw["bars"]]
    K = float(sys.argv[3]) if len(sys.argv) > 3 else C.BARRIER_K
    H = int(sys.argv[4]) if len(sys.argv) > 4 else C.BARRIER_H
    X, Y, M, dates = build(bars, raw["close"], K, H)
    np.savez_compressed(sys.argv[2], X=X, Y=Y, M=M, dates=np.array(dates))
    print("filas", len(X), "etiquetadas", int((Y >= 0).sum()), "seg", round(time.time() - t0))
