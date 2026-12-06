"""Evalúa predicciones fuera de muestra y simula operaciones del modo predictivo.
Uso: python3 -m research.pattern_eval datos.npz pred1.npz [pred2.npz ...] [--thr 0.04,0.06]
"""
import sys
import numpy as np

from bot import config as C

DEV = ("2021-07", "2025-07")   # [inicio, fin) desarrollo
TEST = ("2025-07", "2099-01")


def auc(y, p):
    order = np.argsort(p)
    r = np.empty(len(p)); r[order] = np.arange(1, len(p) + 1)
    n1 = y.sum(); n0 = len(y) - n1
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n0 * n1)


def pred_metrics(Y, prob, sel):
    s = sel & (Y >= 0) & ~np.isnan(prob)
    y, p = Y[s], prob[s]
    out = {"n": int(s.sum()), "acc": round(100 * ((p > .5) == (y == 1)).mean(), 2), "auc": round(auc(y, p), 4)}
    for c in (0.03, 0.06, 0.1):
        k = np.abs(p - .5) >= c
        out[f"acc@{c}"] = (round(100 * ((p[k] > .5) == (y[k] == 1)).mean(), 1), int(k.sum())) if k.any() else None
    return out


def simulate(M, prob, sel, thr, K=C.BARRIER_K, H=C.BARRIER_H, lev=C.LEVERAGE, budget=C.DAILY_BUDGET_EUR,
             half=C.HALF_SPREAD_SPY, cost_w=1.0, flat_min=20, noentry_min=25, first_min=5):
    """Modo predictivo: entra si la ventaja supera umbral + coste; sale en ±K·ATR, a las H velas o a las 15:40."""
    day = M[:, 0].astype(int)
    pnl_day = {}
    trades = []
    idx = np.where(sel)[0]
    i = 0
    while i < len(idx):
        r = idx[i]
        dd = day[r]
        j = i
        rows = []
        while j < len(idx) and day[idx[j]] == dd:
            rows.append(idx[j]); j += 1
        i = j
        cash = budget
        pos = None
        for q, rr in enumerate(rows):
            t, o, h, l, c, atr, close_t, open_t = M[rr, 1:9]
            t_end = t + 300
            left = (close_t - t_end) / 60
            since = (t_end - open_t) / 60
            if pos:
                s = pos["side"]
                hit = None
                if q > pos["q"]:
                    if (o - pos["sl"]) * s <= 0: hit = o
                    elif (o - pos["tp"]) * s >= 0: hit = o
                    elif ((l if s > 0 else h) - pos["sl"]) * s <= 0: hit = pos["sl"]
                    elif ((h if s > 0 else l) - pos["tp"]) * s >= 0: hit = pos["tp"]
                if hit is None and (q - pos["q"] >= H or left <= flat_min):
                    hit = c
                if hit is not None:
                    ex = hit - s * half
                    pl = s * pos["qty"] * (ex - pos["e"])
                    cash += pl
                    trades.append(pl)
                    pos = None
            p = prob[rr]
            if pos is None and not np.isnan(p) and since >= first_min and left > noentry_min:
                need = thr + cost_w * (2 * half / atr) / (2 * K)
                e = p - 0.5
                if abs(e) >= need:
                    s = 1 if e > 0 else -1
                    en = c + s * half
                    pos = {"side": s, "e": en, "qty": cash * lev / en, "sl": en - s * K * atr,
                           "tp": en + s * K * atr, "q": q}
        if pos:
            c = M[rows[-1], 5]; s = pos["side"]
            pl = s * pos["qty"] * ((c - s * half) - pos["e"]); cash += pl; trades.append(pl)
        pnl_day[dd] = cash - budget
    return pnl_day, trades


def summarize(pnl_day, trades, ndays):
    v = np.array(list(pnl_day.values())) if pnl_day else np.zeros(1)
    t = np.array(trades) if trades else np.zeros(1)
    cum = np.cumsum(v); dd = (np.maximum.accumulate(cum) - cum).max() if len(cum) else 0
    return {"dias": ndays, "total": round(v.sum(), 1), "media": round(v.mean(), 2),
            "sharpe": round(v.mean() / v.std() * np.sqrt(252), 2) if v.std() > 0 else 0,
            "dd": round(dd, 1), "ops_dia": round(len(trades) / max(ndays, 1), 2),
            "gan%": round(100 * (t > 0).mean(), 1) if trades else 0,
            "pf": round(t[t > 0].sum() / -t[t <= 0].sum(), 2) if (t <= 0).any() and t[t <= 0].sum() < 0 else 0}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    thrs = [0.04]
    if "--thr" in sys.argv:
        thrs = [float(v) for v in sys.argv[sys.argv.index("--thr") + 1].split(",")]
        args = [a for a in args if a != sys.argv[sys.argv.index("--thr") + 1]]
    d = np.load(args[0])
    Y, M, dates = d["Y"], d["M"], d["dates"]
    month = np.array([dates[int(i)][:7] for i in M[:, 0]])
    import os
    K = float(os.environ.get("K", C.BARRIER_K)); H = int(os.environ.get("H", C.BARRIER_H))
    for f in args[1:]:
        pr = np.load(f)
        prob = pr["prob"]
        print(f"\n== {f}  {pr['params']}")
        for lab, (a, b) in (("desarrollo", DEV), ("prueba", TEST)):
            sel = (month >= a) & (month < b)
            print(f"  {lab:10} predicción: {pred_metrics(Y, prob, sel)}")
            nd = len(set(M[sel, 0].astype(int)))
            for thr in thrs:
                pdays, tr = simulate(M, prob, sel, thr, K=K, H=H)
                print(f"  {lab:10} umbral {thr}: {summarize(pdays, tr, nd)}")


if __name__ == "__main__":
    main()
