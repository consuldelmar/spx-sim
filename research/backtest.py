"""Backtest walk-forward completo (aprendizaje online + búsqueda nocturna cada día).

Uso: python3 -m research.backtest bars.json.gz salida.json [CLAVE=valor ...]
Las claves sobrescriben bot/config.py (p.ej. LABEL_MODE=dir COST_EDGE_W=0).
"""
import gzip
import json
import os
import sys
import time

from bot import config as C


def apply_overrides(args):
    for a in args:
        k, v = a.split("=", 1)
        if k.startswith("GRID_"):  # GRID_tp_atr=1.5,2,3,4,6,99 → valores que prueba la búsqueda nocturna
            C.PARAM_GRID = dict(C.PARAM_GRID)
            C.PARAM_GRID[k[5:]] = [float(x) for x in v.split(",")]
            continue
        if k.startswith("FIX_"):  # FIX_tp_atr=99 → parámetro fijo (inicio y rejilla)
            C.PARAM_GRID = dict(C.PARAM_GRID)
            C.PARAM_GRID[k[4:]] = [float(v)]
            C.DEFAULT_PARAMS = dict(C.DEFAULT_PARAMS)
            C.DEFAULT_PARAMS[k[4:]] = float(v)
            continue
        old = getattr(C, k)
        if isinstance(old, bool):
            v = v.lower() in ("1", "true", "si")
        elif isinstance(old, (int, float)):
            v = type(old)(float(v))
        setattr(C, k, v)
    C.HALF_SPREAD_SPY = C.SPREAD_POINTS / 20.0


def install_filter(spec):
    """FILTRO=ruta.npz:datos.npz:margen → la estrategia intradía solo entra si el modelo de patrones coincide."""
    import numpy as np
    import bot.engine as E
    pred, data, margin = spec.split(":")
    margin = float(margin)
    prob = np.load(pred)["prob"]; M = np.load(data)["M"]
    pp = {int(t) + 300: float(v) for t, v in zip(M[:, 1], prob) if v == v}
    orig = E.decide

    def wrapped(tr, price, t, p_up, atr, P, can_enter, must_flat, why):
        q = pp.get(int(t))
        if can_enter and tr["pos"] is None:
            if q is None or (p_up - 0.5) * (q - 0.5) <= 0 or abs(q - 0.5) < margin:
                can_enter = False
        return orig(tr, price, t, p_up, atr, P, can_enter, must_flat, why)
    E.decide = wrapped


def install_breakeven(spec):
    """BE=1.0 → cuando la posición va 1 ATR a favor, el stop pasa a la entrada (en vivo y en la búsqueda nocturna)."""
    import bot.engine as E
    import bot.learn as L
    trig = float(spec)
    orig = E.check_bar

    def wrapped(tr, bar, P):
        orig(tr, bar, P)
        pos = tr["pos"]
        if pos and pos.get("strategy", "intradia") == "intradia":
            s = pos["side"]
            if (pos["best"] - pos["entry"]) * s >= trig * pos["atr"] and (pos["entry"] - pos["stop"]) * s > 0:
                pos["stop"] = pos["entry"]
    E.check_bar = wrapped
    L.check_bar = wrapped


def main():
    src, out = sys.argv[1], sys.argv[2]
    extra = [a for a in sys.argv[3:] if a.startswith(("FILTRO=", "BE=", "VARIANTE="))]
    apply_overrides([a for a in sys.argv[3:] if a not in extra])
    for a in extra:
        if a.startswith("FILTRO="):
            install_filter(a.split("=", 1)[1])
        elif a.startswith("VARIANTE="):
            os.environ["SPX_VARIANTE"] = a.split("=", 1)[1]
        else:
            install_breakeven(a.split("=", 1)[1])
    from bot.data import aggregate_daily, et_date
    from bot.engine import new_state
    from bot.learn import nightly
    from bot.run import replay_day

    raw = json.load(gzip.open(src, "rt"))
    bars = [{"t": b[0], "o": b[1], "h": b[2], "l": b[3], "c": b[4], "v": b[5]} for b in raw["bars"]]
    close_map = raw["close"]
    daily_all = aggregate_daily(bars)
    dates = [d["date"] for d in daily_all if d["date"] in close_map]
    end_idx = {}
    for i, b in enumerate(bars):
        end_idx[et_date(b["t"])] = i + 1
    replay = dates[C.WARMUP_CONTEXT_DAYS:]
    state = new_state()
    state["variant"] = os.environ.get("SPX_VARIANTE", "actual")
    res, trades = [], []
    t0 = time.time()
    for k, d in enumerate(replay):
        state["daily"] = [x for x in daily_all if x["date"] < d][-80:]
        state["day"] = None
        summ, tr = replay_day(state, bars, d, 1.08, close_map[d])
        state["daily"] = [x for x in daily_all if x["date"] <= d][-80:]
        if k >= 4:
            nightly(state, d, tag="bt")
        summ.pop("params", None)
        summ["p_next"] = dict(state["params"])
        res.append(summ)
        trades.extend({k2: v for k2, v in t.items() if k2 != "why"} for t in tr)
    json.dump({"overrides": sys.argv[3:], "days": res, "trades": trades,
               "secs": round(time.time() - t0)}, open(out, "w"))
    print(out, "días", len(res), "seg", round(time.time() - t0))


if __name__ == "__main__":
    main()
