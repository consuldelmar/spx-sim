"""Modo momentum (zona de ruido + filtro) en otros índices y acciones, igual que en vivo (5x, compuesto).

Uso: python3 -m research.momentum_multi NOMBRE fuente coste_ida_vuelta_pct [NOMBRE fuente coste ...]
  fuente = ruta a bars_*.json.gz (Alpaca, sesión EE. UU.) o eu:ruta.csv (Dukascopy, sesión 9:00-17:30 Madrid)
  coste  = spread ida y vuelta en % del precio (p. ej. 0.02); "vivo" = el coste del SPY en vivo
"""
import csv
import gzip
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from bot import momentum as MO
from bot.data import ET, et_date
from research.ibex.load import yahoo_daily

MAD = ZoneInfo("Europe/Madrid")
US_CHECKS, US_SLOTS = list(MO.CHECKS), list(MO.SLOTS)


def load_us(path):
    raw = json.load(gzip.open(path, "rt"))
    by = defaultdict(list)
    for t, o, h, l, c, v in raw["bars"]:
        by[et_date(t)].append({"t": t, "o": o, "h": h, "l": l, "c": c, "v": v})
    return [(d, by[d]) for d in sorted(by)]


def load_eu(path):
    """Sesión 9:00-17:30 de Madrid, re-etiquetada como si empezara a las 9:30 ET del mismo día."""
    by = defaultdict(list)
    with open(path) as f:
        for r in csv.DictReader(f):
            t = int(r["timestamp"]) // 1000
            lt = datetime.fromtimestamp(t, MAD)
            m = lt.hour * 60 + lt.minute - 540
            if 0 <= m < 510 and lt.weekday() < 5:
                d = lt.date().isoformat()
                o0 = int(datetime.fromisoformat(d).replace(hour=9, minute=30, tzinfo=ET).timestamp())
                by[d].append({"t": o0 + m * 60, "o": float(r["open"]), "h": float(r["high"]),
                              "l": float(r["low"]), "c": float(r["close"]), "v": float(r["volume"]) or 1.0})
    return [(d, by[d]) for d in sorted(by) if len(by[d]) >= 90]


def stats(summ, trades, start="2021-01"):
    S = [s for s in summ if s["date"] >= start]
    cap, peak, dd = 1000.0, 1000.0, 0.0
    years, wk = defaultdict(lambda: 1.0), defaultdict(lambda: 1.0)
    for s in S:
        g = 1 + s["ret_pct"] / 100
        cap *= g; years[s["date"][:4]] *= g
        wk[datetime.fromisoformat(s["date"]).isocalendar()[:2]] *= g
        peak = max(peak, cap); dd = max(dd, 1 - cap / peak)
    T = [t for t in trades if t["date"] >= start]
    w = [t["ret_pct"] for t in T if t["pnl_eur"] > 0]; l = [t["ret_pct"] for t in T if t["pnl_eur"] <= 0]
    return {"capital": round(cap), "dd_pct": round(100 * dd, 1), "n": len(T),
            "acierto": round(100 * len(w) / max(1, len(T)), 1),
            "gana_media": round(sum(w) / max(1, len(w)), 2), "pierde_media": round(sum(l) / max(1, len(l)), 2),
            "semanas_pos": round(100 * sum(1 for v in wk.values() if v > 1) / max(1, len(wk))),
            "años": {y: round(100 * (v - 1)) for y, v in sorted(years.items())},
            "sin_filtro_5x_fijo": round(sum(s["base_ret_pct"] for s in S) * 10)}


def main():
    vx = yahoo_daily("/tmp/ibex/daily_VIX.csv")["Close"]
    vix = {str(k)[:10]: float(v) for k, v in vx.items()}
    out = {}
    a = sys.argv[1:]
    for i in range(0, len(a), 3):
        name, src, cost = a[i], a[i + 1], a[i + 2]
        eu = src.startswith("eu:")
        days = load_eu(src[3:]) if eu else load_us(src)
        MO.CHECKS = list(range(30, 510, 30)) if eu else US_CHECKS
        MO.SLOTS = list(range(5, 515, 5)) if eu else US_SLOTS
        MO.HALF_FRAC = None if cost == "vivo" else float(cost) / 200
        summ, trades, rows, prof, final = MO.replay(days, vix, capital=1000.0)
        st = stats(summ, trades)
        st["dias"] = len(days); st["coste_rt_pct"] = cost
        out[name] = st
        print(name, json.dumps(st, ensure_ascii=False), flush=True)
    json.dump(out, open("/tmp/mom_multi.json" if len(a) > 3 else f"/tmp/mom_{a[0]}.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
