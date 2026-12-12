"""¿Revisar cada minuto en vez de cada 5? Conservador con velas reales de 1 min (walk-forward completo).

Uso: python3 -m research.cadencia bars_1Min.json.gz salida.json

Las velas de 5 min se construyen agrupando las de 1 min, así que el modelo, sus señales y el
aprendizaje (online + búsqueda nocturna) son idénticos en todas las variantes. Cada día se repite
desde la misma copia del estado con tres formas de ejecutar:

- A "5min"      : como ahora. Decide al cerrar cada vela de 5 min; stops con máx./mín. de la vela de 5 min
                  (si se tocan stop y objetivo en la misma vela, se asume el stop).
- C "stops_1m"  : igual que A, pero los stops y objetivos se revisan con velas de 1 min.
- B "1min"      : además decide cada minuto (precio = cierre de la vela de 1 min, señales con las velas
                  de 5 min ya cerradas, igual que hace un tick en vivo entre dos velas).
- "1min_simple" : el agente actual tal cual, ejecutado cada minuto: decide cada minuto, pero los stops
                  se siguen revisando con las velas de 5 min (y con el precio de cada minuto).
- "stops_1m_sin_trail": stops y objetivos con velas de 1 min, pero el stop dinámico se mueve cada 5 min.
(variantes con MODOS=1min_simple,stops_1m_sin_trail)

El estado que pasa al día siguiente (modelo, parámetros) es el de A; B y C no lo alteran.
"""
import copy
import gzip
import json
import sys
import time
from collections import defaultdict

from bot import config as C
import bot.engine as E
from bot.data import aggregate_daily, et_date
from bot.engine import Engine, new_state
from bot.learn import nightly
from bot.run import _ctx, _day_index
import os

MODOS = tuple(os.environ.get("MODOS", "1min,stops_1m").split(","))


def sub_check(tr, sb, P, trail=True):
    """check_bar con una vela de 1 min (la salida se fecha al final de ese minuto)."""
    pos = tr["pos"]
    if not pos or sb["t"] < pos["entry_t"]:
        return
    s, end = pos["side"], sb["t"] + 60
    o, h, l = sb["o"], sb["h"], sb["l"]
    adverse, favour = (l, h) if s > 0 else (h, l)
    if (o - pos["stop"]) * s <= 0:
        return E._close(tr, o, end, E._stop_reason(pos), P)
    if (o - pos["tp"]) * s >= 0:
        return E._close(tr, o, end, "take_profit", P)
    if (adverse - pos["stop"]) * s <= 0:
        return E._close(tr, pos["stop"], end, E._stop_reason(pos), P)
    if (favour - pos["tp"]) * s >= 0:
        return E._close(tr, pos["tp"], end, "take_profit", P)
    if trail and P["trail_atr"] > 0 and pos.get("strategy", "intradia") == "intradia":
        pos["best"] = max(pos["best"], favour) if s > 0 else min(pos["best"], favour)
        ns = pos["best"] - s * P["trail_atr"] * pos["atr"]
        if (ns - pos["stop"]) * s > 0:
            pos["stop"] = ns
            if (ns - pos["entry"]) * s > 0:
                pos["trailed"] = True


def replay(state, bars, subs, d, fx, close_t, mode):
    ids = _day_index(bars, d)
    eng = Engine(state)
    eng.start_day(d, fx, bars[ids[0]]["t"], close_t)
    tr = eng.day["trader"]
    for i in ids:
        if mode != "5min":
            sb_list = subs.get(bars[i]["t"], [])
            if i > ids[0]:
                pctx, pds = _ctx(bars, ids[0], i - 1)
            for j, sb in enumerate(sb_list):
                if mode in ("1min", "stops_1m"):
                    sub_check(tr, sb, eng.P)
                elif mode == "stops_1m_sin_trail":
                    sub_check(tr, sb, eng.P, trail=False)
                # el último minuto de la vela lo decide la vela de 5 min (igual que en A)
                if mode in ("1min", "1min_simple") and i > ids[0] and j < len(sb_list) - 1:
                    eng.decide(sb["c"], sb["t"] + 60, pctx, pds)
        ctx, ds = _ctx(bars, ids[0], i)
        x, atr = eng.on_bar(bars[i], ctx, ds)
        eng.decide(bars[i]["c"], bars[i]["t"] + C.BAR_SEC, ctx, ds, x, atr)
    last = bars[ids[-1]]
    return eng.end_day(last["c"], max(close_t, last["t"] + C.BAR_SEC))


def main():
    src, out = sys.argv[1], sys.argv[2]
    raw = json.load(gzip.open(src, "rt"))
    ones = [{"t": b[0], "o": b[1], "h": b[2], "l": b[3], "c": b[4], "v": b[5]} for b in raw["bars"]]
    g = defaultdict(list)
    for b in ones:
        g[b["t"] - b["t"] % 300].append(b)
    bars, subs = [], {}
    for t0 in sorted(g):
        sb = sorted(g[t0], key=lambda b: b["t"])
        subs[t0] = sb
        bars.append({"t": t0, "o": sb[0]["o"], "h": max(b["h"] for b in sb), "l": min(b["l"] for b in sb),
                     "c": sb[-1]["c"], "v": sum(b["v"] for b in sb)})
    close_map = raw["close"]
    daily_all = aggregate_daily(bars)
    dates = [x["date"] for x in daily_all if x["date"] in close_map]
    replay_dates = dates[C.WARMUP_CONTEXT_DAYS:]
    state = new_state()
    res = []
    t0 = time.time()
    for k, d in enumerate(replay_dates):
        state["daily"] = [x for x in daily_all if x["date"] < d][-80:]
        state["day"] = None
        row = {"date": d}
        for mode in MODOS:
            st = copy.deepcopy(state)
            summ, trades = replay(st, bars, subs, d, 1.08, close_map[d], mode)
            row[mode] = [summ["ret_pct"], summ["n_trades"], summ["wins"],
                         sum(t["pnl_eur"] for t in trades if t.get("strategy") == "intradia") / summ["start_eur"] * 100]
        summ, trades = replay(state, bars, subs, d, 1.08, close_map[d], "5min")
        row["5min"] = [summ["ret_pct"], summ["n_trades"], summ["wins"],
                       sum(t["pnl_eur"] for t in trades if t.get("strategy") == "intradia") / summ["start_eur"] * 100]
        state["daily"] = [x for x in daily_all if x["date"] <= d][-80:]
        if k >= 4:
            nightly(state, d, tag="bt")
        res.append(row)
        if k % 20 == 0:
            print(d, round(time.time() - t0), "s", {m: round(sum(r[m][0] for r in res), 1) for m in ("5min",) + MODOS}, flush=True)
            json.dump(res, open(out, "w"))
    json.dump(res, open(out, "w"))
    print(out, "días", len(res), "seg", round(time.time() - t0))


if __name__ == "__main__":
    main()
