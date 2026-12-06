"""Aprendizaje nocturno: reentreno del modelo + prueba y error de parámetros.

1. Reentrena el modelo con todos los ejemplos guardados (los recientes pesan más).
2. Repite los últimos días con cientos de combinaciones de stop loss, take profit,
   umbral de entrada, stop dinámico... y mide beneficio, % de acierto y caída máxima.
3. Mueve los parámetros GRADUALMENTE hacia la mejor combinación, para no
   sobreajustarse a un solo día de ruido.
"""
import random

from . import config as C
from . import features as F
from .engine import Model, new_trader, check_bar, decide, _close, time_flags
from .data import et_date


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


def precompute(bars_all, daily_all, dates, close_map, model):
    """Para cada día: velas + probabilidad del modelo y ATR al cierre de cada vela."""
    by_day = {}
    for i, b in enumerate(bars_all):
        by_day.setdefault(et_date(b["t"]), []).append(i)
    out = []
    for d in dates:
        ids = by_day.get(d)
        daily = [x for x in daily_all if x["date"] < d][-60:]
        if not ids or len(daily) < 3:
            continue
        start = ids[0]
        open_t = bars_all[start]["t"]
        close_t = close_map[d]
        items = []
        for i in ids:
            lo = min(start, i + 1 - F.WIN)
            lo = max(lo, 0)
            ctx = bars_all[lo:i + 1]
            b = bars_all[i]
            t_end = b["t"] + C.BAR_SEC
            x, atr = F.compute(daily, ctx, start - lo, b["c"], t_end, open_t, close_t)
            can, flat = time_flags(t_end, open_t, close_t)
            items.append((b, t_end, model.p(x) if x else 0.5, atr or 0.0, can and x is not None, flat))
        out.append({"date": d, "items": items})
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


def nightly(state, bars_all, close_map, label, tag="vivo"):
    """Ejecuta el ciclo de aprendizaje con las velas disponibles hasta hoy."""
    n = retrain(state, seed=sum(map(ord, label)))
    model = Model(state["model"])
    daily_all = state["daily"]
    dates = sorted({et_date(b["t"]) for b in bars_all})
    dates = [d for d in dates if d in close_map and any(x["date"] < d for x in daily_all)]
    dates = dates[-C.SEARCH_DAYS:]
    if len(dates) < 3:
        return None
    pre = precompute(bars_all, daily_all, dates, close_map, model)
    cur, best, ncand = search(pre, state["params"], seed=sum(map(ord, label)))
    old = dict(state["params"])
    state["params"] = smooth(old, best[1])
    rec = {"date": label, "tag": tag, "samples": n, "days": len(pre), "candidates": ncand,
           "before": old, "after": state["params"], "best": best[1],
           "obj_before": round(cur[0], 3), "obj_best": round(best[0], 3),
           "info_before": cur[2], "info_best": best[2]}
    state["params_history"] = (state.get("params_history", []) + [rec])[-400:]
    return rec
