"""Aprendizaje nocturno: reentreno del modelo + prueba y error de parámetros.

1. Reentrena el modelo con todos los ejemplos guardados (los recientes pesan más).
2. Repite los últimos días con cientos de combinaciones de stop loss, take profit,
   umbral de entrada, stop dinámico... y mide beneficio, % de acierto y caída máxima.
3. Mueve los parámetros GRADUALMENTE hacia la mejor combinación, para no
   sobreajustarse a un solo día de ruido.
"""
import random

from . import config as C
from .engine import Model, new_trader, check_bar, decide, _close, time_flags


def retrain(state, seed=0):
    samples = state.get("samples", [])
    if len(samples) < 200:
        return 0
    model = Model(state["model"])
    dates = sorted({s[2] for s in samples})
    idx = {d: i for i, d in enumerate(dates)}
    last = len(dates) - 1
    rng = random.Random(seed)
    order = list(range(len(samples)))
    for _ in range(2):
        rng.shuffle(order)
        for k in order:
            x, y, d = samples[k]
            w = 0.5 ** ((last - idx[d]) / C.RECENCY_HALFLIFE_DAYS)
            model.update(x, y, C.NIGHTLY_LR, weight=w)
    state["model"] = model.to_dict()
    return len(samples)


def precompute(phist):
    """Días recientes con la predicción que el modelo hizo EN SU MOMENTO (sin mirar el futuro).

    Así la prueba y error de parámetros no se engaña con un modelo que ya ha visto esos días.
    """
    out = []
    for day in phist:
        items = []
        for t, o, h, l, c, p, atr in day["items"]:
            t_end = t + C.BAR_SEC
            can, flat = time_flags(t_end, day["open_t"], day["close_t"])
            items.append(({"t": t, "o": o, "h": h, "l": l, "c": c}, t_end, p, atr, can, flat))
        if items:
            out.append({"date": day["date"], "items": items})
    return out


def simulate(pre, P):
    rets, n, wins = [], 0, 0
    for day in pre:
        tr = new_trader(100.0, day["date"], 1.0)
        for b, t_end, p, atr, can, flat in day["items"]:
            check_bar(tr, b, P)
            decide(tr, b["c"], t_end, p, atr, P, can, flat, None)
        last = day["items"][-1]
        if tr["pos"]:
            _close(tr, last[0]["c"], last[1], "cierre_dia", P)
        rets.append(tr["cash"] - 100.0)
        n += len(tr["trades"])
        wins += sum(1 for t in tr["trades"] if t["pnl_eur"] > 0)
    return rets, n, wins


def objective(rets, n, wins):
    """Equilibrio entre beneficio total, % de acierto y caída máxima."""
    total = sum(rets)
    peak = cum = dd = 0.0
    for r in rets:
        cum += r; peak = max(peak, cum); dd = max(dd, peak - cum)
    hit = wins / n if n else 0.0
    obj = total - 0.5 * dd + 2.0 * (hit - 0.5) * min(1.0, n / 10)
    if n < 3:
        obj -= 1.0
    return obj, {"total_pct": round(total, 3), "dd_pct": round(dd, 3),
                 "hit": round(hit, 3), "n": n}


def _neighbors(P):
    out = []
    for k, grid in C.PARAM_GRID.items():
        g = sorted(grid)
        j = min(range(len(g)), key=lambda i: abs(g[i] - P[k]))
        for jj in (j - 1, j + 1):
            if 0 <= jj < len(g):
                q = dict(P); q[k] = g[jj]; out.append(q)
    return out


def search(pre, P, seed, n_random=220):
    rng = random.Random(seed)
    cands = [dict(P)] + _neighbors(P)
    for _ in range(n_random):
        cands.append({k: rng.choice(v) for k, v in C.PARAM_GRID.items()})
    scored = []
    for q in cands:
        obj, info = objective(*simulate(pre, q))
        scored.append((obj, q, info))
    cur = scored[0]
    best = max(scored, key=lambda s: s[0])
    return cur, best, len(cands)


def smooth(P, best, a=C.PARAM_SMOOTHING):
    new = {}
    for k in P:
        v = P[k] + a * (best[k] - P[k])
        new[k] = int(round(v)) if k == "cooldown" else round(v, 4)
    return new


def nightly(state, label, tag="vivo"):
    """Reentrena el modelo y ajusta parámetros por prueba y error con los últimos días."""
    n = retrain(state, seed=sum(map(ord, label)))
    pre = precompute(state.get("phist", [])[-C.SEARCH_DAYS:])
    if len(pre) < 3:
        return None
    cur, best, ncand = search(pre, state["params"], seed=sum(map(ord, label)))
    old = dict(state["params"])
    state["params"] = smooth(old, best[1])
    rec = {"date": label, "tag": tag, "samples": n, "days": len(pre), "candidates": ncand,
           "before": old, "after": state["params"], "best": best[1],
           "obj_before": round(cur[0], 3), "obj_best": round(best[0], 3),
           "info_before": cur[2], "info_best": best[2]}
    state["params_history"] = (state.get("params_history", []) + [rec])[-400:]
    return rec
