"""Evalúa predicciones intradía del IBEX y simula operaciones (spread de 5 puntos, 1.000 €/día).
Uso: python3 -m research.ibex.eval_intraday datos.npz K H pred1.npz [pred2.npz ...]
"""
import sys
import numpy as np

from research.pattern_eval import simulate, summarize, pred_metrics
from research.ibex.wf import DEV, TEST

HALF = 2.5  # medio spread en puntos (XTB SPA35 ~5 puntos por operación completa)


def simulate_adaptive(M, prob, sel, thr, K, H, lev, window=20, bad=0.45, extra=0.04):
    """'Aprende de aciertos y errores': si las últimas operaciones van mal, exige más ventaja."""
    day = M[:, 0].astype(int)
    pnl_day, trades, hist = {}, [], []
    idx = np.where(sel)[0]
    i = 0
    while i < len(idx):
        dd = day[idx[i]]; rows = []
        while i < len(idx) and day[idx[i]] == dd:
            rows.append(idx[i]); i += 1
        cash, pos = 1000.0, None
        for q, rr in enumerate(rows):
            t, o, h, l, c, atr, close_t, open_t = M[rr, 1:9]
            left = (close_t - t - 300) / 60; since = (t + 300 - open_t) / 60
            if pos:
                s = pos["side"]; hit = None
                if q > pos["q"]:
                    if (o - pos["sl"]) * s <= 0 or (o - pos["tp"]) * s >= 0: hit = o
                    elif ((l if s > 0 else h) - pos["sl"]) * s <= 0: hit = pos["sl"]
                    elif ((h if s > 0 else l) - pos["tp"]) * s >= 0: hit = pos["tp"]
                if hit is None and (q - pos["q"] >= H or left <= 5):
                    hit = c
                if hit is not None:
                    pl = s * pos["qty"] * ((hit - s * HALF) - pos["e"]); cash += pl
                    trades.append(pl); hist.append(pl > 0); pos = None
            p = prob[rr]
            if pos is None and p == p and since >= 5 and left > 15:
                recent = hist[-window:]
                need = thr + (2 * HALF / atr) / (2 * K)
                if len(recent) >= window and np.mean(recent) < bad:
                    need += extra
                e = p - 0.5
                if abs(e) >= need:
                    s = 1 if e > 0 else -1; en = c + s * HALF
                    pos = {"side": s, "e": en, "qty": cash * lev / en, "sl": en - s * K * atr,
                           "tp": en + s * K * atr, "q": q}
        if pos:
            c = M[rows[-1], 5]; s = pos["side"]
            pl = s * pos["qty"] * ((c - s * HALF) - pos["e"]); cash += pl; trades.append(pl); hist.append(pl > 0)
        pnl_day[dd] = cash - 1000.0
    return pnl_day, trades


def main():
    d = np.load(sys.argv[1]); K = float(sys.argv[2]); H = int(sys.argv[3])
    Y, M, dates = d["Y"], d["M"], d["dates"]
    month = np.array([dates[int(i)][:7] for i in M[:, 0]])
    for f in sys.argv[4:]:
        prob = np.load(f)["prob"]
        print(f"\n== {f}")
        for lab, (a, b) in (("desarrollo", DEV), ("prueba", TEST)):
            sel = (month >= a) & (month < b)
            print(f"  {lab:10} predicción: {pred_metrics(Y, prob, sel)}")
            nd = len(set(M[sel, 0].astype(int)))
            for thr in (0.04, 0.08, 0.12):
                for lev in (3, 5):
                    pdays, tr = simulate(M, prob, sel, thr, K=K, H=H, lev=lev, budget=1000.0, half=HALF,
                                         flat_min=5, noentry_min=15)
                    pa, ta = simulate_adaptive(M, prob, sel, thr, K, H, lev)
                    s1, s2 = summarize(pdays, tr, nd), summarize(pa, ta, nd)
                    print(f"  {lab:10} umbral {thr} {lev}x: {s1['total']:>8}€ sh {s1['sharpe']:>5} ops/día {s1['ops_dia']:>4} "
                          f"gan {s1['gan%']:>4}% | adaptativo: {s2['total']:>8}€ sh {s2['sharpe']:>5} ops/día {s2['ops_dia']:>4}")


if __name__ == "__main__":
    main()
