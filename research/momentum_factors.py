"""Modo momentum con datos SIP desde 2016 y factores nuevos en el filtro.

Uso: python3 -m research.momentum_factors bars_sip.json.gz carpeta_cboe VARIANTE [desde] [walk_start]
  VARIANTE: base | cal (día de Fed / dato de IPC o empleo) | term (estructura del VIX) | all
  carpeta_cboe: VIX.csv, VIX9D.csv, VIX3M.csv de CBOE. Fechas de eventos en research/data/*.txt.
Guarda los resúmenes diarios en /tmp/mf_VARIANTE.json.
"""
import bisect
import csv
import json
import os
import sys
from collections import defaultdict
from datetime import datetime

from bot import momentum as MO
from research.momentum_multi import load_us

HERE = os.path.dirname(__file__)


def cboe(path):
    out = {}
    for r in csv.DictReader(open(path)):
        try:
            d = datetime.strptime(r["DATE"], "%m/%d/%Y").date().isoformat()
            out[d] = float(r["CLOSE"])
        except (ValueError, KeyError):
            pass
    return out


def prev(series, keys, date):
    k = bisect.bisect_left(keys, date)
    return series[keys[k - 1]] if k >= 1 else None


def main():
    src, folder, variant = sys.argv[1], sys.argv[2], sys.argv[3]
    since = sys.argv[4] if len(sys.argv) > 4 else "2016-01-01"
    walk = sys.argv[5] if len(sys.argv) > 5 else "2017-01"
    vix, v9, v3 = (cboe(os.path.join(folder, f"{n}.csv")) for n in ("VIX", "VIX9D", "VIX3M"))
    k9, k3, kv = sorted(v9), sorted(v3), sorted(vix)
    ev = {n: set(open(os.path.join(HERE, "data", f"{n}.txt")).read().split()) for n in ("fomc", "cpi", "nfp")}

    def extra(date):
        x = []
        if variant in ("cal", "all"):
            x += [1.0 if date in ev["fomc"] else 0.0, 1.0 if (date in ev["cpi"] or date in ev["nfp"]) else 0.0]
        if variant in ("term", "all"):
            a, b, c = prev(v9, k9, date), prev(vix, kv, date), prev(v3, k3, date)
            x += [(a / b - 1) if a and b else 0.0, (b / c - 1) if b and c else 0.0]
        return x

    orig = MO._features
    MO._features = lambda d, *a: orig(d, *a) + extra(d["date"])
    name = variant
    volk = float(os.environ.get("VOLK", "0"))  # VOLK=0.038 → apalancamiento del día = min(5, VOLK / volatilidad de 14 días)
    if volk:
        nd = MO.new_day

        def new_day(date, open_t, ctx, capital):
            MO.LEV = min(5.0, volk / max(ctx["vol14"], 1e-4))
            return nd(date, open_t, ctx, capital)
        MO.new_day = new_day
        name = f"{variant}_k{volk}"
    days = [(d, b) for d, b in load_us(src) if d >= since]
    summ, trades, rows, prof, final = MO.replay(days, vix, walk_start=walk, capital=1000.0)
    json.dump({"variant": name, "since": since, "walk": walk, "days": summ,
               "trades": [{k: t[k] for k in ("date", "pnl_eur", "ret_pct")} for t in trades],
               "w": final and final.get("w")}, open(f"/tmp/mf_{name}_{since[:4]}.json", "w"))
    print(name, since, "días", len(summ), "operaciones", len(trades), flush=True)


def report(names, start="2017-01"):
    for n in names:
        r = json.load(open(f"/tmp/mf_{n}.json"))
        S = [s for s in r["days"] if s["date"] >= start]
        T = [t for t in r["trades"] if t["date"] >= start]
        cap, peak, dd = 1000.0, 1000.0, 0.0
        yrs = defaultdict(lambda: 1.0); raw = defaultdict(float)
        for s in S:
            g = 1 + s["ret_pct"] / 100; cap *= g; yrs[s["date"][:4]] *= g
            raw[s["date"][:4]] += s["base_ret_pct"]
            peak = max(peak, cap); dd = max(dd, 1 - cap / peak)
        sub = {}
        for a, b in (("2017", "2021"), ("2021", "2027")):
            c = 1.0
            for s in S:
                if a <= s["date"][:4] < b:
                    c *= 1 + s["ret_pct"] / 100
            sub[f"{a}-{int(b) - 1}"] = round(1000 * c)
        hit = 100 * sum(1 for t in T if t["pnl_eur"] > 0) / max(1, len(T))
        print(f"{n:10s} 1000→{cap:8.0f}  caída {100*dd:4.1f}%  ops {len(T):4d}  acierto {hit:4.1f}%  {sub}")
        print("   por año %:", {y: round(100 * (v - 1)) for y, v in sorted(yrs.items())})
        print("   sin filtro 5x (suma %):", {y: round(v) for y, v in sorted(raw.items())})


if __name__ == "__main__":
    if sys.argv[1] == "informe":
        report(sys.argv[2:])
    else:
        main()
